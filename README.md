# J.A.R.V.I.S. MARK Ω (OMEGA)

**YOUR PERSONAL INTELLIGENCE. YOUR ENTIRE DIGITAL WORLD.**

A Windows desktop AI assistant that runs on your PC, talks with you, sees your screen and webcam,
controls applications and files, researches the web, remembers what matters, runs long background
tasks, and can be reached privately from your iPhone.

> This is an original implementation inspired by the JARVIS-style assistant videos of FatihMakes.
> It does not copy his code, branding, artwork or assets. Earth imagery is public-domain NASA
> imagery from the three.js examples (see `docs/ATTRIBUTION.md`).

---

## 1. What it can do

| Area | What works |
|---|---|
| **Interface** | Dark cyan command centre: left navigation and conversations, centre WebGL 3D reactor + conversation, right live telemetry, bottom voice/text bar. Resizable panels. Full-screen (F11), compact floating window, and transparent always-on-top mini overlay. |
| **3D reactor** | Hand-written WebGL shader: plasma core, six rotating mechanical rings, particles, scanning beam, progress ring. Reacts to state: idle, listening, thinking, speaking, executing, warning, critical, sleep. Audio-reactive from real microphone / speech envelope levels. |
| **Voice** | Microphone capture with energy-based voice activity detection, push-to-talk, wake word ("Hey JARVIS", typo tolerant), follow-up window, barge-in (interrupt JARVIS while it speaks). Local speech recognition with faster-whisper, or cloud Whisper via Groq/OpenAI. Speech output with Windows SAPI voices or neural edge-tts voices. Voice/device/rate/volume settings. |
| **AI brain** | OpenAI, OpenRouter, Groq, DeepSeek, Anthropic, Gemini, Ollama, LM Studio and llama.cpp through one provider layer. Per-role models (chat, fast, reasoning, vision, coding, research). Connection tests, model listing, health checks, automatic fallback, request/token tracking. |
| **Computer control** | 55 tools: launch/close/focus apps and windows, mouse, keyboard, clipboard, PowerShell commands with approval, files (search, read, write, move, copy, rename, delete, organise Downloads, find duplicates), documents (PDF, DOCX, XLSX, CSV read; MD/TXT/DOCX/PDF write), volume, media keys, brightness, notifications, startup apps, lock screen. |
| **Screen vision** | Screenshot capture, screen diff, active window detection, and analysis by a vision model ("What am I looking at?"). |
| **Webcam vision** | Live preview, face detection, opt-in face enrolment and recognition (OpenCV LBPH, templates stored only on this PC), hand gesture recognition (MediaPipe when installed, OpenCV fallback), landmark overlay. Gestures map to actions. |
| **Earth** | Real 3D WebGL globe with NASA day/night textures, atmosphere, city markers, drag/zoom, place search, live weather (Open-Meteo) and country facts (restcountries.com). Say "JARVIS, show me Earth" or "zoom into London". |
| **Agents** | Background tasks: LLM plans steps, executes them with tools, retries failed steps, logs progress, saves a Markdown deliverable, survives restarts (paused, resumable), supports pause / resume / cancel and concurrent tasks. |
| **Research** | Real web search + page reading, cited reports with Executive Summary, Findings, Evidence, Uncertainties, Conclusions. Saves Markdown, PDF and DOCX. Citation verification. |
| **Memory** | SQLite long-term memory with categories and importance, semantic-style search (char n-gram cosine), edit, delete, import/export; conversations stored and searchable. |
| **Routines** | One-time, daily, interval, app-open, folder-change and system-threshold triggers; action lists; quiet hours; reminders. Visual builder in the Routines page. |
| **Plugins** | Isolated subprocess execution, manifest + declared permissions checked before every run, enable/disable, logs, install from folder, uninstall. Three example plugins included. |
| **Remote phone dashboard** | FastAPI server with a Safari-friendly mobile page: chat, status, tasks, routines, files (home folder only), notifications. Pairing code + hashed bearer tokens + 30-day expiry + logs. Localhost by default. |
| **Monitoring** | Real CPU, RAM, disk, network and NVIDIA GPU (nvidia-smi) readings, historical sparklines, top processes, alerts, gaming mode. |
| **Setup** | First-run wizard: provider + key + test, microphone/speakers/wake word, camera + gestures, permissions, system test. |

