#!/usr/bin/env python3
"""BTC Ledger Keeper v9 (V9-F1) — bot trader make.fun.

Strategi tren multi-aset (ETH, SOL, RAY) melawan ledger BTC:
- Sinyal tren lambat 162 langkah + momentum 48/12, breadth 3 aset.
- Entry terkuat 30-35% (22/20% saat flips tinggi atau loss streak),
  add 27% maks 2x dengan gerbang jump/hi dan empat gerbang add-kedua.
- Exit berlapis: hard stop -3%, trailing adaptif (2,5% untuk posisi
  kedua), slow-avg break, slow2 (192) dua lapis, time stop 60,
  drawdown guard 2%, penutupan akhir jendela.
- Forced entry kecil bila belum ada fill menjelang akhir jendela.
Deterministik, stdlib saja, tanpa network/file.
"""

import json
import math
import sys

TOTAL = 288
ASSETS = ("ETH", "SOL", "RAY")


class AssetState:
    __slots__ = (
        "closes", "last_close", "qty", "expo", "is_long", "ref_close",
        "peak_close", "entry_step", "entry_equity", "add_count",
        "cool_until", "is_second_flag", "slow2_streak", "prev_slow2",
        "step", "fill_ref",
    )

    def __init__(self):
        self.closes = []
        self.last_close = None
        self.qty = 0.0
        self.expo = 0
        self.is_long = False
        self.ref_close = 0.0
        self.peak_close = 0.0
        self.entry_step = 0
        self.entry_equity = 1.0
        self.add_count = 0
        self.cool_until = -1
        self.is_second_flag = False
        self.slow2_streak = 0
        self.prev_slow2 = None
        self.step = 0
        self.fill_ref = None  # referensi harga fill terbobot qty (blend)


class Bot:
    def __init__(self):
        self.state = {a: AssetState() for a in ASSETS}
        self.cash = 1.0
        self.fills = 0
        self.equity_peak = 1.0
        self.loss_streak = 0
        self.dd_cool_until = -1
        self.pending = []  # list of (asset, action, spend)
        self.forced_exit_step = None
        self.forced_asset = None

    def equity(self):
        total = self.cash
        for a in ASSETS:
            st = self.state[a]
            if st.last_close is not None:
                total += st.qty * st.last_close
        return total

    def apply_pending(self, asset, open_price):
        st = self.state[asset]
        remaining = []
        for (a, action, spend) in self.pending:
            if a != asset:
                remaining.append((a, action, spend))
                continue
            if action == "buy":
                if st.qty == 0:
                    st.entry_equity = self.equity()
                qty_before = st.qty
                bought = spend * 0.997 / open_price
                if qty_before == 0:
                    st.fill_ref = open_price
                else:
                    st.fill_ref = (qty_before * st.fill_ref
                                   + bought * open_price) / (qty_before + bought)
                st.qty += bought
                self.cash -= spend
                self.fills += 1
            else:  # sell
                self.cash += st.qty * open_price * 0.997
                st.qty = 0.0
                st.expo = 0
                self.fills += 1
                if self.equity() < st.entry_equity:
                    self.loss_streak += 1
                else:
                    self.loss_streak = 0
        self.pending = remaining


def features(st):
    """Return feature dict, or None bila len(closes) < 162."""
    closes = st.closes
    n = len(closes)
    if n < 162:
        return None
    price = closes[-1]
    slow_avg = sum(closes[-162:]) / 162
    trend = price / slow_avg - 1
    mom48 = price / closes[-49] - 1
    mom12 = price / closes[-13] - 1
    rets = [math.log(closes[i] / closes[i - 1])
            for i in range(max(1, n - 24), n)]
    if len(rets) >= 8:
        mean = sum(rets) / len(rets)
        vol24 = math.sqrt(sum((r - mean) ** 2 for r in rets) / len(rets))
    else:
        vol24 = 0.0
    jump12 = max((abs(r) for r in rets[-12:]), default=0.0)
    flips = 0
    if n >= 60:
        signs = [1 if closes[i] > closes[i - 12] else -1
                 for i in range(n - 48, n - 12)]
        flips = sum(1 for i in range(1, len(signs))
                    if signs[i] != signs[i - 1])
    if n >= 192:
        slow2_trend = price / (sum(closes[-192:]) / 192) - 1
    else:
        slow2_trend = None
    return {
        "price": price, "slow_avg": slow_avg, "trend": trend,
        "mom48": mom48, "mom12": mom12, "vol24": vol24,
        "jump12": jump12, "flips": flips, "slow2_trend": slow2_trend,
    }



