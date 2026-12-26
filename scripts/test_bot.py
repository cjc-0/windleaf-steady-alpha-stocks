"""Unit + live dry-run smoke test for WindLeaf Steady Alpha (predicted-stocks-week-01)."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "python"))
import main as bot  # noqa: E402


def test_logic() -> None:
    rising = [100.0 + i * 0.15 for i in range(30)]
    trend, vol, z = bot.compute_metrics(rising)
    assert trend > 0.0008, f"expected positive trend, got {trend}"
    assert vol > 0.0, f"expected positive vol, got {vol}"

    # Verify inverse-vol allocates more to lower-vol asset
    weights = bot.compute_target_weights(
        {"SPY": (0.002, 0.001, 0.5), "NVDA": (0.002, 0.004, 0.5)},
        max_gross=0.45,
        max_pos=0.40,
        profit_lock_active=False,
    )
    assert weights["SPY"] > weights["NVDA"], f"expected inverse-vol tilt, got {weights}"
    assert abs(sum(weights.values()) - 0.45) < 1e-9, f"expected gross 0.45, got {sum(weights.values())}"

    # Verify profit lock halves gross exposure
    locked = bot.compute_target_weights(
        {"SPY": (0.002, 0.001, 0.5), "NVDA": (0.002, 0.004, 0.5)},
        max_gross=0.45,
        max_pos=0.40,
        profit_lock_active=True,
    )
    assert abs(sum(locked.values()) - 0.225) < 1e-9, f"expected halved gross 0.225, got {sum(locked.values())}"

    # Verify overextended spike is filtered out
    spiked = bot.compute_target_weights(
        {"SPY": (0.005, 0.001, 2.2)},
        max_gross=0.45,
        max_pos=0.12,
        profit_lock_active=False,
    )
    assert spiked["SPY"] == 0.0, f"expected spike filtered out, got {spiked}"

    # Verify NYSE session clock (Mon Dec 28 14:30Z = 09:30 ET open)
    day_s, mins_et, is_open = bot.session_clock(datetime(2026, 12, 28, 14, 30, tzinfo=timezone.utc))
    assert day_s == "2026-12-28" and mins_et == 9 * 60 + 30 and is_open is True
    _, _, closed_sat = bot.session_clock(datetime(2026, 12, 26, 15, 0, tzinfo=timezone.utc))
    assert closed_sat is False
    print("PASS: logic & session_clock tests")


def test_live_yahoo() -> None:
    symbols = ["SPY", "QQQ", "XLV", "XLP", "MSFT", "AAPL"]
    metrics = {}
    for sym in symbols:
        bars = bot.fetch_yahoo_bars(sym)
        assert len(bars) >= 16, f"{sym} returned only {len(bars)} bars"
        m = bot.compute_metrics(bars)
        metrics[sym] = m
        print(f"  {sym}: n={len(bars)} last={bars[-1]:.2f} trend={m[0]:+.4%} vol={m[1]:.4%} z={m[2]:+.2f}")
    weights = bot.compute_target_weights(metrics, max_gross=0.45, max_pos=0.12, profit_lock_active=False)
    print(f"PASS: live Yahoo feed ({len(symbols)} symbols), sample weights={weights}")


if __name__ == "__main__":
    test_logic()
    test_live_yahoo()
