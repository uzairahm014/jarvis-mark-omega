"""Everyday abilities (weather, news, briefing, music, power, own settings) and instant commands.

Instant commands are clear requests that need no AI at all, so they answer at once, work without a key
and do not use up the free AI's one reply per 45 seconds.
"""
from __future__ import annotations

import datetime
import re
import subprocess
import threading
import urllib.parse
import webbrowser
import xml.etree.ElementTree as ET
from typing import Any

import httpx

from ..computer.browser import USER_AGENT
from ..voice.character import VOICES
from .events import bus

_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
_SKY = {0: "clear skies", 1: "mostly clear skies", 2: "some cloud", 3: "overcast skies", 45: "fog", 48: "freezing fog", 51: "light drizzle",
        53: "drizzle", 55: "heavy drizzle", 61: "light rain", 63: "rain", 65: "heavy rain", 66: "freezing rain", 67: "freezing rain",
        71: "light snow", 73: "snow", 75: "heavy snow", 77: "snow grains", 80: "light showers", 81: "showers", 82: "violent showers",
        85: "snow showers", 86: "heavy snow showers", 95: "thunderstorms", 96: "thunderstorms with hail", 99: "thunderstorms with hail"}


def _get(url: str, **params: Any) -> httpx.Response:
    reply = httpx.get(url, params=params or None, timeout=12, follow_redirects=True, headers={"User-Agent": USER_AGENT, "Accept-Language": "en-GB,en"})
    reply.raise_for_status()
    return reply


def weather(settings, place: str = "") -> dict[str, Any]:
    place = place.strip() or str(settings.get("user.town", "") or "")
    if not place:
        return {"ok": False, "message": "I do not know your town yet, sir. Say: my town is, and its name."}
    try:
        found = _get("https://geocoding-api.open-meteo.com/v1/search", name=place, count=1).json().get("results")
        if not found:
            return {"ok": False, "message": f"I cannot find a place called {place}, sir."}
        spot = found[0]
        data = _get("https://api.open-meteo.com/v1/forecast", latitude=spot["latitude"], longitude=spot["longitude"], timezone="auto", forecast_days=1,
                    current="temperature_2m,apparent_temperature,weather_code,wind_speed_10m",
                    daily="temperature_2m_max,temperature_2m_min,precipitation_probability_max").json()
    except (httpx.HTTPError, ValueError) as exc:
        return {"ok": False, "message": f"I could not reach the weather service, sir. {type(exc).__name__}."}
    now, day = data["current"], data["daily"]
    rain = day["precipitation_probability_max"][0]
    return {"ok": True, "message": f"It is {now['temperature_2m']:.0f} degrees in {spot['name']} with {_SKY.get(now['weather_code'], 'changeable skies')}, "
            f"feeling like {now['apparent_temperature']:.0f}. Today goes from {day['temperature_2m_min'][0]:.0f} to {day['temperature_2m_max'][0]:.0f}"
            + (f", with a {rain} percent chance of rain." if rain is not None else ".")}


def news(topic: str = "", count: int = 4) -> dict[str, Any]:
    url = ("https://news.google.com/rss/search?" + urllib.parse.urlencode({"q": topic, "hl": "en-GB", "gl": "GB", "ceid": "GB:en"})
           if topic.strip() else "https://feeds.bbci.co.uk/news/rss.xml")
    try:
        items = ET.fromstring(_get(url).content).findall(".//item")[:count]
    except (httpx.HTTPError, ET.ParseError) as exc:
        return {"ok": False, "message": f"I could not reach the news, sir. {type(exc).__name__}."}
    titles = [(i.findtext("title") or "").strip() for i in items]
    if not titles:
        return {"ok": False, "message": f"I found no news about {topic}, sir."}
    return {"ok": True, "message": ("The latest on " + topic if topic else "The headlines") + ": " + ". ".join(t.rstrip(".") for t in titles) + ".",
            "links": [i.findtext("link") for i in items]}


