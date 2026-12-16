"""Doc event hooks: read the documents with Frappe, call the pure rules in rules.py, warn and record.

Doctype and field names checked against the frappe/erpnext and frappe/frappe repositories, branch version-15
(the JSON files under erpnext/accounts/doctype/..., erpnext/setup/doctype/... and frappe/core/doctype/...):

- Purchase Invoice (erpnext/accounts/doctype/purchase_invoice/purchase_invoice.json): supplier (Link Supplier),
  bill_no (Data, "Supplier Invoice No"), bill_date (Date), posting_date (Date), company (Link Company),
  currency (Link Currency), grand_total, base_grand_total (Currency, company currency), is_return (Check).
- Payment Entry (erpnext/accounts/doctype/payment_entry/payment_entry.json): payment_type (Select:
  Receive, Pay, Internal Transfer), party_type (Link DocType), party (Dynamic Link), paid_amount,
  base_paid_amount (Currency, company currency), posting_date (Date), company, party_bank_account (Link Bank
  Account), bank_account (Link Bank Account, the company's own).
- Bank Account (erpnext/accounts/doctype/bank_account/bank_account.json): party_type, party, iban,
  bank_account_no, is_default, disabled; "track_changes": 1, so every change is kept as a Version.
- Version (frappe/core/doctype/version/version.json): ref_doctype, docname, data (Code, JSON).
- Holiday List (erpnext/setup/doctype/holiday_list/holiday_list.json): child table holidays (options Holiday);
  Holiday (erpnext/setup/doctype/holiday/holiday.json): holiday_date (Date), description (Text Editor).
- Company (erpnext/setup/doctype/company/company.json): default_holiday_list (Link Holiday List),
  default_currency (Link Currency).

Purchase Invoice, Payment Entry and Bank Account fields above were also found unchanged on erpnext version-16.

Nothing here calls an outside service. By default nothing blocks: the checks show a message and, if the
settings say so, leave a Payment Guard Alert for a person to review.
"""

from __future__ import annotations

import json
from datetime import date

import frappe
from frappe import _
from frappe.utils import escape_html, getdate  # escape_html lives in frappe.utils.data (version-15)

from payment_guard import rules

SETTINGS = "Payment Guard Settings"
ALERT = "Payment Guard Alert"
HISTORY_LIMIT = 500  # previous invoices of the supplier read per check


def _settings():
    return frappe.get_cached_doc(SETTINGS)


def _opt(settings, fieldname, default):
    value = settings.get(fieldname)
    return default if value in (None, "") else value


def _lang() -> str:
    return getattr(frappe.local, "lang", None) or "en"


def _day(value) -> date | None:
    return getdate(value) if value else None


# Purchase Invoice ---------------------------------------------------------------------------------------------


def _invoice_from_row(row) -> rules.Invoice:
    return rules.Invoice(
        id=row.name,
        supplier=row.supplier,
        ref=row.bill_no or "",
        date=_day(row.bill_date or row.posting_date),
        amount=abs(float(row.base_grand_total or 0)),
        state=rules.state_from_docstatus(row.docstatus),
        name=row.name,
    )


def check_purchase_invoice(doc) -> list[rules.Finding]:
    """The findings for one Purchase Invoice (returns are skipped: a debit note repeats a total on purpose)."""
    settings = _settings()
    if not settings.enabled or not doc.supplier or doc.is_return:
        return []
    this = _invoice_from_row(doc)
    others = [
        _invoice_from_row(row)
        for row in frappe.get_all(
            "Purchase Invoice",
            filters={"supplier": doc.supplier, "company": doc.company, "is_return": 0, "name": ("!=", doc.name or "")},
            fields=["name", "supplier", "bill_no", "bill_date", "posting_date", "base_grand_total", "docstatus"],
            order_by="posting_date desc",
            limit_page_length=HISTORY_LIMIT,
        )
    ]
    findings = []
    if settings.check_duplicates:
        findings += rules.duplicate_invoices(this, others, int(_opt(settings, "duplicate_days", 10)))
    if settings.check_unusual_amount:
        found = rules.unusual_amount(
            this,
            others,
            float(_opt(settings, "unusual_ratio", rules.DEFAULTS["unusual_ratio"])),
            int(_opt(settings, "unusual_min_history", rules.DEFAULTS["unusual_min_history"])),
        )
        if found:
            findings.append(found)
    return findings


def purchase_invoice_validate(doc, method=None):
    _report(doc, check_purchase_invoice(doc), doc.supplier, on_submit=False)


def purchase_invoice_before_submit(doc, method=None):
    _report(doc, check_purchase_invoice(doc), doc.supplier, on_submit=True)


# Payment Entry ------------------------------------------------------------------------------------------------


def _holidays(company: str, settings) -> dict[date, str]:
    holiday_list = settings.holiday_list or frappe.get_cached_value("Company", company, "default_holiday_list")
    if not holiday_list:
        return {}
    rows = frappe.get_all(
        "Holiday",
        filters={"parent": holiday_list, "parenttype": "Holiday List"},
        fields=["holiday_date", "description"],
    )
    return rules.holidays_from_rows([(_day(r.holiday_date), r.description) for r in rows])


def _supplier_account(doc) -> str | None:
    """The Bank Account the payment goes to: the one on the entry, else the supplier's default one."""
    if doc.party_bank_account:
        return doc.party_bank_account
    return frappe.db.get_value(
        "Bank Account", {"party_type": "Supplier", "party": doc.party, "is_default": 1, "disabled": 0}, "name"
    )


