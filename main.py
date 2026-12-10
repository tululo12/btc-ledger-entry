#!/usr/bin/env python3
"""BTC Ledger Keeper v10 (V10-F1).

Deterministic trader for the make.fun BTC ledger bounty: three traded
assets (ETH, SOL, RAY) against BTC over a 288-step window. Slow-trend
(162) entries with momentum confirmation, breadth-aware exposure cap,
gated pyramiding, and a layered exit stack (hard stop, adaptive
trailing, trend band, slow2 192 exits, failed-breakout exit,
stale-entry exit, time stop, portfolio drawdown guard, end guard).

Protocol: read one JSON candle line per asset from stdin, write exactly
one JSON decision line per input line to stdout. Fills happen at the
next open of the same asset with a 0.3% fee per side.
"""

import json
import math
import sys

TOTAL_STEPS = 288
SLOW_WINDOW = 162
SLOW2_WINDOW = 192
ASSET_ORDER = ("ETH", "SOL", "RAY")

# Entry parameters.
ENTRY_MOM48_MIN = 0.004
ENTRY_MOM12_MAX = 0.02
VOL_MAX = 0.005
SECOND_VOL_MAX = 0.006
ENTRY_AVGTREND_MIN = -0.005
ENTRY_SLOW2_MIN = -0.002
EXTENSION_TREND = 0.04
EXTENSION_MOM48 = 0.05
BREADTH_MIN = 2
LATE_STEP = 240
LATE_MOM12_MIN = 0.003
END_ENTRY_GUARD = 28
SIZE_BASE = 30
SIZE_STRONG = 35
STRONG_TREND = 0.02
FLIPS_CUT_AT = 4
FLIPS_SIZE = 22
LOSS_STREAK_SIZE = 20
SIZE_MIN = 20
CAP_BASE = 45
CAP_HIGH = 100
CAP_HIGH_TREND = 0.02
SECOND_AVGTREND_MIN = 0.03
SECOND_TREND_MIN = 0.02
SECOND_MOM12_MIN = 0.005
MAX_POSITIONS = 2

# Add (pyramiding) parameters.
ADD_PCT = 27
MAX_ADDS = 2
ADD1_GAIN = 0.016
ADD2_GAIN = 0.04
ADD_MOM12_MIN = 0.005
ADD_MOM12_MAX = 0.045
ADD_VOL_MAX = 0.01
ADD_END_GUARD = 24
ADD_JUMP_MAX = 0.014
ADD_JUMP_HOLD = 12
ADD_JUMP_GAIN = 0.02
ADD_HI_MOM12 = 0.04
ADD_HI_GIVEBACK = -0.004
ADD2_MOM12_MAX = 0.01
ADD2_PEAK_GAIN = 0.05
ADD2_GIVEBACK = -0.008
ADD2_HOLD = 76

# Exit parameters.
STOP_GAIN = -0.03
TRAIL_ARM = 0.015
TRAIL_BASE = 0.018
TRAIL_TIGHT = 0.012
TRAIL_TIGHT_GAIN = 0.05
TRAIL_SECOND = 0.025
BAND_FACTOR = 0.99
SLOW2_EXIT = -0.0045
SLOW2_BYPASS_MOM12 = -0.012
TIER2_SLOW2 = -0.003
TIER2_MOM12 = -0.009
TIER2_COOLDOWN = 36
FB_PEAK_GAIN = 0.011
FB_HOLD = 24
STALE_MOM48 = 0.06
STALE_MOM12 = 0.01
STALE_HOLD = 12
STALE_COOLDOWN = 48
TIME_STOP_HOLD = 60
TIME_STOP_GAIN = 0.01
DD_EXIT = 0.02
DD_COOLDOWN = 24
END_EXIT_GUARD = 12
COOLDOWN_HARD = 12
COOLDOWN_HARD_STREAK = 24
COOLDOWN_SOFT = 4

# Force-entry fallback.
FORCE_STEP = 200
FORCE_PCT = 20
FORCE_EXIT_COOLDOWN = 12

FEE = 0.003
START_CASH = 1e12  # pBTC


