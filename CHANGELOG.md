# Changelog

All notable changes to J.A.R.V.I.S. MARK OMEGA.

## 1.2.1 — 2026-12-30

- Fixed: on iPhone and Mac, JARVIS showed the command but never answered. It now notices when you stop talking.
- "Yes, sir?" is spoken, and JARVIS says so when an answer needs time.

## 1.2.0 — 2026-12-30

- The old command centre is removed. The hologram is the only window; closing it quits JARVIS and opens nothing.
  "Hide yourself" keeps JARVIS listening in the tray.
- Fixed the faint window that flashed on and off: the graphics card is read inside the app, and no helper program
  opens a window.
- Fixed the lag: main-thread stalls over 20 ms went from 87 to 0 in the same test. The hologram looks the same.
- New JARVIS voice: a British neural voice with its own sound shaping. Four voices, changed by saying
  "change your voice".
- Clear requests answer at once without AI: weather, news, briefing, music, volume, reminders, windows, power.
- New: reads and operates other Windows programs by button name, arranges windows, plays YouTube, shuts down or
  restarts, saves a copied AI key, updates itself.

## 1.1.0 — 2026-12-30

- New hologram: one GPU-drawn energy sphere on blue, with rings, particles and a voice corona. It turns
  amber while JARVIS waits for a yes or no. Pairing forms and approval pop-ups are gone.
- The phone thinks and acts by itself: on-device agent with web search, page reading, files (CSV, reports,
  small games), contacts, calls, messages, reminders and memory. Apple Intelligence devices also use the
  built-in model. The computer is optional.
- Free AI now calls real tools on phone and PC (limit of the service: one reply every 45 seconds).
- "Call me when it is done": watches programs and background tasks, then rings the phone.
- New PC tools: browser history search, Claude Code builds, Blender scripts, Unreal Editor scripts.
- Link the computer by voice: "link my phone" on the PC, "link my computer" on the phone, then say the code.
- Approve or refuse PC actions by voice or thumb, on the PC or on the phone.
- Android: optional phone control in other apps (Accessibility service).
- Fixed: commands ran twice in hologram mode; "call me when..." was treated as a phone number; offline
  local AI servers slowed every request; pairing codes now expire after five wrong tries.

## 1.0.19 — 2026-12-29

### The PC app now opens in the full-screen hologram
- The Windows app starts in the same local hologram page as the phone apps: loading screen, then
  one blue hologram on a blue background, with no other controls. **Escape** (or Ctrl+Shift+J)
  returns to the command centre; the **HOLOGRAM** header button and the tray menu reopen it.
  Set `JARVIS_COMMAND_CENTRE=1` or `ui.start_in_hologram: false` to start in the command centre.
- The page is wired to the PC, not to a remote server: wake-word speech through the PC
  microphone, the full assistant and all 65 tools through a new `ask` bridge command, Windows
  SAPI / edge-tts speech, live camera hand gestures (open palm, fist, pinch, point, swipe,
  thumbs) sent to the hologram, and app launching by voice. The free AI connector stays as the
  fallback.
- The old command centre is unchanged and still available. The phone and Mac apps carry the same
  page update (1.0.19).

## 1.0.18 — 2026-12-29

### Native phone apps (on-device voice, hologram and hand gestures), Mac app, free AI
- **Native Android, iPhone/iPad and Mac apps.** The UI is no longer loaded from the PC. One local
  page (`mobile/web`) is bundled in every shell: loading screen, then one full-screen blue
  hologram (reactor ticks, gyro rings, plasma core, particles, listen/speak halo) with no other
  buttons visible. All controls work by voice or hand gesture.
- **On-device voice.** Android: `SpeechRecognizer` + `TextToSpeech` (British male voice preferred).
  Apple (shared `mobile/apple/Jarvis`): `SFSpeechRecognizer` + `AVSpeechSynthesizer` (en-GB
  enhanced voice preferred). Wake word "Jarvis", barge-in by pinch, touch, tap to talk.
- **On-device hand gestures (no PC needed).** Android: CameraX-free Camera1 + MediaPipe Hand
  Landmarker (model downloaded in CI, works offline). Apple: front camera + Vision
  `VNDetectHumanHandPoseRequest`. Gestures: open palm = wake/listen, pinch = silence,
  fist = mute microphone, point = steer the hologram, swipe = spin, thumbs up/down.
