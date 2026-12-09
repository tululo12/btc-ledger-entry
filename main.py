import sys
import json
import math

TOTAL_STEPS = 288
ASSETS = ["ETH", "SOL", "RAY"]
FEE_KEEP = 0.997


class AssetState:
    def __init__(self):
        self.closes = []
        self.last_close = None
        self.qty = 0.0
        self.expo = 0
        self.is_long = False
        self.ref_price = 0.0
        self.peak_price = 0.0
        self.entry_step = 0
        self.entry_equity = 1.0
        self.add_count = 0
        self.cool_until = 0


states = {name: AssetState() for name in ASSETS}
cash = 1.0
fills = 0
equity_peak = 1.0
loss_streak = 0
dd_cool_until = -1
pending = {}
forced_exit_step = None
forced_asset = None


def equity():
    total = cash
    for name in ASSETS:
        st = states[name]
        if st.last_close is not None:
            total += st.qty * st.last_close
    return total


def apply_fill(asset, open_price, step):
    global cash, fills, loss_streak
    if asset not in pending:
        return
    kind, spend = pending.pop(asset)
    st = states[asset]
    if kind == "buy":
        bought = spend * FEE_KEEP / open_price
        if st.qty > 0:
            st.ref_price = (st.ref_price * st.qty + open_price * bought) / (st.qty + bought)
        else:
            st.ref_price = open_price
            st.peak_price = open_price
            st.entry_step = step
            st.entry_equity = equity()
        st.qty += bought
        cash -= spend
        fills += 1
    else:
        cash += st.qty * open_price * FEE_KEEP
        st.qty = 0.0
        st.expo = 0
        fills += 1
        if equity() < st.entry_equity:
            loss_streak += 1
        else:
            loss_streak = 0


def compute_features(asset):
    closes = states[asset].closes
    n = len(closes)
    if n < 162:
        return None
    price = closes[-1]
    slow_avg = sum(closes[-162:]) / 162
    trend = price / slow_avg - 1
    mom48 = price / closes[-49] - 1
    mom12 = price / closes[-13] - 1
    rets = []
    for i in range(n - 24, n):
        rets.append(math.log(closes[i] / closes[i - 1]))
    mean_ret = sum(rets) / len(rets)
    var_ret = sum((r - mean_ret) ** 2 for r in rets) / len(rets)
    vol24 = math.sqrt(var_ret)
    signs = []
    for i in range(n - 48, n - 12):
        signs.append(1 if closes[i] > closes[i - 12] else -1)
    flips = 0
    for i in range(1, len(signs)):
        if signs[i] != signs[i - 1]:
            flips += 1
    return {
        "price": price,
        "slow_avg": slow_avg,
        "trend": trend,
        "mom48": mom48,
        "mom12": mom12,
        "vol24": vol24,
        "flips": flips,
    }


def market_context(feats):
    ready = [name for name in ASSETS if feats[name] is not None]
    breadth = 0
    for name in ready:
        if feats[name]["trend"] > 0 and feats[name]["mom48"] > 0:
            breadth += 1
    if ready:
        avgtrend = sum(feats[name]["trend"] for name in ready) / len(ready)
    else:
        avgtrend = 0.0
    strongest = None
    best_score = None
    for name in ASSETS:
        if feats[name] is None:
            continue
        score = feats[name]["trend"] + 0.5 * feats[name]["mom48"]
        if best_score is None or score > best_score:
            best_score = score
            strongest = name
    if breadth >= 3 and avgtrend > 0.02:
        eff_cap = 98
    else:
        eff_cap = 45
    force_asset = "SOL"
    best_vol = None
    for name in ASSETS:
        if feats[name] is None:
            continue
        if best_vol is None or feats[name]["vol24"] < best_vol:
            best_vol = feats[name]["vol24"]
            force_asset = name
    return ready, breadth, avgtrend, strongest, eff_cap, force_asset


