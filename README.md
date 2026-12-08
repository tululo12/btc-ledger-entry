# BTC Ledger Keeper

![make.fun](https://make.fun/badge/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4.svg)
![rank](https://make.fun/badge/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4/tululo12/btc-ledger-entry/rank.svg)
![reward](https://make.fun/badge/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4/tululo12/btc-ledger-entry/reward.svg)

Entry for the make.fun bounty
[BTC Ledger: Trade 14 Assets, Keep the Most BTC](https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4).

A slow-trend, drawdown-first paper trader for ETH, SOL and RAY against
BTC. It buys only the strongest asset after a 132-step trend confirms,
sizes small, exits fast on stop / trailing / trend-band / drawdown
rules, and pyramids once only when momentum is strong but not
stretched. See [STRATEGY.md](STRATEGY.md) for the full rationale.

- `main.py` — the bot (Python 3 standard library only, stdin/stdout).
- `STRATEGY.md` — strategy description and robustness notes.
- `LICENSE` — MIT.
