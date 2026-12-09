# BTC Ledger Keeper v5

Drawdown-first trading bot for the make.fun BTC Ledger bounty: it trades ETH,
SOL and RAY against BTC on 15-minute candles, starting from 1 BTC of paper
money, and is scored on final BTC times one minus the worst drawdown.

[![Competition](https://make.fun/badge/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4.svg)](https://make.fun/competitions/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4)
[![Rank](https://make.fun/badge/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4/tululo12/btc-ledger-entry/rank.svg)](https://make.fun/competitions/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4)
[![Reward](https://make.fun/badge/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4/tululo12/btc-ledger-entry/reward.svg)](https://make.fun/competitions/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4)

Bounty: https://make.fun/competitions/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4

## How it runs

`main.py` (Python 3.13, standard library only) reads one JSON candle line per
asset on stdin and answers exactly one JSON decision line per input line on
stdout: `{"action":"hold"}`, `{"action":"buy","pct":N}` or
`{"action":"sell","pct":N}` with N a whole number from 20 to 100. It is fully
deterministic and uses no files, network or randomness.

## Strategy in brief

Version 5 keeps the slow-trend core (price versus its 162-candle average,
48- and 12-candle momentum, 24-candle volatility) and adds a gated
second entry: a second position is allowed only when all three assets trend
up together, the average trend exceeds 3%, the candidate asset's own trend
exceeds 2% and its 12-candle momentum exceeds 1%, with at most two positions
open. Exposure is capped at 45% normally and 75% in a strong basket regime.
Exits combine a 3% stop, a trend band, a 1.8% trailing giveback armed after
a 1.5% gain, a time stop, a portfolio drawdown exit and end-of-window
guards. See STRATEGY.md for the full decision rules.

## License

MIT. See LICENSE.
