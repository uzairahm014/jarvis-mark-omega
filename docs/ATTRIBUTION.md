# Attribution and third-party assets

## Original work

J.A.R.V.I.S. MARK OMEGA is an original implementation. The JARVIS-style command-centre concept is
inspired by the public videos of FatihMakes (YouTube). No code, artwork, branding or other
protected assets from those projects are included.

## Bundled assets

- `app/ui/assets/earth_day.jpg` — "Earth at night / Blue Marble" style day texture distributed with
  the three.js examples (`examples/textures/planets/earth_atmos_2048.jpg`). Source imagery is NASA
  Visible Earth, public domain.
- `app/ui/assets/earth_night.png` — night city-lights texture distributed with the three.js examples
  (`examples/textures/planets/earth_lights_2048.png`). Source imagery is NASA Earth at Night,
  public domain.
- `app/ui/assets/reactor.html` and `earth.html` — original WebGL shaders written for this project.

## Live data services used at runtime (no keys required)

- Open-Meteo forecast and geocoding API — weather and place search on the Earth page and in the
  example weather plugin. https://open-meteo.com
- restcountries.com — country facts on the Earth page. https://restcountries.com
- DuckDuckGo HTML search endpoint — used by the research/search tools to find pages.
- Wikipedia and other sites are read only as normal web pages when research opens them.

## Libraries

PySide6 / Qt (LGPLv3), Qt WebEngine (Chromium + LGPL), httpx (BSD), psutil (BSD), NumPy (BSD),
Pillow (HPND), FastAPI (MIT), uvicorn (BSD), pydantic (MIT), OpenCV (Apache 2.0, optional),
faster-whisper / CTranslate2 (MIT, optional), edge-tts (GPL-3.0, optional), pyautogui (BSD, optional),
pypdf (BSD, optional), python-docx (MIT, optional), reportlab (BSD, optional), openpyxl (MIT,
optional). Check each project's licence before redistribution.
