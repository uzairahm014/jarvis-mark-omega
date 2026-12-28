# JARVIS Remote — native Android and iOS apps

These are small native shells (Java + WebView on Android, SwiftUI + WKWebView on iOS) around the
phone app that JARVIS serves from your own PC (`Settings → Remote Access → START`).

- First run asks for the phone link shown on the PC (for example `http://192.168.1.20:8772`).
  Android can also scan the QR code with the camera.
- The link is saved. Later starts open the dashboard directly. Press Back (Android) or the gear
  button (iOS) to change the PC.
- The apps talk straight to your PC. There is no cloud relay and no store account.

## How the builds work (GitHub Actions)

`.github/workflows/mobile.yml` runs on every `v*` tag (and by hand):

| Job | Runner | Result |
|---|---|---|
| `android` | ubuntu-latest, Java 17, Gradle 8.9, Android SDK | `JARVIS-Remote-Android.apk` (signed when the secrets below exist) |
| `ios` | macos-15-intel, Xcode, XcodeGen | `JARVIS-Remote-iOS-unsigned.ipa` (unsigned .app in Payload/) |

Both jobs attach their file to the GitHub release of the tag.

## Android signing secrets

The APK is signed with a release key that lives only in the repository secrets:

| Secret | Meaning |
|---|---|
| `ANDROID_KEYSTORE_BASE64` | base64 of the PKCS12 keystore |
| `ANDROID_KEYSTORE_PASSWORD` | keystore password |
| `ANDROID_KEY_ALIAS` | key alias (`jarvis`) |
| `ANDROID_KEY_PASSWORD` | key password |

Keep this key: Android only installs an update when the signature matches.

## Installing on a phone

- **Android:** open `JARVIS-Remote-Android.apk` on the phone and allow "install unknown apps" for
  the browser or file manager when asked.
- **iPhone / iPad:** the `.ipa` is unsigned because Apple signing needs an Apple Developer account
  or an Apple ID. Install it with AltStore or Sideloadly (they sign it on your PC with your Apple
  ID). With an Apple Developer Program account, open `mobile/ios/project.yml` in Xcode (via
  XcodeGen), set your team and bundle ID, and upload to TestFlight or the App Store.
