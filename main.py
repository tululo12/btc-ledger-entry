#!/usr/bin/env python3
"""BTC Ledger Keeper v3 — slow-trend, drawdown-first trader.

Trades ETH, SOL and RAY against BTC on 15-minute candles. The score is
final BTC multiplied by one minus the worst equity drawdown, so the bot
protects the equity curve first and chases upside second: it only buys
the single strongest asset after a slow 132-step trend confirms, sizes
small, exits fast on stop / trailing / trend-band / drawdown rules, and
pyramids once only when momentum is strong but not stretched.

Protocol: one JSON candle line in, exactly one JSON decision line out.
"""

import json
import math
import statistics
import sys

ASSETS = ("ETH", "SOL", "RAY")
TOTAL_STEPS = 288
PRICE_SCALE = 1_000_000_000_000.0
FEE_KEEP = 0.997

# --- strategy parameters (v3 FINAL-B) ---
TREND_WINDOW = 132          # slow SMA window for the trend filter
EXPOSURE_CAP = 45           # max total exposure, percent of equity
SIZE_BASE = 30              # default entry size, percent of equity
SIZE_STRONG = 35            # entry size when the trend is strong
STRONG_TREND = 0.02         # trend above this counts as strong
CHOP_SIZE = 20              # reduced size in choppy / losing conditions
CHOP_FLIPS = 4              # momentum sign flips that mark chop
STOP_LOSS = 0.03            # hard stop, fraction below entry reference
TRAIL_GIVEBACK = 0.025      # trailing exit give-back from peak price
TRAIL_ARM = 0.015           # gain needed before the trail arms
TREND_BAND = 0.01           # exit when close falls this far under the SMA
TIME_STOP = 160             # max holding time in steps
DD_EXIT = 0.02              # equity drawdown that forces an exit
DD_COOLDOWN = 24            # entry pause after a drawdown exit
COOLDOWN = 12               # entry pause after a hard exit
PROFIT_COOLDOWN = 4         # entry pause after a soft exit
ADD_PCT = 25                # one-time pyramid size
ADD_MIN_GAIN = 0.02         # gain needed before pyramiding
ADD_MIN_MOM12 = 0.005       # momentum needed before pyramiding
ADD_MAX_MOM12 = 0.04        # block the pyramid when momentum is stretched
ADD_MAX_VOL24 = 0.01        # block the pyramid when volatility is extreme
ADD_END_GUARD = 24          # no pyramid this close to the end
ENTRY_MIN_MOM48 = 0.005     # 48-step momentum needed to enter
ENTRY_MIN_MOM12 = -0.003    # 12-step momentum floor to enter
ENTRY_MAX_MOM12 = 0.02      # block entries chasing a 12-step spike
ENTRY_MAX_VOL24 = 0.005     # block entries in high volatility
MAX_POSITIONS = 3
END_ENTRY_GUARD = 16        # no new entries this close to the end
END_EXIT_GUARD = 12         # force exits this close to the end
FORCE_STEP = 180            # eligibility trade deadline step
FORCE_SIZE = 20
FORCE_HOLD = 1


def compute_features(history):
    """Trend/momentum/volatility snapshot for one asset, or None.

    Features become ready once the slow window is full. ``history`` is
    the list of closes seen so far, oldest first, current close last.
    """
    if len(history) < TREND_WINDOW:
        return None
    price = history[-1]
    slow_avg = sum(history[-TREND_WINDOW:]) / TREND_WINDOW
    trend = price / slow_avg - 1.0
    mom48 = price / history[-49] - 1.0 if len(history) > 48 else 0.0
    mom12 = price / history[-13] - 1.0 if len(history) > 12 else 0.0
    flips = 0
    if len(history) >= 60:
        prev_sign = None
        for i in range(len(history) - 48, len(history) - 12):
            sign = 1 if history[i] > history[i - 12] else -1
            if prev_sign is not None and sign != prev_sign:
                flips += 1
            prev_sign = sign
    rets = []
    for i in range(max(1, len(history) - 24), len(history)):
        if history[i - 1] > 0:
            rets.append(math.log(history[i] / history[i - 1]))
    vol24 = statistics.pstdev(rets) if len(rets) >= 8 else 0.0
    return {
        "trend": trend,
        "mom48": mom48,
        "mom12": mom12,
        "slow_avg": slow_avg,
        "flips": flips,
        "vol24": vol24,
    }


