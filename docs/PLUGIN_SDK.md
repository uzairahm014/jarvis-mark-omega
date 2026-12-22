# Plugin SDK

Plugins extend JARVIS with small, isolated tools. Each plugin is a folder containing
`manifest.json` and a Python file with a `run(args, context)` function.

JARVIS copies the bundled examples from `plugins_examples/` into
`%USERPROFILE%\.jarvis_mark_omega\plugins\` on first start. They also appear in
**Plugins** inside the app.

## Folder layout

```
my_plugin/
  manifest.json
  plugin.py
```

### manifest.json

```json
{
  "name": "my_plugin",
  "version": "1.0.0",
  "description": "One sentence that tells the user what this plugin does.",
  "entry": "plugin.py",
  "permissions": ["browser.open"],
  "config": {"city": "London"}
}
```

| Field | Required | Meaning |
|---|---|---|
| `name` | yes | Unique name. Used by the AI tool `plugin_run`. Lower-case and underscores are easiest. |
| `version` | yes | Any version string. |
| `description` | yes | Shown in the Plugins page and given to the AI model. |
| `entry` | yes | Python file inside the plugin folder. Must stay inside the folder. |
| `permissions` | no | List of JARVIS permission names this plugin needs (see below). |
| `config` | no | Free-form settings passed to the plugin as `context["config"]`. |

### plugin.py

```python
def run(args, context):
    place = str(args.get("place") or context["config"].get("city") or "London")
    return f"Weather for {place} would go here."
```

- `args` is the dictionary the AI model (or the Run box in the Plugins page) passed. Always expect
  missing or wrongly typed values and handle them.
- `context` contains:
  - `config` — the manifest `config` object
  - `home` — your user home folder
  - `plugin_dir` — the plugin's own folder
- Return a string. It is shown to the user, sent back to the AI model as the tool result, and
  written to the plugin log (first 500 characters).
- Raise an exception to report failure; the error text is logged and shown.
- You may print to stdout, but keep it small. The host reads the last JSON line printed by the
  worker, not your output.

## Permissions

Declare every capability you use. Valid names are the same as the permission list in
`app/core/permissions.py`:

`app.launch`, `app.close`, `files.read`, `files.write`, `files.delete`, `terminal.execute`,
`terminal.admin`, `mouse_keyboard`, `browser.open`, `browser.download`, `screen.capture`, `webcam`,
`microphone`, `system.volume`, `system.media`, `system.startup`, `system.notification`,
`process.kill`, `install.software`, `message.send`, `purchase`, `security.change`, `remote.files`,
`plugin.install`.

Rules:

- Unknown permission names block installation.
- Before **every** run the host checks that none of the declared permissions is set to **Deny**.
  If one is denied, the plugin does not start and the reason is logged.
- The permissions are declarations for the user and the host gate; the worker process still runs
  with your Windows user rights. Do not install plugins you do not trust.

## Examples in this repository

| Plugin | Permissions | Shows |
|---|---|---|
| `hello_world` | none | The minimal contract and `context["config"]`. |
| `system_report` | none | Reading live values with `psutil` inside the isolated worker. |
| `weather_forecast` | `browser.open` | Calling a public HTTP API (Open-Meteo) with the standard library. |

Try them in the Plugins page: select a plugin, enter `{"name": "Tony"}` or `{"place": "Tokyo"}` in
the arguments box and press **RUN PLUGIN**. The AI can also call them: "Run the weather plugin for
Karachi".

## Isolation and limits

- The plugin runs in a separate Python process started with `-I` (isolated mode) and a 60-second
  timeout. It cannot import the JARVIS application packages.
- Standard library, installed third-party packages (psutil, requests-like `urllib`, etc.) are
  available as normal.
- There is no OS-level sandbox; a plugin can use the network and files your user account can.
  Review code before installing.

## Installing a plugin

1. Create the folder with `manifest.json` and your Python file.
2. Open **Plugins → INSTALL FROM FOLDER…** and choose the folder. Installation asks for approval
   (`plugin.install`).
3. Enable/disable, inspect logs, run with arguments and uninstall from the same page.

## Developer checklist

- [ ] Manifest has name, version, description, entry.
- [ ] `run(args, context)` handles missing arguments and returns a short readable string.
- [ ] Only necessary permissions are declared.
- [ ] No secrets are hard-coded; use `config` or documented public APIs.
- [ ] Errors are raised with clear messages.
- [ ] The plugin works when run a second time without side effects you did not intend.
