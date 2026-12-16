# Copyright (c) 2026, Clearbuild Labs and contributors
# For license information, please see license.txt
"""Runs inside a bench with ERPNext installed (see README.md, "Tests"):

    bench --site test_site set-config allow_tests true
    bench --site test_site run-tests --app payment_guard

Each check is exercised end to end with real ERPNext documents: a supplier, Purchase Invoices, a Bank Account
and Payment Entries are created and submitted, and the test looks for the Payment Guard Alert they leave.
"""

import frappe
from frappe.tests.utils import FrappeTestCase
from frappe.utils import add_days, getdate, nowdate

from payment_guard import events

ALERT = "Payment Guard Alert"


def _company():
    """A company with the default cash and payable accounts that the test payments use."""
    return frappe.db.get_value(
        "Company",
        {"default_cash_account": ["is", "set"], "default_payable_account": ["is", "set"]},
        "name",
        order_by="creation asc",
    )


def _supplier():
    supplier = frappe.new_doc("Supplier")
    supplier.supplier_name = f"PG Test Supplier {frappe.generate_hash(length=8)}"
    supplier.supplier_group = frappe.db.get_value("Supplier Group", {"is_group": 0}, "name")
    supplier.insert(ignore_permissions=True)
    return supplier.name


def _item():
    code = "PG Test Service"
    if not frappe.db.exists("Item", code):
        item = frappe.new_doc("Item")
        item.item_code = code
        item.item_name = code
        item.item_group = frappe.db.get_value("Item Group", {"is_group": 0}, "name")
        item.stock_uom = "Nos"
        item.is_stock_item = 0
        item.insert(ignore_permissions=True)
    return code


def _invoice(supplier, bill_no, amount, day, submit=True):
    invoice = frappe.new_doc("Purchase Invoice")
    invoice.supplier = supplier
    invoice.company = _company()
    invoice.set_posting_time = 1
    invoice.posting_date = day
    invoice.bill_no = bill_no
    invoice.bill_date = day
    invoice.append("items", {"item_code": _item(), "qty": 1, "rate": amount})
    invoice.insert(ignore_permissions=True)
    if submit:
        invoice.submit()
    return invoice


def _bank_account(supplier, iban, is_default=1):
    bank = "PG Test Bank"
    if not frappe.db.exists("Bank", bank):
        frappe.get_doc({"doctype": "Bank", "bank_name": bank}).insert(ignore_permissions=True)
    account = frappe.new_doc("Bank Account")
    account.account_name = f"PG {frappe.generate_hash(length=6)}"
    account.bank = bank
    account.party_type = "Supplier"
    account.party = supplier
    account.iban = iban
    account.is_default = is_default
    account.insert(ignore_permissions=True)
    return account


def _payment(supplier, amount, day, party_bank_account=None):
    company = frappe.get_cached_doc("Company", _company())
    payment = frappe.new_doc("Payment Entry")
    payment.payment_type = "Pay"
    payment.company = company.name
    payment.posting_date = day
    payment.party_type = "Supplier"
    payment.party = supplier
    payment.party_bank_account = party_bank_account
    payment.paid_from = company.default_cash_account
    payment.paid_to = company.default_payable_account
    payment.paid_amount = amount
    payment.received_amount = amount
    payment.insert(ignore_permissions=True)
    payment.submit()
    return payment


def _alerts(doc, rule):
    return frappe.get_all(
        ALERT,
        filters={"reference_doctype": doc.doctype, "reference_name": doc.name, "rule": rule},
        fields=["name", "status", "message", "amount"],
    )


class TestPaymentGuardAlert(FrappeTestCase):
    def setUp(self):
        settings = frappe.get_single("Payment Guard Settings")
        settings.enabled = 1
        settings.block_on_submit = 0
        settings.record_alerts = 1
        settings.save(ignore_permissions=True)
        frappe.clear_document_cache("Payment Guard Settings", "Payment Guard Settings")

    def test_settings_have_defaults(self):
        settings = frappe.get_single("Payment Guard Settings")
        self.assertTrue(settings.enabled)
        self.assertFalse(settings.block_on_submit)

    def test_receipt_is_not_checked(self):
        doc = frappe._dict(
            payment_type="Receive", party_type="Customer", party="_Test Customer", posting_date="2026-12-12"
        )
        self.assertEqual(events.check_payment_entry(doc), [])

    def test_duplicate_invoice_number(self):
        supplier = _supplier()
        _invoice(supplier, "F-2026/0042", 120, add_days(nowdate(), -3))
        second = _invoice(supplier, "f2026 42", 95, nowdate())
        alerts = _alerts(second, "Duplicate invoice")
        self.assertEqual(len(alerts), 1)
        self.assertEqual(alerts[0].status, "Open")

    def test_unusual_amount(self):
        supplier = _supplier()
        for days_ago, amount in ((40, 100), (30, 110), (20, 90), (10, 105)):
            _invoice(supplier, f"N-{days_ago}", amount, add_days(nowdate(), -days_ago))
        big = _invoice(supplier, "N-BIG", 900, nowdate())
        self.assertEqual(len(_alerts(big, "Unusual amount")), 1)
        usual = _invoice(supplier, "N-OK", 120, nowdate())
        self.assertEqual(_alerts(usual, "Unusual amount"), [])

    def test_new_bank_account_before_payment(self):
        supplier = _supplier()
        _bank_account(supplier, "ES9121000418450200051332", is_default=0)
        new = _bank_account(supplier, "GB33BUKB20201555555555", is_default=1)
        payment = _payment(supplier, 500, _weekday(nowdate()), party_bank_account=new.name)
        alerts = _alerts(payment, "Bank account change")
        self.assertEqual(len(alerts), 1)
        self.assertIn("5555", alerts[0].message)
        self.assertNotIn("GB33BUKB20201555555555", alerts[0].message)

    def test_first_bank_account_is_not_a_change(self):
        supplier = _supplier()
        only = _bank_account(supplier, "DE89370400440532013000")
        payment = _payment(supplier, 500, _weekday(nowdate()), party_bank_account=only.name)
        self.assertEqual(_alerts(payment, "Bank account change"), [])

    def test_payment_on_a_saturday(self):
        supplier = _supplier()
        saturday = _saturday(nowdate())
        payment = _payment(supplier, 250, saturday)
        self.assertEqual(len(_alerts(payment, "Non-working day")), 1)

    def test_alert_is_recorded_once(self):
        supplier = _supplier()
        payment = _payment(supplier, 75, _saturday(nowdate()))
        finding = events.rules.non_working_day(getdate(payment.posting_date), 75.0)
        events._record(payment, finding, "again", supplier, "USD")
        self.assertEqual(len(_alerts(payment, "Non-working day")), 1)

    def test_block_on_submit(self):
        settings = frappe.get_single("Payment Guard Settings")
        settings.block_on_submit = 1
        settings.save(ignore_permissions=True)
        frappe.clear_document_cache("Payment Guard Settings", "Payment Guard Settings")
        supplier = _supplier()
        _invoice(supplier, "B-1", 50, add_days(nowdate(), -2))
        duplicate = _invoice(supplier, "B-1", 60, nowdate(), submit=False)
        self.assertRaises(frappe.ValidationError, duplicate.submit)


def _saturday(day):
    """The most recent Saturday on or before ``day``, inside the current fiscal year where possible."""
    day = getdate(day)
    return add_days(day, -((day.weekday() - 5) % 7))


def _weekday(day):
    """``day`` moved back to a Monday to Friday, so the non-working-day check stays out of the way."""
    day = getdate(day)
    return add_days(day, -max(0, day.weekday() - 4))