- **Free AI connector, no key.** New provider `free` (Pollinations text GET endpoint,
  `https://text.pollinations.ai`) and the same endpoint as the standalone phone fallback when no PC
  is paired. Public free tier: about one answer every 45 seconds per network; a 402/429 answer
  tells the user to wait. General chat only (no tool calling). Used last in `ai.fallback_order`.
- **Phone ↔ PC control both ways.** Phone: JARVIS app with `source: "phone"` (short spoken
  replies), QR/code pairing, PC task-done announcements, and new `phone_control` tool (PC asks the
  phone to say text, notify, vibrate, open a URL or app, dial, compose an SMS, switch the torch,
  set a timer) through a real command queue (`GET /api/phone/poll`, `POST /api/phone/ack`); the
  next `GET /api/status` shows the app's paired phone as online. Server now sends CORS headers so
  the local app pages can call it directly with a bearer token. Local PCM playback (AVAudioPlayer /
  AudioTrack) removed; audio is now only speech engines.
- **macOS build** (`mobile/macos`, SwiftUI + WKWebView, macOS 13+, ad-hoc signed zip
  `JARVIS-macOS-unsigned.zip`). Release assets: `JARVIS-Android.apk`, `JARVIS-iOS-unsigned.ipa`,
  `JARVIS-macOS-unsigned.zip` and the Windows Setup/ZIP.
- Limit: the iOS IPA is unsigned (needs AltStore/Sideloadly or an Apple Developer account); the
  Mac zip is ad-hoc signed (right-click → Open the first time); the Android APK is signed with the
  repository keystore. The apps were compiled in CI but not tried on a physical phone or Mac here.

## 1.0.17 — 2026-12-28

