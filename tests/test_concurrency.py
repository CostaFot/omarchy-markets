"""Several helpers write the same state dir at once: a bar per monitor, the
CLI, a background poll. The marketplace review of 2.0.0 (#18889) found that
one could overwrite a holding another had just saved. These tests are the
interleavings it described, plus the real thing: helpers run in parallel."""

import json
import os
import subprocess
import sys
import tempfile
import textwrap
import time
import unittest

import _paths  # noqa: F401
from _paths import BIN, ROOT
from marketslib import state
from marketslib.cache import CandleCache, QuoteCache
from marketslib.models import CandleSeries, Instrument, Quote
from marketslib.repo import Repository, Settings
from marketslib.store import Portfolio, Watchlist


def quote(symbol, price, valid=True):
    return Quote(symbol=symbol, name=symbol, category="crypto", price=price, change=0.0,
                 change_pct=0.0, currency="USD", valid=valid, updated_at=1)


class StaleSnapshotsDoNotLoseChanges(unittest.TestCase):
    """Two objects loaded from the same files before either wrote: what a
    second helper process looks like from the first one's side."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = self.tmp.name

    def tearDown(self):
        self.tmp.cleanup()

    def holdings(self):
        return [p["symbol"] for p in Portfolio(os.path.join(self.dir, "portfolio.json")).positions()]

    def test_two_portfolio_writers_keep_both_holdings(self):
        path = os.path.join(self.dir, "portfolio.json")
        a, b = Portfolio(path), Portfolio(path)
        a.set(Instrument("BTC", "Bitcoin", "crypto"), 0.5)
        b.set(Instrument("AAPL", "Apple", "stock"), 10)  # b never saw BTC
        self.assertEqual(self.holdings(), ["BTC", "AAPL"])
        a.remove("AAPL")  # a never saw AAPL either
        self.assertEqual(self.holdings(), ["BTC"])

    def test_two_watchlist_writers_keep_both_changes(self):
        path = os.path.join(self.dir, "watchlist.json")
        a, b = Watchlist(path), Watchlist(path)
        a.add_to_watchlist(Instrument("TSLA", "Tesla", "stock"))
        b.add_favorite(Instrument("DOGE", "Dogecoin", "crypto"))
        b.remove_favorite("ETH")
        fresh = Watchlist(path)
        self.assertIsNotNone(fresh.instrument("TSLA"))
        self.assertEqual(fresh.flags("DOGE"), (False, True))
        self.assertEqual(fresh.flags("ETH"), (True, False))

    def test_a_refresh_never_replaces_a_holding_saved_after_it_started(self):
        # The review's own case: a poll loads, another process saves a
        # holding, the poll then saves what it learned.
        Portfolio(os.path.join(self.dir, "portfolio.json")).set(Instrument("SOL", "Solana", "crypto"), 3)
        poll = Repository(Settings(), directory=self.dir)
        other = Repository(Settings(), directory=self.dir)
        other.portfolio.set(Instrument("ETH", "Ethereum", "crypto"), 2)
        poll.providers[1]._learned["SOL"] = "solana"  # CoinGecko learned the held SOL's id this run
        poll.quote_cache.upsert(quote("SOL", 150.0), now=10)
        poll.flush()
        self.assertEqual(self.holdings(), ["SOL", "ETH"])
        with open(os.path.join(self.dir, "coin-ids.json")) as f:
            self.assertEqual(json.load(f)["SOL"], "solana")

    def test_quote_caches_merge_and_the_later_fetch_wins(self):
        path = os.path.join(self.dir, "quotes-cache.json")
        a, b = QuoteCache(path), QuoteCache(path)
        a.upsert(quote("BTC", 100.0), now=20)
        a.upsert(quote("ETH", 10.0), now=20)
        b.upsert(quote("BTC", 90.0), now=10)  # older fetch, saved last
        b.upsert(quote("SOL", 1.0), now=10)
        a.save()
        b.save()
        fresh = QuoteCache(path)
        self.assertEqual(fresh.get("BTC").price, 100.0)
        self.assertEqual({k for k in fresh.entries}, {"BTC", "ETH", "SOL"})

    def test_within_one_second_a_fresh_price_beats_a_kept_one(self):
        path = os.path.join(self.dir, "quotes-cache.json")
        seed = QuoteCache(path)
        seed.upsert(quote("BTC", 80.0), now=1)
        seed.save()
        a, b = QuoteCache(path), QuoteCache(path)
        a.upsert(quote("BTC", 100.0), now=30)
        b.upsert(quote("BTC", 0.0, valid=False), now=30)  # kept 80, marked stale
        a.save()
        b.save()
        got = QuoteCache(path).get("BTC")
        self.assertEqual((got.price, got.stale), (100.0, False))

    def test_candle_caches_merge(self):
        path = os.path.join(self.dir, "candles-cache.json")
        a, b = CandleCache(path), CandleCache(path)
        a.put(CandleSeries(symbol="BTC", range="1D", points=[[1, 1.0]], valid=True), now=5)
        b.put(CandleSeries(symbol="AAPL", range="1M", points=[[1, 2.0]], valid=True), now=5)
        a.save()
        b.save()
        self.assertEqual(set(CandleCache(path).entries), {"BTC|1D", "AAPL|1M"})

    def test_fx_rates_keep_the_newer_rate_per_pair(self):
        a = Repository(Settings(), directory=self.dir)
        b = Repository(Settings(), directory=self.dir)
        a.fx.cache["GBP>USD"] = {"rate": 1.30, "at": 200}
        a.fx.dirty = True
        b.fx.cache["GBP>USD"] = {"rate": 1.20, "at": 100}
        b.fx.cache["EUR>USD"] = {"rate": 1.10, "at": 100}
        b.fx.dirty = True
        a.flush()
        b.flush()
        with open(os.path.join(self.dir, "fx-rates.json")) as f:
            rates = json.load(f)
        self.assertEqual(rates["GBP>USD"]["rate"], 1.30)
        self.assertEqual(rates["EUR>USD"]["rate"], 1.10)


class TheLockIsCrossProcess(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.tmp.name, "portfolio.json")

    def tearDown(self):
        self.tmp.cleanup()

    def test_a_second_process_waits_for_the_holder(self):
        holder = subprocess.Popen(
            [sys.executable, "-c", textwrap.dedent(f"""
                import sys, time
                sys.path.insert(0, {BIN!r})
                from marketslib import state
                with state.locked({self.path!r}):
                    print("held", flush=True)
                    time.sleep(0.6)
            """)],
            stdout=subprocess.PIPE, text=True,
        )
        try:
            self.assertEqual(holder.stdout.readline().strip(), "held")
            started = time.monotonic()
            with state.locked(self.path):
                waited = time.monotonic() - started
        finally:
            holder.wait(timeout=10)
            holder.stdout.close()
        self.assertGreater(waited, 0.3)

    def test_it_is_reentrant_within_a_process(self):
        with state.locked(self.path):
            with state.locked(self.path):
                pass
            Portfolio(self.path).set(Instrument("BTC", "Bitcoin", "crypto"), 1)
        self.assertEqual(state._held, {})


class ParallelHelpers(unittest.TestCase):
    """bin/markets, as QML runs it, many at once against one state dir."""

    def test_parallel_portfolio_sets_all_land(self):
        with tempfile.TemporaryDirectory() as tmp:
            env = dict(os.environ, MARKETS_STATE_DIR=tmp, MARKETS_BACKOFF_SCALE="0")
            symbols = [f"T{i}" for i in range(10)]
            procs = [
                subprocess.Popen(
                    [sys.executable, os.path.join(ROOT, "bin", "markets"),
                     "portfolio", "set", f"{s}:crypto", "crypto", s, "1"],
                    env=env, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True,
                )
                for s in symbols
            ]
            for p in procs:
                out, _ = p.communicate(timeout=60)
                self.assertEqual(p.returncode, 0)
                self.assertNotIn('"code":"bad_args"', out)
            with open(os.path.join(tmp, "portfolio.json")) as f:
                held = sorted(e["symbol"] for e in json.load(f))
            self.assertEqual(held, sorted(symbols))


if __name__ == "__main__":
    unittest.main()
