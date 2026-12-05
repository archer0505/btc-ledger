#!/usr/bin/env python3
"""BTC Ledger bot: staged, volatility-adjusted momentum with drawdown control.

Trades ETH, SOL and RAY against BTC on 15-minute candles. The bot starts
with 1 BTC, stays mostly in BTC, and only deploys 20%-of-equity chunks into
assets whose 12-hour trend is strong relative to their own volatility.
It checks for entries twice (after 12h and 30h of candles), exits a
position whose 24-hour trend has broken down, and de-risks everything if
portfolio drawdown exceeds a limit. If no trade has filled late in the
window it makes one small round-trip so the entry is prize-eligible.

Protocol: one JSON candle line in on stdin, one JSON decision line out.
Deterministic, standard library only, no network.
"""
import json
import math
import sys

ASSETS = ("ETH", "SOL", "RAY")
FEE_KEEP = 0.997            # 0.3% fee on every fill
LOOKBACK = 48               # 12 hours of 15-minute candles
ENTRY_STEPS = (48, 120)     # entry checkpoints (step index from first candle)
ENTRY_WINDOW = 8            # steps after a checkpoint during which entry is allowed
SCORE_THRESHOLD = 0.3       # min volatility-adjusted trend score to buy
EXIT_LOOKBACK = 96          # 24 hours
EXIT_RETURN = -0.03         # exit if 24h return falls below this
DRAWDOWN_LIMIT = 0.025      # de-risk all if portfolio drawdown exceeds this
QUALIFY_STEP = 264          # forced qualifying trade if nothing filled by here
STEP_MS = 900_000


