"""Installation: save Payment Guard Settings once with the defaults of its fields, so the checks are on from
the first invoice and the thresholds show their values in the form."""

import frappe


def after_install():
    settings = frappe.get_single("Payment Guard Settings")
    for field in settings.meta.fields:
        if field.default is not None and settings.get(field.fieldname) in (None, ""):
            settings.set(field.fieldname, field.default)
    settings.save(ignore_permissions=True)
