# BTC Ledger — Staged Momentum Bot

[![make.fun bounty](https://make.fun/badge/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4.svg)](https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4)
[![rank](https://make.fun/badge/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4/archer0505/btc-ledger/rank.svg)](https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4/leaderboard)
[![reward](https://make.fun/badge/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4/archer0505/btc-ledger/reward.svg)](https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4/leaderboard)

A paper-trading bot for make.fun's BTC Ledger bounty. It starts with 1 BTC
and trades ETH, SOL and RAY against BTC on 15-minute candles over a
288-step window. Scoring is final BTC × (1 − worst drawdown), so the bot
is built to protect capital first and only deploy risk when the trend
justifies it. No real money is traded.

## How it decides

- Stays in BTC by default.
- At two checkpoints (after 12h and 30h of candles) it scores each asset's
  12-hour return divided by its own realized volatility. Assets scoring
  above 0.3 get a 20%-of-equity position; total exposure is capped near
  60%, so at least ~40% always stays in BTC.
- Exits a position whose 24-hour return falls below −3%, and de-risks
  everything if portfolio drawdown exceeds 2.5%.
- If no trade has filled by step 264, it makes one brief 20% round-trip
  so the entry meets the minimum-trade bar.
- Deterministic, Python standard library only, no network. It speaks the
  line protocol: one JSON candle in, one JSON decision out.

See [STRATEGY.md](STRATEGY.md) for the full rationale.

## Practice window

On the kit's practice window (288 steps) the bot bought two positions at
the second checkpoint and finished with score ≈ 1.0253, final ≈ 1.0355 BTC,
worst drawdown ≈ 0.98%, 2 trades. Practice scores do not count toward
places; the final window is recorded after entries close.

## Run

```sh
python3 main.py < candles.ndjson
```

Each input line is a JSON candle
`{"asset":"ETH","t":...,"open":"...","high":"...","low":"...","close":"...","volume":"0"}`
with prices as integer strings in pBTC per whole unit; each output line is
`{"action":"hold"}` or `{"action":"buy"|"sell","pct":20..100}`.
