import sys
import json
import math

TOTAL = 288
ASSETS = ["ETH", "SOL", "RAY"]

class AssetState:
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
        self.step = -1

states = {a: AssetState() for a in ASSETS}
cash = 1.0
fills = 0
equity_peak = 1.0
loss_streak = 0
dd_cool_until = -1
pending = []  # list of (asset, action, spend)
forced_exit_step = None
forced_asset = None

def equity():
    total = cash
    for a in ASSETS:
        st = states[a]
        if st.last_close is not None:
            total += st.qty * st.last_close
    return total

def total_expo():
    return sum(states[a].expo for a in ASSETS)

def n_long():
    return sum(1 for a in ASSETS if states[a].is_long)

def apply_fill(asset, open_price):
    global cash, fills, loss_streak
    st = states[asset]
    remaining = []
    for (a, action, spend) in pending:
        if a != asset:
            remaining.append((a, action, spend))
            continue
        if action == "buy":
            bought = spend * 0.997 / open_price
            if st.qty == 0:
                st.entry_equity = equity()
                st.ref_close = open_price
            else:
                st.ref_close = (st.qty * st.ref_close + bought * open_price) / (st.qty + bought)
            st.qty += bought
            cash -= spend
            fills += 1
        elif action == "sell":
            cash += st.qty * open_price * 0.997
            st.qty = 0.0
            st.expo = 0
            fills += 1
            if equity() < st.entry_equity:
                loss_streak += 1
            else:
                loss_streak = 0
    pending[:] = remaining

def features(st):
    closes = st.closes
    if len(closes) < 162:
        return None
    price = closes[-1]
    slow_avg = sum(closes[-162:]) / 162
    trend = price / slow_avg - 1
    mom48 = price / closes[-49] - 1
    mom12 = price / closes[-13] - 1
    rets = []
    for i in range(max(1, len(closes) - 24), len(closes)):
        rets.append(math.log(closes[i] / closes[i - 1]))
    if len(rets) < 8:
        vol24 = 0.0
    else:
        mean = sum(rets) / len(rets)
        var = sum((r - mean) ** 2 for r in rets) / len(rets)
        vol24 = math.sqrt(var)
    flips = 0
    if len(closes) >= 60:
        signs = []
        for i in range(len(closes) - 48, len(closes) - 12):
            signs.append(1 if closes[i] > closes[i - 12] else -1)
        for j in range(1, len(signs)):
            if signs[j] != signs[j - 1]:
                flips += 1
    if len(closes) >= 192:
        slow2_trend = price / (sum(closes[-192:]) / 192) - 1
    else:
        slow2_trend = None
    return {
        "price": price, "slow_avg": slow_avg, "trend": trend,
        "mom48": mom48, "mom12": mom12, "vol24": vol24,
        "flips": flips, "slow2_trend": slow2_trend,
    }

def market_context():
    ready = {}
    for a in ASSETS:
        f = features(states[a])
        if f is not None:
            ready[a] = f
    breadth = sum(1 for f in ready.values() if f["trend"] > 0 and f["mom48"] > 0)
    if ready:
        avgtrend_ready = sum(f["trend"] for f in ready.values()) / len(ready)
    else:
        avgtrend_ready = None
    strongest = None
    best = None
    for a in ASSETS:
        if a in ready:
            score = ready[a]["trend"] + 0.5 * ready[a]["mom48"]
            if best is None or score > best:
                best = score
                strongest = a
    if breadth >= 3 and avgtrend_ready is not None and avgtrend_ready > 0.02:
        eff_cap = 99
    else:
        eff_cap = 45
    return ready, breadth, avgtrend_ready, strongest, eff_cap

def force_asset_choice(ready):
    chosen = None
    best_vol = None
    for a in ASSETS:
        if a in ready:
            v = ready[a]["vol24"]
            if best_vol is None or v < best_vol:
                best_vol = v
                chosen = a
    if chosen is None:
        return "SOL"
    return chosen

