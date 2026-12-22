# Deployment guide — GitHub, EXE, website, Vercel and iPhone

This page explains how the app is published and what each part needs.

## 1. GitHub repository

Repository: <https://github.com/uzairahm014/jarvis-mark-omega> (public, branch `main`).

The repository holds the full source, the tests, the workflows, the static site (`site/`) and
this documentation. Push to `main` with a normal commit; there is no special branch policy.

## 2. Windows EXE (GitHub Actions)

Workflow: `.github/workflows/build-windows.yml`

It runs on every push and pull request, and on version tags:

1. Installs Python 3.12 and the requirements on a `windows-latest` runner.
2. Runs the full pytest suite (63 tests).
3. Runs `installer/build_exe.ps1`, which:
   - builds `dist/JARVIS-MARK-OMEGA/JARVIS-MARK-OMEGA.exe` with PyInstaller (windowed, folder build),
   - checks the plugin worker mode of the built exe (`--plugin-worker`),
   - starts the built exe off-screen for 8 seconds and fails if it exits early or logs a traceback.
4. Zips the app folder to `JARVIS-MARK-OMEGA-win64.zip` and uploads it as a build artifact.
5. When the push is a tag like `v1.0.0`, it creates that GitHub Release and attaches the ZIP.

Getting a new release:

```bash
git tag v1.0.0
git push origin v1.0.0
```

Direct download link (always the newest release):

<https://github.com/uzairahm014/jarvis-mark-omega/releases/latest/download/JARVIS-MARK-OMEGA-win64.zip>

The same script runs on a local PC: `powershell -ExecutionPolicy Bypass -File installer\build_exe.ps1`.

Notes about the packaged app:

- It is a folder build (not one file) because Qt WebEngine needs its resource files beside the exe.
  Unzip the whole folder and run `JARVIS-MARK-OMEGA.exe`.
- The build is not code-signed, so Windows SmartScreen can show "Windows protected your PC".
  Press "More info" then "Run anyway", or build it yourself from the source.
- Optional Python packages that are not installed in the build environment are left out. If you
  want faster-whisper, OpenCV or edge-tts inside the exe, install `requirements-optional.txt` in
  the build environment first (GitHub Actions already does this).
- Plugins in the packaged app run as a second process of the same exe (`--plugin-worker`).

## 3. Website

The static site is in `site/index.html` (one file, no external scripts).

- **GitHub Pages** (active, no extra accounts): `.github/workflows/pages.yml` publishes `site/` on
  every push to `main`.
  URL: <https://uzairahm014.github.io/jarvis-mark-omega/>
  Enable once: repository Settings → Pages → Source = **GitHub Actions** (or run
  `gh api -X POST repos/uzairahm014/jarvis-mark-omega/pages -f build_type=workflow`).
- **Vercel** (live): <https://jarvis-mark-omega.vercel.app> — linked to this repository and
  redeploys on every push to `main`. Root `vercel.json` has `framework: null` and
  `outputDirectory: "site"`. Workflow file: `.github/workflows/deploy-vercel.yml` (needs secrets
  only if you want to deploy from Actions instead of the Git link). Details:
  - Option A (easiest): open <https://vercel.com/new>, import `uzairahm014/jarvis-mark-omega`, set
    **Root Directory** to `site`, Framework Preset = Other, Deploy. Vercel then deploys on every
    push. The free `*.vercel.app` address is the short link.
  - Option B (workflow in this repo): `.github/workflows/deploy-vercel.yml` deploys with the Vercel
    CLI when these repository secrets exist (Settings → Secrets and variables → Actions):
    `VERCEL_TOKEN`, `VERCEL_ORG_ID`, `VERCEL_PROJECT_ID`. Create the project once with
    `npx vercel link` in the repository root (this writes `.vercel/project.json` with both ids) and
    create a token at <https://vercel.com/account/tokens>. Without the secrets the workflow finishes
    green and skips the deploy step.
  - Root `vercel.json` sets `framework: null` (Framework Preset "Other"), `outputDirectory: "site"`
    and `cleanUrls`. Without `framework: null`, Vercel sees `app/main.py` and wrongly treats the
    repository as a FastAPI backend (`FASTAPI_ENTRYPOINT_NOT_FOUND`). With it, the deploy works
    from the repository root without changing any dashboard settings. Setting the project's Root
    Directory to `site` also works.
  - Vercel hosts only the static page. The desktop app cannot run on Vercel (serverless hosting
    cannot run a Windows desktop application or reach your PC's devices).

## 4. iPhone

There is **no `.ipa` file**, and this repository does not build one:

- Building or signing an `.ipa` needs macOS, Xcode and (for normal installation) an Apple Developer
  account. It cannot be done on this Windows PC or with the free GitHub Actions Windows runner.
- The iPhone side of JARVIS is the private remote dashboard served by your own PC
  (`app/remote/server.py`).

How to use it as an iPhone app (PWA):

1. On the PC: **Settings → Remote Access → Enable**, press **Start**, note the URL and the pairing
   code.
2. Reach the PC safely: install Tailscale on the PC and the iPhone, and run `tailscale serve
   --bg 8080` (or bind `0.0.0.0` only on a trusted home network). Do not forward a router port.
3. In iPhone Safari, open the URL, enter the pairing code and a device name.
4. Tap **Share → Add to Home Screen**. The icon, name and full-screen mode come from
   `/manifest.webmanifest` and `/icon.png` served by the PC.

## 5. Checklist after changing this repository

| Step | Command / place |
|---|---|
| Tests | `python -m pytest -q` |
| Local exe + self-checks | `powershell -ExecutionPolicy Bypass -File installer\build_exe.ps1` |
| Release | `git tag v1.0.1 && git push origin v1.0.1`, then watch Actions → Build Windows EXE |
| Site | push to `main`, then watch Actions → Deploy site to GitHub Pages |
| Vercel | import at vercel.com/new (root `site`) or set the three secrets |
