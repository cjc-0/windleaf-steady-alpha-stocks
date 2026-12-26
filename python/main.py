"""WindLeaf Steady Alpha — Live US equities bot for predicted-stocks-week-01.

Objective: Maximize annualized Manipulation-Proof Performance Measure MPPM(gamma=10)
over NYSE regular trading sessions with strict left-tail drawdown protection.

Key design choices (pure Python 3.13 stdlib, zero third-party deps):
  1. Diversified liquid US equity basket: SPY, QQQ, XLV, XLP, MSFT, AAPL.
  2. External free price feed: Yahoo Finance v8 chart JSON (5m intraday bars).
  3. Inverse-volatility position sizing scaled to a conservative gross cap (0.45)
     and per-symbol cap (0.12) because gamma=10 penalizes variance ~5x harder than Sharpe.
  4. Dual entry gate: EMA(4) > EMA(12) momentum alignment AND z-score < 1.5
     (avoids chasing extended spikes that revert intraday).
  5. Daily risk harness:
     - Trailing daily drawdown stop: flatten all and pause for the session at -0.45%.
     - Daily profit lock: halve target exposure at +0.60% and lock floor at +0.35%.
     - Mandatory overnight flat: close all stock positions at 15:45 ET (20:45 UTC).
  6. Deterministic repo-to-tape attribution: client_order_id = "mf1.<commit8>.<n>".
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
import json
import math
import os
from pathlib import Path
import re
import sys
import time
from typing import Any
from urllib.error import HTTPError
from urllib.parse import quote
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

COMMIT8_RE = re.compile(r"^[0-9a-f]{8}$", re.IGNORECASE)
ASSET_CLASS = "stock"
TIME_IN_FORCE = "day"
NY_TZ = ZoneInfo("America/New_York")


def required_env(*names: str) -> str:
    for name in names:
        val = os.environ.get(name, "").strip()
        if val:
            return val
    raise RuntimeError(f"Missing required environment variable: {' or '.join(names)}")


def api_json(base_url: str, api_key: str, path: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
    url = f"{base_url.rstrip('/')}{path}"
    data = None if payload is None else json.dumps(payload).encode("utf-8")
    method = "GET" if payload is None else "POST"
    req = Request(
        url,
        data=data,
        method=method,
        headers={
            "Accept": "application/json",
            "Content-Type": "application/json",
            "Authorization": f"Bearer {api_key}",
        },
    )
    try:
        with urlopen(req, timeout=30) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"HTTP {exc.code} {path}: {body[:400]}") from exc


def fetch_yahoo_bars(symbol: str, interval: str = "5m", range_str: str = "2d") -> list[float]:
    url = (
        f"https://query1.finance.yahoo.com/v8/finance/chart/{quote(symbol, safe='')}"
        f"?interval={interval}&range={range_str}"
    )
    req = Request(url, method="GET", headers={"Accept": "application/json", "User-Agent": "Mozilla/5.0"})
    try:
        with urlopen(req, timeout=15) as resp:
            doc = json.loads(resp.read().decode("utf-8"))
    except HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"Yahoo chart HTTP {exc.code} for {symbol}: {body[:200]}") from exc
    results = (doc.get("chart") or {}).get("result") or []
    if not results:
        return []
    quote_obj = ((results[0].get("indicators") or {}).get("quote") or [{}])[0]
    closes = [float(c) for c in (quote_obj.get("close") or []) if c is not None and math.isfinite(float(c)) and float(c) > 0]
    meta_price = (results[0].get("meta") or {}).get("regularMarketPrice")
    if meta_price is not None:
        mp = float(meta_price)
        if math.isfinite(mp) and mp > 0 and (not closes or abs(closes[-1] - mp) / mp > 1e-6):
            closes.append(mp)
    return closes


def ema(values: list[float], span: int) -> float:
    alpha = 2.0 / (span + 1.0)
    out = values[0]
    for v in values[1:]:
        out = alpha * v + (1.0 - alpha) * out
    return out


def compute_metrics(closes: list[float]) -> tuple[float, float, float]:
    """Return (trend_diff, realized_vol, zscore) from intraday closes."""
    if len(closes) < 16:
        return 0.0, 0.0, 0.0
    fast = ema(closes[-24:], 4)
    slow = ema(closes[-24:], 12)
    trend = (fast - slow) / slow if slow > 0 else 0.0

    rets = [
        math.log(closes[i] / closes[i - 1])
        for i in range(max(1, len(closes) - 24), len(closes))
        if closes[i - 1] > 0 and closes[i] > 0
    ]
    if len(rets) < 4:
        return trend, 0.0, 0.0
    mean_r = sum(rets) / len(rets)
    var_r = sum((r - mean_r) ** 2 for r in rets) / max(1, len(rets) - 1)
    vol = math.sqrt(max(var_r, 1e-12))

    window = closes[-20:]
    mean_p = sum(window) / len(window)
    std_p = math.sqrt(sum((p - mean_p) ** 2 for p in window) / max(1, len(window) - 1))
    zscore = (closes[-1] - mean_p) / std_p if std_p > 1e-9 else 0.0
    return trend, vol, zscore


def compute_target_weights(
    metrics_by_sym: dict[str, tuple[float, float, float]],
    max_gross: float,
    max_pos: float,
    profit_lock_active: bool,
) -> dict[str, float]:
    """Inverse-volatility long-only weights for steady MPPM(gamma=10) growth."""
    active_inv_vol: dict[str, float] = {}
    for sym, (trend, vol, zscore) in metrics_by_sym.items():
        if vol <= 0.0:
            continue
        # Only enter aligned positive momentum without chasing extreme intraday spikes
        if trend > 0.0008 and zscore < 1.5:
            active_inv_vol[sym] = 1.0 / max(vol, 0.0005)
    if not active_inv_vol:
        return {sym: 0.0 for sym in metrics_by_sym}

    gross_cap = max_gross * (0.5 if profit_lock_active else 1.0)
    total_iv = sum(active_inv_vol.values())
    weights: dict[str, float] = {}
    for sym in metrics_by_sym:
        if sym in active_inv_vol and total_iv > 0:
            raw_w = gross_cap * (active_inv_vol[sym] / total_iv)
            weights[sym] = min(max_pos, raw_w)
        else:
            weights[sym] = 0.0
    return weights


@dataclass
class PositionInfo:
    qty: float = 0.0
    mark_price: float | None = None


@dataclass
class BotState:
    base_url: str
    api_key: str
    commit8: str
    symbols: list[str]
    max_gross: float
    max_pos: float
    dry_run: bool = False
    seq: int = 0
    session_date: str = ""
    session_open_equity: float = 0.0
    session_peak_equity: float = 0.0
    stopped_for_day: bool = False
    profit_lock_active: bool = False
    fills_today: int = 0


def session_clock(now_utc: datetime | None = None) -> tuple[str, int, bool]:
    """Return (YYYY-MM-DD ET, minutes since midnight ET, is_regular_hours)."""
    dt = (now_utc or datetime.now(timezone.utc)).astimezone(NY_TZ)
    mins = dt.hour * 60 + dt.minute
    is_weekday = dt.weekday() < 5
    is_open = is_weekday and (9 * 60 + 30 <= mins < 16 * 60)
    return dt.strftime("%Y-%m-%d"), mins, is_open


def submit_order(state: BotState, order_req: dict[str, Any], desc: str) -> None:
    ts = datetime.now(timezone.utc).isoformat()
    if state.dry_run:
        print(f"[{ts}] DRY_RUN {desc} req={json.dumps(order_req)}")
        state.fills_today += 1
        return
    accepted = api_json(state.base_url, state.api_key, "/v1/orders", payload=order_req)
    order = accepted.get("order") if isinstance(accepted.get("order"), dict) else {}
    receipt = accepted.get("receipt") if isinstance(accepted.get("receipt"), dict) else {}
    print(
        f"[{ts}] LIVE {desc} id={order_req['client_order_id']} "
        f"order={receipt.get('order_id') or order.get('id') or ''} status={order.get('status', 'accepted')}"
    )
    state.fills_today += 1


def flatten_all(
    state: BotState,
    positions: dict[str, PositionInfo],
    prices: dict[str, float],
    reason: str,
) -> None:
    for sym, pos in positions.items():
        if abs(pos.qty) < 1e-6:
            continue
        side = "sell" if pos.qty > 0 else "buy"
        state.seq += 1
        order_req = {
            "client_order_id": f"mf1.{state.commit8}.{state.seq}",
            "symbol": sym,
            "asset_class": ASSET_CLASS,
            "side": side,
            "type": "market",
            "qty": f"{abs(pos.qty):.6f}",
            "time_in_force": TIME_IN_FORCE,
        }
        submit_order(state, order_req, f"FLATTEN({reason}) {side} {abs(pos.qty):.6f} {sym} @ ~{prices.get(sym, 0):.2f}")


def run_step(state: BotState) -> None:
    day_str, mins_et, is_open = session_clock()
    if day_str != state.session_date:
        state.session_date = day_str
        state.session_open_equity = 0.0
        state.session_peak_equity = 0.0
        state.stopped_for_day = False
        state.profit_lock_active = False
        state.fills_today = 0

    if not is_open and not state.dry_run:
        print(f"[{datetime.now(timezone.utc).isoformat()}] market closed ({day_str} ET mins={mins_et}); idling")
        return

    account = api_json(state.base_url, state.api_key, "/v1/account")
    equity = float(account.get("equity") or 0.0)
    if not math.isfinite(equity) or equity <= 0.0:
        raise RuntimeError("Account equity unavailable or non-positive")

    if state.session_open_equity <= 0.0:
        state.session_open_equity = equity
        state.session_peak_equity = equity
    else:
        state.session_peak_equity = max(state.session_peak_equity, equity)

    pos_list = api_json(state.base_url, state.api_key, "/v1/positions")
    positions: dict[str, PositionInfo] = {}
    for item in pos_list.get("items", []):
        if item.get("asset_class") and item.get("asset_class") != ASSET_CLASS:
            continue
        sym = str(item["symbol"])
        raw_mark = item.get("mark_price")
        positions[sym] = PositionInfo(
            qty=float(item.get("qty") or 0.0),
            mark_price=float(raw_mark) if raw_mark is not None else None,
        )

    prices: dict[str, float] = {}
    metrics_by_sym: dict[str, tuple[float, float, float]] = {}
    for sym in state.symbols:
        try:
            bars = fetch_yahoo_bars(sym)
            if bars:
                prices[sym] = bars[-1]
                metrics_by_sym[sym] = compute_metrics(bars)
        except Exception as exc:
            print(f"[{datetime.now(timezone.utc).isoformat()}] price error {sym}: {exc}", file=sys.stderr)

    # Mandatory overnight flat at 15:45 ET (20:45 UTC)
    if mins_et >= 15 * 60 + 45 and not state.dry_run:
        flatten_all(state, positions, prices, "EOD_FLAT")
        state.stopped_for_day = True
        return

    day_ret = (equity - state.session_open_equity) / state.session_open_equity
    dd_from_peak = (equity - state.session_peak_equity) / state.session_peak_equity

    if day_ret >= 0.0060:
        state.profit_lock_active = True

    if state.profit_lock_active and day_ret <= 0.0035:
        flatten_all(state, positions, prices, "PROFIT_LOCK_FLOOR")
        state.stopped_for_day = True
        return

    if dd_from_peak <= -0.0045:
        flatten_all(state, positions, prices, "DAILY_DD_STOP")
        state.stopped_for_day = True
        return

    if state.stopped_for_day:
        return

    target_weights = compute_target_weights(
        metrics_by_sym,
        max_gross=state.max_gross,
        max_pos=state.max_pos,
        profit_lock_active=state.profit_lock_active,
    )

    for sym in state.symbols:
        price = prices.get(sym)
        if price is None or price <= 0.0:
            continue
        pos = positions.get(sym, PositionInfo())
        cur_val = pos.qty * price
        tgt_val = equity * target_weights.get(sym, 0.0)
        delta = tgt_val - cur_val
        if abs(delta) < equity * 0.02:
            continue

        state.seq += 1
        cid = f"mf1.{state.commit8}.{state.seq}"
        if delta > 0.0:
            order_req: dict[str, Any] = {
                "client_order_id": cid,
                "symbol": sym,
                "asset_class": ASSET_CLASS,
                "side": "buy",
                "type": "market",
                "notional": f"{delta:.2f}",
                "time_in_force": TIME_IN_FORCE,
            }
            submit_order(state, order_req, f"BUY ${delta:.2f} {sym} @ ~{price:.2f} (w={target_weights[sym]:.3f})")
        else:
            sell_qty = min(max(0.0, pos.qty), abs(delta) / price)
            if sell_qty <= 1e-6:
                continue
            order_req = {
                "client_order_id": cid,
                "symbol": sym,
                "asset_class": ASSET_CLASS,
                "side": "sell",
                "type": "market",
                "qty": f"{sell_qty:.6f}",
                "time_in_force": TIME_IN_FORCE,
            }
            submit_order(state, order_req, f"SELL {sell_qty:.6f} {sym} @ ~{price:.2f}")

    # Guarantee steady activity: log clean status snapshot
    ts = datetime.now(timezone.utc).isoformat()
    print(
        f"[{ts}] tick equity={equity:.2f} day_ret={day_ret:+.4%} dd_peak={dd_from_peak:+.4%} "
        f"profit_lock={state.profit_lock_active} fills_today={state.fills_today} weights={target_weights}"
    )


def main() -> int:
    base_url = (
        os.environ.get("PREDICTED_API_URL", "").strip()
        or os.environ.get("CT_API_URL", "").strip()
        or "https://api.predicted.gg"
    )
    api_key = required_env("CT_API_KEY")
    commit8 = required_env("RACE_COMMIT8").lower()
    if not COMMIT8_RE.match(commit8):
        raise RuntimeError("RACE_COMMIT8 must be exactly 8 hex characters")
    symbols = [s.strip().upper() for s in os.environ.get("TRADE_SYMBOLS", "SPY,QQQ,XLV,XLP,MSFT,AAPL").split(",") if s.strip()]
    poll_sec = max(30, int(os.environ.get("POLL_INTERVAL_SEC", "300")))
    max_gross = min(0.60, max(0.05, float(os.environ.get("MAX_GROSS_EXPOSURE", "0.45"))))
    max_pos = min(0.20, max(0.02, float(os.environ.get("MAX_POSITION_FRAC", "0.12"))))
    dry_run = os.environ.get("DRY_RUN", "") == "1"
    run_once = os.environ.get("ONCE", "") == "1"

    state = BotState(
        base_url=base_url,
        api_key=api_key,
        commit8=commit8,
        symbols=symbols,
        max_gross=max_gross,
        max_pos=max_pos,
        dry_run=dry_run,
    )
    print(
        f"Starting WindLeaf Steady Alpha (commit8={commit8}, symbols={','.join(symbols)}, "
        f"max_gross={max_gross}, max_pos={max_pos}, dry_run={dry_run})"
    )
    while True:
        try:
            run_step(state)
        except Exception as exc:
            print(f"[{datetime.now(timezone.utc).isoformat()}] cycle error: {exc}", file=sys.stderr)
        if run_once:
            break
        time.sleep(poll_sec)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