class LedgerBot:
    """Stateful strategy: mirrors fills internally, decides per candle."""

    def __init__(self):
        self.closes = {a: [] for a in ASSETS}
        self.last_close = {}
        self.cash = 1.0
        self.qty = {a: 0.0 for a in ASSETS}
        self.expo = {a: 0 for a in ASSETS}
        self.is_long = {a: False for a in ASSETS}
        self.ref_price = {}
        self.peak_price = {}
        self.entry_step = {}
        self.entry_equity = {}
        self.add_count = {a: 0 for a in ASSETS}
        self.cool_until = {a: -1 for a in ASSETS}
        self.dd_cool_until = -1
        self.pending = []
        self.fills = 0
        self.equity_peak = 1.0
        self.loss_streak = 0
        self.forced_exit_step = None
        self.forced_asset = "SOL"

    def equity(self):
        total = self.cash
        for a in ASSETS:
            if a in self.last_close:
                total += self.qty[a] * self.last_close[a]
        return total

    def apply_fills(self, asset, open_price, step):
        """Settle queued orders for ``asset`` at this candle's open."""
        still_open = []
        for pend_asset, action, spend in self.pending:
            if pend_asset != asset:
                still_open.append((pend_asset, action, spend))
                continue
            if action == "buy":
                bought = spend * FEE_KEEP / open_price
                held = self.qty[asset]
                if held > 0:
                    self.ref_price[asset] = (
                        self.ref_price[asset] * held + open_price * bought
                    ) / (held + bought)
                else:
                    self.ref_price[asset] = open_price
                    self.peak_price[asset] = open_price
                    self.entry_step[asset] = step
                    self.entry_equity[asset] = self.equity()
                self.qty[asset] += bought
                self.cash -= spend
                self.fills += 1
            else:
                self.cash += self.qty[asset] * open_price * FEE_KEEP
                self.qty[asset] = 0.0
                self.expo[asset] = 0
                self.fills += 1
                if self.equity() < self.entry_equity.get(asset, 0.0):
                    self.loss_streak += 1
                else:
                    self.loss_streak = 0
        self.pending = still_open

    def features(self, asset):
        return compute_features(self.closes[asset])

    def strongest_asset(self):
        best = None
        best_score = None
        for a in ASSETS:
            f = self.features(a)
            if f is None:
                continue
            score = f["trend"] + f["mom48"]
            if best_score is None or score > best_score:
                best_score = score
                best = a
        return best

    def breadth(self):
        n = 0
        for a in ASSETS:
            f = self.features(a)
            if f is not None and f["trend"] > 0 and f["mom48"] > 0:
                n += 1
        return n

    def force_asset(self):
        """Calmest feature-ready asset (lowest 24-step volatility)."""
        best = None
        best_vol = None
        for a in ASSETS:
            f = self.features(a)
            if f is None:
                continue
            if best_vol is None or f["vol24"] < best_vol:
                best_vol = f["vol24"]
                best = a
        return best or "SOL"

    def _exit_position(self, asset, step, hard, drawdown):
        self.is_long[asset] = False
        self.add_count[asset] = 0
        wait = COOLDOWN * 2 if self.loss_streak >= 2 else COOLDOWN
        self.cool_until[asset] = step + (wait if hard else PROFIT_COOLDOWN)
        if drawdown >= DD_EXIT:
            self.dd_cool_until = step + DD_COOLDOWN
        self.pending.append((asset, "sell", 0.0))
        return ("sell", 100)

    def _manage_long(self, asset, close_price, step, eq, drawdown):
        """Exit / pyramid logic for an open position."""
        if close_price > self.peak_price[asset]:
            self.peak_price[asset] = close_price
        gain = close_price / self.ref_price[asset] - 1.0
        giveback = close_price / self.peak_price[asset] - 1.0
        f = self.features(asset)
        leave = False
        hard = False
        if gain <= -STOP_LOSS:
            leave, hard = True, True
        elif gain > TRAIL_ARM and giveback <= -TRAIL_GIVEBACK:
            leave = True
        elif f is not None and close_price < f["slow_avg"] * (1.0 - TREND_BAND):
            leave = True
        elif step - self.entry_step[asset] >= TIME_STOP:
            leave = True
        elif drawdown >= DD_EXIT:
            leave, hard = True, True
        elif step >= TOTAL_STEPS - END_EXIT_GUARD:
            leave = True
        if leave:
            return self._exit_position(asset, step, hard, drawdown)
        total_expo = sum(self.expo.values())
        add_ok = True
        if f is not None and f["mom12"] > ADD_MAX_MOM12:
            add_ok = False
        if f is not None and f["vol24"] > ADD_MAX_VOL24:
            add_ok = False
        if (
            add_ok
            and self.add_count[asset] < 1
            and gain > ADD_MIN_GAIN
            and f is not None
            and f["mom12"] > ADD_MIN_MOM12
            and total_expo + ADD_PCT <= EXPOSURE_CAP
            and step < TOTAL_STEPS - ADD_END_GUARD
        ):
            self.add_count[asset] += 1
            self.expo[asset] += ADD_PCT
            self.pending.append((asset, "buy", eq * ADD_PCT / 100.0))
            return ("buy", ADD_PCT)
        return None

    def _force_trade(self, asset, close_price, step, eq, force_step_eff):
        """Eligibility trade: one small round trip if nothing filled yet."""
        if self.fills != 0 or step < force_step_eff:
            return None
        if step >= TOTAL_STEPS - END_EXIT_GUARD - 1:
            return None
        if asset != self.force_asset():
            return None
        self.is_long[asset] = True
        self.ref_price[asset] = close_price
        self.peak_price[asset] = close_price
        self.entry_step[asset] = step
        self.expo[asset] = FORCE_SIZE
        self.forced_asset = asset
        self.pending.append((asset, "buy", eq * FORCE_SIZE / 100.0))
        self.forced_exit_step = step + FORCE_HOLD
        return ("buy", FORCE_SIZE)

    def decide(self, asset, candle, step):
        open_price = float(candle["open"]) / PRICE_SCALE
        close_price = float(candle["close"]) / PRICE_SCALE
        self.apply_fills(asset, open_price, step)
        self.last_close[asset] = close_price
        self.closes[asset].append(close_price)
        eq = self.equity()
        if eq > self.equity_peak:
            self.equity_peak = eq
        drawdown = 1.0 - eq / self.equity_peak if self.equity_peak > 0 else 0.0

        if (
            self.forced_exit_step is not None
            and step >= self.forced_exit_step
            and self.is_long[asset]
            and asset == self.forced_asset
        ):
            self.is_long[asset] = False
            self.forced_exit_step = None
            self.pending.append((asset, "sell", 0.0))
            return ("sell", 100)

        if self.is_long[asset]:
            return self._manage_long(asset, close_price, step, eq, drawdown)

        early_force_step = min(FORCE_STEP, max(48, TOTAL_STEPS - 24))
        forced = self._force_trade(asset, close_price, step, eq, early_force_step)
        if forced is not None:
            return forced

        if step >= TOTAL_STEPS - END_ENTRY_GUARD:
            return None
        if step < self.cool_until[asset] or step < self.dd_cool_until:
            return None
        f = self.features(asset)
        if f is None:
            return None
        total_expo = sum(self.expo.values())
        n_long = sum(1 for x in ASSETS if self.is_long[x])
        signal = (
            asset == self.strongest_asset()
            and f["trend"] > 0.0
            and f["mom48"] > ENTRY_MIN_MOM48
            and f["mom12"] > ENTRY_MIN_MOM12
            and total_expo < EXPOSURE_CAP
            and n_long < MAX_POSITIONS
            and self.breadth() >= 1
        )
        if f["vol24"] > ENTRY_MAX_VOL24:
            signal = False
        if f["mom12"] > ENTRY_MAX_MOM12:
            signal = False
        if signal:
            size = SIZE_STRONG if f["trend"] > STRONG_TREND else SIZE_BASE
            if f["flips"] >= CHOP_FLIPS or self.loss_streak >= 2:
                size = CHOP_SIZE
            size = min(size, EXPOSURE_CAP - total_expo)
            if size < 20:
                return None
            self.is_long[asset] = True
            self.ref_price[asset] = close_price
            self.peak_price[asset] = close_price
            self.entry_step[asset] = step
            self.expo[asset] = size
            self.add_count[asset] = 0
            self.pending.append((asset, "buy", eq * size / 100.0))
            return ("buy", int(size))

        late_force_step = min(FORCE_STEP, max(TREND_WINDOW, TOTAL_STEPS - 24))
        return self._force_trade(asset, close_price, step, eq, late_force_step)


def main():
    bot = LedgerBot()
    step = 0
    seen_this_step = set()
    out = sys.stdout
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            candle = json.loads(line)
            asset = candle["asset"]
        except Exception:
            out.write('{"action":"hold"}\n')
            out.flush()
            continue
        if asset in seen_this_step:
            step += 1
            seen_this_step = set()
        seen_this_step.add(asset)
        decision = None
        if asset in ASSETS:
            try:
                decision = bot.decide(asset, candle, step)
            except Exception:
                decision = None
        if decision is None:
            out.write('{"action":"hold"}\n')
        else:
            action, pct = decision
            out.write(json.dumps({"action": action, "pct": int(pct)}) + "\n")
        out.flush()


if __name__ == "__main__":
    main()