def play(query: str, permissions=None) -> dict[str, Any]:
    """Play the first matching video or song on YouTube."""
    if permissions:
        permissions.check("browser.open", "Play on YouTube", query)
    try:
        page = _get("https://www.youtube.com/results", search_query=query).text
        video = re.search(r'"videoRenderer":\{"videoId":"([\w-]{11})"', page)
    except httpx.HTTPError:
        video = None
    if not video:       # still useful: show the results
        webbrowser.open("https://www.youtube.com/results?" + urllib.parse.urlencode({"search_query": query}))
        return {"ok": True, "message": f"I could not pick one, sir, so here are the results for {query}."}
    webbrowser.open("https://www.youtube.com/watch?v=" + video.group(1))
    title = re.search(re.escape(video.group(1)) + r'.{0,4000}?"title":\{"runs":\[\{"text":"((?:[^"\\]|\\.)*)"', page, re.S)
    name = re.sub(r"\\u([0-9a-f]{4})", lambda m: chr(int(m.group(1), 16)), title.group(1)).replace('\\"', '"') if title else query
    return {"ok": True, "message": f"Playing {name}, sir."}


def power(action: str, permissions) -> dict[str, Any]:
    commands = {"shutdown": ["shutdown", "/s", "/t", "20"], "restart": ["shutdown", "/r", "/t", "20"], "cancel": ["shutdown", "/a"],
                "sleep": ["rundll32.exe", "powrprof.dll,SetSuspendState", "0,1,0"]}
    if action not in commands:
        return {"ok": False, "message": "Use shutdown, restart, sleep or cancel."}
    if action != "cancel":
        permissions.check("system.power", {"shutdown": "Shut down the computer", "restart": "Restart the computer", "sleep": "Put the computer to sleep"}[action])
    done = subprocess.run(commands[action], capture_output=True, text=True, timeout=15, creationflags=_NO_WINDOW)
    if done.returncode:
        return {"ok": False, "message": f"Windows refused, sir. {done.stderr.strip()[:150]}"}
    return {"ok": True, "message": {"cancel": "Cancelled, sir.", "sleep": "Good night, sir."}.get(action, "In twenty seconds, sir. Say cancel the shutdown to stop me.")}


def set_voice(settings, name: str = "") -> dict[str, Any]:
    names = list(VOICES)
    current = settings.get("voice.character", names[0])
    name = name.lower().strip() or names[(names.index(current) + 1) % len(names) if current in names else 0]
    if name not in VOICES:
        return {"ok": False, "message": f"My voices are {', '.join(names)}."}
    settings.set("voice.character", name)
    return {"ok": True, "message": f"This is my {name} voice, sir. I hope it suits you."}


KEY_SHAPES = {"groq": r"gsk_\w{20,}", "openrouter": r"sk-or-[\w-]{20,}", "anthropic": r"sk-ant-[\w-]{20,}", "gemini": r"AIza[\w-]{30,}",
              "openai": r"sk-(?:proj-)?[\w-]{20,}"}


def save_copied_key(settings, router, permissions) -> dict[str, Any]:
    """Store the AI key the user copied. The key goes straight to the local secrets file, never to an AI."""
    from ..computer import keyboard
    text = str(keyboard.get_clipboard().get("text") or "").strip()
    provider = next((p for p, shape in KEY_SHAPES.items() if re.fullmatch(shape, text)), None)
    if not provider:
        return {"ok": False, "message": "I see no AI key on the clipboard, sir. Copy the whole key first, then ask me again."}
    permissions.check("security.key", f"Save the copied {provider} key and use it as my brain")
    settings.set_api_key(provider, text)
    settings.set("ai.active_provider", provider)
    router.rebuild()
    ok, detail = router.health(provider)
    keyboard.set_clipboard("")
    return {"ok": ok, "message": f"I am now thinking with {provider}, sir." if ok else f"I saved the key, but {provider} did not accept it: {detail[:150]}"}


