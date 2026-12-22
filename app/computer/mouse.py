"""Mouse control via pyautogui (with clear errors when unavailable)."""
from __future__ import annotations

import time


def _pyautogui():
    try:
        import pyautogui
        pyautogui.FAILSAFE = True
        pyautogui.PAUSE = 0.05
        return pyautogui
    except Exception as exc:  # pragma: no cover
        raise RuntimeError(f"Mouse control unavailable: {exc}") from exc


def _size():
    gui = _pyautogui()
    return gui.size()


def move(x: float, y: float, duration: float = 0.2, permissions=None) -> dict:
    if permissions:
        permissions.check("mouse_keyboard", "Move mouse", f"to ({x}, {y})")
    gui = _pyautogui()
    width, height = gui.size()
    tx, ty = int(max(0, min(width - 1, x))), int(max(0, min(height - 1, y)))
    gui.moveTo(tx, ty, duration=duration)
    pos = gui.position()
    return {"ok": True, "message": f"Mouse moved to ({pos.x}, {pos.y})."}


def click(x: float | None = None, y: float | None = None, button: str = "left", clicks: int = 1, permissions=None) -> dict:
    if permissions:
        permissions.check("mouse_keyboard", f"{button} click", f"x={x}, y={y}, clicks={clicks}")
    gui = _pyautogui()
    if x is not None and y is not None:
        width, height = gui.size()
        gui.click(int(max(0, min(width - 1, x))), int(max(0, min(height - 1, y))), clicks=clicks, interval=0.12, button=button)
    else:
        gui.click(clicks=clicks, interval=0.12, button=button)
    pos = gui.position()
    return {"ok": True, "message": f"Clicked {button} {clicks}x at ({pos.x}, {pos.y})."}


def scroll(amount: int, permissions=None) -> dict:
    if permissions:
        permissions.check("mouse_keyboard", "Scroll", f"amount={amount}")
    gui = _pyautogui()
    gui.scroll(int(amount))
    return {"ok": True, "message": f"Scrolled {amount} clicks."}


def drag(x1: float, y1: float, x2: float, y2: float, duration: float = 0.4, permissions=None) -> dict:
    if permissions:
        permissions.check("mouse_keyboard", "Drag mouse", f"({x1},{y1}) -> ({x2},{y2})")
    gui = _pyautogui()
    gui.moveTo(x1, y1)
    gui.dragTo(x2, y2, duration=duration)
    return {"ok": True, "message": f"Dragged from ({x1},{y1}) to ({x2},{y2})."}


def position() -> dict:
    gui = _pyautogui()
    pos = gui.position()
    return {"x": pos.x, "y": pos.y, "screen_width": gui.size().width, "screen_height": gui.size().height}
