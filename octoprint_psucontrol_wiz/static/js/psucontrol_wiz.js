$(function () {
    function PSUControlWiZViewModel(parameters) {
        var self = this;
        self.settings = parameters[0];

        self.testing = ko.observable(false);
        self.testResult = ko.observable(null);

        self.testConnection = function () {
            var address = self.settings.settings.plugins.psucontrol_wiz.address();
            self.testing(true);
            self.testResult(null);
            OctoPrint.simpleApiCommand("psucontrol_wiz", "test", { address: address })
                .done(function (response) {
                    self.testResult(response);
                })
                .fail(function () {
                    self.testResult({ ok: false, error: "request to OctoPrint failed" });
                })
                .always(function () {
                    self.testing(false);
                });
        };
    }

    OCTOPRINT_VIEWMODELS.push({
        construct: PSUControlWiZViewModel,
        dependencies: ["settingsViewModel"],
        elements: ["#settings_plugin_psucontrol_wiz"]
    });
});
