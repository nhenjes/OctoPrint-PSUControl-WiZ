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
    """Stand-in for octoprint.plugin, used only when OctoPrint isn't installed.

    It mirrors OctoPrint's real plugin class hierarchy (octoprint/plugin/types.py
    and core.py), so mistakes in the order of plugin base classes fail here the
    same way they fail inside OctoPrint.
    """
    try:
        import octoprint.plugin  # noqa: F401  (use the real thing when available)
        return
    except ImportError:
        pass
    octoprint = types.ModuleType("octoprint")
    octoprint._fake = True
    plugin = types.ModuleType("octoprint.plugin")
    core = types.ModuleType("octoprint.plugin.core")

    class Plugin(object):
        pass

    class RestartNeedingPlugin(Plugin):
        pass

    class ReloadNeedingPlugin(Plugin):
        pass

    class SortablePlugin(Plugin):
        pass

    class OctoPrintPlugin(Plugin):
        pass

    class StartupPlugin(OctoPrintPlugin, SortablePlugin):
        pass

    class AssetPlugin(OctoPrintPlugin, RestartNeedingPlugin):
        pass

    class TemplatePlugin(OctoPrintPlugin, ReloadNeedingPlugin):
        pass

    class SimpleApiPlugin(OctoPrintPlugin):
        pass

    class SettingsPlugin(OctoPrintPlugin):
        def on_settings_save(self, data):
            pass

    for cls in (Plugin, RestartNeedingPlugin, ReloadNeedingPlugin, SortablePlugin):
        setattr(core, cls.__name__, cls)
    for cls in (OctoPrintPlugin, StartupPlugin, AssetPlugin, TemplatePlugin, SimpleApiPlugin,
                SettingsPlugin, RestartNeedingPlugin, ReloadNeedingPlugin, SortablePlugin):
        setattr(plugin, cls.__name__, cls)
    plugin.core = core
    octoprint.plugin = plugin
    sys.modules["octoprint"] = octoprint
    sys.modules["octoprint.plugin"] = plugin
    sys.modules["octoprint.plugin.core"] = core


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


class LoadTests(unittest.TestCase):
    """Loading the plugin the way OctoPrint does (bug in 0.1.3: it failed to load)."""

    def test_plugin_loads(self):
        plugin_module.__plugin_load__()
        impl = plugin_module.__plugin_implementation__
        self.assertIsInstance(impl, plugin_module.PSUControl_WiZ)
        self.assertIn("octoprint.plugin.softwareupdate.check_config", plugin_module.__plugin_hooks__)

    def test_needs_restart_after_install(self):
        import octoprint.plugin.core as core
        self.assertTrue(issubclass(plugin_module.PSUControl_WiZ, core.RestartNeedingPlugin))

    def test_uses_real_octoprint_when_installed(self):
        import octoprint
        if getattr(octoprint, "_fake", False):
            self.skipTest("OctoPrint not installed; using the stand-in hierarchy")
        import octoprint.plugin as op
        self.assertTrue(issubclass(plugin_module.PSUControl_WiZ, op.AssetPlugin))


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

    def test_failed_switch_raises_to_psucontrol(self):
        """PSU Control only learns a switch failed if the sub-plugin raises."""
        self.reachable = False
        for switch in (self.plugin.turn_psu_on, self.plugin.turn_psu_off, self.plugin.turn_psu_on):
            with self.assertRaises(wiz.WizError) as ctx:
                switch()
            self.assertIn("Unable to switch plug", str(ctx.exception))

    def test_failed_switch_keeps_last_known_state(self):
        self.assertTrue(self.plugin.get_psu_state())
        self.reachable = False
        with self.assertRaises(wiz.WizError):
            self.plugin.turn_psu_off()
        self.assertTrue(self.plugin.get_psu_state(), "a failed switch must not change the known state")

    # --- settings page wiring ---
    def test_settings_page_assets_are_loaded(self):
        """OctoPrint only loads get_assets() from plugins that mix in AssetPlugin.

        Without it the settings page JavaScript never loads: the address box stays
        empty and the Test button does nothing (bug fixed in 0.1.3).
        """
        import octoprint.plugin as op
        self.assertIsInstance(self.plugin, op.AssetPlugin)
        js = self.plugin.get_assets()["js"]
        for path in js:
            self.assertTrue(os.path.isfile(os.path.join(_ROOT, "octoprint_psucontrol_wiz", "static", path)), path)

    def test_settings_template_matches_viewmodel_and_settings(self):
        """The JS view model must bind the element OctoPrint wraps the template in,
        and the template must use settings keys the plugin actually defines."""
        import re
        pkg = os.path.join(_ROOT, "octoprint_psucontrol_wiz")
        js = open(os.path.join(pkg, "static", "js", "psucontrol_wiz.js")).read()
        self.assertIn('"#settings_plugin_psucontrol_wiz"', js)
        self.assertIn("settingsViewModel", js)
        tpl = open(os.path.join(pkg, "templates", "psucontrol_wiz_settings.jinja2")).read()
        used = set(re.findall(r"settings\.settings\.plugins\.psucontrol_wiz\.(\w+)", tpl))
        self.assertTrue(used)
        self.assertLessEqual(used, set(self.plugin.get_settings_defaults()))
        for name in re.findall(r"(?:click|enable|visible|if|ifnot):\s*!?\s*(\w+)", tpl):
            if name != "settings":
                self.assertIn("self." + name, js, name)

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
