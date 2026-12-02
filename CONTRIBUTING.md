# Contributing

Thanks for helping improve PSU Control - WiZ. Bug reports, plug compatibility reports and pull requests are all welcome.

## Why `main` must always be release-ready

OctoPrint's Plugin Manager installs this plugin from `archive/main.zip`. **Anyone installing it fresh gets whatever is on `main` at that moment**, not the latest release. Existing users only update from tagged GitHub releases.

So `main` is protected: changes land only through pull requests that pass the tests, and nothing half-finished is merged.

## Reporting a problem

Open an [issue](https://github.com/nhenjes/OctoPrint-PSUControl-WiZ/issues) and include:

- the plug's model and firmware (shown by **Test connection** in the plugin's settings)
- your OctoPrint, PSU Control and plugin versions, and your operating system
- OctoPrint's log with DEBUG logging enabled for `octoprint.plugins.psucontrol` and `octoprint.plugins.psucontrol_wiz`

If the plugin works on an operating system or plug model not listed yet, please open an issue saying so. That's how support for new platforms gets added.

**Security issues:** please don't open a public issue. Use GitHub's [private vulnerability reporting](https://github.com/nhenjes/OctoPrint-PSUControl-WiZ/security/advisories/new) instead.

## Making a change

1. Fork the repository and create a branch from `main` (for example `fix-timeout-handling`).
2. Make your change. Keep pull requests focused on one thing.
3. Add or update tests in `tests/` for anything that changes behavior.
4. Run the tests (see below) and make sure they pass.
5. Open a pull request against `main`. Describe what changed and why, and how you tested it, especially with a real plug.

The automated tests run on every pull request and must pass before it can be merged.

## Running the tests

The tests use a fake WiZ plug on `127.0.0.1`, so they never switch a real device.

Quick run, using a stand-in for OctoPrint's plugin classes:

```
python3 -m unittest discover -s tests
```

Full run against real OctoPrint (this is what CI does, and catches plugin-loading problems the stand-in can miss):

```
python3 -m venv .venv
.venv/bin/pip install "OctoPrint>=2.0"
.venv/bin/python -m unittest discover -s tests
```

OctoPrint supports Python 3.7–3.13. Use one of those versions for the full run.

### Testing in a real OctoPrint

Before releasing, install the plugin in a real OctoPrint and check that:

- OctoPrint's log shows `Registered plugin - psucontrol_wiz` and no errors from the plugin
- the settings page shows the saved address, and **Test connection** reports the plug
- PSU Control can switch the plug off and on

## Releasing (maintainer)

1. Merge the release-ready changes into `main` through a pull request.
2. Bump `plugin_version` in `setup.py` in that pull request.
3. After merging, tag the release on `main` **without a `v` prefix** (OctoPrint's updater downloads `archive/<tag>.zip`):

   ```
   git tag -a 0.1.5 -m "0.1.5"
   git push origin 0.1.5
   ```

4. Create a GitHub release for the tag with notes on what changed. OctoPrint's Software Update finds new versions through GitHub releases.
5. Release tags are protected and can't be moved or deleted. If a release is broken, publish a new fixed version and mark the broken one in its release notes.

## Code of conduct

Be respectful and constructive. This project follows the [OctoPrint Code of Conduct](https://octoprint.org/conduct/).
