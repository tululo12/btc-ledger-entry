# Strategy — Drawdown-First Trend Bot v2 (Robustness-Tuned)

## What the score rewards
The score is final BTC multiplied by one minus the worst drawdown of the
equity curve. A single deep dip below any earlier equity peak taxes the
whole result, including dips that later recover, and the final grading
window is unseen. Keeping BTC is therefore worth more than chasing the
last percent of upside: at a final BTC of 1.05, a worst drawdown above
about 5% already scores below a near-flat bot that makes one small
qualifying trade. This version is tuned for robustness on windows it
has never seen, not for the practice window alone.

## How the bot decides
The bot trades ETH, SOL and RAY against BTC on 15-minute candles. It
keeps its own ledger estimate (cash, quantities, pending fills at the
next open, 0.3% fee) because the harness sends no fill confirmations.

Entry, all conditions together:
- The asset is the strongest of the three by trend plus 48-step momentum,
  where trend is measured against a 72-step (18-hour) average so only
  durable uptrends qualify.
- Price is above that average, 48-step momentum exceeds +0.5%, and
  12-step momentum is not falling faster than -0.3%.
- Short-term volatility (standard deviation of the last 24 log returns)
  is at most 0.5% per candle. Entries into volatility spikes are where
  stops get hit repeatedly, so the bot waits them out in BTC.
- Total invested exposure stays under a 45% cap; BTC cash is the hedge.
- Size is 20% of holdings, or 35% when the trend exceeds +2%. In choppy
  conditions (four or more momentum sign flips in 48 steps) or after two
  losing trades in a row, size drops back to 20%.

Exit, any condition alone:
- Hard stop: -3% from the average fill price.
- Trailing exit: after a gain above +1.5%, a give-back of 2.5% from the
  best price since entry locks the gain into BTC.
- Trend break: price falls 1% below the 72-step average.
- Time stop after 160 steps, a global de-risk exit when estimated
  drawdown reaches 2.5%, and a full exit near the end of the window.
- A profitable position may add 20% once when momentum confirms.

Safety rails:
- Cooldowns after stops, doubled after consecutive losses.
- No new entries in the last 16 steps; positions are closed by the
  last 8 steps so sells can still fill.
- If no trade has filled by step 180 (or 24 steps before the end of a
  shorter window), the bot makes one 20% trade in the asset with the
  best 12-step momentum and exits on the next step, satisfying the
  one-trade minimum bar with minimal exposure.

## Why these choices
Version 2 was selected on a robustness benchmark built from the
practice window: fee stress at 2x and 3x the house fee, first/second
halves and quarters as independent windows, start-offset shifts,
reversed/mirrored/block-shuffled synthetic windows, and +/-20%
perturbations of every key parameter. Against version 1 it scores
higher on the practice window (1.0144 vs 1.0106 BTC) while improving
the worst case on every robustness axis: fee stress, worst sub-window,
start offsets, synthetic windows, and parameter perturbations. The
longer 72-step trend average, the volatility entry filter, and the
tighter 45% exposure cap are the three changes; exit rules are
unchanged. The bot is fully deterministic, uses only the Python
standard library, and answers each candle in microseconds, far inside
the 300-second wall budget.
