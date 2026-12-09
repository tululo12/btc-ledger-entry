# BTC Ledger Keeper v5 — Strategy

The score is final BTC multiplied by one minus the worst drawdown, so this
bot is drawdown-first: it trades rarely, sizes down in choppy or losing
conditions, and protects gains with several independent exits. It only
trades ETH, SOL and RAY against BTC on 15-minute candles.

## Features (per asset, from closes)

- Trend: close divided by the 162-candle simple moving average, minus 1.
  Features are ready once 162 closes are available.
- Momentum 48 and momentum 12: close versus the close 48 and 12 steps ago.
- Volatility 24: population standard deviation of the last 24 one-step
  returns.
- Flips: number of sign changes of momentum 12 over the last 48 steps,
  used as a chop detector.

Assets are evaluated in the order ETH, SOL, RAY within each step; each
asset's close is added before its decision, so breadth and average trend
use the freshest features available at that moment. Breadth counts assets
with trend above 0 and momentum 48 above 0. The strongest asset maximises
trend plus momentum 48.

## Entries

The strongest asset may enter when its trend is positive, momentum 48
exceeds 0.4%, momentum 12 is above -0.3% and at most 2% (an extension
filter against chasing spikes), and volatility 24 is at most 0.5%.

A second entry (any non-strongest asset) is allowed only behind four
gates: at least one position is already open and fewer than two are open;
breadth is 3; the average trend of the three assets exceeds 3%; and the
candidate's own trend exceeds 2% with momentum 12 above 1%. The ordinary
entry filters (momentum 12 at most 2%, volatility at most 0.5%, exposure
below the effective cap, no active cooldown, before the end-entry guard)
still apply. At most two positions are ever open, which structurally
prevents a third position from stacking exposure after a splice in the
data.

Sizing starts at 30% of holdings, rises to 35% when trend exceeds 2%, and
is capped at 20% when flips reach 4 or the loss streak reaches 2. Size is
then limited to the remaining room under the effective exposure cap (75%
when breadth is 3 and average trend exceeds 2%, otherwise 45%); entries
smaller than the 20% minimum trade are skipped.

A winning position may add 25% once: gain above 2%, momentum 12 above
0.5% and at most 4%, volatility at most 1%, total exposure plus 25 within
the effective cap, and before step total-24.

If no trade has happened by step 180, the bot buys 20% of the
lowest-volatility asset and sells it one step later, so the entry always
has at least one filled trade.

## Exits

A position sells in full when any of these fires: the end-exit guard at
step total-12; a 3% stop loss; trend below -1%; a trailing giveback of
1.8% from the peak close once the peak gain has reached 1.5%; a 160-step
time stop; or a portfolio drawdown of 2% measured on a paper ledger that
mirrors the scoring engine's fills and fees. Normal exits are evaluated
before the end-entry guard (step total-16); the forced end exit then
closes anything still open.

After an exit, a global cooldown blocks new entries: 4 steps after a
profit, 12 steps after a loss, and 24 steps once the loss streak reaches
2. A drawdown exit adds a 24-step drawdown cooldown and resets the equity
peak. A position is marked long at decision time; fills occur at the next
candle's open.

## Determinism and limits

The bot is deterministic, uses only the Python standard library, reads
stdin and writes stdout, and keeps all state in memory. On the practice
window it makes 9 trades with no rejected decisions.
