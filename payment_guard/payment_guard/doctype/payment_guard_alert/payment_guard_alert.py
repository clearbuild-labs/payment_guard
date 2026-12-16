# Copyright (c) 2026, Clearbuild Labs and contributors
# For license information, please see license.txt

from frappe.model.document import Document


class PaymentGuardAlert(Document):
    """One finding on a submitted Purchase Invoice or Payment Entry. Payment Guard fills it in; a person only
    changes its status and review note."""