def update_self(permissions) -> dict[str, Any]:
    from .. import __version__
    from . import updater
    if not updater.is_frozen():
        return {"ok": False, "message": "This copy runs from source, sir, so it does not update itself."}
    try:
        release = updater.check_for_update(__version__)
    except Exception as exc:
        return {"ok": False, "message": f"I could not check for updates, sir. {exc}"}
    if not release:
        return {"ok": True, "message": f"I am up to date, sir. Version {__version__}."}
    if not release.get("zip_url"):
        return {"ok": False, "message": "The new version is not ready to download yet, sir."}
    permissions.check("app.update", f"Install version {release['version']} of JARVIS and restart")

    def work() -> None:
        try:
            updater.apply_update(updater.download_update(release))
            bus.emit("jarvis.window", "quit")
        except Exception as exc:
            bus.emit("jarvis.announce", f"The update failed, sir. {exc}")

    threading.Thread(target=work, daemon=True, name="update-install").start()
    return {"ok": True, "message": f"Downloading version {release['version']}. I will restart when it is ready, sir."}


def briefing(registry) -> dict[str, Any]:
    settings, now = registry.services["settings"], datetime.datetime.now()
    part = "morning" if now.hour < 12 else "afternoon" if now.hour < 18 else "evening"
    said = [f"Good {part}, sir. It is {now:%H:%M} on {now:%A}, {now.day} {now:%B}."]
    jobs = {}
    threads = [threading.Thread(target=lambda n=n, f=f: jobs.__setitem__(n, f()), daemon=True)
               for n, f in (("weather", lambda: weather(settings)), ("news", lambda: news(count=3)))]
    for t in threads:
        t.start()
    for t in threads:
        t.join(14)
    if jobs.get("weather", {}).get("ok"):
        said.append(jobs["weather"]["message"])
    routines, agent = registry.services.get("routines"), registry.services.get("agent")
    due = [r for r in (routines.reminders() if routines else []) if r["due_at"] < now.timestamp() + 86400]
    if due:
        said.append("Reminders: " + "; ".join(f"{r['text']} at {datetime.datetime.fromtimestamp(r['due_at']):%H:%M}" for r in due[:4]) + ".")
    running = [t for t in (agent.list_tasks(20) if agent else []) if t["status"] == "running"]
    if running:
        said.append(f"{len(running)} task{'s are' if len(running) > 1 else ' is'} running: " + ", ".join(t["title"] for t in running[:3]) + ".")
    if jobs.get("news", {}).get("ok"):
        said.append(jobs["news"]["message"])
    return {"ok": True, "message": " ".join(said)}


# ---------------------------------------------------------------- instant commands
def _number(text: str) -> float:
    words = {"a": 1, "an": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "ten": 10, "fifteen": 15, "twenty": 20, "thirty": 30, "forty": 40, "half an": .5}
    return words.get(text) or float(text)


