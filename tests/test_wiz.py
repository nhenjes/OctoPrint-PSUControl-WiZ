"""Tests for the WiZ protocol client against a fake plug on localhost.

Run with:  python3 -m unittest discover -s tests
(No OctoPrint install needed.)
"""
import importlib.util
import json
import os
import socket
import threading
import unittest

_HERE = os.path.dirname(os.path.abspath(__file__))
_spec = importlib.util.spec_from_file_location(
    "wiz", os.path.join(_HERE, "..", "octoprint_psucontrol_wiz", "wiz.py"))
wiz = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(wiz)


class FakePlug(threading.Thread):
    """Answers WiZ commands on 127.0.0.1:38899 like a real plug.

    drop_first: ignore this many incoming packets (simulates packet loss)
    error:      answer every command with an error
    stuck:      accept setState but never actually change state
    rogue:      before each real reply, send a forged "on" reply from a different port
    """

    def __init__(self, drop_first=0, error=False, stuck=False, rogue=False):
        super().__init__(daemon=True)
        self.state = False
        self.drop_first = drop_first
        self.error = error
        self.stuck = stuck
        self.rogue = rogue
        self.received = []
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sock.bind(("127.0.0.1", wiz.WIZ_PORT))
        self.sock.settimeout(0.1)
        self.rogue_sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.running = True

    def run(self):
        while self.running:
            try:
                data, addr = self.sock.recvfrom(4096)
            except socket.timeout:
                continue
            msg = json.loads(data)
            self.received.append(msg)
            if self.drop_first > 0:
                self.drop_first -= 1
                continue
            method = msg["method"]
            if self.error:
                reply = {"method": method, "error": {"code": -32601, "message": "Method not found"}}
            elif method == "setState":
                if not self.stuck:
                    self.state = msg["params"]["state"]
                reply = {"method": method, "result": {"success": True}}
            elif method == "getPilot":
                reply = {"method": method, "result": {"mac": "aabbccddeeff", "state": self.state}}
            elif method == "getSystemConfig":
                reply = {"method": method, "result": {"moduleName": "ESP25_SOCKET_01", "fwVersion": "1.39.0"}}
            else:
                continue
            if self.rogue and method == "getPilot":
                forged = {"method": method, "result": {"state": not self.state}}
                self.rogue_sock.sendto(json.dumps(forged).encode(), addr)
            self.sock.sendto(json.dumps(reply).encode(), addr)

    def stop(self):
        self.running = False
        self.join()
        self.sock.close()
        self.rogue_sock.close()


class PlugTestCase(unittest.TestCase):
    def start_plug(self, **kwargs):
        plug = FakePlug(**kwargs)
        plug.start()
        self.addCleanup(plug.stop)
        return plug


class WizClientTests(PlugTestCase):
    def test_on_off_and_status(self):
        plug = self.start_plug()
        wiz.set_state("127.0.0.1", True, timeout=0.3)
        self.assertTrue(plug.state)
        self.assertTrue(wiz.get_state("127.0.0.1", timeout=0.3))
        wiz.set_state("127.0.0.1", False, timeout=0.3)
        self.assertFalse(wiz.get_state("127.0.0.1", timeout=0.3))

    def test_retries_after_dropped_packets(self):
        plug = self.start_plug(drop_first=2)
        wiz.send("127.0.0.1", "setState", {"state": True}, timeout=0.3, retries=3)
        self.assertTrue(plug.state)
        self.assertEqual(len(plug.received), 3)

    def test_gives_up_with_clear_error(self):
        self.start_plug(drop_first=99)
        with self.assertRaises(wiz.WizError) as ctx:
            wiz.get_state("127.0.0.1", timeout=0.2, retries=2)
        self.assertIn("No reply", str(ctx.exception))

    def test_plug_error_reply(self):
        self.start_plug(error=True)
        with self.assertRaises(wiz.WizError) as ctx:
            wiz.set_state("127.0.0.1", True, timeout=0.3)
        self.assertIn("error", str(ctx.exception))

    def test_system_config(self):
        self.start_plug()
        info = wiz.get_system_config("127.0.0.1", timeout=0.3)
        self.assertEqual(info["moduleName"], "ESP25_SOCKET_01")

    # --- fix 3: only trust replies from the plug itself ---
    def test_ignores_replies_from_other_sources(self):
        plug = self.start_plug(rogue=True)
        plug.state = False
        for _ in range(5):
            self.assertFalse(wiz.get_state("127.0.0.1", timeout=0.3))

    # --- fix 5: confirm switching ---
    def test_switch_is_verified_and_retried(self):
        plug = self.start_plug(stuck=True)
        with self.assertRaises(wiz.WizError) as ctx:
            wiz.set_state("127.0.0.1", True, timeout=0.2)
        self.assertIn("did not switch on", str(ctx.exception))
        set_calls = [m for m in plug.received if m["method"] == "setState"]
        self.assertEqual(len(set_calls), 2)  # sent once, retried once

    def test_switch_without_verify_skips_readback(self):
        plug = self.start_plug()
        wiz.set_state("127.0.0.1", True, verify=False, timeout=0.3)
        self.assertEqual([m["method"] for m in plug.received], ["setState"])


class ValidationTests(unittest.TestCase):
    # --- fix 4: sensible limits and address validation ---
    def test_timeout_clamped(self):
        self.assertEqual(wiz.clamp_timeout(30), wiz.TIMEOUT_MAX)
        self.assertEqual(wiz.clamp_timeout(0), wiz.TIMEOUT_MIN)
        self.assertEqual(wiz.clamp_timeout("junk"), wiz.TIMEOUT_DEFAULT)
        self.assertEqual(wiz.clamp_timeout(None), wiz.TIMEOUT_DEFAULT)
        self.assertEqual(wiz.clamp_timeout(float("nan")), wiz.TIMEOUT_DEFAULT)
        self.assertEqual(wiz.clamp_timeout(1.5), 1.5)

    def test_retries_clamped(self):
        self.assertEqual(wiz.clamp_retries(100), wiz.RETRIES_MAX)
        self.assertEqual(wiz.clamp_retries(0), wiz.RETRIES_MIN)
        self.assertEqual(wiz.clamp_retries("x"), wiz.RETRIES_DEFAULT)
        self.assertEqual(wiz.clamp_retries(4), 4)

    def test_worst_case_poll_is_bounded(self):
        self.assertLessEqual(wiz.TIMEOUT_MAX * wiz.RETRIES_MAX, 50)

    def test_address_validation(self):
        for good in ("192.168.1.50", " 10.0.0.5 ", "wiz-plug.local", "printer-plug", "fe80::1"):
            self.assertTrue(wiz.validate_address(good))
        for bad in ("", "   ", None, "http://192.168.1.5", "1.2.3.4; rm -rf /", "bad host", "a" * 300):
            with self.assertRaises(wiz.WizError):
                wiz.validate_address(bad)

    def test_missing_address(self):
        with self.assertRaises(wiz.WizError):
            wiz.get_state("", timeout=0.2)


if __name__ == "__main__":
    unittest.main()
