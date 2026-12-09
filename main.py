#!/usr/bin/env python3
"""BTC Ledger Keeper v6 - drawdown-first slow-trend bot.

Reads one JSON candle line per asset (ETH, SOL, RAY) from stdin and writes
exactly one JSON decision line per input line to stdout. Long-only trend
following against BTC with a hard drawdown budget: the score is final BTC
times (1 - worst drawdown), so exposure is capped, winners are trailed, and
cash in BTC is the default hedge.

Strategy (V6-F1):
  - Slow trend: price vs SMA(162); features need 162 closes.
  - Strongest asset by trend + 0.5 * mom48 may enter; a second position in
    a non-strongest asset needs breadth 3, average trend > 3%, asset trend
    > 2% and mom12 > 1%. At most 2 positions.
  - Entry needs trend > 0, mom48 > 0.4%, 0 < mom12 <= 2%, vol24 <= 0.5%.
    Size 30 (35 if trend > 2%), cut to 20 in chop (flips >= 4) or after
    2 straight losses. Exposure cap 45, or 90 when all three assets trend
    strongly together (breadth 3 and average trend > 2%).
  - One +25 pyramid add per position once gain > 1.6% (guarded against
    chasing spikes: mom12 <= 4%, vol24 <= 1%).
  - Exits, in order: 3% stop; trailing giveback 1.8% once gain > 1.5%
    (tightened to 1.2% once gain > 5%); trend band -1%; 160-step time
    stop; 2% equity-drawdown exit; forced exit 12 steps before the end.
  - Eligibility insurance: if nothing has filled by step 200, buy 20 on
    the calmest asset and sell it one step later.
"""

import json
import math
import sys

ASSETS = ("ETH", "SOL", "RAY")
TOTAL_STEPS = 288

SLOW = 162
ENTRY_M48 = 0.004
ENTRY_M12_FLOOR = 0.0
ENTRY_M12_MAX = 0.02
VOL_MAX = 0.005
SIZE_BASE = 30
SIZE_STRONG = 35
STRONG_TREND = 0.02
SIZE_CHOP = 20
FLIPS_CAP = 4
CAP_BASE = 45
CAP_HIGH = 90
CAP_HIGH_AVG_TREND = 0.02
MAX_POSITIONS = 2
SECOND_AVG_TREND = 0.03
SECOND_TREND = 0.02
SECOND_M12 = 0.01
SCORE_M48_WEIGHT = 0.5

STOP = 0.03
TRAIL = 0.018
TRAIL_TIGHT = 0.012
TRAIL_TIGHT_GAIN = 0.05
TRAIL_ARM = 0.015
TREND_BAND = 0.01
TIME_STOP = 160
DD_EXIT = 0.02
DD_COOLDOWN = 24
COOLDOWN_HARD = 12
COOLDOWN_HARD_STREAK = 24
COOLDOWN_SOFT = 4

ADD_PCT = 25
ADD_PROFIT = 0.016
ADD_MOM_MIN = 0.005
ADD_MOM_MAX = 0.04
ADD_VOL_MAX = 0.01
ADD_END_GUARD = 24

END_ENTRY_GUARD = 16
END_EXIT_GUARD = 12
FORCE_STEP = 200
FORCE_PCT = 20
FORCE_END_GUARD = 13

FEE_KEEP = 0.997


def sma(values, n):
    return sum(values[-n:]) / n


def features(closes):
    """Feature dict for one asset, or None until SLOW closes exist."""
    if len(closes) < SLOW:
        return None
    price = closes[-1]
    trend = price / sma(closes, SLOW) - 1.0
    mom48 = price / closes[-49] - 1.0
    mom12 = price / closes[-13] - 1.0
    rets = [math.log(closes[i] / closes[i - 1]) for i in range(len(closes) - 24, len(closes))]
    mean = sum(rets) / len(rets)
    vol24 = math.sqrt(sum((r - mean) ** 2 for r in rets) / len(rets))
    flips = count_flips(closes)
    return {"trend": trend, "mom48": mom48, "mom12": mom12, "vol24": vol24, "flips": flips}


def count_flips(closes):
    """Chop gauge: sign changes of the 48-step momentum over 80 closes."""
    window = closes[-80:]
    signs = []
    base = len(closes) - len(window)
    for j in range(len(window)):
        i = base + j
        if i < 48:
            continue
        signs.append(1 if closes[i] > closes[i - 48] else -1)
    return sum(1 for k in range(1, len(signs)) if signs[k] != signs[k - 1])


