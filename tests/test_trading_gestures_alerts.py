"""Tests: MetaTrader 5 bridge + XAUUSD auto-trader logic, hand gesture detection, phone-call alerts."""
from __future__ import annotations

import threading
import time
from types import SimpleNamespace

import pytest

from app.computer import gestures, trading
from app.core import phone_call


# ---------------------------------------------------------------------------
# Fake MetaTrader 5 module
# ---------------------------------------------------------------------------
class FakeMT5:
    ORDER_TYPE_BUY = 0
    ORDER_TYPE_SELL = 1
    TRADE_ACTION_DEAL = 1
    ORDER_TIME_GTC = 0
    ORDER_FILLING_IOC = 1
    ORDER_FILLING_FOK = 0
    TRADE_RETCODE_DONE = 10009
    TIMEFRAME_M5 = 5
    TIMEFRAME_M15 = 15

    def __init__(self, demo=True, trade_allowed=True, ask=2400.5, bid=2400.2, rates=None, positions=None):
        self.demo = demo
        self.trade_allowed = trade_allowed
        self.ask = ask
        self.bid = bid
        self.rates = list(rates or [])
        self.open_positions = list(positions or [])
        self.sent = []
        self.inits = 0
        self.shutdowns = 0

    def initialize(self):
        self.inits += 1
        return True

    def last_error(self):
        return (1, "Success")

    def shutdown(self):
        self.shutdowns += 1

    def terminal_info(self):
        return SimpleNamespace(trade_allowed=self.trade_allowed)

    def account_info(self):
        return SimpleNamespace(login=123456, server="Demo-Server", trade_mode=0 if self.demo else 2,
                               balance=10000.0, equity=10050.0, currency="USD", leverage=100)

    def symbol_info(self, sym):
        if not str(sym).upper().startswith("XAU"):
            return None
        return SimpleNamespace(visible=True, digits=2, point=0.01, volume_step=0.01, volume_min=0.01,
                               volume_max=50.0, trade_stops_level=0, filling_mode=2)

    def symbol_select(self, sym, on=True):
        return True

    def symbol_info_tick(self, sym):
        return SimpleNamespace(ask=self.ask, bid=self.bid)

    def positions_get(self, symbol=None):
        if symbol:
            return tuple(p for p in self.open_positions if p.symbol == symbol)
        return tuple(self.open_positions)

    def order_send(self, request):
        self.sent.append(dict(request))
        return SimpleNamespace(retcode=self.TRADE_RETCODE_DONE, order=555, price=request["price"], comment="done")

    def copy_rates_from_pos(self, sym, tf, pos, count):
        return self.rates


@pytest.fixture()
def trading_on(ctx):
    ctx.settings.set("trading.enabled", True, save=False)
    yield ctx.settings
    ctx.settings.set("trading.enabled", False, save=False)


def test_mt5_trading_off_and_live_blocked(ctx, monkeypatch):
    fake = FakeMT5(demo=True)
    monkeypatch.setattr(trading, "_mt5_module", fake)
    # Default: trading is OFF, so nothing is sent.
    res = trading.order(ctx.settings, None, "buy")
    assert res["ok"] is False and "Trading is OFF" in res["message"]
    assert fake.sent == []

    ctx.settings.set("trading.enabled", True, save=False)
    try:
        live = FakeMT5(demo=False)
        monkeypatch.setattr(trading, "_mt5_module", live)
        blocked = trading.order(ctx.settings, None, "buy")
        assert blocked["ok"] is False and "live trading is OFF" in blocked["message"]
        assert live.sent == []
        # Turning live trading on lets a real account trade (same order path).
        ctx.settings.set("trading.allow_live", True, save=False)
        allowed = trading.order(ctx.settings, None, "buy")
        assert allowed["ok"] is True and len(live.sent) == 1
        ctx.settings.set("trading.allow_live", False, save=False)
        # The terminal switch must be on too.
        off_terminal = FakeMT5(demo=True, trade_allowed=False)
        monkeypatch.setattr(trading, "_mt5_module", off_terminal)
        res2 = trading.order(ctx.settings, None, "buy")
        assert res2["ok"] is False and "algorithmic trading is OFF" in res2["message"]
    finally:
        ctx.settings.set("trading.enabled", False, save=False)


