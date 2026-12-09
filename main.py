#!/usr/bin/env python3
# BTC Ledger Keeper v5: gated second-entry drawdown-first bot.
# Reads one JSON candle line per asset on stdin and answers exactly one
# JSON decision line per input line on stdout. Deterministic, stdlib only.
import sys
import json
import math

ASSETS = ("ETH", "SOL", "RAY")
TOTAL = 288
STEP_MS = 900000
SLOW = 162
CAP_BASE = 45
CAP_HIGH = 75
CAP_HIGH_TREND = 0.02
ENTRY_M48 = 0.004
M12_FLOOR = -0.003
M12_EXT_MAX = 0.02
VOL_MAX = 0.005
SIZE_BASE = 30
SIZE_STRONG = 35
SIZE_CAPPED = 20
STRONG_TREND = 0.02
FLIPS_CAP = 4
STOP = 0.03
BAND = 0.01
TRAIL = 0.018
TRAIL_ARM = 0.015
TIME_STOP = 160
DD_EXIT = 0.02
DD_COOLDOWN = 24
COOLDOWN = 12
COOLDOWN_LONG = 24
PROFIT_COOLDOWN = 4
ADD_PCT = 25
ADD_GAIN = 0.02
ADD_M12_MIN = 0.005
ADD_M12_MAX = 0.04
ADD_VOL_MAX = 0.01
MAX_POSITIONS = 2
SECOND_AVG_TREND = 0.03
SECOND_TREND = 0.02
SECOND_M12_MIN = 0.01
FORCE_STEP = 180
END_ENTRY_GUARD = 16
END_EXIT_GUARD = 12
START_PBTC = 1000000000000
SCALE = 1000000000000


def compute_features(closes):
    n = len(closes)
    if n < SLOW:
        return None
    price = closes[-1]
    sma = sum(closes[-SLOW:]) / SLOW
    trend = price / sma - 1.0
    mom48 = price / closes[-49] - 1.0
    mom12 = price / closes[-13] - 1.0
    rets = [closes[j] / closes[j - 1] - 1.0 for j in range(n - 24, n)]
    mean = sum(rets) / 24.0
    var = sum((x - mean) * (x - mean) for x in rets) / 24.0
    vol24 = math.sqrt(var)
    flips = 0
    prev_sign = 0
    for j in range(n - 48, n):
        m = closes[j] / closes[j - 12] - 1.0
        sign = 1 if m > 0 else (-1 if m < 0 else 0)
        if sign != 0:
            if prev_sign != 0 and sign != prev_sign:
                flips += 1
            prev_sign = sign
    return (trend, mom48, mom12, vol24, flips)


class Position:
    __slots__ = ("is_long", "entry_price", "entry_step", "peak", "pct", "added", "forced")

    def __init__(self):
        self.is_long = False
        self.entry_price = 0
        self.entry_step = 0
        self.peak = 0
        self.pct = 0
        self.added = False
        self.forced = False


