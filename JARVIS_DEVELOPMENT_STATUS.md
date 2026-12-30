# J.A.R.V.I.S. MARK OMEGA — Development Status

Last updated: 2026-12-30
Version: 1.2.0
Platform: Windows 11 (developed and verified on the target PC: Ryzen 9 9950X3D, RTX 5070 Ti, 32 GB RAM)

## 1. Current project state

The project is a working, testable desktop application. Every visible control is connected to a real
service; there are no placeholder answers, fake telemetry values or simulation-only buttons. Features
that need an API key, a camera, a microphone, internet or an optional package detect that fact and
say so in the UI and in logs.

- Python 3.12 virtual environment with all core and optional dependencies installed.
- Application launches, builds the full command-centre window, starts telemetry, routines and
  optional remote server, and shuts down cleanly.
- Real-display verification: full-screen boot sequence (live arc reactor, boot log with real
  start-up facts, progress rail, WELCOME BACK, SIR.), command centre page (live WebGL reactor, live
  RTX 5070 Ti telemetry, conversation panel) and Earth page (textured WebGL globe, markers, live
  panels) were launched and screenshotted. Off-screen verification: all eight pages render and save
  screenshots. The HUD pages (command, earth, vision, tasks, memory, routines, plugins, settings),
  the mini overlay, the compact window and the boot sequence were captured and reviewed. The setup
  wizard was rendered page by page (widget grab) and reviewed after the HUD restyle.
- Setup wizard verified headlessly through all six pages to FINISH.
- Automated test suite: **140 tests, all passing** (see section 5).
- The Windows app starts in the same full-screen hologram page as the phone apps (v1.0.19):
  PC wake-word voice, full assistant and tools, SAPI/edge speech, camera hand gestures, and app
  launching through a QWebChannel bridge; Escape returns to the command centre.
- Native apps for Android, iPhone/iPad and Mac (v1.0.18): standalone on-device voice, hologram,
  hand gestures and free no-key AI; compiled in CI, not yet tried on a physical phone or Mac.

Data folder: `%USERPROFILE%\.jarvis_mark_omega` (config.json, secrets.json, jarvis.db, screenshots,
tts cache, faces, models, tasks, reports).

### 1.2.0: one window

The command centre, setup wizard, overlay, compact window, Earth page and their settings screens were removed
at the user's request. Older sections below still describe them; the last version that has them is commit 38604bc.
Settings without a voice command yet are in `%USERPROFILE%\.jarvis_mark_omega\config.json`. Programs that offer no
accessibility information (Unreal Editor, many games) cannot be operated by button name.

### 1.1.0: what was really checked, and what was not

| Item | Checked how |
|---|---|
| Hologram on the GPU, states, boot | Seen in a browser at phone size and in the real desktop window |
| Spoken yes / no reaching the permission system | Real desktop hologram window, with the transcript injected (not a live microphone) |
| Phone agent (tools, approvals, limits, pairing codes) | The shipped JavaScript run in Node with a fake phone |
| Watching programs until they stop or exit | Real processes |
| Free AI calling tools | Real service |
| Swift and Java code for 1.1.0 | Not compiled on this PC (needs Xcode / Android SDK). The CI build must pass first |
| Ringing, contacts, Apple model, Android phone control | Not tried on a physical phone |
| Claude Code, Blender and Unreal tools | Written, not run end to end |

Platform limits: iOS does not let any app read or control other apps, so on iPhone JARVIS opens apps, uses
Apple Shortcuts and prepares calls and messages. JARVIS never completes a payment by itself.

## 2. Implemented features (by phase)

### Phase 1 — Foundation: complete
- PySide6 app entry (`app/main.py`, `run_jarvis.pyw`), service bootstrap (`app/bootstrap.py`).
- JSON settings with defaults migration and separate secrets file; `JARVIS_HOME` override.
- SQLite database (14 tables incl. conversations, memories, tasks, routines, audit_log, usage,
  faces, plugins, remote_devices/remote_log, action_history, reminders).
- AI providers: OpenAI, OpenRouter, Groq, DeepSeek, Ollama, LM Studio, llama.cpp (OpenAI-compatible
  adapter), Anthropic (Messages API), Google Gemini, and Free AI (no key; public Pollinations text
  endpoint, about one answer every 45 s per network, chat only, last in the fallback order).
  Streaming, tool calling, health checks, model listing, role routing, automatic fallback,
  usage/token tracking.
