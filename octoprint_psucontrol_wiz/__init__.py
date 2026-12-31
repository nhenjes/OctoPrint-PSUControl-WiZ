# coding=utf-8
from __future__ import absolute_import

__author__ = "Nate Henjes"
__license__ = "GNU Affero General Public License http://www.gnu.org/licenses/agpl.html"
__copyright__ = "Copyright (C) 2026 Nate Henjes - Released under terms of the AGPLv3 License"

import octoprint.plugin

from . import wiz


# AssetPlugin already makes this a restart-needing plugin; listing
# RestartNeedingPlugin separately before it breaks Python's class ordering.
class PSUControl_WiZ(octoprint.plugin.StartupPlugin,
                     octoprint.plugin.AssetPlugin,
                     octoprint.plugin.TemplatePlugin,
                     octoprint.plugin.SettingsPlugin,
                     octoprint.plugin.SimpleApiPlugin):

    def __init__(self):
        self.config = dict()
        # Last state the plug actually reported, and whether it's currently unreachable.
        # Used so a dropped reply doesn't read as "power off", and to log outages once.
        self._last_state = None
        self._unreachable = False

    # ---- Settings ----

    def get_settings_defaults(self):
        return dict(
            address='',
            timeout=wiz.TIMEOUT_DEFAULT,
            retries=wiz.RETRIES_DEFAULT,
        )

    def on_settings_initialized(self):
        self.reload_settings()

    def reload_settings(self):
        address = (self._settings.get(['address']) or '').strip()
        if address:
            try:
                wiz.validate_address(address)
            except wiz.WizError as e:
                self._logger.warning("Invalid plug address: {}".format(e))
        self.config['address'] = address
        # Clamp so a bad value can't make each poll hang for minutes.
        self.config['timeout'] = wiz.clamp_timeout(self._settings.get(['timeout']))
        self.config['retries'] = wiz.clamp_retries(self._settings.get(['retries']))
        # New settings: start fresh, and report the next outage again.
        self._last_state = None
        self._unreachable = False
        self._logger.debug("Settings: {}".format(self.config))

    def on_settings_save(self, data):
        octoprint.plugin.SettingsPlugin.on_settings_save(self, data)
        self.reload_settings()

    def get_settings_version(self):
        return 1

    def on_settings_migrate(self, target, current=None):
        pass

    # ---- Registration with PSU Control ----

    def on_startup(self, host, port):
        psucontrol_helpers = self._plugin_manager.get_helpers("psucontrol")
        if not psucontrol_helpers or 'register_plugin' not in psucontrol_helpers.keys():
            self._logger.warning("The version of PSUControl that is installed does not support plugin registration.")
            return

        self._logger.debug("Registering plugin with PSUControl")
        psucontrol_helpers['register_plugin'](self)

    # ---- PSU Control sub-plugin interface ----

    def _opts(self):
        return dict(timeout=self.config['timeout'], retries=self.config['retries'])

    def _switch(self, on):
        word = "On" if on else "Off"
        self._logger.debug("Switching PSU {}".format(word))
        try:
            wiz.set_state(self.config['address'], on, **self._opts())
        except wiz.WizError as e:
            # Re-raise so PSU Control knows the switch failed: it logs the error and
            # skips its post-switch steps (auto-connect, post-on script).
            raise wiz.WizError("Unable to switch plug {}: {}. Check settings.".format(word.lower(), e)) from e
        self._last_state = on
        self._mark_reachable()

    def turn_psu_on(self):
        self._switch(True)

    def turn_psu_off(self):
        self._switch(False)

    def get_psu_state(self):
        try:
            state = wiz.get_state(self.config['address'], **self._opts())
        except wiz.WizError as e:
            if not self._unreachable:
                self._unreachable = True
                self._logger.error(
                    "Unable to determine status: {}. Check settings. "
                    "Reporting the last known state until the plug answers again.".format(e))
            # A dropped reply shouldn't read as "power off": keep the last real answer.
            return bool(self._last_state)
        self._last_state = state
        self._mark_reachable()
        return state

    def _mark_reachable(self):
        if self._unreachable:
            self._unreachable = False
            self._logger.info("Plug at {} is reachable again.".format(self.config['address']))

    # ---- "Test connection" button on the settings page ----

    def get_api_commands(self):
        return dict(test=["address"])

    def is_api_protected(self):
        # Only logged-in users may call the API; on_api_command further limits it to SETTINGS.
        return True

    def on_api_command(self, command, data):
        import flask
        from octoprint.access.permissions import Permissions

        # Only users who may change settings can make the server probe an address.
        if not Permissions.SETTINGS.can():
            flask.abort(403)

        if command == "test":
            try:
                address = wiz.validate_address(data.get("address"))
                info = wiz.get_system_config(address, **self._opts())
                state = wiz.get_state(address, **self._opts())
            except wiz.WizError as e:
                return flask.jsonify(ok=False, error=str(e))
            return flask.jsonify(
                ok=True,
                module=info.get("moduleName"),
                mac=info.get("mac"),
                firmware=info.get("fwVersion"),
                is_socket="SOCKET" in (info.get("moduleName") or "").upper(),
                state="on" if state else "off",
            )

    # ---- UI ----

    def get_template_configs(self):
        return [
            dict(type="settings", custom_bindings=True)
        ]

    def is_template_autoescaped(self):
        # The settings template renders no server-side variables, so autoescaping is safe.
        return True

    def get_assets(self):
        return dict(js=["js/psucontrol_wiz.js"])

    # ---- Software update ----

    def get_update_information(self):
        return dict(
            psucontrol_wiz=dict(
                displayName="PSU Control - WiZ",
                displayVersion=self._plugin_version,

                type="github_release",
                user="nhenjes",
                repo="OctoPrint-PSUControl-WiZ",
                current=self._plugin_version,

                pip="https://github.com/nhenjes/OctoPrint-PSUControl-WiZ/archive/{target_version}.zip"
            )
        )


__plugin_name__ = "PSU Control - WiZ"
# OctoPrint can't read the author from a package built with pyproject.toml.
__plugin_author__ = __author__
__plugin_pythoncompat__ = ">=3.7,<4"


def __plugin_load__():
    global __plugin_implementation__
    __plugin_implementation__ = PSUControl_WiZ()

    global __plugin_hooks__
    __plugin_hooks__ = {
        "octoprint.plugin.softwareupdate.check_config": __plugin_implementation__.get_update_information
    }