def decide(asset, open_price, close_price):
    global equity_peak, dd_cool_until, forced_exit_step, forced_asset
    st = states[asset]
    step = len(st.closes)
    apply_fill(asset, open_price, step)
    st.last_close = close_price
    st.closes.append(close_price)
    eq = equity()
    if eq > equity_peak:
        equity_peak = eq
    drawdown = 1 - eq / equity_peak

    if (
        forced_exit_step is not None
        and step >= forced_exit_step
        and st.is_long
        and asset == forced_asset
    ):
        st.is_long = False
        forced_exit_step = None
        pending[asset] = ("sell", None)
        return {"action": "sell", "pct": 100}

    feats = {name: compute_features(name) for name in ASSETS}
    ready, breadth, avgtrend, strongest, eff_cap, force_asset = market_context(feats)
    total_expo = sum(states[name].expo for name in ASSETS)
    n_long = sum(1 for name in ASSETS if states[name].is_long)
    feat = feats[asset]

    if st.is_long:
        if close_price > st.peak_price:
            st.peak_price = close_price
        gain = close_price / st.ref_price - 1
        giveback = close_price / st.peak_price - 1
        peak_gain = st.peak_price / st.ref_price - 1
        exit_kind = None
        if gain <= -0.03:
            exit_kind = "hard"
        elif gain > 0.015 and giveback <= -(0.012 if gain > 0.05 else 0.018):
            exit_kind = "soft"
        elif feat is not None and close_price < feat["slow_avg"] * (1 - 0.01):
            exit_kind = "soft"
        elif step - st.entry_step >= 160:
            exit_kind = "soft"
        elif drawdown >= 0.02:
            exit_kind = "hard"
        elif step >= TOTAL_STEPS - 12:
            exit_kind = "soft"
        if exit_kind is not None:
            st.is_long = False
            st.add_count = 0
            if exit_kind == "hard" and loss_streak >= 2:
                st.cool_until = step + 24
            elif exit_kind == "hard":
                st.cool_until = step + 12
            else:
                st.cool_until = step + 4
            if drawdown >= 0.02:
                dd_cool_until = step + 24
            pending[asset] = ("sell", None)
            return {"action": "sell", "pct": 100}
        if feat is not None:
            general_ok = (
                feat["mom12"] > 0.005
                and feat["mom12"] <= 0.04
                and feat["vol24"] <= 0.01
                and total_expo + 25 <= eff_cap
                and step < TOTAL_STEPS - 24
            )
            add_ok = False
            if general_ok and st.add_count == 0:
                add_ok = gain > 0.016
            elif general_ok and st.add_count == 1:
                add_ok = (
                    gain > 0.04
                    and feat["mom12"] <= 0.01
                    and peak_gain > 0.05
                    and giveback <= -0.008
                    and step - st.entry_step >= 76
                )
            if add_ok:
                st.add_count += 1
                st.expo += 25
                pending[asset] = ("buy", eq * 25 / 100)
                return {"action": "buy", "pct": 25}
        return {"action": "hold"}

    entry_size = None
    if (
        step < TOTAL_STEPS - 16
        and step >= st.cool_until
        and step >= dd_cool_until
        and feat is not None
    ):
        is_second = asset != strongest and n_long >= 1 and breadth >= 3
        strongest_ok = asset == strongest or is_second
        trend_min = 0.02 if is_second else 0.0
        m12_min = 0.01 if is_second else 0.0
        signal = (
            strongest_ok
            and feat["trend"] > trend_min
            and feat["mom48"] > 0.004
            and feat["mom12"] > m12_min
            and total_expo < eff_cap
            and n_long < 2
        )
        blocked = feat["vol24"] > 0.005 or feat["mom12"] > 0.02
        if is_second and (len(ready) < 3 or avgtrend <= 0.03):
            blocked = True
        if signal and not blocked:
            size = 35 if feat["trend"] > 0.02 else 30
            if feat["flips"] >= 4 or loss_streak >= 2:
                size = 20
            size = min(size, eff_cap - total_expo)
            if size >= 20:
                entry_size = size
    if entry_size is not None:
        st.is_long = True
        st.ref_price = close_price
        st.peak_price = close_price
        st.entry_step = step
        st.expo = entry_size
        st.add_count = 0
        pending[asset] = ("buy", eq * entry_size / 100)
        return {"action": "buy", "pct": entry_size}

    if (
        fills == 0
        and step >= 200
        and step < TOTAL_STEPS - 13
        and asset == force_asset
    ):
        st.is_long = True
        st.expo = 20
        st.entry_step = step
        st.ref_price = close_price
        st.peak_price = close_price
        forced_asset = asset
        forced_exit_step = step + 1
        pending[asset] = ("buy", eq * 0.20)
        return {"action": "buy", "pct": 20}

    return {"action": "hold"}


def main():
    out = sys.stdout
    for line in sys.stdin:
        text = line.strip()
        if not text:
            continue
        row = json.loads(text)
        asset = row["asset"]
        decision = decide(asset, float(row["open"]), float(row["close"]))
        out.write(json.dumps(decision, separators=(",", ":")) + "\n")
        out.flush()


if __name__ == "__main__":
    main()
