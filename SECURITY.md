# Security

JARVIS MARK OMEGA acts on your computer, so it is built to ask first, log everything and keep
secrets local.

## 1. Permission model

Every sensitive operation passes through `app/core/permissions.py` before it runs.
Each permission has one of three rules: **Allow**, **Ask first**, **Deny**.

| Permission | Default | Used by |
|---|---|---|
| app.launch / app.close | allow / ask | launching apps, closing processes |
| files.read / files.write | allow | reading and creating files |
| files.delete | **ask** | deleting files and folders |
| terminal.execute / terminal.admin | **ask** / **deny** | PowerShell commands; admin-level commands |
| mouse_keyboard | allow | mouse, keyboard, clipboard |
| browser.open / browser.download | allow / **ask** | opening sites, downloading files |
| screen.capture | allow | screenshots for screen vision |
| webcam / microphone | **ask** / allow | camera on, microphone on |
| system.volume / system.media / system.notification | allow | volume, media keys, toasts |
| system.startup | **ask** | adding/removing startup entries |
| process.kill | **ask** | closing applications |
| install.software / purchase / security.change | **deny** | never auto-allowed |
| remote.files | **ask** | listing files from the phone |
| plugin.install | **ask** | installing plugins |

- "Ask first" shows a confirmation dialog on the PC (Allow / No, default No) from a worker thread,
  and the action blocks until you answer. If no UI is available (or the dialog times out after
  180 s) the request is **denied** (fail closed).
- Sensitive permissions marked as always-ask cannot be silently auto-approved by the assistant loop.
- Every check is written to the `audit_log` table (permission, action, decision, detail, time) and
  visible in **Settings → Security**. Every tool call is also written to `action_history`.

## 2. Secrets

- API keys are stored in `<data folder>/secrets.json`, separate from `config.json`. They are never
  written to logs, conversation history or the audit log.
- `JARVIS_<PROVIDER>_API_KEY` or `<PROVIDER>_API_KEY` environment variables are also accepted.
- The Settings screen only shows masked keys (first 4 and last 4 characters).
- The data folder is under your Windows user profile (`%USERPROFILE%\.jarvis_mark_omega`). Protect it
  with your normal Windows account security.

## 3. Remote phone dashboard

- **Off by default.** The server binds to `127.0.0.1` by default.
- Pairing uses a random 6-digit code that is valid for 10 minutes and rotates immediately after a
  successful pairing. Codes are compared with a constant-time comparison.
- Pairing returns a random 256-bit bearer token. Only its SHA-256 hash is stored (table
  `remote_devices`). Tokens expire after 30 days. Devices can be revoked in Settings or on the phone.
- Every remote action (pair, failed pair, chat, task control, file listing, unpair) is logged in
  `remote_log`, including device name and time.
- File listing from the phone is limited to your home folder, and checks the `remote.files`
  permission rule for each request.
- The dashboard itself is a single static page with no third-party scripts.
- **Encryption:** the built-in server is plain HTTP. For access from outside the PC, run
  [Tailscale](https://tailscale.com) on the PC and phone and use `tailscale serve` (HTTPS tunnel) or
  reach the PC over the encrypted tailnet. Do not forward the port on your router.
- The PC keeps running background tasks when the phone disconnects.

## 4. Face recognition and camera privacy

- Face detection (counting boxes) runs locally. Face **recognition** is off until you enable it and
  enrol a person in **Vision → Enrol face**.
- Templates are stored locally in `<data folder>/faces/` (160×160 grayscale LBPH samples in
  `templates.npz` and `lbph.yml`). No face images are uploaded by the face engine.
- Each enrolled person can be deleted from the Vision page, which removes their templates and
  retrains the model.
- The camera status indicator is shown in the bottom bar, the Vision page and inside the browser
  tool path. The camera only turns on when you press the button or ask JARVIS (which asks permission
  the first time under the `webcam` rule).
- "Look through webcam" captures one frame and sends it to the configured vision AI model (cloud
  providers receive that image; a local vision model keeps it on the PC).

## 5. Plugins

- Plugins run in a separate Python process (`app/plugins/worker.py`, launched with `-I`) — they
  cannot import JARVIS internals or touch its database handle.
- Each plugin declares the permissions it needs in `manifest.json`. Before every run the host checks
  that every declared permission is a real permission and is not set to **Deny**. Unknown
  permissions block installation.
- Installation requires the `plugin.install` confirmation and copies the plugin into the user data
  folder. Plugin runs have a 60 s timeout and every run/error is logged in `plugin_logs`.
- **Limit:** isolation is process-level, not an OS sandbox. A plugin still runs with your Windows
  user rights and can access the network and files Python can access. Install only plugins you
  trust, and review `plugin.py` first.

## 6. AI providers and data flow

- Prompts, tool results, screenshots and webcam frames are sent to the provider you configure
  (OpenAI, OpenRouter, Groq, DeepSeek, Anthropic, Gemini, or your local Ollama/LM Studio/llama.cpp).
- With a local provider, inference stays on this PC; web research, weather and map search still use
  the internet.
- JARVIS does not secretly collect telemetry. All stored data lives in the data folder described
  above and can be inspected or deleted there.

## 7. Reporting a problem

This is a personal project; if you publish it, add your preferred security contact here. When
reporting an issue, include the JARVIS version, the file and function involved, and steps to
reproduce. Do not include API keys or personal data in reports.