- Assistant: system prompt with date, live model info and relevant memories; tool loop with
  iteration limit; plain streaming mode; auto titles; regenerate; stop; persistent conversations.

### Phase 2 — Voice: complete (with optional dependencies)
- 16 kHz capture with energy VAD, pre-roll, silence cut, push-to-talk flush.
- Local speech recognition (faster-whisper, lazy model download) and cloud Whisper (Groq/OpenAI).
- TTS: Windows SAPI (WAV, real envelope for visualiser) and edge-tts neural voices (MP3).
- Wake word "Hey JARVIS" with typo tolerance, follow-up window, barge-in interruption, quiet hours.
- Audio visualiser from real input/output levels; reactor audio reactivity.
- Settings: devices, engine choices, voice list, rate, volume, VAD threshold, silence length.

### Phase 3 — Computer control: complete
- Applications: Start Menu scan, fuzzy match, launch by name/path/URL/executable/shell, close with
  approval, focus window, list windows/processes.
- 65 registered tools (list in section 3).
- Files, documents, terminal, browser, system volume/media/brightness/notifications/startup/lock.
- Permission gate on every sensitive operation; confirmation dialog; audit log; action history.
- Result verification: tools check their own outcomes (file exists, window focused, process exited,
  command exit code).

### Phase 4 — Vision: complete with noted limits
- Screen capture (all screens / region / monitor), diff, active window, vision-model analysis.
- Webcam stream thread, live preview with overlays, capture; "look through webcam" tool.
- Face detection (Haar) + opt-in enrolment/recognition (LBPH, local templates, deletion, retrain).
- Gestures: MediaPipe Hands (landmarks, open palm, fist, thumb up/down, point, two fingers, pinch,
  swipe left/right, finger gun, pinky) with OpenCV contour fallback; confidence threshold and
  temporal smoothing; gesture → action mapping; preview overlays.
- Motion level and optical-flow tracker helpers (`vision/tracking.py`).

### Phase 5 — Visual system: complete
- Full-screen boot sequence (`app/ui/boot_screen.py`): live arc reactor canvas, HUD frame, progress
  rail with percentage and phase, boot log with real start-up facts (tools, memory records and
  threads, AI link, voice, vision, monitor, data home), WELCOME BACK, SIR. and fade into the
  command centre. Click or any key skips. Settings: `app.boot_animation`, `app.boot_duration_ms`;
  environment: `JARVIS_NO_BOOT=1`.
- HUD interface theme: sharp-cornered panels with painted corner brackets (HudFrame), space-grid
  and edge-ruler window background (HudRoot), mono data labels with accent bars, angular buttons,
  inputs, tabs, lists and message slabs, numbered sidebar navigation, dark Windows title bar via
  DWM attributes.
- Authentic open HUD home screen: transparent header, sidebar, dock and telemetry strip with
  hairline rules and corner brackets; hero arc reactor stage (`ReactorStage`) with painted HUD
  bezel (tick ring, arc segments, crosshair, cardinal markers, corner labels); floating chat with
  underline command input, rule-only message slabs and open suggestion rows; open telemetry rows;
  radar rings in the background.
- Windows installer and self-update: `installer/JARVIS-MARK-OMEGA-Setup.iss` (Inno Setup 6,
  per-user install, shortcuts, uninstaller) is compiled by CI for every `v*` tag and attached to
  the release. `app/core/updater.py` checks GitHub releases, downloads the release ZIP with
  progress and applies it through a small script that replaces files after exit and restarts the
  app. The header shows an amber UPDATE button when a newer version exists; Settings → System has
  an UPDATES box with CHECK FOR UPDATES / INSTALL UPDATE NOW. Only the installed build updates
  itself.
- Compact window and setup wizard styled to match: HUD header with MARK Ω subtitle, OPEN/close
  buttons and underline input; wizard with HUD backdrop, logo chip, six-step progress rail, large
  uppercase headings, mono field labels, dividers and dark title bar.
- Original WebGL arc reactor HUD (plasma core, 10 rounded coils, bezel ring, segmented arcs,
  tick rings, cardinal brackets, particles, scan beam, progress ring, 8 states, audio level,
  alpha/opacity, palette interpolation).