def _bank_change(doc, settings, amount: float) -> rules.Finding | None:
    account_name = _supplier_account(doc)
    if not account_name:
        return None
    account = frappe.db.get_value(
        "Bank Account", account_name, ["name", "iban", "bank_account_no", "creation"], as_dict=True
    )
    if not account:
        return None
    versions = frappe.get_all(
        "Version",
        filters={"ref_doctype": "Bank Account", "docname": account_name},
        fields=["creation", "data"],
        order_by="creation asc",
    )
    since, previous = rules.account_since(_day(account.creation), [(_day(v.creation), v.data) for v in versions])
    if not previous:
        # Another account of the same supplier created before this one also counts as "had an account before".
        older = frappe.get_all(
            "Bank Account",
            filters={
                "party_type": "Supplier",
                "party": doc.party,
                "name": ("!=", account_name),
                "creation": ("<", account.creation),
            },
            fields=["iban", "bank_account_no"],
            order_by="creation desc",
            limit_page_length=1,
        )
        if older:
            previous = older[0].iban or older[0].bank_account_no or _("another account")
    return rules.bank_change(
        payment_date=_day(doc.posting_date),
        amount=amount,
        account=account.iban or account.bank_account_no or account.name,
        account_since=since,
        had_previous_account=bool(previous),
        previous_account=previous,
        supplier_created=_day(frappe.db.get_value("Supplier", doc.party, "creation")),
        days=int(_opt(settings, "bank_change_days", rules.DEFAULTS["bank_change_days"])),
        new_supplier_days=int(_opt(settings, "new_supplier_days", rules.DEFAULTS["new_supplier_days"])),
    )


def check_payment_entry(doc) -> list[rules.Finding]:
    """The findings for an outgoing Payment Entry to a supplier."""
    settings = _settings()
    if not settings.enabled or doc.payment_type != "Pay" or doc.party_type != "Supplier" or not doc.party:
        return []
    if not doc.posting_date:
        return []
    amount = abs(float(doc.base_paid_amount or doc.paid_amount or 0))
    findings = []
    if settings.check_bank_change:
        found = _bank_change(doc, settings, amount)
        if found:
            findings.append(found)
    if settings.check_non_working_day:
        found = rules.non_working_day(_day(doc.posting_date), amount, _holidays(doc.company, settings))
        if found:
            findings.append(found)
    return findings


def payment_entry_validate(doc, method=None):
    _report(doc, check_payment_entry(doc), doc.party, on_submit=False)


def payment_entry_before_submit(doc, method=None):
    _report(doc, check_payment_entry(doc), doc.party, on_submit=True)


# Warnings and alerts ------------------------------------------------------------------------------------------


RULE_LABELS = {  # the options of Payment Guard Alert's "rule" field
    "duplicate_invoice": "Duplicate invoice",
    "unusual_amount": "Unusual amount",
    "bank_change": "Bank account change",
    "non_working_day": "Non-working day",
}
TITLES = {
    "duplicate_invoice": "Possible duplicate invoice",
    "unusual_amount": "Unusual amount",
    "bank_change": "Supplier bank account changed recently",
    "non_working_day": "Payment on a weekend or holiday",
}


def _report(doc, findings: list[rules.Finding], supplier: str, on_submit: bool):
    """Warn (or block on submit, if the settings say so) and keep one alert per document, rule and related doc."""
    if not findings:
        return
    settings = _settings()
    currency = frappe.get_cached_value("Company", doc.company, "default_currency") or "EUR"
    supplier_name = frappe.db.get_value("Supplier", supplier, "supplier_name") or supplier
    texts = [
        (finding, rules.reason(finding.rule, finding.facts, _lang(), currency, supplier_name)) for finding in findings
    ]
    if on_submit and settings.block_on_submit:
        frappe.throw(
            "<br><br>".join(f"<b>{_(TITLES[f.rule])}</b>: {escape_html(t)}" for f, t in texts),
            title=_("Payment Guard"),
        )
    if not on_submit:
        for finding, text in texts:
            frappe.msgprint(escape_html(text), title=_(TITLES[finding.rule]), indicator="orange", alert=False)
    if on_submit and settings.record_alerts:
        for finding, text in texts:
            _record(doc, finding, text, supplier, currency)


def _record(doc, finding: rules.Finding, text: str, supplier: str, currency: str):
    fingerprint = f"{doc.doctype}|{doc.name}|{finding.rule}|{','.join(finding.related)}"
    existing = frappe.db.get_value(ALERT, {"fingerprint": fingerprint}, "name")
    values = {
        "rule": RULE_LABELS[finding.rule],
        "reference_doctype": doc.doctype,
        "reference_name": doc.name,
        "supplier": supplier,
        "company": doc.company,
        "posting_date": doc.posting_date,
        "amount": finding.amount,
        "currency": currency,
        "message": text,
        "facts": json.dumps(finding.facts, ensure_ascii=False, sort_keys=True),
        "related_documents": ", ".join(finding.related[:20]),
        "fingerprint": fingerprint,
    }
    if existing:
        frappe.db.set_value(ALERT, existing, values)
        return
    alert = frappe.new_doc(ALERT)
    alert.update(values)
    alert.status = "Open"
    alert.insert(ignore_permissions=True)
