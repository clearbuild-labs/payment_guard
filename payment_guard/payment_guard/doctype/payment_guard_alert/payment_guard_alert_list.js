// Copyright (c) 2026, Clearbuild Labs and contributors
// For license information, please see license.txt

frappe.listview_settings["Payment Guard Alert"] = {
	get_indicator(doc) {
		const colors = { Open: "orange", Reviewed: "green", Dismissed: "gray" };
		return [__(doc.status), colors[doc.status] || "gray", "status,=," + doc.status];
	},
};
