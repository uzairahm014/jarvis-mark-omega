"""Example JARVIS plugin: hello_world.

Every plugin exposes run(args, context) and returns a string.
It runs in an isolated Python process with no access to JARVIS internals.
"""


def run(args, context):
    name = str(args.get("name", "sir")).strip() or "sir"
    greeting = context.get("config", {}).get("greeting", "Systems online")
    return f"{greeting}, {name}. Plugin 'hello_world' v1.0.0 is running in its own isolated process."