class AssetState:
    __slots__ = ("closes", "is_long", "pos_size", "ref", "peak", "entry_step",
                 "added", "cooldown_until", "force_hold", "pending")

    def __init__(self):
        self.closes = []
        self.is_long = False
        self.pos_size = 0
        self.ref = 0.0
        self.peak = 0.0
        self.entry_step = -1
        self.added = False
        self.cooldown_until = -1
        self.force_hold = False
        self.pending = None  # (kind, pct, equity_at_decision, close_at_decision)


class Bot:
    def __init__(self):
        self.state = {a: AssetState() for a in ASSETS}
        self.cash = 1.0
        self.qty = {a: 0.0 for a in ASSETS}
        self.total_exposure = 0
        self.loss_streak = 0
        self.dd_cooldown_until = -1
        self.peak_equity = 1.0
        self.any_buy_issued = False

    def equity(self):
        total = self.cash
        for a in ASSETS:
            st = self.state[a]
            if self.qty[a] > 0.0 and st.closes:
                total += self.qty[a] * st.closes[-1]
        return total

    def apply_fill(self, asset, open_price):
        st = self.state[asset]
        if st.pending is None:
            return
        kind, pct, eq_at_decision, close_at_decision = st.pending
        st.pending = None
        if kind == "buy":
            spend = eq_at_decision * pct / 100.0
            if spend > self.cash:
                spend = self.cash
            if spend <= 0.0 or open_price <= 0.0:
                return
            got = spend * FEE_KEEP / open_price
            held = self.qty[asset]
            if held > 0.0:
                st.ref = (st.ref * held + open_price * got) / (held + got)
            else:
                st.ref = open_price
                st.peak = open_price
            self.qty[asset] = held + got
            self.cash -= spend
        else:
            held = self.qty[asset]
            if held <= 0.0 or open_price <= 0.0:
                return
            want = eq_at_decision * pct / 100.0 / close_at_decision if close_at_decision > 0 else held
            sold = held if want >= held else want
            self.cash += sold * open_price * FEE_KEEP
            self.qty[asset] = held - sold

    def market_view(self):
        feats = {}
        for a in ASSETS:
            f = features(self.state[a].closes)
            if f is not None:
                feats[a] = f
        breadth = sum(1 for f in feats.values() if f["trend"] > 0 and f["mom48"] > 0)
        avg_trend = (sum(f["trend"] for f in feats.values()) / len(feats)) if feats else 0.0
        cap = CAP_HIGH if (breadth >= 3 and avg_trend > CAP_HIGH_AVG_TREND) else CAP_BASE
        strongest = None
        best = None
        for a in ASSETS:
            if a in feats:
                score = feats[a]["trend"] + SCORE_M48_WEIGHT * feats[a]["mom48"]
                if best is None or score > best:
                    best = score
                    strongest = a
        return feats, breadth, avg_trend, cap, strongest

    def n_long(self):
        return sum(1 for a in ASSETS if self.state[a].is_long)

    def exit_position(self, asset, step, hard, gain, drawdown):
        st = self.state[asset]
        st.is_long = False
        st.force_hold = False
        self.total_exposure -= st.pos_size
        st.pos_size = 0
        st.added = False
        if gain < 0:
            self.loss_streak += 1
        else:
            self.loss_streak = 0
        if hard:
            cd = COOLDOWN_HARD_STREAK if self.loss_streak >= 2 else COOLDOWN_HARD
        else:
            cd = COOLDOWN_SOFT
        st.cooldown_until = step + cd
        if drawdown >= DD_EXIT:
            self.dd_cooldown_until = step + DD_COOLDOWN

    def decide(self, asset, step):
        st = self.state[asset]
        close = st.closes[-1]
        eq = self.equity()
        if eq > self.peak_equity:
            self.peak_equity = eq
        drawdown = 1.0 - eq / self.peak_equity if self.peak_equity > 0 else 0.0
        feats, breadth, avg_trend, cap, strongest = self.market_view()
        feat = feats.get(asset)

        if st.is_long:
            gain = close / st.ref - 1.0 if st.ref > 0 else 0.0
            if st.force_hold and step > st.entry_step:
                self.exit_position(asset, step, False, gain, drawdown)
                return ("sell", 100)
            hard = False
            exit_now = False
            if gain <= -STOP:
                exit_now, hard = True, True
            elif gain > TRAIL_ARM:
                trail = TRAIL_TIGHT if gain > TRAIL_TIGHT_GAIN else TRAIL
                if close / st.peak - 1.0 <= -trail:
                    exit_now = True
            if not exit_now and feat is not None and feat["trend"] < -TREND_BAND:
                exit_now = True
            if not exit_now and step - st.entry_step >= TIME_STOP:
                exit_now = True
            if not exit_now and drawdown >= DD_EXIT:
                exit_now, hard = True, True
            if not exit_now and step >= TOTAL_STEPS - END_EXIT_GUARD:
                exit_now = True
            if exit_now:
                self.exit_position(asset, step, hard, gain, drawdown)
                return ("sell", 100)
            if (not st.added and feat is not None and gain > ADD_PROFIT
                    and feat["mom12"] > ADD_MOM_MIN and feat["mom12"] <= ADD_MOM_MAX
                    and feat["vol24"] <= ADD_VOL_MAX
                    and self.total_exposure + ADD_PCT <= cap
                    and step < TOTAL_STEPS - ADD_END_GUARD):
                st.added = True
                st.pos_size += ADD_PCT
                self.total_exposure += ADD_PCT
                return ("buy", ADD_PCT)
            return ("hold", 0)

        # Flat: normal / second entry first, eligibility force trade last.
        if feat is not None and step < TOTAL_STEPS - END_ENTRY_GUARD:
            size = self.entry_size(asset, feat, breadth, avg_trend, cap, strongest)
            if size is not None:
                st.is_long = True
                st.pos_size = size
                st.entry_step = step
                st.added = False
                st.force_hold = False
                st.peak = close
                self.total_exposure += size
                return ("buy", size)

        force_at = min(FORCE_STEP, max(48, TOTAL_STEPS - 24))
        if (not self.any_buy_issued and step >= force_at
                and step < TOTAL_STEPS - FORCE_END_GUARD
                and self.force_choice(feats) == asset):
            st.is_long = True
            st.pos_size = FORCE_PCT
            st.entry_step = step
            st.added = True
            st.force_hold = True
            st.peak = close
            self.total_exposure += FORCE_PCT
            return ("buy", FORCE_PCT)
        return ("hold", 0)

    def entry_size(self, asset, feat, breadth, avg_trend, cap, strongest):
        st = self.state[asset]
        step = len(st.closes) - 1
        if self.n_long() >= MAX_POSITIONS:
            return None
        if self.total_exposure >= cap:
            return None
        if step < st.cooldown_until or step < self.dd_cooldown_until:
            return None
        if feat["mom48"] <= ENTRY_M48 or feat["mom12"] > ENTRY_M12_MAX or feat["vol24"] > VOL_MAX:
            return None
        if asset == strongest:
            if breadth < 1 or feat["trend"] <= 0 or feat["mom12"] <= ENTRY_M12_FLOOR:
                return None
        else:
            if self.n_long() < 1 or breadth != 3:
                return None
            if avg_trend <= SECOND_AVG_TREND or feat["trend"] <= SECOND_TREND:
                return None
            if feat["mom12"] <= SECOND_M12:
                return None
        size = SIZE_STRONG if feat["trend"] > STRONG_TREND else SIZE_BASE
        if feat["flips"] >= FLIPS_CAP or self.loss_streak >= 2:
            size = SIZE_CHOP
        size = min(size, cap - self.total_exposure)
        if size < 20:
            return None
        return size

    def force_choice(self, feats):
        choice = None
        best_vol = None
        for a in ASSETS:
            if a in feats:
                v = feats[a]["vol24"]
                if best_vol is None or v < best_vol:
                    best_vol = v
                    choice = a
        return choice if choice is not None else "SOL"


def main():
    bot = Bot()
    out = sys.stdout
    for line in sys.stdin:
        line = line.strip()
        action = ("hold", 0)
        try:
            msg = json.loads(line)
            asset = msg.get("asset")
            if asset in bot.state:
                st = bot.state[asset]
                open_price = float(msg.get("open", 0))
                close = float(msg.get("close", 0))
                if open_price > 0:
                    bot.apply_fill(asset, open_price)
                st.closes.append(close)
                if st.is_long and close > st.peak:
                    st.peak = close
                step = len(st.closes) - 1
                action = bot.decide(asset, step)
                if action[0] in ("buy", "sell"):
                    st.pending = (action[0], action[1], bot.equity(), close)
                    if action[0] == "buy":
                        bot.any_buy_issued = True
        except Exception:
            action = ("hold", 0)
        if action[0] == "hold":
            out.write('{"action":"hold"}\n')
        else:
            out.write(json.dumps({"action": action[0], "pct": action[1]}) + "\n")
        out.flush()


if __name__ == "__main__":
    main()
