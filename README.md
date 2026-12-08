# OctoPrint PSU Control - WiZ

Adds [WiZ](https://www.wizconnected.com/) smart plug support to [OctoPrint-PSUControl](https://github.com/kantlivelong/OctoPrint-PSUControl) as a sub-plugin, so OctoPrint can switch your printer's power through a WiZ plug: turn it on before a print and off automatically when it's done and cooled down.

It talks to the plug directly over your local network (UDP port 38899). No WiZ account, cloud connection, or extra Python libraries are needed.

## Requirements

- OctoPrint with [PSU Control](https://plugins.octoprint.org/plugins/psucontrol/) installed
- A WiZ smart plug set up in the WiZ app and connected to your Wi-Fi
- The plug on a network OctoPrint can reach. If your router keeps IoT devices on a separate network or VLAN, allow OctoPrint to send UDP to the plug on port 38899.

## Setup

1. Install this plugin from Plugin Manager, or with **Get from URL**:
   `https://github.com/nhenjes/OctoPrint-PSUControl-WiZ/archive/main.zip`

   Or from the command line, using the `pip` in OctoPrint's own environment, then restart OctoPrint. On OctoPi:

   ```
   ~/oprint/bin/pip install "https://github.com/nhenjes/OctoPrint-PSUControl-WiZ/archive/main.zip"
   sudo service octoprint restart
   ```

   On other installs, use the `pip` from the virtual environment OctoPrint runs in. A plain `pip install` puts the plugin in the system Python, where OctoPrint never finds it.
2. Give the plug a fixed (reserved) IP address in your router, so it doesn't change.
3. In **Settings → PSU Control - WiZ**, enter the plug's IP address and click **Test connection**.
4. In **Settings → PSU Control**, select **WiZ** as the Switching method and the Sensing method.
5. Recommended: in PSU Control, turn on automatic power-off when idle, and only power off once the hotend is below 50 °C.

## Before you use a plug for a printer

- **Check the rating.** The plug must be rated for your printer's power draw (most WiZ plugs are 15 A, but check yours).
- **Remove old schedules and scenes.** In the WiZ app, delete any schedules, timers or room scenes that include the plug. Otherwise a "lights off at 11 pm" routine will cut power mid-print.
- **Keep the Raspberry Pi on its own power.** If it's on the same plug, OctoPrint turns itself off along with the printer.
- **Keep the plug's network private.** WiZ's local control has no password: anything on the same network can switch the plug, with or without this plugin. Keep guests and untrusted devices on a separate network.

## How it behaves

- Each command is sent up to 3 times (default) because UDP can drop packets, waiting 1 s (default) for each reply. Both are adjustable under **Advanced**, limited to 1–10 attempts and 0.2–5 s. An unreachable plug delays a status check by up to timeout × attempts (3 s with the defaults).
- Switching is confirmed by reading the plug's state back; if it didn't change, the command is sent once more, then an error is logged.
- If a status check gets no answer, the last state the plug reported is kept, so a Wi-Fi blip doesn't read as "power off". An outage is logged once, and again when the plug comes back.
- Only replies coming from the plug's own address and port are accepted.

## Testing from the command line

The protocol code can be run directly, which is handy for checking a plug before configuring OctoPrint:

```
~/oprint/bin/python -m octoprint_psucontrol_wiz.wiz 192.168.1.50 status
~/oprint/bin/python -m octoprint_psucontrol_wiz.wiz 192.168.1.50 info
```

## Support

Open an issue on [GitHub](https://github.com/nhenjes/OctoPrint-PSUControl-WiZ/issues). Please include your plug's model and firmware (shown by **Test connection**), and OctoPrint's log with DEBUG logging enabled for `octoprint.plugins.psucontrol` and `octoprint.plugins.psucontrol_wiz`.

## Contributing

Bug reports, compatibility reports and pull requests are welcome. See [CONTRIBUTING.md](CONTRIBUTING.md) for how to report problems, run the tests and submit changes.

**Note for contributors:** OctoPrint's Plugin Manager installs fresh copies of this plugin from the `main` branch, not from the latest release. `main` is therefore protected and must always be release-ready: all changes go through pull requests that pass the automated tests.

## License

AGPLv3, the same as PSU Control. WiZ is a trademark of its owner; this project is not affiliated with or endorsed by WiZ or Signify.