_NUM = r"(\d+(?:\.\d+)?|half an|an?|one|two|three|four|five|ten|fifteen|twenty|thirty|forty)"
INSTANT: list[tuple[str, Any]] = [
    (r"(?:what(?:'s| is) the |how(?:'s| is) the )?weather(?: (?:like|forecast))?(?: today| now)?(?: (?:in|for) (.+?))?(?: today| now)?", lambda m: ("weather", {"place": m[1] or ""})),
    (r"(?:my town is|i live in|my city is) (.+)", lambda m: ("set_town", {"town": m[1]})),
    (r"(?:what(?:'s| is) the |give me the |read me the |any )?(?:latest )?(?:news|headlines)(?: (?:about|on) (.+))?", lambda m: ("news", {"topic": m[1] or ""})),
    (r"(?:good morning|(?:give me )?(?:my |the |a )?(?:daily |morning )?briefing|brief me)", lambda m: ("briefing", {})),
    (r"(?:pause|resume|unpause)(?: (?:the )?(?:music|video|song|it))?|play(?: (?:the )?music)?", lambda m: ("media_control", {"action": "play_pause"})),
    (r"(?:next|skip)(?: (?:the |this )?(?:song|track|video))?", lambda m: ("media_control", {"action": "next"})),
    (r"(?:previous|last)(?: (?:song|track))|go back a (?:song|track)", lambda m: ("media_control", {"action": "previous"})),
    (r"play (?!.*\b(?:and|then)\b)(.+?)(?: on youtube)?", lambda m: ("play", {"query": m[1]})),
    (r"(?:set |turn )?(?:the )?volume (?:to |at )?(\d{1,3})(?: ?%| percent)?", lambda m: ("system_volume", {"action": "set", "level": min(100, int(m[1]))})),
    (r"(?:turn (?:it|the volume|the sound) |volume )(up|down)|(?:turn )(up|down)(?: the (?:volume|sound))", lambda m: ("system_volume", {"action": m[1] or m[2]})),
    (r"(?:un)?mute(?: (?:the )?(?:sound|volume|computer|pc))?", lambda m: ("system_volume", {"action": "mute"})),
    (r"lock (?:the |my )?(?:pc|computer|screen)", lambda m: ("lock_screen", {})),
    (r"(?:how hard is|how is|check) (?:my |the )?(?:pc|computer|system)(?: (?:working|doing|status))?(?: right now)?|system status", lambda m: ("get_system_status", {})),
    (r"(?:check|show|list|what are) (?:me )?(?:my |the )?(?:running |background )?tasks(?: on (?:my |the )?(?:pc|computer))?", lambda m: ("list_tasks", {})),
    (r"(?:pair|link|connect)(?: to)? (?:my |the )?(?:phone|iphone|android)", lambda m: ("link_phone", {})),
    (rf"remind me in {_NUM} (minute|hour)s? (?:to |about |that )?(.+)", lambda m: ("set_reminder", {"text": m[3], "minutes": _number(m[1]) * (60 if m[2] == "hour" else 1)})),
    (rf"remind me (?:to |about )(.+) in {_NUM} (minute|hour)s?", lambda m: ("set_reminder", {"text": m[1], "minutes": _number(m[2]) * (60 if m[3] == "hour" else 1)})),
    (r"(?:call|ring|tell) me when (?:the |my )?(.+?) (?:is|are|has|have)(?: been)? (?:done|finished|ready|complete|closed)", lambda m: ("watch_program", {"name": m[1]})),
    (r"(?:change|switch) your voice(?: to (\w+))?|use your (\w+) voice", lambda m: ("set_voice", {"name": m[1] or m[2] or ""})),
    (r"use (?:the|my) (?:key i copied|copied key)", lambda m: ("save_copied_key", {})),
    (r"(hide|show) yourself|(hide)|go to the background", lambda m: ("jarvis_window", {"action": "show" if m[1] == "show" else "hide"})),
    (r"(?:close|quit|exit|shut down|turn off) (?:yourself|jarvis)|goodbye(?: jarvis)?", lambda m: ("jarvis_window", {"action": "quit"})),
    (r"(minimi[sz]e|maximi[sz]e|restore) (?:the |this |my )?(?:window|(.+))", lambda m: ("arrange_window", {"action": m[1], "window": m[2] or ""})),
    (r"(?:move|put|snap) (?:the |this |my )?(?:window|(.+?)) (?:to |on )?(?:the )?(left|right)", lambda m: ("arrange_window", {"action": m[2], "window": m[1] or ""})),
    (r"(shut ?down|restart|sleep|turn off|put) (?:the |my )?(?:pc|computer)(?: to sleep)?", lambda m: ("computer_power", {"action": {"turn off": "shutdown", "shut down": "shutdown", "put": "sleep"}.get(m[1], m[1])})),
    (r"cancel the (?:shutdown|restart)", lambda m: ("computer_power", {"action": "cancel"})),
    (r"(?:check for updates|update yourself)", lambda m: ("update_self", {})),
]
_COMPILED = [(re.compile(pattern, re.I), build) for pattern, build in INSTANT]