class Keeper:
    def __init__(self):
        self.closes = {a: [] for a in ASSETS}
        self.features = {a: None for a in ASSETS}
        self.latest_close = {}
        self.positions = {a: Position() for a in ASSETS}
        self.exposure = 0
        self.loss_streak = 0
        self.cooldown_until = -1
        self.dd_cooldown_until = -1
        self.trade_count = 0
        self.base_t = None
        # Paper ledger mirroring the scoring engine, used only to measure
        # portfolio drawdown for the DD exit.
        self.cash = START_PBTC
        self.quantity = {a: 0 for a in ASSETS}
        self.pending = []
        self.peak_equity = float(START_PBTC)

    def equity(self):
        total = self.cash
        for a in ASSETS:
            if self.quantity[a] > 0 and a in self.latest_close:
                total += self.quantity[a] * self.latest_close[a] // SCALE
        return total

    def settle_fills(self, asset, opn):
        remaining = []
        for pa, kind, amount in self.pending:
            if pa != asset:
                remaining.append((pa, kind, amount))
                continue
            if kind == "buy":
                qty = (amount * 9970 // 10000) * SCALE // opn
                if qty > 0:
                    self.cash -= amount
                    self.quantity[asset] += qty
            else:
                proceeds = (amount * opn // SCALE) * 9970 // 10000
                self.cash += proceeds
                self.quantity[asset] -= amount
        self.pending = remaining

    def context(self):
        ready = {}
        for a in ASSETS:
            if self.features[a] is not None:
                ready[a] = self.features[a]
        breadth = 0
        trend_sum = 0.0
        for a in ready:
            trend_sum += ready[a][0]
            if ready[a][0] > 0 and ready[a][1] > 0:
                breadth += 1
        avg_trend = trend_sum / len(ready) if ready else 0.0
        cap = CAP_HIGH if (breadth >= 3 and avg_trend > CAP_HIGH_TREND) else CAP_BASE
        strongest = None
        best = None
        for a in ASSETS:
            if a in ready:
                score = ready[a][0] + ready[a][1]
                if best is None or score > best:
                    best = score
                    strongest = a
        return ready, breadth, avg_trend, cap, strongest

    def entry_size(self, feat, cap):
        size = SIZE_BASE
        if feat[4] >= FLIPS_CAP or self.loss_streak >= 2:
            size = SIZE_CAPPED
        elif feat[0] > STRONG_TREND:
            size = SIZE_STRONG
        room = cap - self.exposure
        if size > room:
            size = room
        return size


    def decide(self, asset, step, price):
        feat = self.features[asset]
        ready, breadth, avg_trend, cap, strongest = self.context()
        n_long = sum(1 for a in ASSETS if self.positions[a].is_long)
        eq = self.equity()
        if eq > self.peak_equity:
            self.peak_equity = float(eq)
        drawdown = (self.peak_equity - eq) / self.peak_equity if self.peak_equity else 0.0
        pos = self.positions[asset]

        if pos.is_long:
            if price > pos.peak:
                pos.peak = price
            gain = price / pos.entry_price - 1.0
            exit_now = False
            if step >= TOTAL - END_EXIT_GUARD:
                exit_now = True
            elif step < TOTAL - END_ENTRY_GUARD:
                if gain <= -STOP:
                    exit_now = True
                elif feat is not None and feat[0] < -BAND:
                    exit_now = True
                elif pos.peak / pos.entry_price - 1.0 >= TRAIL_ARM and price / pos.peak - 1.0 <= -TRAIL:
                    exit_now = True
                elif step - pos.entry_step >= TIME_STOP:
                    exit_now = True
                elif drawdown >= DD_EXIT:
                    exit_now = True
                elif pos.forced and step >= pos.entry_step + 1:
                    exit_now = True
            if exit_now:
                qty = eq * SCALE // price
                if qty > self.quantity[asset]:
                    qty = self.quantity[asset]
                if qty > 0:
                    self.pending.append((asset, "sell", qty))
                self.exposure -= pos.pct
                pos.is_long = False
                if gain < 0:
                    self.loss_streak += 1
                    self.cooldown_until = step + (COOLDOWN_LONG if self.loss_streak >= 2 else COOLDOWN)
                else:
                    self.loss_streak = 0
                    self.cooldown_until = step + PROFIT_COOLDOWN
                if drawdown >= DD_EXIT and step < TOTAL - END_ENTRY_GUARD:
                    self.dd_cooldown_until = step + DD_COOLDOWN
                    self.peak_equity = float(eq)
                pos.forced = False
                self.trade_count += 1
                return {"action": "sell", "pct": 100}
            if (
                not pos.added
                and feat is not None
                and gain > ADD_GAIN
                and feat[2] > ADD_M12_MIN
                and feat[2] <= ADD_M12_MAX
                and feat[3] <= ADD_VOL_MAX
                and self.exposure + ADD_PCT <= cap
                and step < TOTAL - 24
            ):
                self.pending.append((asset, "buy", eq * ADD_PCT // 100))
                self.exposure += ADD_PCT
                pos.pct += ADD_PCT
                pos.added = True
                self.trade_count += 1
                return {"action": "buy", "pct": ADD_PCT}
            return {"action": "hold"}

        enter = False
        size = 0
        if (
            feat is not None
            and step < TOTAL - END_ENTRY_GUARD
            and step > self.cooldown_until
            and step > self.dd_cooldown_until
            and n_long < MAX_POSITIONS
            and self.exposure < cap
        ):
            ordinary = (
                feat[0] > 0
                and feat[1] > ENTRY_M48
                and feat[2] > M12_FLOOR
                and feat[2] <= M12_EXT_MAX
                and feat[3] <= VOL_MAX
            )
            if asset == strongest and ordinary:
                enter = True
            elif (
                asset != strongest
                and n_long >= 1
                and breadth == 3
                and avg_trend > SECOND_AVG_TREND
                and feat[0] > SECOND_TREND
                and feat[1] > ENTRY_M48
                and feat[2] > SECOND_M12_MIN
                and feat[2] <= M12_EXT_MAX
                and feat[3] <= VOL_MAX
            ):
                enter = True
            if enter:
                size = self.entry_size(feat, cap)
                if size < 20:
                    enter = False
        if not enter and step == FORCE_STEP and self.trade_count == 0 and n_long == 0 and ready:
            calmest = None
            calmest_vol = None
            for a in ASSETS:
                if a in ready and (calmest_vol is None or ready[a][3] < calmest_vol):
                    calmest_vol = ready[a][3]
                    calmest = a
            if calmest == asset:
                enter = True
                size = 20
                pos.forced = True
        if enter:
            self.pending.append((asset, "buy", eq * size // 100))
            pos.is_long = True
            pos.entry_price = price
            pos.entry_step = step
            pos.peak = price
            pos.pct = size
            pos.added = False
            self.exposure += size
            self.trade_count += 1
            return {"action": "buy", "pct": size}
        return {"action": "hold"}

    def handle(self, obj):
        asset = obj.get("asset")
        if asset not in self.closes:
            return {"action": "hold"}
        t = int(obj.get("t", 0))
        if self.base_t is None:
            self.base_t = t
        step = (t - self.base_t) // STEP_MS
        opn = int(obj.get("open", "0"))
        price = int(obj.get("close", "0"))
        if opn > 0:
            self.settle_fills(asset, opn)
        self.closes[asset].append(price)
        self.latest_close[asset] = price
        self.features[asset] = compute_features(self.closes[asset])
        return self.decide(asset, step, price)


def main():
    keeper = Keeper()
    out = sys.stdout
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            obj = json.loads(line)
            decision = keeper.handle(obj)
        except Exception:
            decision = {"action": "hold"}
        out.write(json.dumps(decision, separators=(",", ":")) + "\n")
        out.flush()


if __name__ == "__main__":
    main()
