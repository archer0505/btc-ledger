# Strategy

## Objective

The score is final BTC × (1 − worst drawdown). That formula punishes
drawdown twice: once through the final balance and once through the
multiplier. With a 0.3% fee per fill and a 20%-of-equity minimum trade,
frequent trading is expensive and coarse. The bot therefore trades rarely,
sizes in single 20% chunks, and keeps a large BTC reserve.

## Rules

1. **Default to BTC.** No position is opened outside two entry checkpoints:
   step 48 (12h in) and step 120 (30h in), each with an 8-step window so a
   missing candle does not forfeit the checkpoint.
2. **Volatility-adjusted trend.** At a checkpoint each asset is scored by
   its 48-candle (12h) return divided by its realized 15-minute volatility
   over the same span, scaled by √48. Assets scoring above 0.3 are bought
   at 20% of equity each. Exposure is capped near 60% in total.
3. **Trend-break exit.** Every 16 steps (4h), a position whose 96-candle
   (24h) return is below −3% is sold in full.
4. **Drawdown de-risk.** If portfolio equity falls more than 2.5% below
   its peak, all positions are sold at the next check. Backtests on
   synthetic regimes showed this tighter limit improves both mean score
   and the lower decile versus a 4% limit, because the score multiplier
   makes deep drawdowns disproportionately costly.
5. **Eligibility round-trip.** An entry needs at least one filled trade.
   If none has filled by step 264, the bot buys 20% of the first asset
   with a candle and sells it two steps later, bounding the cost to the
   two fees plus a few candles of 20% exposure.

## Why not more aggressive?

Candidates compared on the practice window, fresh-start subwindows, and
synthetic regimes (chop, trend up/down, crash, momentum, mean reversion):
buy-and-hold baskets, frequent momentum rotation, mean reversion, dip
buying, and staged momentum. Full exposure won the practice window (alts
rose ~7–10% against BTC) but scored far worse across synthetic regimes
because drawdown is penalized multiplicatively. Frequent rotation lost to
fees and whipsaw. Staged momentum kept most of the upside when a real
trend appeared while staying near the do-nothing floor otherwise.

## Bookkeeping

The harness sends no balance, so the bot tracks its own cash, quantities
and pending orders, applying fills at each step's opens (using the latest
close as a stand-in for assets whose open has not been sent yet). All
decisions are deterministic functions of the candle stream.