- WebGL Earth: NASA day/night textures inlined as data URLs, smooth high-resolution sphere,
  starfield background, atmosphere halo, warm terminator, night lights, 35 city markers with
  click-to-focus, drag/rotate/tilt, zoom, touch, search, live Open-Meteo weather, restcountries
  facts.
- Telemetry right panel with bars, sparklines, GPU name/temp/VRAM, top processes, active window,
  alerts; gaming mode.

### Phase 6 — Intelligence: complete
- Memory CRUD, categories, importance, semantic-style search, relevant-for-context selection,
  import/export, conversation search.
- Agent engine: planning (JSON), tool execution per step, retry, pause/resume/cancel, concurrent
  tasks, persistent state, restart recovery to paused, logs, saved Markdown output, memory note.
- Research engine: query planning, DuckDuckGo search, page fetch/extract, cited report,
  verification, Markdown/PDF/DOCX saving.
- Routines: 6 trigger types, actions, enable/disable, run-now, delete, reminders, quiet hours.
- Plugins: manifests, install/uninstall, enable/disable, config, logs, isolated subprocess worker,
  permission pre-check, 60 s timeout; examples: hello_world, system_report, weather_forecast.
- UI pages: Tasks, Memory, Routines, Plugins, Vision, Earth, Settings.

### Phase 7 — Remote access: complete
- FastAPI server with mobile page, pairing, hashed tokens, expiry, logging, chat (`source` phone/remote),
  status, tasks control, routines, home-folder file listing, notifications, unpair, CORS for the
  local app pages, and a phone command queue (`/api/phone/poll`, `/api/phone/ack`).
- `phone_control` tool: PC asks the paired phone app to say, notify, vibrate, open a URL or app,
  dial, compose an SMS, switch the torch or set a timer.
- Settings tab with bind options, port, pairing code, device list, revoke, logs.

### Phase 7b — Native Android, iOS and macOS apps (v1.0.18): complete (built in CI)
- One local page (`mobile/web`) bundled in every shell: loading screen, full-screen blue hologram,
  wake-word voice, voice commands, gesture overlay, pairing overlay, PC poll + phone command poll,
  free AI fallback, typing fallback.
- Android (`mobile/android`, Java + WebView): `Bridge.java` (SpeechRecognizer, TextToSpeech,
  haptics, torch, battery, apps, calls, SMS composer, shortcuts, zxing ScanContract QR), 
  `HandGestures.java` (Camera1 + MediaPipe Hand Landmarker, on-device model).
- Apple (`mobile/apple/Jarvis`, shared by `mobile/ios` and `mobile/macos`): `JarvisSpeech.swift`
  (SFSpeechRecognizer + AVSpeechSynthesizer), `JarvisCamera.swift` (Vision hand pose + barcode QR),
  `JarvisBridge.swift` (apps, URLs, calls/SMS/shortcuts on iOS, volume/battery/apps on macOS),
  `RootView.swift` (WKWebView from the bundle).
- CI (`mobile.yml`): signed `JARVIS-Android.apk`, `JARVIS-iOS-unsigned.ipa`,
  `JARVIS-macOS-unsigned.zip` attached to the release; hand model downloaded in the job.

### Phase 8 — Polish and delivery: complete
- Setup wizard (6 pages) with live provider test and system test.
- Settings centre (AI, Voice, Vision, Security, Remote, System & Appearance, diagnostics, startup).
- Compact window and transparent mini overlay; F11 full-screen; gaming mode; tray icon.
- Installer: `scripts/install.ps1`, `scripts/run.ps1`, `installer/build_exe.ps1`,
  `installer/JARVIS-MARK-OMEGA-Setup.iss`.
- Docs: README, SECURITY, CHANGELOG, troubleshooting, plugin SDK, attribution, routines example.

## 3. Tool inventory (65)

apps: open_app, close_app, focus_window, list_windows, list_installed_apps, list_running_apps
web: open_url, web_search, read_webpage, download_file, browser_tab
input: mouse_move, mouse_click, mouse_scroll, mouse_drag, type_text, press_key, hotkey, clipboard
files: search_files, recent_files, read_file, write_file, write_document, create_folder, move_file,
copy_file, rename_file, delete_file, organise_downloads, find_duplicates
system: system_volume, media_control, brightness, notify, startup_apps, lock_screen, run_command,
get_system_status
memory: memory_save, memory_search, memory_list, memory_delete
vision: look_at_screen, look_through_webcam, camera_control
agent/research: start_agent_task, research_topic, list_tasks, control_task
automation: create_routine, list_routines, set_reminder
plugins: plugin_list, plugin_run
phone: phone_control

