"""Tests for the plugin's PSU Control behavior, using a stand-in for OctoPrint.

Covers: last-known state on dropped replies (fix 1), logging an outage once (fix 2),
and clamped settings (fix 4). The real plug protocol is replaced with a fake.
"""
import importlib
import logging
import os
import sys
import types
import unittest

_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))


def _install_fake_octoprint():
    """Just enough of octoprint.plugin for the plugin module to import."""
    if "octoprint" in sys.modules and getattr(sys.modules["octoprint"], "_fake", False):
        return
    octoprint = types.ModuleType("octoprint")
    octoprint._fake = True
    plugin = types.ModuleType("octoprint.plugin")
    for name in ("StartupPlugin", "RestartNeedingPlugin", "TemplatePlugin", "SimpleApiPlugin"):
        setattr(plugin, name, type(name, (object,), {}))

    class SettingsPlugin(object):
        def on_settings_save(self, data):
            pass

    plugin.SettingsPlugin = SettingsPlugin
    octoprint.plugin = plugin
    sys.modules["octoprint"] = octoprint
    sys.modules["octoprint.plugin"] = plugin


_install_fake_octoprint()
sys.path.insert(0, _ROOT)
plugin_module = importlib.import_module("octoprint_psucontrol_wiz")
wiz = plugin_module.wiz


class FakeSettings(object):
    def __init__(self, **values):
        self.values = values

    def get(self, path):
        return self.values.get(path[0])


class ListHandler(logging.Handler):
    def __init__(self):
        super().__init__()
        self.records = []

    def emit(self, record):
        self.records.append(record)


class PluginTests(unittest.TestCase):
    def setUp(self):
        self.plugin = plugin_module.PSUControl_WiZ()
        self.plugin._settings = FakeSettings(address="192.168.1.50", timeout=1.0, retries=3)
        self.log = ListHandler()
        self.plugin._logger = logging.getLogger("test.psucontrol_wiz.%s" % id(self))
        self.plugin._logger.setLevel(logging.DEBUG)
        self.plugin._logger.addHandler(self.log)
        self.plugin._logger.propagate = False
        self.plugin.reload_settings()

        # Replace the network calls with a controllable fake plug.
        self.plug_on = True
        self.reachable = True
        self._orig = (wiz.get_state, wiz.set_state)

        def fake_get_state(address, **kwargs):
            if not self.reachable:
                raise wiz.WizError("No reply")
            return self.plug_on

        def fake_set_state(address, on, **kwargs):
            if not self.reachable:
                raise wiz.WizError("No reply")
            self.plug_on = on

        wiz.get_state, wiz.set_state = fake_get_state, fake_set_state

    def tearDown(self):
        wiz.get_state, wiz.set_state = self._orig

    def errors(self):
        return [r for r in self.log.records if r.levelno >= logging.ERROR]

    # --- fix 1 ---
    def test_dropped_reply_keeps_last_known_state(self):
        self.assertTrue(self.plugin.get_psu_state())
        self.reachable = False
        for _ in range(5):
            self.assertTrue(self.plugin.get_psu_state(), "a dropped reply must not read as off")

    def test_real_off_is_reported(self):
        self.assertTrue(self.plugin.get_psu_state())
        self.plug_on = False
        self.assertFalse(self.plugin.get_psu_state())

    def test_unknown_state_before_first_answer_is_off(self):
        self.reachable = False
        self.assertFalse(self.plugin.get_psu_state())

    def test_switching_updates_last_known_state(self):
        self.plugin.turn_psu_off()
        self.assertFalse(self.plug_on)
        self.reachable = False
        self.assertFalse(self.plugin.get_psu_state())

    # --- fix 2 ---
    def test_outage_logged_once_and_recovery_logged(self):
        self.plugin.get_psu_state()
        self.reachable = False
        for _ in range(20):
            self.plugin.get_psu_state()
        self.assertEqual(len(self.errors()), 1)
        self.reachable = True
        self.plugin.get_psu_state()
        self.assertTrue(any("reachable again" in r.getMessage() for r in self.log.records))
        self.reachable = False
        self.plugin.get_psu_state()
        self.assertEqual(len(self.errors()), 2, "a new outage is logged again")

    def test_failed_switch_is_always_logged(self):
        self.reachable = False
        self.plugin.turn_psu_on()
        self.plugin.turn_psu_on()
        self.assertEqual(len(self.errors()), 2)

    # --- fix 4 ---
    def test_settings_are_clamped(self):
        self.plugin._settings = FakeSettings(address="192.168.1.50", timeout=60, retries=50)
        self.plugin.reload_settings()
        self.assertEqual(self.plugin.config["timeout"], wiz.TIMEOUT_MAX)
        self.assertEqual(self.plugin.config["retries"], wiz.RETRIES_MAX)

    def test_invalid_address_warns(self):
        self.plugin._settings = FakeSettings(address="http://oops", timeout=1, retries=3)
        self.plugin.reload_settings()
        self.assertTrue(any(r.levelno == logging.WARNING and "Invalid plug address" in r.getMessage()
                            for r in self.log.records))


if __name__ == "__main__":
    unittest.main()