class Bot(Bot):
    """Bot dengan logika keputusan (method decide)."""

    def decide(self, asset, open_price, close_price):
        st = self.state[asset]
        step = st.step
        st.step += 1

        # 1. Fill pending aset ini di open, lalu catat close.
        self.apply_pending(asset, open_price)
        st.last_close = close_price
        st.closes.append(close_price)

        eq = self.equity()
        if eq > self.equity_peak:
            self.equity_peak = eq
        drawdown = 1 - eq / self.equity_peak

        # 2. Forced exit.
        if (self.forced_exit_step is not None and step >= self.forced_exit_step
                and st.is_long and asset == self.forced_asset):
            st.is_long = False
            self.forced_exit_step = None
            st.cool_until = step + 12
            self.pending.append((asset, "sell", 0.0))
            return {"action": "sell", "pct": 100}

        feat = {a: features(self.state[a]) for a in ASSETS}
        ready = [a for a in ASSETS if feat[a] is not None]
        breadth = sum(1 for a in ready
                      if feat[a]["trend"] > 0 and feat[a]["mom48"] > 0)
        if ready:
            avgtrend_ready = sum(feat[a]["trend"] for a in ready) / len(ready)
            strongest = max(ready,
                            key=lambda a: feat[a]["trend"]
                            + 0.5 * feat[a]["mom48"])
        else:
            avgtrend_ready = None
            strongest = None
        if breadth >= 3 and avgtrend_ready is not None and avgtrend_ready > 0.02:
            eff_cap = 100
        else:
            eff_cap = 45
        total_expo = sum(self.state[a].expo for a in ASSETS)
        n_long = sum(1 for a in ASSETS if self.state[a].is_long)

        f = feat[asset]

        # 3. Posisi terbuka: exit berlapis, lalu add.
        if st.is_long:
            if close_price > st.peak_close:
                st.peak_close = close_price
            gain = close_price / st.ref_close - 1
            giveback = close_price / st.peak_close - 1
            peak_gain = st.peak_close / st.ref_close - 1

            prev_s2 = st.prev_slow2
            s2 = f["slow2_trend"] if f is not None else None
            if s2 is not None and s2 < -0.0045:
                st.slow2_streak += 1
            else:
                st.slow2_streak = 0
            st.prev_slow2 = s2

            # Trailing memakai gain terhadap fill_ref (harga fill terbobot
            # qty): arm dan pemilihan trail ketat mengikuti gain ekonomi
            # posisi, sedangkan gain lain tetap terhadap ref_close.
            if st.fill_ref is not None:
                trail_gain = close_price / st.fill_ref - 1
            else:
                trail_gain = None
            if st.is_second_flag:
                trail_eff = 0.025
            elif trail_gain is not None and trail_gain > 0.05:
                trail_eff = 0.012
            else:
                trail_eff = 0.018

            exit_kind = None  # "hard" | "soft" | "slow2b"
            if gain <= -0.03:
                exit_kind = "hard"
            elif trail_gain is not None and trail_gain > 0.015 \
                    and giveback <= -trail_eff:
                exit_kind = "soft"
            elif f is not None and close_price < f["slow_avg"] * (1 - 0.01):
                exit_kind = "soft"
            elif (f is not None and s2 is not None and s2 < -0.0045
                    and (st.slow2_streak >= 2 or f["mom12"] < -0.012
                         or (prev_s2 is not None and prev_s2 < -0.0045))):
                exit_kind = "hard"
            elif (f is not None and s2 is not None and s2 < -0.003
                    and f["mom12"] < -0.009 and gain < 0.0
                    and prev_s2 is not None and prev_s2 < 0.0):
                exit_kind = "slow2b"
            elif step - st.entry_step >= 60 and gain < 0.01:
                exit_kind = "soft"
            elif drawdown >= 0.02:
                exit_kind = "hard"
            elif step >= TOTAL - 12:
                exit_kind = "soft"

            if exit_kind is not None:
                st.is_long = False
                st.is_second_flag = False
                st.add_count = 0
                if exit_kind == "slow2b":
                    st.cool_until = step + 36
                elif exit_kind == "hard":
                    st.cool_until = step + (24 if self.loss_streak >= 2 else 12)
                else:
                    st.cool_until = step + 4
                if drawdown >= 0.02:
                    self.dd_cool_until = step + 24
                self.pending.append((asset, "sell", 0.0))
                return {"action": "sell", "pct": 100}

            # Add (butuh fitur siap).
            if f is not None:
                add_profit = 0.016 if st.add_count == 0 else 0.04
                ok = (
                    st.add_count < 2
                    and gain > add_profit
                    and f["mom12"] > 0.005
                    and f["mom12"] <= 0.045
                    and f["vol24"] <= 0.01
                    and total_expo + 27 <= eff_cap
                    and step < TOTAL - 24
                )
                if ok and f["jump12"] > 0.014 and step - st.entry_step < 12 \
                        and gain < 0.02:
                    ok = False
                if ok and f["mom12"] > 0.04 and giveback > -0.004:
                    ok = False
                if ok and st.add_count >= 1:
                    ok = (
                        f["mom12"] <= 0.01
                        and peak_gain > 0.05
                        and giveback <= -0.008
                        and step - st.entry_step >= 76
                    )
                if ok:
                    st.add_count += 1
                    st.expo += 27
                    self.pending.append((asset, "buy", eq * 27 / 100))
                    return {"action": "buy", "pct": 27}
            return {"action": "hold"}

        # 4. Flat: forced entry bila belum ada fill.
        if self.fills == 0 and 200 <= step < TOTAL - 13:
            if ready:
                force_asset = min(ready, key=lambda a: feat[a]["vol24"])
            else:
                force_asset = "SOL"
            if asset == force_asset:
                st.is_long = True
                st.is_second_flag = False
                st.expo = 20
                st.entry_step = step
                st.ref_close = close_price
                st.peak_close = close_price
                st.add_count = 0
                self.forced_asset = asset
                self.forced_exit_step = step + 1
                self.pending.append((asset, "buy", eq * 0.20))
                return {"action": "buy", "pct": 20}

        # 5. Entry normal.
        if (step < TOTAL - 16 and step >= st.cool_until
                and step >= self.dd_cool_until and f is not None):
            is_second = (asset != strongest and n_long >= 1 and breadth >= 3)
            strongest_ok = (asset == strongest or is_second)
            if is_second and (len(ready) < 3 or avgtrend_ready is None
                              or avgtrend_ready <= 0.03):
                strongest_ok = False
            trend_min = 0.02 if is_second else 0.0
            m12_min = 0.005 if is_second else 0.0
            signal = (
                strongest_ok
                and f["trend"] > trend_min
                and f["mom48"] > 0.004
                and f["mom12"] > m12_min
                and total_expo < eff_cap
                and n_long < 2
            )
            if signal and (f["vol24"] > 0.005 or f["mom12"] > 0.02):
                signal = False
            if signal and f["slow2_trend"] is not None \
                    and f["slow2_trend"] <= -0.002:
                signal = False
            if signal and f["trend"] > 0.04 and f["mom48"] > 0.05:
                signal = False
            if signal and not is_second and (
                    len(ready) < 3 or avgtrend_ready is None
                    or avgtrend_ready <= -0.005):
                signal = False
            if signal:
                size = 35 if f["trend"] > 0.02 else 30
                if f["flips"] >= 4 or self.loss_streak >= 2:
                    size = 22 if f["flips"] >= 4 else 20
                if self.loss_streak >= 2:
                    size = min(size, 20)
                size = min(size, eff_cap - total_expo)
                if size >= 20:
                    st.is_long = True
                    st.is_second_flag = is_second
                    st.ref_close = close_price
                    st.peak_close = close_price
                    st.entry_step = step
                    st.expo = size
                    st.add_count = 0
                    self.pending.append((asset, "buy", eq * size / 100))
                    return {"action": "buy", "pct": size}

        return {"action": "hold"}


def main():
    bot = Bot()
    out = sys.stdout
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        row = json.loads(line)
        asset = row["asset"]
        open_price = int(row["open"]) / 10 ** 12
        close_price = int(row["close"]) / 10 ** 12
        decision = bot.decide(asset, open_price, close_price)
        out.write(json.dumps(decision, separators=(",", ":")) + "\n")
        out.flush()


if __name__ == "__main__":
    main()