### Same features, iOS build fixed (runner capacity)
- 1.0.15 and 1.0.16 had Android OK, but the iOS job never got a Mac: GitHub's arm64 hosted
  macOS pool cancels jobs after about 15 minutes in the queue (capacity shortage since November
  2026, actions/runner-images#15291). The iOS job now uses `macos-15-intel`, which starts at
  once. Verified on a main-branch test run: signed Android APK, and an unsigned iOS IPA
  (360 KB, arm64 Mach-O, Info.plist 1.0.16, app icons in the bundle).

## 1.0.16 — 2026-12-28

### Same features as 1.0.15, with the Android build fix
- 1.0.15 failed in CI at the Android `checkReleaseDuplicateClasses` step: zxing-android-embedded
  brought old kotlin-stdlib-jdk7/jdk8 jars. The app now uses the Kotlin BOM 1.8.22, so the build
  passes. Windows Setup, the signed Android APK and the iOS app are attached to this release.

## 1.0.15 — 2026-12-28

### Native Android and iOS apps (built by GitHub Actions)
- **Android** (`mobile/android`): Java + WebView app. First run asks for the PC phone link or lets
  you scan the QR code from Settings -> Remote Access with the camera. The link is saved; the
  dashboard opens full screen next time. Back goes back, or opens the connect screen to change
  the PC. Release APK is signed with a keystore held in the repository secrets and checked with
  `apksigner` in CI.
- **iOS / iPadOS** (`mobile/ios`): SwiftUI + WKWebView app made with XcodeGen and built on a
  macOS runner (`xcodebuild`, unsigned). Connect screen asks for the phone link once; a small
  gear button returns to it.
- New workflow `.github/workflows/mobile.yml` runs on every `v*` tag and attaches
  `JARVIS-Remote-Android.apk` and `JARVIS-Remote-iOS-unsigned.ipa` to the GitHub release next to
  the Windows Setup and ZIP. App icons come from the same art as the phone page
  (`mobile/scripts/make_icons.py`).
- Limit: an iPhone only installs an app signed by Apple. The workflow does not hold Apple signing
  certificates, so the IPA is unsigned (install with AltStore or Sideloadly, or sign it in Xcode
  with an Apple Developer account). A Play Store or App Store listing needs your own store
  accounts and review.

## 1.0.14 — 2026-12-28

### Holographic phone UI v3 with touch gestures
- The phone page hero is now a JARVIS-style HUD: an outer tick ring with four gauge arcs (CPU,
  RAM, GPU, disk), a radar sweep, gyroscope rings, a wire globe and corner brackets.
- Touch gestures on the hologram: drag to turn the globe (with momentum), pinch to zoom, a quick
  horizontal swipe switches tab (BRIDGE / CHAT / TASKS), double-tap starts a scan sweep and
  refreshes the telemetry. A hint line shows the gestures.

### Hand gesture link (Windows webcam)
- New `hand_gestures` tool (start / stop / status / scan): the webcam watches the hand with
  OpenCV. Point with one finger to move the mouse cursor, close the hand to click. Needs the
  `gestures.control` permission (asks first).

### MetaTrader 5 trading (optional, off by default)
- New tools: `mt5_status`, `mt5_quote`, `mt5_positions`, `mt5_order`, `mt5_close_all`,
  `mt5_autotrade`. They use the official MetaTrader5 Python package with your installed MT5
  terminal (added to the Windows build and requirements-optional.txt).
- Safety: trading is OFF until `trading.enabled` is true; live accounts also need
  `trading.allow_live`; algorithmic trading must be ON in the terminal; every market order needs
  a stop loss and a take profit; volume is capped at `trading.max_lot` (0.10); the permissions
  `trading.trade` and `trading.auto` ask first; every order goes to the audit log.
- `mt5_autotrade` runs an autonomous XAUUSD strategy: EMA 9/21 cross on closed M5 bars, one
  position at a time, spread filter, stop loss 6 USD and take profit 12 USD by default (all in
  settings under `trading.*`). It is a simple rule, not a promise of profit. Test it on a demo
  account first.

### Call your phone when a task is done (Twilio, optional)
- When `alerts.call_enabled` is true and Twilio details are set (Account SID, Auth Token, From
  number, your number), JARVIS calls your phone and speaks the result when a background task
  completes, fails or is cancelled. Also a `call_me` tool. Needs your own Twilio account; the
  four fields are listed at the top of `app/core/phone_call.py`.

## 1.0.13 — 2026-12-28

### Update verification release
- Same features as 1.0.12. This version is offered by the UPDATE button to an installed 1.0.12
  copy, to verify the self-update path end to end (UPDATE → ZIP download → file swap → restart →
  settings and data folder kept, phone server still up on the new build).

## 1.0.12 — 2026-12-28

### Phone app v2 — futuristic holographic dashboard (iPhone, iPad, Android)
- New look: dark HUD with corner brackets, scan lines, neon cyan glow and a **live hologram** — an
  animated wireframe globe with gyroscope rings drawn on a canvas. It brightens while JARVIS
  thinks, switches to GAMING MODE and dims to STANDBY/LINK LOST with the PC state.
- Bottom tab bar: **BRIDGE** (hologram, live telemetry, PC control), **CHAT** (conversation with
  voice input) and **TASKS** (status, progress, pause/resume buttons).
- **PC control pad** on the phone: LOCK PC, PLAY/PAUSE, NEXT, VOL −, VOL +, MUTE and a field to
  open an app, folder or web address on the PC. Each button calls the new `/api/control` endpoint,
  which runs the same desktop tools (and the same permission rules) as the assistant. A phone
  device that is not paired gets 401; unknown actions get 400.
- **Alert when a task is done**: the page watches background tasks and shows a "TASK COMPLETE" /
  "TASK FAILED" message with a short tone and vibration when a running task ends.
- Chat history, pairing, install button (Install app on Android; Add to Home Screen on iPhone) kept.

### New desktop tool: stock price
- `stock_price(symbol)` reads the current price and daily change of a stock, ETF or index
  (for example AAPL, TSLA, ^GSPC) and reports it in chat on the PC and on the phone.

### Phone server fix in the installed build
- The installed build started the phone server (after the 1.0.11 WebSocket fix) but requests hung:
  uvicorn picked the optional `httptools` accelerator, which is only partly bundled. The phone
  server now pins the pure-Python `h11` HTTP protocol (`http="h11"`, `ws=None`).
- Verified on the installed 1.0.11 build that the server listens; the h11 fix itself is checked on
  the installed 1.0.12 build with real HTTP requests to `/`, `/sw.js`, the manifest and the icons.

## 1.0.11 — 2026-12-28

### Phone server fix in the installed build
- The installed (frozen) build could not start the phone server: uvicorn tried to import the
  optional `websockets` package, which the Windows build does not ship, and the server thread
  stopped. The phone server now turns WebSocket support off (`ws=None`); the phone dashboard
  uses plain HTTP requests only, so nothing is lost. Verified on the installed build.
- Version used as the test update: an installed 1.0.10 copy is updated to the next release,
  restarts and keeps its settings and data folder.

## 1.0.10 — 2026-12-28

### Update wait loop fix (found by the installed-update test)
- The update script now waits for JARVIS to exit with one PowerShell `Get-Process` loop. The old
  `tasklist | find` pipe hung forever in the windowless `cmd.exe` that the installed app starts,
  so the app closed and the new files were never copied.
- Test updated: the script must use the PowerShell wait and must not contain the old pipe.

## 1.0.9 — 2026-12-24

### JARVIS on iPhone and Android
- The phone dashboard is now a complete installable web app (PWA): service worker (the app opens
  from the home screen even when the PC is offline), 192 px, 512 px and maskable home-screen
  icons, a web manifest with app id, and an INSTALL button inside the page.
- Install help inside the page for both phones: iPhone / iPad (Safari → Share → Add to Home Screen)
  and Android (Chrome → ⋮ → Install app or Add to home screen).
- Settings → Remote Access now shows the phone link (the PC's LAN address, not 0.0.0.0) and a
  QR code to scan with the phone camera. When the server listens on this PC only, the panel says
  how to open it for phones.
- The phone page shows a connection bar when the PC cannot be reached, and keeps the chat text
  size at 16 px so iOS does not zoom on focus.
- `qrcode` added to requirements and to the Windows build.

## 1.0.8 — 2026-12-24

### Update launcher fix (found by the installed-update test)
- The batch file that swaps in the new files is now started with null standard handles. A
  windowed build has no usable console handles, so `cmd.exe` stopped at its first console
  command (the update download finished, the app closed and nothing else happened).
- The script now removes the whole staging folder after the swap, not only the inner app folder.
- Added a test for the launcher arguments and the staging cleanup.

## 1.0.7 — 2026-12-24

### Verified installed build
- Release used for the end-to-end installed-update check: an installed 1.0.6 updates itself in
  place to 1.0.7, restarts and keeps its settings and data folder.

## 1.0.6 — 2026-12-24

### Update script fix (found by a real installed-update test)
- The batch file that replaces the app files after exit was written with doubled carriage
  returns, so Windows `cmd` could not run it: the app closed and did not restart. The file is
  now written with single Windows line breaks, and the script calls `tasklist`, `find`, `ping`,
  `robocopy` and `rmdir` by full system path so a modified PATH cannot break it.
- The installer closes a running JARVIS copy before replacing files (window close first, then
  the process tree if needed).
- Added `tests/test_updater.py` (version compare, release parsing, update script line endings,
  bad update rejection).

## 1.0.5 — 2026-12-24

### Update polish
- The bottom status strip now shows the installed build (`BUILD 1.0.5`), so an update is visible
  right after the restart.
- The startup update check retries once before it gives up, and a tray message appears when an
  update is found while the main window is hidden.
- The setup program now closes a running JARVIS copy (its window first, then the process tree if
  needed) before it replaces files, so an install or upgrade never stops at a "files in use"
  prompt, in normal or silent mode.

## 1.0.4 — 2026-12-24

### Windows installer and self-update
- New setup program `JARVIS-MARK-OMEGA-Setup.exe` (Inno Setup 6), built by GitHub Actions for every
  release tag. It installs for the current user (no admin prompt), adds Start Menu and desktop
  shortcuts, optional start with Windows, and an uninstaller.
- Self-update in the installed app: JARVIS checks GitHub for the latest release when it starts. If
  a newer build exists, an amber UPDATE v… button appears in the header and the Settings → System
  page shows an UPDATES box with CHECK FOR UPDATES and INSTALL UPDATE NOW. Installing downloads the
  release ZIP with progress, then a small script waits for the app to exit, replaces the files,
  starts the new version and deletes itself. Settings, memories and chats stay in place.
- Source checkouts never modify themselves; the updater only runs in the installed build.
- Site download buttons now point to the setup program and the FAQ explains updates.

### Page polish from the open-HUD review
- Earth: CITY FOCUS bar is now an open HUD strip; the globe sits in a bracketed open stage with no
  box; search field and LOCATE / RESET are stacked so they no longer overlap; info card and
  controls use sharp HUD corners and brighter text; the note is larger and easier to read.
- Vision: brighter placeholder and note text; the empty ENROLLED PEOPLE list shows a clear hint.
- Routines: empty list hint; schedule fields that do not apply to the chosen trigger now dim;
  the tools list is easier to read.
- Plugins: the result area shows a short hint before a run; the detail area takes less empty space.
- Tasks: sharp hint and result slabs with brighter text.
- Settings: new UPDATES group; disabled fields are dimmed for clarity.

## 1.0.3 — 2026-12-24

### Authentic HUD home screen, compact window and setup wizard
- Command Centre is now an open HUD instead of boxed panels: transparent header, sidebar, dock and
  telemetry strip with hairline rules and corner brackets; a large hero arc reactor stage with a
  painted HUD bezel (tick ring, four glowing arc segments, crosshair, cardinal markers and corner
  labels); floating chat with underline input, rule-only message slabs and open suggestion rows;
  telemetry readouts as open rows with accent bars and no card boxes; faint radar rings in the
  window background; sidebar items numbered 01–08.
- Compact window: HUD header with title, MARK Ω · COMPACT subtitle, compact OPEN / close buttons,
  divider, state chip and underline command input; wider body so labels no longer clip.
- Setup wizard: HUD backdrop (glow, grid, edge ticks, corner brackets), logo chip, title, six-step
  progress rail, STEP x / 6 label, large uppercase page headings with rules, mono field labels,
  dividers above the page and above the navigation, dark Windows title bar.
- Shared `apply_dark_titlebar` and `ReactorStage` widgets; site home screenshot refreshed;
  version 1.0.3.

## 1.0.2 — 2026-12-24

### HUD interface and boot sequence
- New full-screen boot sequence at start-up: live arc reactor, HUD frame, progress rail with
  percentage and phase, real start-up facts (tools, memory records and threads, AI link, voice,
  vision, monitor, data home), typed boot log and “WELCOME BACK, SIR.” before fading into the
  command centre. Click or any key skips it. Turn it off with `app.boot_animation` = false or
  `JARVIS_NO_BOOT=1`; tune it with `app.boot_duration_ms`.
- Whole app restyled as a sharp-cornered HUD: hairline cyan panels with corner brackets drawn on
  every panel, metric card and window strip, HUD grid and edge-ruler background, mono data labels
  with accent bars, angular buttons, inputs, tabs, lists and message slabs, square avatars and
  scrollbars, numbered sidebar navigation.
- Command centre: message slabs instead of rounded bubbles; square reactor frame; sharper state
  chip. Telemetry: bracketed metric cards with the new palette. Compact window and mini overlay
  use the same HUD frame, with an angular overlay shape.

## 1.0.1 — 2026-12-23

### Website
- Landing page rebuilt as a JARVIS HUD: live WebGL arc reactor (same shader as the app), boot
  sequence, typed greeting, spec strip, capability ticker, HUD-framed real screenshots, systems
  table, terminal install, phone steps and query list. No card grid. Fresh 1.0.1 screenshots and
  version 1.0.1.

### Visual system
- App-wide redesign: glass panels, gradient buttons, chat bubbles, reactor stage, metric cards
  and a new design palette.
- Reactor redrawn as a detailed arc reactor HUD: plasma core, 10 rounded coils, bezel ring,
  segmented arcs, tick rings, cardinal brackets, scan beam, progress ring and 8 state palettes.
- Earth: NASA day/night textures are inlined as data URLs so WebGL can upload them (file:// images
  were blocked as tainted); smooth high-resolution sphere, starfield background, atmosphere halo,
  warm day/night terminator and night city lights. Fixed the night texture filename and the city
  focus angle.
- Earth page: city focus buttons restyled.
- Vision: live feed header, recognition readout card and cleaner preview frame.
- Routines: fields use labelled columns, fixed clipped buttons, reminder input on its own row and
  a wrapped tool list for the actions JSON.
- Plugins: the first plugin is selected automatically; clear empty state with permissions, config
  and logs.
- Tasks and Memory: empty-state hints and clearer placeholder panels.
- Settings: tab and group titles no longer drop the “&” character; permission dropdowns widened.

## 1.0.0 — 2026-12-22

First complete build.

### Packaging and publishing
- Public GitHub repository with GitHub Actions workflows: Windows EXE build + self-checks +
  release publishing on tags, GitHub Pages site deploy, and optional Vercel deploy.
- Static site in `site/` (download page and install guide) with root `vercel.json`.
- Packaged exe fixes: plugin worker runs as a second process of the frozen exe
  (`--plugin-worker`), startup shortcut uses the exe path, plugin output is read as UTF-8.
- Remote dashboard is an installable web app on iPhone: manifest with icon, apple-touch-icon and
  home-screen meta tags; `/icon.png` is drawn on the PC, nothing external is loaded.
- `docs/DEPLOYMENT.md`: GitHub, EXE, Pages, Vercel secrets and iPhone steps.

### Foundation
- PySide6 desktop application with dark cyan command-centre theme, resizable left / centre / right
  layout, header strip, bottom voice bar, full-screen (F11), compact floating window and transparent
  mini overlay.
- JSON configuration (`config.json`) and separate secrets (`secrets.json`) in the user data folder.
- SQLite database with conversations, messages, memories, tasks, routines, audit log, usage,
  faces, plugins, plugin logs, remote devices, remote log, action history and reminders.
- Event bus connecting backend services to the UI.
- Permission manager with allow / ask / deny rules, confirmation dialogs, fail-closed behaviour and
  an audit trail.

### AI
- Unified provider layer: OpenAI, OpenRouter, Groq, DeepSeek (OpenAI-compatible), Anthropic,
  Google Gemini, Ollama, LM Studio, llama.cpp.
- Role-based model routing (chat, fast, reasoning, vision, coding, research) with automatic
  fallback, health checks, model listing, timeout handling and usage tracking.
- 55 registered tools covering apps, input, files, documents, terminal, web, vision, memory,
  routines, plugins, tasks and research.
- Assistant with memory-aware system prompt, tool loop, plain streaming mode, regenerate, stop,
  auto conversation titles and persistent history.

### Voice
- QtMultimedia capture at 16 kHz with energy VAD, pre-roll, utterance cut on silence and push-to-talk.
- Speech recognition: local faster-whisper or cloud Whisper (Groq / OpenAI).
- Speech synthesis: Windows SAPI voices (WAV with real envelope tracking) and edge-tts neural
  voices.
- Wake word matching with typo tolerance, follow-up window, barge-in interruption, quiet hours.
- Audio visualiser driven by real microphone and speech envelope levels.

### Computer control
- Applications: list installed, launch by name/path/URL, close, focus window, list windows/processes.
- Mouse and keyboard via pyautogui with clipboard fallback for Unicode text.
- Files: search, recent files, create, write, read (txt/code/PDF/DOCX/XLSX/CSV), move, copy,
  rename, delete, organise Downloads, find duplicates, snapshot folder.
- Documents: write Markdown, TXT, DOCX and PDF; read PDF, DOCX, XLSX, CSV.
- System: volume, media keys, brightness (WMI), notifications, startup entries, lock screen.
- PowerShell runner with output capture and error reporting.
- Browser: open URL, search, fetch/read pages, DuckDuckGo result parsing, downloads, tab shortcuts.

### Vision
- Screen capture, region and monitor capture, pixel-diff comparison, vision-model analysis.
- Webcam stream thread, frame preview, face detection, opt-in LBPH face enrolment/recognition with
  local templates and deletion.
- Gesture engine: MediaPipe Hands (landmarks, palm, fist, thumb up/down, point, two fingers,
  pinch, swipe) with OpenCV contour fallback; gestures drive UI actions.
- Motion level and optical-flow point tracker helpers.

### Visual system
- Original WebGL reactor with plasma core, six mechanical rings, particles, scan beam, progress
  ring and eight state palettes.
- Earth page: WebGL textured globe with day/night shading, atmosphere, 35 city markers, drag/zoom,
  Open-Meteo geocoding and weather, restcountries facts.
- Live telemetry: CPU, RAM, disk, network, NVIDIA GPU, battery, top processes, active window,
  sparklines and alerts.

### Intelligence
- Long-term memory with categories, importance, n-gram cosine search, import/export.
- Persistent background agent: plan, execute with tools, retry, pause/resume/cancel, logs, saved
  Markdown deliverable, restart recovery.
- Deep research: query planning, multi-source gathering, cited report, citation verification,
  save as Markdown/PDF/DOCX.
- Routine scheduler: one-time, daily, interval, app-open, folder-change, system-threshold triggers;
  actions; reminders; quiet hours.
- Plugin system: three example plugins, install/uninstall, enable, config, isolated worker process,
  permission gate, logs.

### Remote
- FastAPI private dashboard with mobile Safari page, pairing codes, hashed tokens, expiry, logs,
  chat, status, tasks, routines, files, notifications.

### Delivery
- First-run setup wizard, Settings centre (AI, voice, vision, security, remote, system), diagnostics.
- 62 automated tests.
- Installer scripts (PowerShell setup, PyInstaller build, Inno Setup script), documentation set.