def test_mt5_order_sends_stop_loss_and_take_profit(trading_on, monkeypatch):
    fake = FakeMT5(demo=True, ask=2400.5, bid=2400.2)
    monkeypatch.setattr(trading, "_mt5_module", fake)
    res = trading.order(trading_on, None, "buy", "xauusd", sl_usd=5.0, tp_usd=10.0)
    assert res["ok"] is True, res
    req = fake.sent[-1]
    assert req["symbol"] == "XAUUSD" and req["type"] == FakeMT5.ORDER_TYPE_BUY
    assert req["volume"] == 0.01 and req["price"] == 2400.5
    assert req["sl"] == 2395.5 and req["tp"] == 2410.5
    assert req["magic"] == 777001 and req["type_filling"] == FakeMT5.ORDER_FILLING_IOC
    assert "SL 2395.5" in res["message"] and "TP 2410.5" in res["message"]

    sell = trading.order(trading_on, None, "sell", "XAUUSD", volume=5.0, sl_usd=6.0, tp_usd=12.0)
    req = fake.sent[-1]
    assert sell["ok"] is True and req["type"] == FakeMT5.ORDER_TYPE_SELL
    assert req["price"] == 2400.2 and req["sl"] == 2406.2 and req["tp"] == 2388.2
    # Volume is clamped to the JARVIS safety cap (max_lot 0.10).
    assert req["volume"] == 0.10

    bad = trading.order(trading_on, None, "hold")
    assert bad["ok"] is False and "buy or sell" in bad["message"]


def test_mt5_order_asks_permission_and_validates(trading_on, ctx, monkeypatch):
    from app.core.permissions import PermissionDenied

    fake = FakeMT5(demo=True)
    monkeypatch.setattr(trading, "_mt5_module", fake)
    ctx.permissions.set_rule("trading.trade", "deny")
    try:
        with pytest.raises(PermissionDenied):
            trading.order(ctx.settings, ctx.permissions, "buy")
        assert fake.sent == []
    finally:
        ctx.permissions.set_rule("trading.trade", "allow")

    missing = trading.order(ctx.settings, None, "buy", "NOTASYMBOL")
    assert missing["ok"] is False and "was not found" in missing["message"]
    quote = trading.quote(ctx.settings, "XAUUSD")
    assert quote["ok"] is True and "bid 2400.20" in quote["message"] and "ask 2400.50" in quote["message"]


def test_mt5_status_positions_and_close_all(trading_on, monkeypatch):
    positions = [SimpleNamespace(ticket=11, symbol="XAUUSD", type=0, volume=0.02, price_open=2390.0,
                                 sl=2384.0, tp=2402.0, profit=12.5, comment="JARVIS", magic=777001)]
    fake = FakeMT5(demo=True, positions=positions)
    monkeypatch.setattr(trading, "_mt5_module", fake)

    status = trading.status(trading_on)
    assert status["ok"] is True and status["demo"] is True and status["mode"] == "demo"
    assert status["account"]["login"] == 123456 and status["algo_trading"] is True
    assert "balance 10000.00 USD" in status["message"] and "live trading: blocked" in status["message"]

    pos = trading.positions(trading_on, "XAUUSD")
    assert pos["ok"] is True and pos["profit"] == 12.5
    assert "BUY 0.02 XAUUSD" in pos["message"] and "#11" in pos["message"]
    assert trading.positions(trading_on, "EURUSD")["message"].startswith("No open")

    closed = trading.close_all(trading_on, None, "XAUUSD")
    assert closed["ok"] is True and closed["closed"] == 1 and closed["failed"] == 0
    req = fake.sent[-1]
    assert req["position"] == 11 and req["type"] == FakeMT5.ORDER_TYPE_SELL
    assert req["volume"] == 0.02 and req["price"] == 2400.2