## 2. Quick start (Windows 11)

Requirements: Windows 11, Python **3.12 or newer**, internet for cloud AI and neural voices.

```powershell
# from the project folder
powershell -ExecutionPolicy Bypass -File scripts\install.ps1
```

This creates `.venv`, installs dependencies, runs the tests, and adds a Start Menu shortcut.

Start JARVIS:

```powershell
scripts\run.ps1
# or
.venv\Scripts\pythonw.exe run_jarvis.pyw
```

On first start the **setup wizard** opens:

1. Pick an AI provider and paste an API key (or skip and use a local server later).
   - No key? Run [Ollama](https://ollama.com) (`ollama pull llama3.2`) or LM Studio and choose that provider.
   - Cloud providers are paid by their own terms; free tiers have limits.
2. Choose microphone, speakers, voice mode (wake word or push-to-talk).
3. Enable/disable gestures and face recognition.
4. Review permissions.
5. Run the system test and finish.

Everything can be changed later in **Settings**.

### Voice quick notes

- Press the round **microphone** button to enable listening. In wake mode say "Hey JARVIS …"; in push-to-talk mode hold the **⏺** button while speaking.
- Speech recognition: installs `faster-whisper` (optional deps). The selected model downloads once on first use. Alternatively add a Groq or OpenAI key to use cloud Whisper.
- Speech output: `edge-tts` gives calm neural voices (needs internet); without it JARVIS uses Windows SAPI voices.
- JARVIS only speaks replies that come from voice input. Text chat stays silent unless you speak.
- Interrupt JARVIS by starting to talk while it speaks (barge-in is on by default).

## 3. Useful commands to try

- "What is my system status?"
- "Open Notepad and type a short note"
- "Organise my Downloads folder" (asks before writing; `dry_run` preview available)
- "Find the file I was working on yesterday"
- "Look at my screen and explain what I am looking at"
- "Look through my webcam and tell me what is in front of me"
- "Remember that my main project is called Omega"
- "Set a reminder to check the build in 30 minutes"
- "Every morning at 8, prepare my briefing" (routines)
- "Research the latest graphics cards, compare prices, prepare a report and save it to my documents" (agent)
- "Show me Earth", "Zoom into London", "Show me the weather in Tokyo" (Earth page; also asks the map)
- "Start a background task to organise my projects folder" (Tasks page)

## 4. Phone access (private)

1. Settings → Remote Access: enable, keep bind address **127.0.0.1** and use Tailscale Serve, or bind to `0.0.0.0` only on a trusted private network / Tailscale interface.
2. Start the server. A 6-digit pairing code is shown (valid 10 minutes, single use).
3. On the iPhone (Safari), open the shown URL, enter the code, name the device.
4. The phone can chat with JARVIS, see live CPU/RAM/GPU, monitor and control tasks, list routines and browse files in your home folder.

Security details: `SECURITY.md`.

## 5. Project layout

```
app/
  main.py, bootstrap.py          entry point and service wiring
  config/settings.py             config.json + secrets.json in the data folder
  core/                          assistant, agent engine, tools registry, permissions, events
  ai/                            providers (OpenAI-compatible, Anthropic, Gemini), router, prompts
  voice/                         audio capture/VAD, speech recognition, synthesis, wake word, service
  vision/                        screen, webcam, faces, gestures, tracking
  computer/                      applications, mouse, keyboard, files, browser, system, terminal
  memory/                        SQLite database, long-term memory, semantic search
  research/                      research engine, verification
  automation/                    routines, triggers, reminders, scheduler loop
  plugins/                       plugin manager + isolated worker
  monitoring/                    system monitor (psutil + nvidia-smi)
  remote/                        FastAPI phone dashboard
  ui/                            theme, widgets, views, panels, overlays, WebGL assets
plugins_examples/                hello_world, system_report, weather_forecast
tests/                           62 pytest tests
scripts/                         install.ps1, run.ps1, UI smoke scripts
installer/                       PyInstaller build script + Inno Setup script
docs/                            troubleshooting, plugin SDK, attribution, example routines
```

Data folder: `%USERPROFILE%\.jarvis_mark_omega` (override with `JARVIS_HOME`). It holds
`config.json`, `secrets.json`, `jarvis.db`, screenshots, TTS cache, face templates, task outputs,
and research reports.

## 6. Tests

```powershell
.venv\Scripts\python.exe -m pytest -q
```

62 tests cover settings, database/memory, permissions, tools (files, documents, terminal, duplicates,
organisation, memory, routines), provider routing/fallback, OpenAI-compatible HTTP parsing, assistant
tool loop and streaming, agent planning/cancel/pause/resume, research reports, routines and reminders,
plugins (examples, install, deny, crash isolation), wake word, TTS availability, remote auth and
endpoints, UI imports and assets.

UI smoke checks (optional):

```powershell
.venv\Scripts\python.exe scripts\ui_smoke.py            # off-screen screenshots of every page
.venv\Scripts\python.exe scripts\ui_real_smoke.py       # real-display screenshot (shows the window briefly)
```

## 7. Download, builds and website

- Repository: <https://github.com/uzairahm014/jarvis-mark-omega>
- Windows build (newest release): <https://github.com/uzairahm014/jarvis-mark-omega/releases/latest/download/JARVIS-MARK-OMEGA-win64.zip>
- Site on Vercel: <https://jarvis-mark-omega.vercel.app>
- Site on GitHub Pages: <https://uzairahm014.github.io/jarvis-mark-omega/>
- GitHub Actions: `build-windows.yml` runs the tests, builds the exe, self-checks it and attaches the
  ZIP to a GitHub Release on version tags. `pages.yml` publishes `site/`. `deploy-vercel.yml` deploys
  the site to Vercel when the Vercel secrets are set.
- iPhone: there is no `.ipa`. The private remote dashboard is an installable web app (PWA): open it
  in Safari and use Share -> Add to Home Screen.
- Full steps: `docs/DEPLOYMENT.md`.

## 8. Building a Windows executable / installer

```powershell
powershell -ExecutionPolicy Bypass -File installer\build_exe.ps1           # dist\JARVIS-MARK-OMEGA\
powershell -ExecutionPolicy Bypass -File installer\build_exe.ps1 -Installer # also builds setup .exe if Inno Setup 6 is installed
```

The build uses PyInstaller windowed mode. A folder build is used because Qt WebEngine needs its
resource files beside the executable. The Inno Setup script (`installer\JARVIS-MARK-OMEGA-Setup.iss`)
adds Start Menu, desktop and optional startup shortcuts.

## 9. Honest limitations

These are real, working features, but with the noted limits:

- **OCR / object detection / body pose** are not implemented locally. Screen reading and "what is in front of me" use the configured vision AI model (needs a vision-capable model such as GPT-4o-mini, Gemini Flash, Claude Haiku or a local vision model). Webcam tracks faces and hands; motion/optical-flow helpers exist in `vision/tracking.py` but there is no separate body-pose model.
- **Mouse/keyboard automation** is coordinate/shortcut based (pyautogui), not Windows UI Automation. Tab control and form filling use keyboard shortcuts. If pyautogui is missing those tools return a clear error.
- **Hand gestures** are most accurate with `mediapipe` installed (optional, not in requirements). Without it an OpenCV palm/fist/swipe fallback is used.
- **Face recognition** uses OpenCV Haar + LBPH (built in). It is opt-in and local only.
- **Brightness** works on displays that expose WMI brightness (laptops); desktop monitors usually report "not supported".
- **Remote server** uses HTTP with token auth. For internet-exposed use, put it behind Tailscale (encrypted tunnel) rather than opening a port. There is no built-in TLS.
- **Web pages** are read as text; pages that require JavaScript rendering may return little text.
- **Streaming** is real token streaming when tools are off (tools toggle in the conversation bar). With tools on, the final answer arrives as a whole message after tool calls; the UI then types it out.
- **Local Whisper / edge-tts / faster-whisper** download models or use network on first use.
- Cloud AI providers, edge-tts and weather/country lookup need internet access and are subject to their own terms.

## 10. Where to look next

- `JARVIS_DEVELOPMENT_STATUS.md` — phase-by-phase state, known issues, next steps
- `docs/TROUBLESHOOTING.md`
- `SECURITY.md`
- `docs/PLUGIN_SDK.md`
- `docs/examples/routines.json`
