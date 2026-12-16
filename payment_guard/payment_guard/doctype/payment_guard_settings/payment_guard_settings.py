# Copyright (c) 2026, Clearbuild Labs and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document


class PaymentGuardSettings(Document):
    def validate(self):
        for fieldname in ("duplicate_days", "unusual_min_history", "bank_change_days", "new_supplier_days"):
            if (self.get(fieldname) or 0) < 0:
                frappe.throw(_("{0} cannot be negative.").format(_(self.meta.get_label(fieldname))))
        if self.unusual_ratio is not None and self.unusual_ratio <= 1:
            frappe.throw(_("The unusual amount ratio has to be greater than 1."))
