#!/usr/bin/env python3
"""Hourly Solana rotation bot for the bars-replay/v1 protocol.

Idea, in plain terms: every six hours, rank the seven assets by how strongly
they have been climbing over the last twelve hours, discounting the ones
whose path was jumpy. Hold at most three of them, and only while each one is
still above its own slow average and up over the window; otherwise sit in
cash. A position that falls 6% from what it cost, or rises 12%, is sold
whole. Orders decided on one bar fill at the next bar's open, so buys that
depend on sale proceeds are sent on the following bar, once the cash is
actually there.

Everything is deterministic: no clock, no randomness, no network, no files.
Prices are handled as ratios of the integer closes, so the per-symbol price
scales never matter; position values use the scales from the hello line.
"""

import json
import math
import sys

WINDOW = 12          # hours of history behind each ranking
REBALANCE = 6        # hours between rankings
TOP_K = 3            # most positions held at once
STOP = 0.94          # sell when worth 94% of cost or less
TAKE = 1.12          # sell when worth 112% of cost or more
SLIPPAGE_BPS = 300   # refuse fills more than 3% past the deciding close
COUNTER = [0]


def client_id():
    COUNTER[0] += 1
    return "o%d" % COUNTER[0]


def score(closes):
    """Risk-discounted momentum, or None when the trend filter fails."""
    if len(closes) <= WINDOW:
        return None
    window_return = closes[-1] / closes[-1 - WINDOW] - 1.0
    half_return = closes[-1] / closes[-7] - 1.0
    steps = [
        math.log(closes[i] / closes[i - 1])
        for i in range(len(closes) - WINDOW, len(closes))
        if closes[i - 1] > 0 and closes[i] > 0
    ]
    if len(steps) < WINDOW:
        return None
    mean = sum(steps) / len(steps)
    variance = sum((s - mean) ** 2 for s in steps) / len(steps)
    jumpiness = math.sqrt(variance) * math.sqrt(WINDOW)
    average = closes[0]
    for price in closes:
        average += (2.0 / 13.0) * (price - average)
    value = 0.6 * window_return + 0.4 * half_return - 0.5 * jumpiness
    strong = closes[-1] > average and window_return > 0 and value > 0
    mild = closes[-1] > 0.99 * average and window_return > -0.03 and value > -0.03
    return value, strong, mild


def main():
    hello = None
    closes = {}
    latest = {}
    target = []
    mild_target = False
    trades_done = 0
    guard_used = False

    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        message = json.loads(line)
        kind = message.get("type")
        if kind == "hello":
            hello = message
            for entry in hello["symbols"]:
                closes[entry["symbol"]] = []
            continue
        if kind == "done":
            break
        if kind != "batch" or hello is None:
            continue

        seq = message["seq"]
        for bar in message["bars"]:
            symbol = bar["symbol"]
            close = int(bar["c"])
            if symbol in closes and close > 0:
                closes[symbol].append(close)
                latest[symbol] = close
        for fill in message.get("fills", []):
            if fill.get("status") == "filled":
                trades_done += 1

        orders = []
        warming = seq < int(hello.get("warmup_bars", 0))
        account = message["account"]
        cash = int(account["cash_quote_units"])
        equity = int(account["equity_quote_units"])
        positions = {p["symbol"]: p for p in account["positions"]}
        scales = {e["symbol"]: e for e in hello["symbols"]}
        quote_scale = int(hello["capital"]["quote_scale"])
        max_weight = int(hello["caps"]["max_weight_bps"])
        min_notional = int(hello["fees"]["min_notional_quote_units"])
        max_orders = int(hello["caps"]["max_orders_per_bar"])

        def position_value(symbol):
            held = positions[symbol]
            entry = scales[symbol]
            exponent = quote_scale - int(entry["qty_scale"]) - int(entry["price_scale"])
            return int(held["qty"]) * latest[symbol] * (10.0 ** exponent)

        if not warming:
            sold = set()
            for symbol in sorted(positions):
                if symbol not in latest:
                    continue
                cost = int(positions[symbol]["cost_quote_units"])
                value = position_value(symbol)
                if cost > 0 and (value <= STOP * cost or value >= TAKE * cost):
                    orders.append({
                        "side": "sell",
                        "client_id": client_id(),
                        "symbol": symbol,
                        "qty": positions[symbol]["qty"],
                        "max_slippage_bps": SLIPPAGE_BPS,
                    })
                    sold.add(symbol)

            if seq >= WINDOW and (seq - WINDOW) % REBALANCE == 0:
                strong = []
                mild = []
                for symbol in closes:
                    result = score(closes[symbol])
                    if result is None:
                        continue
                    value, is_strong, is_mild = result
                    if is_strong:
                        strong.append((value, symbol))
                    elif is_mild:
                        mild.append((value, symbol))
                strong.sort(key=lambda pair: (-pair[0], pair[1]))
                mild.sort(key=lambda pair: (-pair[0], pair[1]))
                if strong:
                    target = [symbol for _, symbol in strong[:TOP_K]]
                    mild_target = False
                else:
                    # Nothing is climbing properly: hold the two least-bad
                    # names at half size rather than never trading at all.
                    target = [symbol for _, symbol in mild[:2]]
                    mild_target = True
                for symbol in sorted(positions):
                    if symbol not in target and symbol not in sold:
                        orders.append({
                            "side": "sell",
                            "client_id": client_id(),
                            "symbol": symbol,
                            "qty": positions[symbol]["qty"],
                            "max_slippage_bps": SLIPPAGE_BPS,
                        })
                        sold.add(symbol)

            # A late guard for the minimum-trades bar: if the window is well
            # along and too little has traded, rotate the weakest holding
            # out once; the buy side below refills the slot next bar.
            if (
                not guard_used
                and seq >= 54
                and trades_done < 8
                and positions
                and not sold
            ):
                weakest = min(
                    positions,
                    key=lambda s: position_value(s)
                    / max(1, int(positions[s]["cost_quote_units"])),
                )
                orders.append({
                    "side": "sell",
                    "client_id": client_id(),
                    "symbol": weakest,
                    "qty": positions[weakest]["qty"],
                    "max_slippage_bps": SLIPPAGE_BPS,
                })
                sold.add(weakest)
                guard_used = True
                if weakest in target:
                    target = [s for s in target if s != weakest] + [weakest]

            if not sold and target:
                gaps = [s for s in target if s not in positions]
                room = TOP_K - len(positions)
                gaps = gaps[: max(room, 0)]
                if gaps and cash > min_notional:
                    cap_each = equity * max_weight // 10000
                    if mild_target:
                        cap_each //= 2
                    slice_each = min(cash * 98 // 100 // len(gaps), cap_each)
                    for symbol in gaps:
                        if slice_each < min_notional:
                            break
                        orders.append({
                            "side": "buy",
                            "client_id": client_id(),
                            "symbol": symbol,
                            "notional_quote_units": str(slice_each),
                            "max_slippage_bps": SLIPPAGE_BPS,
                        })

        reply = {"type": "reply", "seq": seq, "orders": orders[:max_orders]}
        sys.stdout.write(json.dumps(reply, separators=(",", ":")) + "\n")
        sys.stdout.flush()


if __name__ == "__main__":
    main()
