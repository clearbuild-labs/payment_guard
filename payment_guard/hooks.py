app_name = "payment_guard"
app_title = "Payment Guard"
app_publisher = "Clearbuild Labs"
app_description = (
    "Warns before you pay: duplicate supplier invoices, supplier bank account changes shortly before a payment, "
    "payments on weekends or holidays and unusual invoice amounts. No AI, nothing leaves ERPNext."
)
app_email = "federico@clearbuildlabs.com"
app_license = "mit"
app_logo_url = "/assets/payment_guard/images/payment_guard_logo.png"

# ERPNext provides Purchase Invoice, Payment Entry, Bank Account, Supplier and Holiday List.
required_apps = ["erpnext"]

# Doc events: the checks run on save (a message) and on submit (a message, an alert for review and, only if
# Payment Guard Settings say so, a block). Event names from the Frappe hooks reference (doc_events).
doc_events = {
    "Purchase Invoice": {
        "validate": "payment_guard.events.purchase_invoice_validate",
        "before_submit": "payment_guard.events.purchase_invoice_before_submit",
    },
    "Payment Entry": {
        "validate": "payment_guard.events.payment_entry_validate",
        "before_submit": "payment_guard.events.payment_entry_before_submit",
    },
}

# Uninstalling the app removes its two doctypes and their records; it changes nothing in ERPNext's own data.

after_install = "payment_guard.install.after_install"

# `bench run-tests --app payment_guard` only runs this app's before_tests hook, so the ERPNext setup that its
# test records need (company, warehouse types, fiscal year) is borrowed from ERPNext itself.
before_tests = "erpnext.setup.utils.before_tests"
