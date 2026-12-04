import sys
import json
import math
import statistics

# Robustness-tuned trend bot for btc-ledger/v1.
# Score = final BTC * (1 - worst drawdown), so drawdown control comes
# first: small positions in the single strongest confirmed uptrend,
# no entries while short-term volatility is elevated, a hard stop,
# a trailing exit that locks gains into BTC, and BTC cash as hedge.

ASSETS = ("ETH", "SOL", "RAY")
SCALE = 1_000_000_000_000
FEE_KEEP = 0.997

SLOW = 72
SIZE_BASE = 20
SIZE_STRONG = 35
STRONG_TREND = 0.02
EXPO_CAP = 45
VOL_MAX = 0.005
STOP = 0.03
TRAIL = 0.025
TRAIL_ARM = 0.015
TREND_BAND = 0.01
COOLDOWN = 12
TIME_STOP = 160
DD_EXIT = 0.025
DD_COOLDOWN = 24
ADD_PROFIT = 0.02
ADD_MOM = 0.005
ENTRY_M48 = 0.005
ENTRY_M12_FLOOR = -0.003
FORCE_STEP = 180
END_ENTRY_GUARD = 16
END_EXIT_GUARD = 8
ADD_GUARD = 24


class Bot:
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
        self.added = {a: False for a in ASSETS}
        self.cool_until = {a: -1 for a in ASSETS}
        self.dd_cool_until = -1
        self.pending = []
        self.fills = 0
        self.equity_peak = 1.0
        self.loss_streak = 0
        self.forced_exit_step = None
        self.forced_asset = None

    def equity(self):
        total = self.cash
        for a in ASSETS:
            if a in self.last_close:
                total += self.qty[a] * self.last_close[a]
        return total

    def apply_fills(self, asset, open_price, step):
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
        hist = self.closes[asset]
        if len(hist) < SLOW:
            return None
        price = hist[-1]
        slow_avg = sum(hist[-SLOW:]) / SLOW
        trend = price / slow_avg - 1.0
        mom48 = price / hist[-49] - 1.0 if len(hist) > 48 else 0.0
        mom12 = price / hist[-13] - 1.0 if len(hist) > 12 else 0.0
        flips = 0
        if len(hist) >= 60:
            prev_sign = None
            for i in range(len(hist) - 48, len(hist) - 12):
                sign = 1 if hist[i] > hist[i - 12] else -1
                if prev_sign is not None and sign != prev_sign:
                    flips += 1
                prev_sign = sign
        rets = []
        for i in range(max(1, len(hist) - 24), len(hist)):
            if hist[i - 1] > 0:
                rets.append(math.log(hist[i] / hist[i - 1]))
        vol24 = statistics.pstdev(rets) if len(rets) >= 8 else 0.0
        return trend, mom48, mom12, slow_avg, flips, vol24

    def strongest_asset(self):
        best = None
        best_score = None
        for a in ASSETS:
            f = self.features(a)
            if f is None:
                continue
            score = f[0] + f[1]
            if best_score is None or score > best_score:
                best_score = score
                best = a
        return best

    def force_asset(self):
        best = None
        best_mom12 = None
        for a in ASSETS:
            f = self.features(a)
            if f is None:
                continue
            if best_mom12 is None or f[2] > best_mom12:
                best_mom12 = f[2]
                best = a
        return best or "SOL"

    def decide(self, asset, open_price, close_price, step, total_steps):
        self.apply_fills(asset, open_price, step)
        self.last_close[asset] = close_price
        self.closes[asset].append(close_price)
        eq = self.equity()
        if eq > self.equity_peak:
            self.equity_peak = eq
        drawdown = 1.0 - eq / self.equity_peak if self.equity_peak > 0 else 0.0

        if (
            self.forced_exit_step is not None
            and asset == self.forced_asset
            and step >= self.forced_exit_step
            and self.is_long[asset]
        ):
            self.is_long[asset] = False
            self.forced_exit_step = None
            self.forced_asset = None
            self.pending.append((asset, "sell", 0.0))
            return {"action": "sell", "pct": 100}

        if self.is_long[asset]:
            if close_price > self.peak_price[asset]:
                self.peak_price[asset] = close_price
            gain = close_price / self.ref_price[asset] - 1.0
            giveback = close_price / self.peak_price[asset] - 1.0
            f = self.features(asset)
            leave = False
            hard = False
            if gain <= -STOP:
                leave, hard = True, True
            elif gain > TRAIL_ARM and giveback <= -TRAIL:
                leave = True
            elif f is not None and close_price < f[3] * (1.0 - TREND_BAND):
                leave = True
            elif step - self.entry_step[asset] >= TIME_STOP:
                leave = True
            elif drawdown >= DD_EXIT:
                leave, hard = True, True
            elif step >= total_steps - END_EXIT_GUARD:
                leave = True
            if leave:
                self.is_long[asset] = False
                self.added[asset] = False
                wait = COOLDOWN * 2 if self.loss_streak >= 2 else COOLDOWN
                self.cool_until[asset] = step + (wait if hard else 4)
                if drawdown >= DD_EXIT:
                    self.dd_cool_until = step + DD_COOLDOWN
                self.pending.append((asset, "sell", 0.0))
                return {"action": "sell", "pct": 100}
            total_expo = sum(self.expo.values())
            if (
                not self.added[asset]
                and gain > ADD_PROFIT
                and f is not None
                and f[2] > ADD_MOM
                and total_expo + 20 <= EXPO_CAP
                and step < total_steps - ADD_GUARD
            ):
                self.added[asset] = True
                self.expo[asset] += 20
                self.pending.append((asset, "buy", eq * 0.20))
                return {"action": "buy", "pct": 20}
            return {"action": "hold"}

        force_step = min(FORCE_STEP, max(48, total_steps - 24))
        if (
            self.fills == 0
            and step >= force_step
            and step < total_steps - END_EXIT_GUARD - 1
            and asset == self.force_asset()
        ):
            self.is_long[asset] = True
            self.ref_price[asset] = close_price
            self.peak_price[asset] = close_price
            self.entry_step[asset] = step
            self.expo[asset] = 20
            self.forced_asset = asset
            self.pending.append((asset, "buy", eq * 0.20))
            self.forced_exit_step = step + 1
            return {"action": "buy", "pct": 20}

        if step >= total_steps - END_ENTRY_GUARD:
            return {"action": "hold"}
        if step < self.cool_until[asset] or step < self.dd_cool_until:
            return {"action": "hold"}
        f = self.features(asset)
        if f is None:
            return {"action": "hold"}
        trend, mom48, mom12, _slow_avg, flips, vol24 = f
        total_expo = sum(self.expo.values())
        if (
            asset == self.strongest_asset()
            and trend > 0
            and mom48 > ENTRY_M48
            and mom12 > ENTRY_M12_FLOOR
            and vol24 <= VOL_MAX
            and total_expo < EXPO_CAP
        ):
            size = SIZE_STRONG if trend > STRONG_TREND else SIZE_BASE
            if flips >= 4 or self.loss_streak >= 2:
                size = 20
            size = min(size, EXPO_CAP - total_expo)
            if size < 20:
                return {"action": "hold"}
            self.is_long[asset] = True
            self.ref_price[asset] = close_price
            self.peak_price[asset] = close_price
            self.entry_step[asset] = step
            self.expo[asset] = size
            self.pending.append((asset, "buy", eq * size / 100.0))
            return {"action": "buy", "pct": size}
        return {"action": "hold"}


def main():
    bot = Bot()
    out = sys.stdout
    step_by_time = {}
    total_steps = 288
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
            asset = msg["asset"]
            t = int(msg["t"])
            open_price = int(msg["open"]) / SCALE
            close_price = int(msg["close"]) / SCALE
        except Exception:
            out.write('{"action":"hold"}\n')
            out.flush()
            continue
        if t not in step_by_time:
            step_by_time[t] = len(step_by_time)
        step = step_by_time[t]
        if asset not in ASSETS:
            out.write('{"action":"hold"}\n')
            out.flush()
            continue
        decision = bot.decide(asset, open_price, close_price, step, total_steps)
        out.write(json.dumps(decision) + "\n")
        out.flush()


if __name__ == "__main__":
    main()
