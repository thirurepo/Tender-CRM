// Run Now / Enable-Disable / View Logs on the CRM Cron Job form.
frappe.ui.form.on("CRM Cron Job", {
    refresh(frm) {
        if (frm.is_new()) return;

        frm.add_custom_button(__("Run Now"), () => {
            frappe.call({
                method: "tender_crm.tender_crm.doctype.crm_cron_job.crm_cron_job.run_now",
                args: { job_name: frm.doc.name },
                freeze: true,
                callback: () => {
                    frappe.show_alert({
                        message: __("Queued. Open the log to follow it."),
                        indicator: "green",
                    });
                },
            });
        });

        frm.add_custom_button(frm.doc.enabled ? __("Disable") : __("Enable"), () => {
            frm.set_value("enabled", frm.doc.enabled ? 0 : 1);
            frm.save();
        });

        frm.add_custom_button(__("View Logs"), () => {
            frappe.set_route("List", "CRM Cron Log", { cron_job: frm.doc.name });
        });

        frm.page.set_indicator(
            frm.doc.enabled ? __("Enabled") : __("Disabled"),
            frm.doc.enabled ? "green" : "gray"
        );
    },
});
