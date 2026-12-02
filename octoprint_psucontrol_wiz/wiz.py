# coding=utf-8
"""Minimal local-network client for WiZ smart plugs.

WiZ devices accept JSON commands over UDP on port 38899 on the local network.
No cloud account, pairing token, or third-party library is needed.

Note: WiZ's local protocol has no authentication. Anything on the same network
can switch the plug, so keep the plug on a network limited to trusted devices.
"""
from __future__ import absolute_import

import ipaddress
import json
import re
import socket
import time

WIZ_PORT = 38899

TIMEOUT_MIN, TIMEOUT_MAX, TIMEOUT_DEFAULT = 0.2, 5.0, 1.0
RETRIES_MIN, RETRIES_MAX, RETRIES_DEFAULT = 1, 10, 3

_HOSTNAME_RE = re.compile(
    r"^(?=.{1,253}$)([A-Za-z0-9]([A-Za-z0-9-]{0,61}[A-Za-z0-9])?)(\.[A-Za-z0-9]([A-Za-z0-9-]{0,61}[A-Za-z0-9])?)*\.?$"
)


class WizError(Exception):
    """Raised when the plug can't be reached, replies badly, or doesn't switch."""


def clamp_timeout(value):
    """Keep the per-attempt reply timeout within sensible bounds."""
    try:
        value = float(value)
    except (TypeError, ValueError):
        return TIMEOUT_DEFAULT
    if value != value:  # NaN
        return TIMEOUT_DEFAULT
    return min(max(value, TIMEOUT_MIN), TIMEOUT_MAX)


def clamp_retries(value):
    """Keep the number of attempts within sensible bounds."""
    try:
        value = int(value)
    except (TypeError, ValueError):
        return RETRIES_DEFAULT
    return min(max(value, RETRIES_MIN), RETRIES_MAX)


def validate_address(address):
    """Return the address stripped, or raise WizError if it isn't an IP address or hostname."""
    address = (address or "").strip()
    if not address:
        raise WizError("No plug address configured")
    try:
        ipaddress.ip_address(address)
        return address
    except ValueError:
        pass
    if _HOSTNAME_RE.match(address):
        return address
    raise WizError("'{}' is not a valid IP address or hostname".format(address))


def _resolve(address):
    try:
        return socket.gethostbyname(address)
    except (socket.error, OSError) as e:
        raise WizError("Could not resolve '{}': {}".format(address, e))


def send(address, method, params=None, timeout=TIMEOUT_DEFAULT, retries=RETRIES_DEFAULT):
    """Send one command and return the parsed result.

    UDP can drop packets, so the command is retried. setState and getPilot are
    idempotent, so a retry is always safe. Only replies coming from the plug's
    own address and port, for the same method, are accepted.
    """
    address = validate_address(address)
    timeout = clamp_timeout(timeout)
    retries = clamp_retries(retries)
    target = (_resolve(address), WIZ_PORT)

    message = json.dumps({"method": method, "params": params or {}}).encode("utf-8")
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        for _ in range(retries):
            sock.sendto(message, target)
            deadline = time.monotonic() + timeout
            while True:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    break
                sock.settimeout(remaining)
                try:
                    data, source = sock.recvfrom(4096)
                except socket.timeout:
                    break
                if source[:2] != target:
                    continue  # not from the plug: ignore it
                try:
                    reply = json.loads(data.decode("utf-8"))
                except ValueError:
                    continue
                if not isinstance(reply, dict) or reply.get("method") != method:
                    continue  # unrelated reply
                if "error" in reply:
                    raise WizError("Plug returned an error: {}".format(reply["error"]))
                result = reply.get("result", {})
                return result if isinstance(result, dict) else {}
    except (socket.error, OSError) as e:
        raise WizError("Network error talking to {}: {}".format(address, e))
    finally:
        sock.close()

    raise WizError("No reply from {} after {} attempt(s)".format(address, retries))


def get_state(address, **kwargs):
    result = send(address, "getPilot", **kwargs)
    if "state" not in result:
        raise WizError("Reply did not include a power state: {}".format(result))
    return bool(result["state"])


def set_state(address, on, verify=True, **kwargs):
    """Switch the plug, then (by default) read the state back to confirm it.

    If the plug didn't change, the command is sent once more before giving up.
    """
    on = bool(on)
    attempts = 2 if verify else 1
    for _ in range(attempts):
        send(address, "setState", {"state": on}, **kwargs)
        if not verify:
            return
        if get_state(address, **kwargs) == on:
            return
    raise WizError("Plug did not switch {} (it still reports {})".format(
        "on" if on else "off", "off" if on else "on"))


def get_system_config(address, **kwargs):
    return send(address, "getSystemConfig", **kwargs)


def main(argv=None):
    """Command-line helper for testing: python -m octoprint_psucontrol_wiz.wiz IP on|off|status|info"""
    import sys

    args = sys.argv[1:] if argv is None else argv
    if len(args) != 2 or args[1] not in ("on", "off", "status", "info"):
        print("usage: python -m octoprint_psucontrol_wiz.wiz <plug-ip> on|off|status|info")
        return 2
    address, cmd = args
    try:
        if cmd in ("on", "off"):
            set_state(address, cmd == "on")
            print("ok")
        elif cmd == "status":
            print("on" if get_state(address) else "off")
        else:
            print(json.dumps(get_system_config(address), indent=2))
    except WizError as e:
        print("error: {}".format(e))
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
