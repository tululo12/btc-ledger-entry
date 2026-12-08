# Strategy — BTC Ledger Keeper v3

## Scoring shape

The score is final BTC multiplied by one minus the worst equity
drawdown: `score = F * (1 - D)`. A mark-to-market dip that later
recovers still cuts the score permanently, and giving back unrealised
peak gains counts as drawdown too. Round trips cost 0.6% of notional
plus a one-step fill delay, so overtrading destroys the score. The bot
therefore trades rarely, sizes small, and exits fast.

## What changed in v3

Benchmarking against the practice field showed the leaderboard is
dominated by slow-trend bots making 2–5 trades, while the previous
version's 72-step trend window traded 9 times and captured only about
a third of the available move. Three measured defects were fixed:

1. **Trend window 72 → 132.** A slower trend filter keeps the bot out
   of early weak entries that used to bleed through the trend band,
   and holds the late-window move longer.
2. **Dead strong-size lever repaired.** The old size-up rule never
   fired in practice (chop flips always capped size back to 20%).
   Base size is now 30% with the chop cap kept, so clean trends are
   captured at meaningful size while choppy conditions stay small.
3. **Pyramid guard.** The one-time add used to chase splice spikes
   (a +7.9% 12-step jump followed by a crash exit at full exposure).
   The add is now blocked when 12-step momentum exceeds 4% or 24-step
   volatility exceeds 1%, which removes the worst unseen-scenario
   loss at no practice cost.

Smaller measured changes: drawdown exit tightened to 2%, pyramid
size 25%, end-of-window exit guard widened to 12 steps, entries
blocked when 12-step momentum exceeds 2% (no chasing spikes), and
the eligibility force-trade now picks the calmest asset instead of
the hottest momentum.

## Rules summary

- Features per asset: trend vs 132-step SMA, 48- and 12-step
  momentum, 24-step log-return volatility, momentum sign flips.
- Entry: only the strongest asset (trend + 48-step momentum), trend
  positive, 48-step momentum above 0.5%, 12-step momentum between
  −0.3% and +2%, volatility at most 0.5%, total exposure under 45%,
  at most 3 positions. Size 30% (35% when trend exceeds 2%), cut to
  20% in chop (4+ flips) or after 2 straight losses.
- Exits, in order: 3% stop, trailing give-back 2.5% after a 1.5%
  gain, close 1% under the SMA, 160-step time stop, 2% equity
  drawdown, end guard at 12 steps remaining.
- Pyramid once: +25% when gain exceeds 2% and momentum is healthy
  but not stretched, total exposure capped at 45%.
- Cooldowns: 12 steps after hard exits (24 after 2 losses), 4 after
  soft exits, 24 global after a drawdown exit.
- Eligibility: if nothing has filled by step 180, one 20% round trip
  on the calmest asset, held 1 step.

## Robustness

Parameters were selected on a replica of the official engine across
five stress axes (fee stress, sub-windows, window offsets, synthetic
mirrored/shuffled series, ±20% parameter perturbation) plus 21 unseen
validation scenarios. The v3 parameter set beats the previous entry
on all five axes with no regression and sits on a wide plateau
(trend window 132–180 and neighbouring values all pass), so it is
not a narrow practice-window optimum. Two clean runs produce
byte-identical decisions.