class Bot:
    def __init__(self):
        self.closes = {a: [] for a in ASSETS}
        self.latest = {}
        self.cash = 1.0
        self.qty = {a: 0.0 for a in ASSETS}
        self.pending = []        # orders decided last step, filling at next open
        self.trades_filled = 0
        self.first_t = None
        self.step = 0
        self.peak_equity = 1.0
        self.entry_done = set()  # checkpoints already used
        self.qualify_asset = None

    # -- portfolio bookkeeping -------------------------------------------------
    def equity(self):
        total = self.cash
        for a in ASSETS:
            if a in self.latest:
                total += self.qty[a] * self.latest[a]
        return total

    def weight(self, asset):
        eq = self.equity()
        if eq <= 0 or asset not in self.latest:
            return 0.0
        return self.qty[asset] * self.latest[asset] / eq

    def apply_fills(self, asset, open_px):
        """Fill pending orders at this step's opens.

        The current asset's open is known exactly; other assets' opens have
        not been sent yet, so their latest close stands in (the difference
        is one candle of drift and only affects our own estimates).
        """
        remaining = []
        for order in self.pending:
            if order["step"] >= self.step:
                remaining.append(order)
                continue
            px = open_px if order["asset"] == asset else self.latest.get(order["asset"])
            if not px or px <= 0:
                continue
            if order["action"] == "buy":
                spend = order["spend"]
                if spend > self.cash + 1e-12:
                    continue
                self.cash -= spend
                self.qty[order["asset"]] += spend * FEE_KEEP / px
                self.trades_filled += 1
            else:
                q = min(self.qty[order["asset"]], order["qty"])
                if q <= 0:
                    continue
                self.qty[order["asset"]] -= q
                self.cash += q * px * FEE_KEEP
                self.trades_filled += 1
        self.pending = remaining

    def place(self, asset, action, pct):
        eq = self.equity()
        if action == "buy":
            spend = eq * pct / 100.0
            reserved = sum(o["spend"] for o in self.pending if o["action"] == "buy")
            if spend <= 0 or spend > self.cash - reserved + 1e-12:
                return {"action": "hold"}
            self.pending.append({"asset": asset, "action": "buy",
                                 "spend": spend, "step": self.step})
        else:
            want = eq * pct / 100.0 / self.latest[asset]
            q = min(self.qty[asset], want)
            if q <= 0:
                return {"action": "hold"}
            self.pending.append({"asset": asset, "action": "sell",
                                 "qty": q, "step": self.step})
        return {"action": action, "pct": pct}

    # -- signals ----------------------------------------------------------------
    def trend_score(self, asset):
        closes = self.closes[asset]
        if len(closes) <= LOOKBACK:
            return None
        ret = closes[-1] / closes[-1 - LOOKBACK] - 1.0
        rets = [math.log(closes[i] / closes[i - 1])
                for i in range(len(closes) - LOOKBACK, len(closes))]
        mean = sum(rets) / len(rets)
        var = sum((r - mean) ** 2 for r in rets) / len(rets)
        vol = math.sqrt(var)
        if vol <= 0:
            return None
        return ret / (vol * math.sqrt(LOOKBACK))

    def return_over(self, asset, lookback):
        closes = self.closes[asset]
        n = min(lookback, len(closes) - 1)
        if n <= 0:
            return None
        return closes[-1] / closes[-1 - n] - 1.0

    # -- decision -----------------------------------------------------------------
    def decide(self, asset):
        # Prize eligibility: at least one filled trade is required. Use the
        # first asset that actually has a candle late in the window, then
        # close it two steps later to keep the exposure brief.
        if self.qualify_asset is not None and asset == self.qualify_asset:
            if (self.step >= QUALIFY_STEP + 2 and self.qty[asset] > 0
                    and not any(o["asset"] == asset for o in self.pending)):
                return self.place(asset, "sell", 100)
        elif self.trades_filled == 0 and not self.pending:
            if self.qualify_asset is None and self.step >= QUALIFY_STEP:
                self.qualify_asset = asset
                return self.place(asset, "buy", 20)

        eq = self.equity()
        self.peak_equity = max(self.peak_equity, eq)
        drawdown = 1.0 - eq / self.peak_equity if self.peak_equity > 0 else 0.0
        holding = self.weight(asset) > 0.01

        # Exits, checked every 4 hours.
        if holding and self.step % 16 == 0:
            if drawdown > DRAWDOWN_LIMIT:
                return self.place(asset, "sell", 100)
            r_exit = self.return_over(asset, EXIT_LOOKBACK)
            if r_exit is not None and r_exit < EXIT_RETURN:
                return self.place(asset, "sell", 100)

        # Entries only near the two checkpoints.
        checkpoint = None
        for cp in ENTRY_STEPS:
            if cp <= self.step <= cp + ENTRY_WINDOW and cp not in self.entry_done:
                checkpoint = cp
                break
        if checkpoint is None or holding:
            return {"action": "hold"}
        if any(o["asset"] == asset and o["action"] == "buy" for o in self.pending):
            return {"action": "hold"}

        scores = {}
        for a in ASSETS:
            s = self.trend_score(a)
            if s is None:
                return {"action": "hold"}
            scores[a] = s
        ranked = sorted(ASSETS, key=lambda a: -scores[a])
        decision = {"action": "hold"}
        if scores[asset] > SCORE_THRESHOLD:
            invested = sum(self.weight(a) for a in ASSETS)
            pending_buys = sum(1 for o in self.pending if o["action"] == "buy")
            if invested + 0.2 * pending_buys < 0.62:
                decision = self.place(asset, "buy", 20)
        if asset == ASSETS[-1] or self.step >= checkpoint + ENTRY_WINDOW:
            self.entry_done.add(checkpoint)
        return decision

    def handle(self, line):
        try:
            msg = json.loads(line)
            asset = msg["asset"]
            t = int(msg["t"])
            open_px = int(msg["open"]) / 1e12
            close_px = int(msg["close"]) / 1e12
        except Exception:
            return {"action": "hold"}
        if asset not in ASSETS or open_px <= 0 or close_px <= 0:
            return {"action": "hold"}
        if self.first_t is None:
            self.first_t = t
        self.step = max(0, (t - self.first_t) // STEP_MS)
        self.apply_fills(asset, open_px)
        self.closes[asset].append(close_px)
        self.latest[asset] = close_px
        return self.decide(asset)


def main():
    bot = Bot()
    out = sys.stdout
    for line in sys.stdin:
        if not line.strip():
            continue
        decision = bot.handle(line)
        out.write(json.dumps(decision, separators=(",", ":")) + "\n")
        out.flush()


if __name__ == "__main__":
    main()
