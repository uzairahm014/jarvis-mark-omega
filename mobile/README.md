# JARVIS native apps — Android, iPhone / iPad, Mac

The phone and Mac apps are **standalone local apps**. They do not load a page from your PC.
Each shell packages the same local interface (`mobile/web`) and gives it a native bridge, so the
loading screen, the blue hologram, the JARVIS voice, the wake word and the hand gestures all run
on the device itself.

| App | Folder | Shell | Package |
|---|---|---|---|
| Android 7+ | `mobile/android` | Java + WebView, MediaPipe Hand Landmarker, Android STT/TTS | `com.jarvis.markomega` |
| iPhone / iPad (iOS 15+) | `mobile/ios` | SwiftUI + WKWebView, shared Swift in `mobile/apple/Jarvis` | `com.jarvis.markomega` |
| Mac (macOS 13+) | `mobile/macos` | SwiftUI + WKWebView, same shared Swift, `JarvisMac` project | `com.jarvis.markomega.mac` |

## What runs on the device

- **Loading screen** (about 5 s, tap to skip), then the **hologram only**: a full-screen blue
  circular hologram (no buttons). Subtitle lines and a reticle for the hand appear while you use it.
- **Voice**: say "Jarvis …" (wake word), or use open palm / tap to listen. JARVIS answers with the
  device voice (British male voice preferred).
- **Hand gestures** (camera, on device): open palm = wake / listen, pinch = silence, fist = mute
  or unmute the microphone, index finger = steer the hologram, swipe = spin, thumbs up / down.
  Turn them on with "hand gestures on" or a long press on the hologram.
- **Touch** (no buttons): tap = talk, double tap = scan, swipe up = talk, swipe down = silence,
  long press = hand gestures on/off, drag = spin, pinch with two fingers = zoom.
- **Voice commands** for everything: "pair my PC", "scan QR code", "hand gestures on/off",
  "time", "battery", "timer 5 minutes", "torch on/off", "open WhatsApp", "call 0300…",
  "text 0300…", "run shortcut Morning", "open blender" (asks the paired PC),
  "help", "stop", "type" (keyboard fallback).
- **Free AI**: with no PC paired, questions go to the free public AI endpoint
  (`https://text.pollinations.ai`, no key, no account). The free tier allows about one answer
  every 45 seconds per network; JARVIS says so when it is cooling down. It is general chat only.
- **Paired PC** (optional): say "pair my PC" → type the phone link from JARVIS on the PC
  (Settings → Remote Access) and the 6-digit code, or press SCAN QR and show the PC's QR code to
  the camera. When paired, questions use the full PC assistant (`source: "phone"`, short spoken
  replies), the hologram shows the PC task list, finished PC tasks are announced, and the PC can
  control the phone with the `phone_control` tool: say / notify / vibrate / open_url / open_app /
  dial / sms / flashlight / timer. The phone checks `/api/status` and `/api/phone/poll` every 5 s.

## Honest limits

- **iPhone**: calls open the Phone app with the number and ask you to confirm; SMS opens the
  Messages composer with the text (press send yourself); apps open only if they have a known URL
  scheme (Spotify, YouTube, Maps, WhatsApp, … — others need a Shortcuts shortcut: "run shortcut
  Name"). iOS does not let apps change the volume or open any installed app. While the app is in
  the background, voice, camera and polling stop (iOS limitation).
- **Android**: apps with a launcher icon open by name; calls use the dialer (or direct call when
  the permission is granted); SMS opens the composer. Torch, volume and timers work.
- **Mac**: speech, Vision gestures, QR scan, apps in /Applications, volume (osascript), battery
  (pmset) work; calls and texts are iPhone-only features.
- The apps were compiled by GitHub Actions and the code paths are unit-checked where possible,
  but they were **not run on a physical phone or Mac** in this project.
- No store accounts exist here: the APK is signed with the repository keystore, the IPA is
  unsigned (install with AltStore or Sideloadly, or sign it in Xcode with your Apple ID / a
  Developer account for TestFlight), and the Mac zip is ad-hoc signed (right-click → Open once).

## How the builds work (GitHub Actions)

`.github/workflows/mobile.yml` runs on every `v*` tag and by hand (`workflow_dispatch`):

| Job | Runner | Result |
|---|---|---|
| `android` | ubuntu-latest, Java 17, Gradle 8.9 | `JARVIS-Android.apk` (signed when the secrets exist) |
| `ios` | macos-15-intel, Xcode, XcodeGen | `JARVIS-iOS-unsigned.ipa` |
| `macos` | macos-15-intel, Xcode, XcodeGen | `JARVIS-macOS-unsigned.zip` (ad-hoc signed `JARVIS.app`) |

Each job attaches its file to the GitHub release of the tag. The workflow also downloads the
MediaPipe `hand_landmarker.task` model (7.8 MB) into the Android assets so hand tracking works
offline, and checks that the hologram page is inside each artifact.

Build locally:

```bash
# Android (needs Android SDK + JDK 17)
python mobile/scripts/make_icons.py android
curl -fsSL -o mobile/android/app/src/main/assets/hand_landmarker.task \
  https://storage.googleapis.com/mediapipe-models/hand_landmarker/hand_landmarker/float16/1/hand_landmarker.task
cd mobile/android && gradle assembleRelease

# iOS / macOS (need a Mac with Xcode + xcodegen)
python mobile/scripts/make_icons.py ios      # or: macos
cd mobile/ios && xcodegen generate && open JarvisRemote.xcodeproj
cd mobile/macos && xcodegen generate && open JarvisMac.xcodeproj
```

## Android signing secrets

| Secret | Meaning |
|---|---|
| `ANDROID_KEYSTORE_BASE64` | base64 of the PKCS12 keystore |
| `ANDROID_KEYSTORE_PASSWORD` | keystore password |
| `ANDROID_KEY_ALIAS` | key alias (`jarvis`) |
| `ANDROID_KEY_PASSWORD` | key password |

Keep this key: Android only installs an update when the signature matches.

## Files

- `web/index.html`, `web/style.css`, `web/holo.js`, `web/brain.js`: the local app (boot screen,
  hologram canvas, bridge, voice/commands/brain, phone command polling, pairing overlay).
- `apple/Jarvis/`: `JarvisApp.swift`, `RootView.swift` (WKWebView from the bundle), `JarvisSpeech.swift`,
  `JarvisBridge.swift`, `JarvisCamera.swift` — shared by iOS and macOS.
- `android/app/src/main/java/com/jarvis/markomega/`: `MainActivity.java`, `Bridge.java`, `HandGestures.java`.
- `scripts/make_icons.py`: launcher icons for Android, iOS and macOS (same art as the PC icon).
