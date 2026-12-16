// Colour the list by last outcome so a failing job stands out.
frappe.listview_settings["CRM Cron Job"] = {
    add_fields: ["enabled", "last_status"],
    get_indicator(doc) {
        if (!doc.enabled) return [__("Disabled"), "gray", "enabled,=,0"];
        if (doc.last_status === "Failed") return [__("Failed"), "red", "last_status,=,Failed"];
        if (doc.last_status === "Running") return [__("Running"), "blue", "last_status,=,Running"];
        return [__("Enabled"), "green", "enabled,=,1"];
    },
};