## 4. Missing, partial or limited (honest list)

| Item | State | Notes |
|---|---|---|
| Local OCR / object detection / body pose | Not implemented | Screen and webcam understanding use the configured vision AI model instead. `vision/tracking.py` provides motion and optical-flow only. |
| Windows UI Automation tree | Not implemented | App/window control uses Win32 window APIs, process APIs and pyautogui fallback. |
| Browser tab/page automation | Partial | Open, search, read pages, download, tab shortcuts via keys. No DOM-level form filler or tab enumeration. |
| Gesture calibration UI | Partial | Threshold control + live landmarks and recognised-gesture display; no guided per-user calibration wizard. |
| Saved projects view | Partial | Conversations, memories (category "project") and tasks are saved; the left panel has conversations and recent tasks but no separate "projects" section. |
| Conversation search UI | Partial | `memory.search_conversations()` exists; the left panel filters nothing yet (search is API-level). |
| Conversation export UI | Partial | `export_conversation(markdown/json)` exists; no export button yet. |
| Attachments / image upload in chat | Not implemented | Image analysis is done through screen/webcam tools; chat is text-only. |
| Face activation rules | Partial | Known faces raise a recognition event and activity note; there is no rule editor for per-person activation actions. |
| Cloud speech: other STT vendors | Not implemented | Groq and OpenAI Whisper only (OpenAI-compatible). |
| Remote: TLS | Not built in | Use Tailscale Serve or a private tailnet. |
| Native apps (Android, iOS, macOS) | Working (built in CI) | Standalone local page in each shell: loading screen, one blue hologram, wake-word voice, voice commands, camera hand gestures (MediaPipe on Android, Vision on Apple), touch controls, free AI fallback, PC pairing with QR. Built by `.github/workflows/mobile.yml`; signed APK with the repository keystore, unsigned IPA, ad-hoc signed Mac zip. Not run on a physical phone or Mac here. |
| Free AI (no key) | Working, rate-limited | Provider `free` (PC) and the same GET endpoint on the phone fallback (`text.pollinations.ai`). About one answer every 45 s per network; 402/429 shows a wait message. General chat only, no tool calls, no vision. |
| Trading (MetaTrader 5) | Working (needs MT5 terminal) | `mt5_status` / `mt5_quote` / `mt5_positions` / `mt5_order` / `mt5_close_all` / `mt5_autotrade`. Off by default (`trading.enabled`), live accounts need `trading.allow_live`, terminal algo switch must be on, SL + TP required, volume capped, permissions ask first. Auto-trader: EMA 9/21 cross on closed M5 bars, one position at a time, spread filter. Logic tested with a fake MT5 module; the real MetaTrader5 package is bundled and reports a clear error when no terminal is running. Not tested against a live/demo terminal. |
| Phone hardware paths in the apps | Untested on hardware | Speech recognition, TTS, hand tracking, torch, haptics, calls/SMS and camera QR scan use real platform APIs, but this project has no phone to run them on: only compile checks in CI and unit tests of the shared logic. |
| Hand gesture mouse (webcam) | Working (OpenCV) | `hand_gestures` start/stop/status/scan: point to move the cursor, close the hand to click. Detection tested on synthetic hand frames; not tested with a physical hand in front of a camera. |
| Phone call on task done | Optional (Twilio) | Off until Twilio Account SID, Auth Token, From and To are set. Call request, TwiML text, permission and the task-finished hook are tested with a mocked HTTP reply; no real call was placed. |
| Remote: background push | Partial | Phone polls `/api/status` and `/api/phone/poll` every 5 s while the app is open; PC tasks/status and phone commands arrive only while the app is awake (no push service; iOS/Android stop background polling). |
| Plugin marketplace listing | Local only | Install from local folder; no remote marketplace catalogue. |
| Media "playback position" | Not implemented | Play/pause/next/previous/stop via media keys; no position tracking. |
| Coding assistant UI | Via agent/tools | Reads/writes code files, runs PowerShell/tests through tools; no dedicated code editor view. |
| Auto updates | Working | In-app updater downloads the release ZIP, swaps files with a generated script, restarts and keeps the data folder (v1.0.10 script fixes: PowerShell wait loop, `rd /S /Q` stage cleanup, DEVNULL handles). |
| Calendar provider integration | Not implemented | Reminders + daily routines act as the organiser. |
| PyInstaller / Inno Setup build | Working in CI | GitHub Actions builds the exe and the Setup EXE and publishes them to GitHub Releases. |
| Black-box UI automation tests | Partial | Off-screen/real-display smoke scripts and headless wizard test exist; no full end-to-end interaction suite. |