def test_stock_and_mt5_tools_are_registered(ctx):
    names = set(ctx.registry.tools)
    for name in ("mt5_status", "mt5_quote", "mt5_positions", "mt5_order", "mt5_close_all",
                 "mt5_autotrade", "hand_gestures", "call_me", "stock_price"):
        assert name in names, name
    # The status tool reports a clear error when MetaTrader 5 is not available (no fake here).
    res = ctx.registry.execute("hand_gestures", {"action": "status"})
    assert res["ok"] is True and "off" in res["message"].lower()
    bad = ctx.registry.execute("hand_gestures", {"action": "fly"})
    assert bad["ok"] is False


# ---------------------------------------------------------------------------
# Auto-trader logic
# ---------------------------------------------------------------------------
def test_ema_cross_signal():
    assert trading.cross_signal([10, 10, 10, 10, 10, 12], fast=2, slow=4) == "buy"
    assert trading.cross_signal([10, 10, 10, 10, 10, 8], fast=2, slow=4) == "sell"
    assert trading.cross_signal([10, 10, 10, 10, 10, 10], fast=2, slow=4) == ""
    assert trading.cross_signal([10, 11], fast=2, slow=4) == ""


def _bars(closes, start=1_700_000_000, step=300):
    return [{"time": start + i * step, "close": float(c)} for i, c in enumerate(closes)]


def test_autotrader_step_places_one_order_per_signal(trading_on):
    closes = [10.0] * 59 + [12.0]           # last closed bar breaks above -> BUY cross
    rates = _bars(closes) + [{"time": 1_700_000_000 + 60 * 300, "close": 12.5}]   # last bar is still forming
    fake = FakeMT5(demo=True, ask=2400.5, bid=2400.2, rates=rates)
    trader = trading.AutoTrader(trading_on, None)
    trader._step(fake, "XAUUSD", FakeMT5.TIMEFRAME_M5, 2, 4, 0.8)
    assert len(fake.sent) == 1 and fake.sent[0]["type"] == FakeMT5.ORDER_TYPE_BUY
    assert trader.state["trades"] == 1 and trader.state["last_signal"].startswith("BUY")
    assert fake.sent[0]["sl"] == 2394.5 and fake.sent[0]["tp"] == 2412.5   # defaults: sl 6, tp 12 on 2400.5
    # The same closed bar is not traded twice.
    trader._step(fake, "XAUUSD", FakeMT5.TIMEFRAME_M5, 2, 4, 0.8)
    assert len(fake.sent) == 1
    assert trader.state["last_error"] == ""


def test_autotrader_skips_wide_spread_and_open_position(trading_on):
    closes = [10.0] * 59 + [12.0]
    rates = _bars(closes) + [{"time": 1_700_000_000 + 60 * 300, "close": 12.5}]

    wide = FakeMT5(demo=True, ask=2400.5, bid=2399.0, rates=rates)   # spread 1.5 > limit 0.8
    trader = trading.AutoTrader(trading_on, None)
    trader._step(wide, "XAUUSD", FakeMT5.TIMEFRAME_M5, 2, 4, 0.8)
    assert wide.sent == [] and trader.state["last_bar"] == 0
    assert any("above the limit" in e for e in trader.state["events"])

    held = SimpleNamespace(ticket=9, symbol="XAUUSD", type=0, volume=0.01, magic=777001)
    busy = FakeMT5(demo=True, rates=rates, positions=[held])
    trader2 = trading.AutoTrader(trading_on, None)
    trader2._step(busy, "XAUUSD", FakeMT5.TIMEFRAME_M5, 2, 4, 0.8)
    assert busy.sent == [] and trader2.state["trades"] == 0
    assert any("already open" in e for e in trader2.state["events"])


