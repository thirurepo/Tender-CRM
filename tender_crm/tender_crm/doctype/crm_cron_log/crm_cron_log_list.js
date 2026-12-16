frappe.listview_settings["CRM Cron Log"] = {
    add_fields: ["status"],
    get_indicator(doc) {
        const colours = { Success: "green", Failed: "red", Running: "blue" };
        return [__(doc.status), colours[doc.status] || "gray", "status,=," + doc.status];
    },
};