def decide(asset, close):
    global equity_peak, dd_cool_until, forced_exit_step, forced_asset
    st = states[asset]
    step = st.step
    eq = equity()
    if eq > equity_peak:
        equity_peak = eq
    drawdown = 1 - eq / equity_peak

    if forced_exit_step is not None and step >= forced_exit_step and st.is_long and asset == forced_asset:
        st.is_long = False
        forced_exit_step = None
        pending.append((asset, "sell", 0))
        return {"action": "sell", "pct": 100}

    ready, breadth, avgtrend_ready, strongest, eff_cap = market_context()
    f = ready.get(asset)

    if st.is_long:
        if close > st.peak_close:
            st.peak_close = close
        gain = close / st.ref_close - 1
        giveback = close / st.peak_close - 1
        peak_gain = st.peak_close / st.ref_close - 1
        if st.is_second_flag:
            trail_eff = 0.025
        elif gain > 0.05:
            trail_eff = 0.012
        else:
            trail_eff = 0.018
        exit_kind = None
        if gain <= -0.03:
            exit_kind = "hard"
        elif gain > 0.015 and giveback <= -trail_eff:
            exit_kind = "soft"
        elif f is not None and close < f["slow_avg"] * (1 - 0.01):
            exit_kind = "soft"
        elif f is not None and f["slow2_trend"] is not None and f["slow2_trend"] < -0.005:
            exit_kind = "hard"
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
            if exit_kind == "hard" and loss_streak >= 2:
                st.cool_until = step + 24
            elif exit_kind == "hard":
                st.cool_until = step + 12
            else:
                st.cool_until = step + 4
            if drawdown >= 0.02:
                dd_cool_until = step + 24
            pending.append((asset, "sell", 0))
            return {"action": "sell", "pct": 100}
        # add evaluation
        if f is not None:
            add_profit = 0.016 if st.add_count == 0 else 0.04
            ok = (
                st.add_count < 2
                and gain > add_profit
                and f["mom12"] > 0.005
                and f["mom12"] <= 0.04
                and f["vol24"] <= 0.01
                and total_expo() + 25 <= eff_cap
                and step < TOTAL - 24
            )
            if ok and st.add_count >= 1:
                ok = (
                    f["mom12"] <= 0.01
                    and peak_gain > 0.05
                    and giveback <= -0.008
                    and step - st.entry_step >= 76
                )
            if ok:
                st.add_count += 1
                st.expo += 25
                pending.append((asset, "buy", eq * 25 / 100))
                return {"action": "buy", "pct": 25}
        return {"action": "hold"}

    # flat
    fa = force_asset_choice(ready)
    if fills == 0 and step >= 200 and step < TOTAL - 13 and asset == fa:
        st.is_long = True
        st.is_second_flag = False
        st.expo = 20
        st.entry_step = step
        st.ref_close = close
        st.peak_close = close
        st.add_count = 0
        forced_asset = asset
        forced_exit_step = step + 1
        pending.append((asset, "buy", eq * 0.20))
        return {"action": "buy", "pct": 20}

    if step < TOTAL - 16 and step >= st.cool_until and step >= dd_cool_until and f is not None:
        is_second = (asset != strongest and n_long() >= 1 and breadth >= 3)
        strongest_ok = (asset == strongest or is_second)
        if is_second:
            if len(ready) < 3 or avgtrend_ready is None or avgtrend_ready <= 0.03:
                strongest_ok = False
        trend_min = 0.02 if is_second else 0.0
        m12_min = 0.01 if is_second else 0.0
        signal = (
            strongest_ok
            and f["trend"] > trend_min
            and f["mom48"] > 0.004
            and f["mom12"] > m12_min
            and total_expo() < eff_cap
            and n_long() < 2
        )
        if f["vol24"] > 0.005 or f["mom12"] > 0.02:
            signal = False
        if not is_second:
            if len(ready) < 3 or avgtrend_ready is None or avgtrend_ready <= -0.005:
                signal = False
        if signal:
            size = 35 if f["trend"] > 0.02 else 30
            if f["flips"] >= 4 or loss_streak >= 2:
                size = 22 if f["flips"] >= 4 else 20
            if loss_streak >= 2:
                size = min(size, 20)
            size = min(size, eff_cap - total_expo())
            if size >= 20:
                st.is_long = True
                st.is_second_flag = is_second
                st.ref_close = close
                st.peak_close = close
                st.entry_step = step
                st.expo = size
                st.add_count = 0
                pending.append((asset, "buy", eq * size / 100))
                return {"action": "buy", "pct": size}
    return {"action": "hold"}

def main():
    out = sys.stdout
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        row = json.loads(line)
        asset = row["asset"]
        open_price = int(row["open"]) / 10 ** 12
        close = int(row["close"]) / 10 ** 12
        st = states[asset]
        st.step += 1
        apply_fill(asset, open_price)
        st.last_close = close
        st.closes.append(close)
        decision = decide(asset, close)
        out.write(json.dumps(decision) + "\n")
        out.flush()

if __name__ == "__main__":
    main()