class AssetState:
    """Per-asset price history, features, and position bookkeeping."""

    def __init__(self, name):
        self.name = name
        self.closes = []
        self.step = -1
        self.is_long = False
        self.pct = 0
        self.entry_step = -1
        self.ref_close = 0.0
        self.peak_close = 0.0
        self.add_count = 0
        self.is_second = False
        self.is_stale = False
        self.is_force = False
        self.slow2_prev = None
        self.slow2_streak = 0
        self.cool_until = -1
        self.pending = None  # ("buy", pct) or ("sell", 100), fills next open
        self.units = 0.0
        self.trend = None
        self.slow2 = None
        self.mom48 = None
        self.mom12 = None
        self.vol24 = None
        self.jump12 = None
        self.flips = None
        self.sma_slow = None

    def add_close(self, close):
        self.closes.append(close)
        self.step = len(self.closes) - 1
        self._compute_features()

    def _compute_features(self):
        closes = self.closes
        n = len(closes)
        price = closes[-1]
        if n >= SLOW_WINDOW:
            self.sma_slow = sum(closes[-SLOW_WINDOW:]) / SLOW_WINDOW
            self.trend = price / self.sma_slow - 1.0
        if n >= SLOW2_WINDOW:
            sma2 = sum(closes[-SLOW2_WINDOW:]) / SLOW2_WINDOW
            self.slow2 = price / sma2 - 1.0
        if n >= 49:
            self.mom48 = price / closes[-49] - 1.0
        if n >= 13:
            self.mom12 = price / closes[-13] - 1.0
        if n >= 25:
            rets = [math.log(closes[i] / closes[i - 1]) for i in range(n - 24, n)]
            mean = sum(rets) / len(rets)
            var = sum((r - mean) ** 2 for r in rets) / len(rets)
            self.vol24 = math.sqrt(var)
            self.jump12 = max(abs(r) for r in rets[-12:])
        if n >= 46:
            signs = []
            for i in range(n - 36, n):
                diff = closes[i] - closes[i - 10]
                signs.append(1 if diff > 0 else (-1 if diff < 0 else 0))
            self.flips = sum(1 for i in range(1, len(signs)) if signs[i] != signs[i - 1])

    @property
    def ready(self):
        return self.trend is not None