def instant(text: str) -> tuple[str, dict[str, Any]] | None:
    """The tool for a request that is completely clear, or None when it needs thinking."""
    clean = re.sub(r"\s+", " ", re.sub(r"[.!?,]+(?=\s|$)", " ", text)).strip()
    clean = re.sub(r"^(?:hey |ok |okay )?jarvis ", "", clean, flags=re.I)
    clean = re.sub(r"^(?:please |can you |could you |would you )+| (?:please|sir|for me|jarvis)$", "", clean, flags=re.I).strip()
    for pattern, build in _COMPILED:
        found = pattern.fullmatch(clean)
        if found:
            return build([found.group(0), *found.groups(), None, None])
    return None


def register(registry, obj) -> None:
    """Add these abilities to the tool registry. obj builds a parameter schema."""
    s, perms, settings = registry.services, registry.perms, registry.services["settings"]
    from ..computer import ui_control
    text = {"type": "string"}

    def town(town: str) -> dict[str, Any]:
        settings.set("user.town", town.strip().title())
        return {"ok": True, "message": f"Noted, sir. {town.strip().title()}."}

    def window(action: str) -> dict[str, Any]:
        bus.emit("jarvis.window", action)
        return {"ok": True, "message": {"quit": "Goodbye, sir.", "hide": "I will be listening, sir."}.get(action, "At your service, sir.")}

    add = registry.add
    add("weather", "Current weather and today's forecast for a place, or for the user's town.", obj({"place": text}), lambda place="": weather(settings, place), "everyday")
    add("set_town", "Remember which town the user lives in, for the weather.", obj({"town": text}, ["town"]), town, "everyday")
    add("news", "Latest headlines, optionally about a topic.", obj({"topic": text}), lambda topic="": news(topic), "everyday")
    add("briefing", "Spoken briefing: time, weather, reminders, running tasks and headlines.", obj({}), lambda: briefing(registry), "everyday")
    add("play", "Play a song or video on YouTube.", obj({"query": text}, ["query"]), lambda query: play(query, perms), "everyday")
    add("window_read", "Read the text, buttons and fields of another program's window. Leave window empty for the one the user was using.", obj({"window": text}), lambda window="": ui_control.read_window(window), "control")
    add("window_act", "Operate another program: click a button, menu or link by its visible name, or type into a field. action: click|type. Use window_read first.",
        obj({"action": text, "target": text, "text": text, "window": text}, ["action"]),
        lambda action, target="", text="", window="": ui_control.act(action, target, text, window, perms), "control")
    add("arrange_window", "Minimise, maximise, restore or snap a window. action: minimise|maximise|restore|left|right.", obj({"action": text, "window": text}, ["action"]), lambda action, window="": ui_control.arrange(action.lower(), window), "control")
    add("computer_power", "Shut down, restart or sleep the computer, or cancel a shutdown. action: shutdown|restart|sleep|cancel.", obj({"action": text}, ["action"]), lambda action: power(action, perms), "system")
    add("set_voice", "Change JARVIS's own voice: " + ", ".join(VOICES) + ".", obj({"name": text}), lambda name="": set_voice(settings, name), "self")
    add("jarvis_window", "Hide JARVIS (it keeps listening), show it again, or quit it. action: hide|show|quit.", obj({"action": text}, ["action"]), window, "self")
    add("save_copied_key", "Save the AI provider key the user has copied and start using it.", obj({}), lambda: save_copied_key(settings, s["router"], perms), "self")
    add("update_self", "Check for a new version of JARVIS and install it.", obj({}), lambda: update_self(perms), "self")
