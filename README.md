# BTC Ledger — Drawdown-First Trend Bot v2

![make.fun](https://make.fun/badge/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4.svg)
![rank](https://make.fun/badge/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4/tululo12/btc-ledger-entry/rank.svg)
![reward](https://make.fun/badge/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4/tululo12/btc-ledger-entry/reward.svg)

Entry for the make.fun bounty [BTC Ledger: Trade 14 Assets, Keep the Most BTC](https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4).

A deterministic Python bot for the btc-ledger/v1 harness. It trades ETH,
SOL and RAY against BTC on 15-minute candles, starting from 1 BTC of
paper money. Because the score is final BTC times one minus the worst
drawdown, the bot puts drawdown control first: small positions in the
single strongest confirmed uptrend, no entries while short-term
volatility is elevated, a hard stop, a trailing exit that locks gains
into BTC, a global de-risk exit, and BTC cash as the hedge. Version 2
is tuned on a robustness benchmark (fee stress, sub-window splits,
start offsets, synthetic windows, parameter perturbations) rather than
the practice window alone. See STRATEGY.md for the full decision rules.

Run: `python3 main.py` reads candle lines on stdin and answers each
with one decision line on stdout.