class Trader:
    """Sequential per-line decision engine over the three assets."""

    def __init__(self):
        self.assets = {name: AssetState(name) for name in ASSET_ORDER}
        self.cash = START_CASH
        self.peak_equity = START_CASH
        self.drawdown = 0.0
        self.loss_streak = 0
        self.dd_cool_until = -1
        self.buys_issued = 0
        self.force_issued = False

    # -- portfolio helpers -------------------------------------------------

    def equity(self, mark_asset=None, mark_price=None):
        total = self.cash
        for state in self.assets.values():
            if state.units > 0 and state.closes:
                price = mark_price if state is mark_asset else state.closes[-1]
                total += state.units * price
        return total

    def total_exposure(self):
        return sum(s.pct for s in self.assets.values() if s.is_long)

    def position_count(self):
        return sum(1 for s in self.assets.values() if s.is_long)

    def breadth_and_avgtrend(self):
        ready = [s for s in self.assets.values() if s.ready]
        if not ready:
            return 0, 0.0
        breadth = sum(1 for s in ready if s.trend > 0 and s.mom48 > 0)
        avgtrend = sum(s.trend for s in ready) / len(ready)
        return breadth, avgtrend

    def cap_effective(self, breadth, avgtrend):
        if breadth >= 3 and avgtrend > CAP_HIGH_TREND:
            return CAP_HIGH
        return CAP_BASE

    def strongest_asset(self):
        best = None
        best_score = None
        for name in ASSET_ORDER:
            state = self.assets[name]
            if not state.ready:
                continue
            score = state.trend + 0.5 * state.mom48
            if best_score is None or score > best_score:
                best = state
                best_score = score
        return best

    def calmest_asset(self):
        best = None
        best_vol = None
        for name in ASSET_ORDER:
            state = self.assets[name]
            if state.vol24 is None:
                continue
            if best_vol is None or state.vol24 < best_vol:
                best = state
                best_vol = state.vol24
        return best

    # -- fills and bookkeeping ---------------------------------------------

    def apply_pending_fill(self, state, open_price):
        if state.pending is None:
            return
        action, pct = state.pending
        state.pending = None
        if action == "buy":
            spend = pct / 100.0 * self.equity(mark_asset=state, mark_price=open_price)
            spend = min(spend, self.cash)
            if spend > 0 and open_price > 0:
                state.units += spend * (1.0 - FEE) / open_price
                self.cash -= spend
        else:
            if state.units > 0 and open_price > 0:
                self.cash += state.units * open_price * (1.0 - FEE)
                state.units = 0.0

    def update_drawdown(self):
        eq = self.equity()
        if eq > self.peak_equity:
            self.peak_equity = eq
        self.drawdown = 1.0 - eq / self.peak_equity if self.peak_equity > 0 else 0.0

    def open_position(self, state, pct, is_second, is_force=False):
        state.is_long = True
        state.pct = pct
        state.entry_step = state.step
        state.ref_close = state.closes[-1]
        state.peak_close = state.closes[-1]
        state.add_count = 0
        state.is_second = is_second
        state.is_force = is_force
        state.is_stale = (
            not is_force
            and state.mom48 is not None
            and state.mom12 is not None
            and state.mom48 > STALE_MOM48
            and state.mom12 < STALE_MOM12
        )
        state.slow2_prev = None
        state.slow2_streak = 0
        state.pending = ("buy", pct)
        self.buys_issued += 1

    def close_position(self, state, gain, kind):
        state.is_long = False
        state.pct = 0
        state.add_count = 0
        state.is_second = False
        state.is_stale = False
        state.is_force = False
        state.pending = ("sell", 100)
        if gain < 0:
            self.loss_streak += 1
        else:
            self.loss_streak = 0
        if kind == "hard":
            cooldown = COOLDOWN_HARD_STREAK if self.loss_streak >= 2 else COOLDOWN_HARD
        elif kind == "tier2":
            cooldown = TIER2_COOLDOWN
        elif kind == "stale":
            cooldown = STALE_COOLDOWN
        elif kind == "force":
            cooldown = FORCE_EXIT_COOLDOWN
        else:
            cooldown = COOLDOWN_SOFT
        state.cool_until = state.step + cooldown

    # -- exits and adds ------------------------------------------------------

    def decide_long(self, state):
        close = state.closes[-1]
        step = state.step
        if close > state.peak_close:
            state.peak_close = close
        gain = close / state.ref_close - 1.0
        peak_gain = state.peak_close / state.ref_close - 1.0
        giveback = close / state.peak_close - 1.0
        hold = step - state.entry_step
        mom12 = state.mom12
        slow2 = state.slow2
        prev_slow2 = state.slow2_prev
        if slow2 is not None and slow2 < SLOW2_EXIT:
            state.slow2_streak += 1
        else:
            state.slow2_streak = 0
        state.slow2_prev = slow2

        # A forced position lives exactly one step.
        if state.is_force and step > state.entry_step:
            self.close_position(state, gain, "force")
            return {"action": "sell", "pct": 100}

        # 1. Hard stop: a 3% loss ends the position immediately.
        if gain <= STOP_GAIN:
            self.close_position(state, gain, "hard")
            return {"action": "sell", "pct": 100}

        # 2. Adaptive trailing stop.
        if state.is_second:
            trail = TRAIL_SECOND
        elif gain > TRAIL_TIGHT_GAIN:
            trail = TRAIL_TIGHT
        else:
            trail = TRAIL_BASE
        if gain > TRAIL_ARM and giveback <= -trail:
            self.close_position(state, gain, "soft")
            return {"action": "sell", "pct": 100}

        # 3. Trend band break: price under the slow average by 1%.
        if state.sma_slow is not None and close < state.sma_slow * BAND_FACTOR:
            self.close_position(state, gain, "hard")
            return {"action": "sell", "pct": 100}

        # 4. Slow2 main exit, confirmed against one-step spikes.
        if slow2 is not None and slow2 < SLOW2_EXIT:
            confirmed = (
                state.slow2_streak >= 2
                or (mom12 is not None and mom12 < SLOW2_BYPASS_MOM12)
                or (prev_slow2 is not None and prev_slow2 < SLOW2_EXIT)
            )
            if confirmed:
                # Confirmed slow2 bleed: hard exit, re-entry braked.
                self.close_position(state, gain, "hard")
                return {"action": "sell", "pct": 100}

        # 5. Slow2 tier-2 bleed exit with a long re-entry brake.
        if (
            slow2 is not None
            and slow2 < TIER2_SLOW2
            and mom12 is not None
            and mom12 < TIER2_MOM12
            and gain < 0
            and prev_slow2 is not None
            and prev_slow2 < 0
        ):
            self.close_position(state, gain, "tier2")
            return {"action": "sell", "pct": 100}

        # 6. Failed-breakout exit: a peak too small to arm the trail that
        #    round-trips through zero with fading momentum.
        if (
            peak_gain >= FB_PEAK_GAIN
            and gain <= 0
            and mom12 is not None
            and mom12 < 0
            and hold >= FB_HOLD
        ):
            self.close_position(state, gain, "soft")
            return {"action": "sell", "pct": 100}

        # 7. Stale-entry exit: an entry taken on old momentum that fails
        #    to prove itself is cut, with a long brake on re-entry.
        if (
            state.is_stale
            and gain < 0
            and mom12 is not None
            and mom12 < 0
            and hold >= STALE_HOLD
        ):
            self.close_position(state, gain, "stale")
            return {"action": "sell", "pct": 100}

        # 8. Time stop for positions that never proved a gain.
        if hold >= TIME_STOP_HOLD and gain < TIME_STOP_GAIN:
            self.close_position(state, gain, "soft")
            return {"action": "sell", "pct": 100}

        # 9. Portfolio drawdown guard.
        if self.drawdown >= DD_EXIT:
            self.dd_cool_until = step + DD_COOLDOWN
            # Drawdown guard exit also pauses new entries portfolio-wide.
            self.close_position(state, gain, "hard")
            return {"action": "sell", "pct": 100}

        # 10. End-of-window guard.
        if step >= TOTAL_STEPS - END_EXIT_GUARD:
            self.close_position(state, gain, "soft")
            return {"action": "sell", "pct": 100}

        # Pyramiding: add only inside a proven trend.
        if self.try_add(state, gain, peak_gain, giveback, hold):
            return {"action": "buy", "pct": ADD_PCT}
        return {"action": "hold"}

    def try_add(self, state, gain, peak_gain, giveback, hold):
        if state.add_count >= MAX_ADDS:
            return False
        if state.step >= TOTAL_STEPS - ADD_END_GUARD:
            return False
        mom12 = state.mom12
        if mom12 is None or state.vol24 is None:
            return False
        if mom12 <= ADD_MOM12_MIN or mom12 > ADD_MOM12_MAX:
            return False
        if state.vol24 > ADD_VOL_MAX:
            return False
        needed_gain = ADD1_GAIN if state.add_count == 0 else ADD2_GAIN
        if gain <= needed_gain:
            return False
        # Jump gate: no adding into a fresh spike on a young, unproven hold.
        if (
            state.jump12 is not None
            and state.jump12 > ADD_JUMP_MAX
            and hold < ADD_JUMP_HOLD
            and gain < ADD_JUMP_GAIN
        ):
            return False
        # Hi gate: very hot momentum needs a pullback first.
        if mom12 > ADD_HI_MOM12 and giveback > ADD_HI_GIVEBACK:
            return False
        # Second add: only a proven winner that already survived a pullback.
        if state.add_count == 1:
            if mom12 > ADD2_MOM12_MAX:
                return False
            if peak_gain <= ADD2_PEAK_GAIN:
                return False
            if giveback > ADD2_GIVEBACK:
                return False
            if hold < ADD2_HOLD:
                return False
        breadth, avgtrend = self.breadth_and_avgtrend()
        if self.total_exposure() + ADD_PCT > self.cap_effective(breadth, avgtrend):
            return False
        # The reference price blends toward the add price, weighted by
        # allocation, so gain and peak gain track the whole position.
        old_pct = state.pct
        state.ref_close = (
            state.ref_close * old_pct + state.closes[-1] * ADD_PCT
        ) / (old_pct + ADD_PCT)
        state.pct += ADD_PCT
        state.add_count += 1
        state.pending = ("buy", ADD_PCT)
        self.buys_issued += 1
        return True


    # -- entries -----------------------------------------------------------

    def entry_blocked_common(self, state, breadth):
        """Blocks shared by the main and second entry paths."""
        if state.mom12 is None or state.mom48 is None or state.vol24 is None:
            return True
        if state.mom12 > ENTRY_MOM12_MAX:
            return True
        if state.slow2 is not None and state.slow2 <= ENTRY_SLOW2_MIN:
            return True
        if state.trend > EXTENSION_TREND and state.mom48 > EXTENSION_MOM48:
            return True
        # Breadth gate: a lone-trend entry in chop is blocked, but an
        # early entry before slow2 exists is allowed through.
        if breadth < BREADTH_MIN and state.slow2 is not None:
            return True
        # Late-window floor: weak late momentum does not open positions.
        if state.step >= LATE_STEP and state.mom12 <= LATE_MOM12_MIN:
            return True
        return False

    def entry_size(self, state, cap_eff):
        size = SIZE_STRONG if state.trend > STRONG_TREND else SIZE_BASE
        if state.flips is not None and state.flips >= FLIPS_CUT_AT:
            size = FLIPS_SIZE
        if self.loss_streak >= 2:
            size = LOSS_STREAK_SIZE
        size = min(size, cap_eff - self.total_exposure())
        return size

    def main_gates_pass(self, state, breadth, avgtrend):
        """Main-entry gates for one flat asset (before the strongest test)."""
        if not state.ready or state.is_long:
            return False
        if state.step < state.cool_until or state.step < self.dd_cool_until:
            return False
        if state.step >= TOTAL_STEPS - END_ENTRY_GUARD:
            return False
        if self.entry_blocked_common(state, breadth):
            return False
        if state.trend <= 0 or state.mom48 <= ENTRY_MOM48_MIN or state.mom12 <= 0:
            return False
        if state.vol24 > VOL_MAX:
            return False
        if avgtrend <= ENTRY_AVGTREND_MIN:
            return False
        return True

    def decide_flat(self, state):
        step = state.step
        if not state.ready:
            return {"action": "hold"}

        # Force fallback: no fill at all by the force step opens a small
        # one-step position in the calmest asset, at most once ever.
        if (
            not self.force_issued
            and self.buys_issued == 0
            and step >= FORCE_STEP
            and self.calmest_asset() is state
        ):
            self.force_issued = True
            self.open_position(state, FORCE_PCT, is_second=False, is_force=True)
            return {"action": "buy", "pct": FORCE_PCT}

        if step < state.cool_until or step < self.dd_cool_until:
            return {"action": "hold"}
        if step >= TOTAL_STEPS - END_ENTRY_GUARD:
            return {"action": "hold"}

        breadth, avgtrend = self.breadth_and_avgtrend()
        if self.entry_blocked_common(state, breadth):
            return {"action": "hold"}
        cap_eff = self.cap_effective(breadth, avgtrend)
        positions = self.position_count()
        if positions >= MAX_POSITIONS:
            return {"action": "hold"}

        # Main entry: only the strongest asset overall (score = trend +
        # 0.5 * mom48, on the latest closes seen so far) may open or
        # extend the book through the main gates. If the strongest asset
        # is blocked or already long, no main entry happens this step.
        if self.main_gates_pass(state, breadth, avgtrend):
            if self.strongest_asset() is state:
                size = self.entry_size(state, cap_eff)
                if size < SIZE_MIN:
                    return {"action": "hold"}
                self.open_position(state, size, is_second=False)
                return {"action": "buy", "pct": size}

        if positions == 1:
            # Second entry: basket-confirmed strength only, with its own
            # slightly wider volatility allowance.
            if breadth < 3:
                return {"action": "hold"}
            if avgtrend <= SECOND_AVGTREND_MIN:
                return {"action": "hold"}
            if state.trend <= SECOND_TREND_MIN:
                return {"action": "hold"}
            if state.mom12 <= SECOND_MOM12_MIN:
                return {"action": "hold"}
            if state.vol24 > SECOND_VOL_MAX:
                return {"action": "hold"}
            size = self.entry_size(state, cap_eff)
            if size < SIZE_MIN:
                return {"action": "hold"}
            self.open_position(state, size, is_second=True)
            return {"action": "buy", "pct": size}

        return {"action": "hold"}

    # -- dispatch ------------------------------------------------------------

    def decide(self, asset_name, open_price, close_price):
        state = self.assets.get(asset_name)
        if state is None:
            return {"action": "hold"}
        self.apply_pending_fill(state, open_price)
        state.add_close(close_price)
        self.update_drawdown()
        if state.is_long:
            return self.decide_long(state)
        return self.decide_flat(state)


def main():
    trader = Trader()
    out = sys.stdout
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            row = json.loads(line)
            asset = row["asset"]
            open_price = float(row["open"])
            close_price = float(row["close"])
        except (ValueError, KeyError, TypeError):
            out.write(json.dumps({"action": "hold"}) + "\n")
            out.flush()
            continue
        decision = trader.decide(asset, open_price, close_price)
        out.write(json.dumps(decision) + "\n")
        out.flush()


if __name__ == "__main__":
    main()
