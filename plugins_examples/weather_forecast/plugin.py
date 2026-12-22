"""Example JARVIS plugin: weather_forecast. Live data from Open-Meteo (no key required)."""

import json
import urllib.parse
import urllib.request

WMO = {0: "clear sky", 1: "mainly clear", 2: "partly cloudy", 3: "overcast", 45: "fog", 48: "rime fog",
       51: "light drizzle", 53: "drizzle", 55: "dense drizzle", 61: "slight rain", 63: "rain", 65: "heavy rain",
       71: "slight snow", 73: "snow", 75: "heavy snow", 80: "rain showers", 81: "rain showers", 82: "violent rain showers",
       95: "thunderstorm", 96: "thunderstorm with hail", 99: "thunderstorm with heavy hail"}


def _get(url):
    request = urllib.request.Request(url, headers={"User-Agent": "JARVIS-Omega-Plugin/1.0"})
    with urllib.request.urlopen(request, timeout=15) as response:
        return json.loads(response.read().decode("utf-8"))


def run(args, context):
    place = str(args.get("place") or context.get("config", {}).get("default_place") or "London").strip()
    geo = _get("https://geocoding-api.open-meteo.com/v1/search?count=1&language=en&format=json&name=" + urllib.parse.quote(place))
    results = geo.get("results") or []
    if not results:
        return f"I could not find a place called '{place}'."
    spot = results[0]
    weather = _get(
        f"https://api.open-meteo.com/v1/forecast?latitude={spot['latitude']}&longitude={spot['longitude']}"
        "&current=temperature_2m,relative_humidity_2m,wind_speed_10m,weather_code&timezone=auto")
    current = weather.get("current", {})
    description = WMO.get(current.get("weather_code"), "unknown conditions")
    location = spot.get("name", place) + (", " + spot["country"] if spot.get("country") else "")
    return (f"Weather in {location}: {current.get('temperature_2m')}°C, {description}, "
            f"humidity {current.get('relative_humidity_2m')}%, wind {current.get('wind_speed_10m')} km/h. Source: Open-Meteo.")