def test_autotrader_start_stop(trading_on, monkeypatch):
    rates = _bars([10.0] * 60)
    fake = FakeMT5(demo=True, rates=rates)
    monkeypatch.setattr(trading, "_mt5_module", fake)
    trading_on.set("trading.poll_seconds", 2.0, save=False)
    trader = trading.AutoTrader(trading_on, None)
    try:
        started = trader.start("XAUUSD")
        assert started["ok"] is True, started
        assert "EMA 9/21" in started["message"]
        time.sleep(0.3)
        st = trader.status()
        assert st["running"] is True and st["symbol"] == "XAUUSD" and st["timeframe"] == "M5"
        stopped = trader.stop()
        assert stopped["ok"] is True and "stopped" in stopped["message"]
        assert trader.status()["running"] is False
        assert fake.shutdowns >= 1          # the worker released the terminal connection
    finally:
        trader.stop()


# ---------------------------------------------------------------------------
# Hand gesture detection
# ---------------------------------------------------------------------------
def test_detect_hand_on_synthetic_frames():
    import cv2
    import numpy as np

    empty = np.zeros((480, 640, 3), dtype=np.uint8)
    res = gestures.detect_hand(empty)
    assert res["found"] is False and res["gesture"] == ""

    skin = np.zeros((480, 640, 3), dtype=np.uint8)
    bgr = (120, 150, 200)                  # RGB (200, 150, 120): inside the YCrCb skin range
    cv2.ellipse(skin, (320, 240), (70, 95), 0, 0, 360, bgr, -1)
    res = gestures.detect_hand(skin)
    assert res["found"] is True
    assert res["gesture"] in ("fist", "point", "open")
    assert 0.35 < res["x"] < 0.65 and 0.35 < res["y"] < 0.65
    assert res["defects"] >= 0 and 0 <= res["fingers"] <= 5

    # Mirrored picture: a blob on the left side of the camera image appears on the right.
    left = np.zeros((480, 640, 3), dtype=np.uint8)
    cv2.ellipse(left, (120, 240), (60, 90), 0, 0, 360, bgr, -1)
    res2 = gestures.detect_hand(left)
    assert res2["found"] is True and res2["x"] > 0.6


def test_gesture_controller_status_without_camera(ctx):
    ctl = gestures.GestureController(ctx.settings)
    st = ctl.status()
    assert st["ok"] is True and st["running"] is False and "off" in st["message"].lower()
    stopped = ctl.stop()
    assert stopped["ok"] is True and "not running" in stopped["message"]


# ---------------------------------------------------------------------------
# Phone call alerts (Twilio)
# ---------------------------------------------------------------------------
class FakeReply:
    def __init__(self, status_code=201, payload=None):
        self.status_code = status_code
        self._payload = payload or {"sid": "CA123"}
        self.text = ""

    def json(self):
        return self._payload


def test_place_call_not_configured_and_validation(ctx, monkeypatch):
    for var in ("TWILIO_ACCOUNT_SID", "TWILIO_AUTH_TOKEN", "TWILIO_FROM_NUMBER", "JARVIS_CALL_TO"):
        monkeypatch.delenv(var, raising=False)
    assert phone_call.is_ready(ctx.settings) is False
    res = phone_call.place_call(ctx.settings, "Hello")
    assert res["ok"] is False and "not set up" in res["message"]
    assert phone_call.task_done_call(ctx.settings, "Task", "completed") is False


