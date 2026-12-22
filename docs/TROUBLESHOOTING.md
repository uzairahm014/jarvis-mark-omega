# Troubleshooting

Use **Settings → System & Appearance → Run diagnostics** first: it checks Python, Qt, OpenCV,
faster-whisper, edge-tts, pyautogui, FastAPI, AI provider readiness, telemetry, voice, camera and
storage in one place.

## Installation

**`scripts\install.ps1` says Python was not found.**
Install Python 3.12 from python.org and tick "Add python.exe to PATH". Then run the script again.
Python 3.12 is recommended because of binary wheels (PySide6, OpenCV, faster-whisper).

**Optional dependencies fail to install.**
JARVIS still runs. Missing pieces degrade one feature at a time and report it in the app:
OpenCV → webcam; faster-whisper → local speech recognition; edge-tts → neural voices;
pypdf/python-docx/reportlab/openpyxl → document formats; pyautogui/pyperclip → mouse/keyboard.

## AI providers

**"I do not have an AI provider connected yet."**
Open Settings → AI Providers, paste an API key, press TEST CONNECTION, then SAVE. Or start a local
server (Ollama/LM Studio/llama.cpp) and press TEST CONNECTION on that provider. The bottom bar shows
the active provider/model.

**A provider works in the test but chat fails.**
Check the model name for that provider and the "Active provider" / role settings. The Activity line
in the Command Centre shows the actual provider error (for example, HTTP 404 model not found, or
HTTP 429 rate limit). JARVIS falls back to the next ready provider automatically.

**Vision commands say the vision model is unavailable.**
Set a vision-capable model on the provider (OpenAI `gpt-4o-mini`, Gemini `gemini-2.0-flash`,
Anthropic `claude-3-5-haiku-latest`, or a local vision model) and set it in the provider's
"Vision model" field. The Vision role can also point to a different provider.

## Voice

**No speech recognition.**
- Check Settings → Voice: the listening status line says which backend is available.
- Local: `pip install faster-whisper`. The first transcription downloads the chosen model
  (`base.en` ≈ 150 MB) into the data folder `models\`. This needs internet once.
- Cloud: add a Groq or OpenAI key; speech is sent to `audio/transcriptions`.
- If the microphone button does not stay on, read the Activity line — the most common causes are
  no input device or the permission `microphone` set to Deny.

**Wake word is not detected.**
Wake word matching uses the speech transcript, so it needs speech recognition to work. Speak the
wake word clearly: "Hey JARVIS, open my browser". Some mis-hearings ("jervis", "jarvas") are
accepted. After JARVIS answers "Yes, sir?" you have a follow-up window (default 8 s).

**JARVIS does not speak.**
- Speech only plays when the microphone is enabled (so JARVIS can hear barge-in) and the reply came
  from voice input.
- Check the voice engine: edge-tts needs internet on each new phrase; Windows SAPI works offline
  with installed voices.
- Quiet hours skip speech unless the phrase is urgent.
- Look at the Activity line for "Speech output unavailable: …".

**JARVIS keeps interrupting itself.**
Lower the microphone gain or raise "Voice activity threshold"; use headphones so the speaker output
does not enter the microphone. Barge-in can be turned off in Settings → Voice.

## Computer control

**App launch fails.**
JARVIS searches Start Menu shortcuts, then PATH, then the Windows shell. For unusual apps, say the
full path, e.g. "open C:\Tools\MyApp\app.exe". If the tool result says "Could not launch", the
Activity line shows Windows' reason.

**Terminal commands are blocked or ask repeatedly.**
`terminal.execute` defaults to Ask first and `terminal.admin` to Deny. Change the rules in
Settings → Security. Admin-level commands are never run elevated by JARVIS.

**Mouse/keyboard tools say unavailable.**
Install optional dependencies: `pip install pyautogui pyperclip`.

**Brightness does nothing.**
Software brightness uses WMI and usually works only on laptop panels. External monitors often
report "does not support software brightness control".

## Vision

**Camera will not open.**
Close other apps that use the camera (Teams, browser tabs), choose the right camera index in
Settings → Vision, and check the Windows camera privacy setting. The Vision page shows the exact
error.

**Gestures are weak.**
The status line shows the backend. Install MediaPipe for the 21-landmark hand tracker:
`pip install mediapipe`. Without it only palm/fist/swipe are estimated from a skin contour.
Raise or lower "Gesture confidence threshold" in Settings → Vision.

**Face recognition does not name people.**
Enable recognition, press ENROL FACE FROM CAMERA while looking at the light, add several samples.
Recognition needs frontal, well-lit faces. Delete a person any time on the Vision page.

## Earth page

- A dark blue "WebGL unavailable" panel means the embedded browser has no WebGL (old GPU driver or
  remote desktop session). Update the graphics driver or run on the local desktop session.
- Weather/country lookups need internet. If they fail the panel shows the actual error message.
- Drag to rotate, scroll to zoom; use the search box or ask "JARVIS, zoom into London".

## Agents and research

**A task is stuck or the app was closed.**
Tasks interrupted by a restart appear as **paused**. Open Tasks and press RESUME. Cancelled or failed
tasks keep their logs.

**Research fails with "no readable web sources".**
Search or page loading needs internet. Some sites block automated requests; retry or make the topic
more specific. Reports are saved to `<data folder>\reports\` as `.md`, `.pdf` and `.docx`.

## Remote phone access

- Server does not start: the port is in use. Pick another port in Settings → Remote Access.
- Phone cannot connect: with bind address `127.0.0.1`, only the PC itself can connect. Either run
  `tailscale serve` on the PC to forward HTTPS to it, or bind `0.0.0.0` on a trusted private network.
- "Wrong pairing code" / "Pairing code expired": codes last 10 minutes and work once. Press NEW CODE.
- Session expired: pair the phone again, or revoke the device in Settings.

## Performance and gaming

- The monitor samples every 1.5 s, or every 5 s in Gaming mode. Gaming mode also turns off desktop
  notifications and floating overlays; voice stays available.
- If the UI feels heavy, close the Earth page (it renders continuously) or use the compact window.
- All data lives in `%USERPROFILE%\.jarvis_mark_omega`. Logs are printed to the console when you run
  with `python run_jarvis.pyw`; actions and remote events are also in the database and the Security
  page.