## 5. Testing results (executed)

Command: `.venv/Scripts/python.exe -m pytest -q -p no:cacheprovider` (with `JARVIS_HOME` in temp)

| Suite | Tests | Result |
|---|---|---|
| Settings, database, memory, semantic search | 6 | pass |
| Permissions, computer tools, files/documents, monitoring, terminal | 11 | pass |
| Providers, router fallback, OpenAI-compatible parsing, health | 8 | pass |
| Assistant tool loop, streaming, regenerate, agent plan/pause/resume/cancel | 11 | pass |
| Research, verification, routines, reminders, plugins | 15 | pass |
| Wake word, speech helpers, TTS, remote auth/endpoints/PWA/control, phone poll/push/ack, free AI provider, stock tool, MT5 trading, gestures, call alerts, native mobile project files, UI imports/assets, wizard, tool inventory | 43 | pass |
| **Total** | **94** | **all pass** |

Manual/automated runtime checks executed:
- `scripts/ui_smoke.py` (off-screen): 8 page screenshots saved, no exceptions.
- `scripts/ui_real_smoke.py` and `scripts/earth_smoke.py` (real display, brief): reactor and Earth
  render with WebGL; live GPU RTX 5070 Ti, CPU, RAM, disk, network and process data shown.
- Setup wizard walked through all 6 pages to FINISH (headless), first-run flag updated.
- Plugin examples executed in isolated workers (hello_world, system_report, custom echo, crash case).
- Real Windows SAPI synthesis attempted when voices are installed (test skips when none present).

Not verified on this machine:
- A real end-to-end conversation against a live cloud provider (no API key configured here) and
  against a local LLM server (Ollama/LM Studio not running). Provider HTTP code is covered by unit
  tests with mocked transports. The first real conversation should be done by the user after adding
  a key in the wizard/Settings.
- Microphone-to-transcript with real speech (no controlled microphone input used in tests);
  capture/VAD/ASR code paths are unit-covered only at the helper level.
- Webcam capture with a physical camera (OpenCV installed, camera not exercised in tests).
- PyInstaller executable and Inno Setup installer (scripts only).
- Native Android / iOS / macOS apps on real devices (voice, hand gestures, QR scan, phone control):
  compile-checked in GitHub Actions only.
- Real answers from the free public AI endpoint beyond one manual request ("Systems online, sir.").

## 6. Known issues / caveats

- `faster-whisper` and `edge-tts` need network on first use.
- `edge-tts` playback has no real amplitude envelope (MP3 through QMediaPlayer); the reactor shows
  a gentle speaking animation in that mode. SAPI playback uses the real WAV envelope.
- Semantic memory search is n-gram cosine similarity, not embeddings. Exact wording or shared word
  stems match best.
- Tool-calling mode answers after tool calls complete (whole message); streaming is used when tools
  are switched off.
- Face recognition accuracy depends on lighting and enrolment samples.
- Windows notifications create a toast per call via PowerShell (about 0.5 s each).
- The agent's saved output goes to `<data folder>\tasks\`; research reports go to
  `<data folder>\reports\`. Ask JARVIS to copy them to Documents if desired.

## 7. Next development steps (recommended order)

1. Add an optional embedding provider for memory (OpenAI/Gemini embeddings or a local model) while
   keeping n-gram fallback.
2. Attachments in chat (drag-and-drop images/documents into the conversation view).
3. Conversation search box + export button in the left panel; saved "projects" grouping.
4. Dedicated OCR (Tesseract or Windows OCR) for offline screen text reading.
5. Guided gesture calibration and per-person face activation rules.
6. Browser automation via CDP/Playwright for DOM-level forms and tabs.
7. Windows toast through a faster native path (winrt or Windows App SDK).
8. Build and sign the PyInstaller executable + Inno Setup installer in CI, and test on a clean VM.
9. macOS/Linux adapters for voice/system/computer modules (interfaces are already isolated).