def test_place_call_success_and_error(ctx, monkeypatch):
    ctx.settings.set("alerts.call_enabled", True, save=False)
    monkeypatch.setenv("TWILIO_ACCOUNT_SID", "AC123")
    monkeypatch.setenv("TWILIO_AUTH_TOKEN", "tok")
    monkeypatch.setenv("TWILIO_FROM_NUMBER", "+15005550006")
    monkeypatch.setenv("JARVIS_CALL_TO", "+44 7700 900123")
    assert phone_call.is_ready(ctx.settings) is True

    calls = []

    def fake_post(url, auth=None, data=None, timeout=None):
        calls.append({"url": url, "auth": auth, "data": data})
        return FakeReply(201, {"sid": "CA999"})

    monkeypatch.setattr(phone_call.httpx, "post", fake_post)
    res = phone_call.place_call(ctx.settings, "The task is complete & saved.")
    assert res["ok"] is True and res["call_sid"] == "CA999"
    sent = calls[-1]
    assert sent["url"] == "https://api.twilio.com/2010-04-01/Accounts/AC123/Calls.json"
    assert sent["auth"] == ("AC123", "tok")
    assert sent["data"]["To"] == "+447700900123" and sent["data"]["From"] == "+15005550006"
    assert "The task is complete &amp; saved." in sent["data"]["Twiml"]

    monkeypatch.setattr(phone_call.httpx, "post", lambda *a, **k: FakeReply(401, {"message": "Authenticate"}))
    bad = phone_call.place_call(ctx.settings, "Hello")
    assert bad["ok"] is False and "HTTP 401" in bad["message"] and "Authenticate" in bad["message"]

    monkeypatch.setenv("JARVIS_CALL_TO", "07700900123")       # no country code
    no_plus = phone_call.place_call(ctx.settings, "Hello")
    assert no_plus["ok"] is False and "country code" in no_plus["message"]


def test_task_done_texts_and_background_call(ctx, monkeypatch):
    assert "is complete" in phone_call.task_done_text("Organise downloads", "completed")
    assert "has failed" in phone_call.task_done_text("Organise downloads", "failed")
    assert "was cancelled" in phone_call.task_done_text("Organise downloads", "cancelled")

    ctx.settings.set("alerts.call_enabled", True, save=False)
    monkeypatch.setenv("TWILIO_ACCOUNT_SID", "AC123")
    monkeypatch.setenv("TWILIO_AUTH_TOKEN", "tok")
    monkeypatch.setenv("TWILIO_FROM_NUMBER", "+15005550006")
    monkeypatch.setenv("JARVIS_CALL_TO", "+447700900123")
    seen = []
    done = threading.Event()

    def fake_post(url, auth=None, data=None, timeout=None):
        seen.append(data)
        done.set()
        return FakeReply(201, {"sid": "CA1"})

    monkeypatch.setattr(phone_call.httpx, "post", fake_post)
    assert phone_call.task_done_call(ctx.settings, "Build report", "completed") is True
    assert done.wait(3.0), "the call worker did not run"
    assert "Build report" in seen[-1]["Twiml"] and "is complete" in seen[-1]["Twiml"]


def test_task_finished_hook_calls_phone(ctx, monkeypatch):
    from app.core import agent as agent_module

    recorded = []
    monkeypatch.setattr(phone_call, "task_done_call", lambda settings, title, status: recorded.append((title, status)) or True)
    ctx.db.execute(
        "INSERT INTO tasks(id, title, objective, status, plan, current_step, result, error, logs, created_at, updated_at)"
        " VALUES(?,?,?,?,?,?,?,?,?,?,?)",
        ("t-hook", "Ring test task", "objective", "running", "[]", 0, "", "", "[]", 0.0, 0.0),
    )
    ctx.agent._update("t-hook", status="completed", result="done")
    assert recorded == [("Ring test task", "completed")]
    ctx.agent._update("t-hook", logs=[])
    assert len(recorded) == 1           # log updates alone do not trigger calls


def test_call_me_tool_permission(ctx, monkeypatch):
    for var in ("TWILIO_ACCOUNT_SID", "TWILIO_AUTH_TOKEN", "TWILIO_FROM_NUMBER", "JARVIS_CALL_TO"):
        monkeypatch.delenv(var, raising=False)
    # The real tool reaches place_call with the permission manager and reports the missing setup.
    res = ctx.registry.execute("call_me", {"message": "Dinner is ready"})
    assert res["ok"] is False and "not set up" in res["message"]
    ctx.permissions.set_rule("alerts.call", "deny")
    try:
        denied = ctx.registry.execute("call_me", {"message": "again"})
        assert denied["ok"] is False and denied.get("denied") is True
    finally:
        ctx.permissions.set_rule("alerts.call", "allow")
