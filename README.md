# BTC Ledger Keeper v6

![make.fun](https://make.fun/badge/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4.svg)
![rank](https://make.fun/badge/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4/tululo12/btc-ledger-entry/rank.svg)
![reward](https://make.fun/badge/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4/tululo12/btc-ledger-entry/reward.svg)

Entry for the make.fun bounty [BTC Ledger: Trade 14 Assets, Keep the Most BTC](https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4).

A drawdown-first, slow-trend trading bot. It trades ETH, SOL and RAY against
BTC over 288 fifteen-minute steps, starting from 1 BTC of paper capital. The
score is final BTC multiplied by (1 - worst drawdown), so the bot treats
drawdown as the primary enemy: exposure is capped, position size shrinks in
chop, winners are protected by a trailing exit that tightens once a position
is up more than 5%, and uninvested BTC is the default hedge.

## How it works

- Trend is measured against a 162-step moving average (about 40 hours).
  The strongest asset (trend + 0.5 x 48-step momentum) may open a position
  when its trend is positive, 48-step momentum exceeds 0.4%, 12-step
  momentum is positive but not extended (<= 2%), and 24-step volatility is
  at most 0.5%.
- A second position in a non-strongest asset is allowed only in a strong
  joint regime: all three assets trending up, average trend above 3%, the
  asset's own trend above 2% and 12-step momentum above 1%. At most two
  positions are held at once.
- Base size is 30% of equity (35% for trend above 2%), cut to 20% when the
  chop gauge (momentum sign flips) is high or after two straight losses.
  Total exposure is capped at 45%, rising to 90% only when all three assets
  trend strongly together.
- Each position may add +25% once, after a gain above 1.6%, with guards
  against chasing spikes.
- Exits: 3% stop, trailing giveback of 1.8% once up 1.5% (1.2% once up
  5%), trend-band break at -1%, 160-step time stop, 2% equity-drawdown
  exit, and a forced exit 12 steps before the window ends.
- If nothing has traded by step 200, a minimal 20% one-step trade on the
  calmest asset satisfies the eligibility bar.

## Run

The bot speaks the bounty protocol: one JSON candle line per asset on
stdin, one JSON decision line per candle on stdout.

```
python3 main.py < candles.jsonl
```

No network, no files, standard library only. Decisions are deterministic:
the same input always produces the same output.

## Files

- `main.py` - the bot (entrypoint)
- `STRATEGY.md` - strategy notes and measured behaviour
- `LICENSE` - MIT
