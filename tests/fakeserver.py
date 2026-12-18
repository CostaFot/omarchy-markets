"""A tiny in-process HTTP server for provider tests. No test touches the internet."""

import json
import os
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, unquote, urlsplit

FIXTURES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures")


def fixture(name):
    with open(os.path.join(FIXTURES, name), "rb") as f:
        return f.read()


def fixture_json(name):
    return json.loads(fixture(name).decode("utf-8"))


class FakeServer:
    """routes: path -> (status, headers, body) or callable(query, path) -> that tuple.
    Paths are matched decoded ("/v8/finance/chart/EURUSD=X"). Every request is
    recorded as (path, query, headers)."""

    def __init__(self):
        self.routes = {}
        self.requests = []
        self._server = None
        self._thread = None
        self.base_url = ""

    def route(self, path, status=200, body=b"", headers=None, json_body=None):
        if json_body is not None:
            body = json.dumps(json_body).encode("utf-8")
        self.routes[path] = (status, headers or {}, body)

    def handler(self, path, fn):
        self.routes[path] = fn

    def hits(self, path=None):
        return [r for r in self.requests if path is None or r[0] == path]

    def start(self):
        server = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                parts = urlsplit(self.path)
                path = unquote(parts.path)
                query = {k: v[0] for k, v in parse_qs(parts.query, keep_blank_values=True).items()}
                server.requests.append((path, query, {k.lower(): v for k, v in self.headers.items()}))
                r = server.routes.get(path)
                if r is None:
                    status, headers, body = 404, {}, b'{"error":"not found"}'
                elif callable(r):
                    status, headers, body = r(query, path)
                else:
                    status, headers, body = r
                self.send_response(status)
                for k, v in headers.items():
                    self.send_header(k, v)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *args):
                pass

        self._server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.base_url = f"http://127.0.0.1:{self._server.server_address[1]}"
        self._thread = threading.Thread(target=self._server.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True)
        self._thread.start()
        return self

    def stop(self):
        if self._server:
            self._server.shutdown()
            self._server.server_close()
            self._server = None

    def __enter__(self):
        return self.start()

    def __exit__(self, *exc):
        self.stop()


def hanging(query, path):
    """A request that never answers: sleeps past every bound the helper has."""
    time.sleep(3600)
    return 200, {}, b"{}"


class _Everything(dict):
    """A route table that answers every path with the same handler."""

    def __init__(self, handler):
        super().__init__()
        self._handler = handler

    def get(self, path, default=None):
        return self._handler


def coingecko_routes(server):
    """The happy-path CoinGecko surface from the recorded fixtures."""
    server.route("/coins/markets", body=fixture("coingecko_markets.json"))
    server.route("/search", body=fixture("coingecko_search.json"))
    server.route("/coins/bitcoin/market_chart", body=fixture("coingecko_chart.json"))
    return server


def yahoo_routes(server):
    """The happy-path Yahoo surface from the recorded fixtures. Yahoo refuses
    requests without a real User-Agent, so the fake does too (429)."""
    # The seed watchlist's other symbols reuse the AAPL / EURUSD bodies so a
    # snapshot prices everything on first sight; only ZZZZQQ is unknown.
    charts = {
        "/v8/finance/chart/AAPL": "yahoo_chart_aapl.json",
        "/v8/finance/chart/MSFT": "yahoo_chart_aapl.json",
        "/v8/finance/chart/NVDA": "yahoo_chart_aapl.json",
        "/v8/finance/chart/HSBA.L": "yahoo_chart_hsba.json",
        "/v8/finance/chart/EURUSD=X": "yahoo_chart_eurusd.json",
        "/v8/finance/chart/GBPUSD=X": "yahoo_chart_eurusd.json",
        "/v8/finance/chart/USDJPY=X": "yahoo_chart_eurusd.json",
    }

    def guarded(name, status=200):
        def handler(query, path):
            ua = [r[2].get("user-agent", "") for r in server.requests][-1]
            if not ua.startswith("costafot.omarchy-markets/"):
                return 429, {}, b"Too Many Requests"
            if path == "/v8/finance/chart/AAPL" and query.get("range") == "5y":
                return 200, {}, fixture("yahoo_chart_5y.json")
            return status, {}, fixture(name)
        return handler

    for path, name in charts.items():
        server.handler(path, guarded(name))
    server.handler("/v8/finance/chart/ZZZZQQ", guarded("yahoo_chart_404.json", status=404))
    server.handler("/v8/finance/spark", guarded("yahoo_spark.json"))
    server.handler("/v1/finance/search", guarded("yahoo_search.json"))
    return server


# USD per one unit, the ECB fixings of 2026-09-02 (the recorded fixture).
FRANKFURTER_USD_PER_UNIT = {"USD": 1.0, "EUR": 1.0 / 0.86371, "GBP": 1.0 / 0.74167, "JPY": 1.0 / 159.6, "CHF": 1.25}


def frankfurter_routes(server):
    """Frankfurter's /v1/latest as observed live 2026-09-03: `rates` holds
    the requested symbols the ECB publishes, unknown ones are dropped
    silently, and a request with no known symbol (or an unknown base) is a
    404 {"message":"not found"}. Any base in the table works, so a test can
    report in EUR as well as USD."""
    table = FRANKFURTER_USD_PER_UNIT

    def latest(query, path):
        base = str(query.get("base") or "EUR").upper()
        wanted = [s.strip().upper() for s in str(query.get("symbols") or "").split(",") if s.strip()]
        if base not in table:
            return 404, {}, b'{"message":"not found"}'
        codes = wanted or [c for c in table if c != base]
        rates = {c: round(table[base] / table[c], 5) for c in codes if c in table and c != base}
        if not rates:
            return 404, {}, b'{"message":"not found"}'
        body = json.dumps({"amount": 1.0, "base": base, "date": "2026-09-02", "rates": rates}).encode("utf-8")
        return 200, {}, body

    server.handler("/v1/latest", latest)
    return server


if __name__ == "__main__":
    # A standalone server for trying the widget by hand:
    #   python3 tests/fakeserver.py --mode 429      # every request is throttled
    #   python3 tests/fakeserver.py --mode hang     # every request stalls (the helper's deadline)
    #   python3 tests/fakeserver.py --mode ok       # the recorded fixtures
    # then point the helper at it:
    #   MARKETS_COINGECKO_URL=http://127.0.0.1:PORT MARKETS_YAHOO_URL=http://127.0.0.1:PORT \
    #   MARKETS_FRANKFURTER_URL=http://127.0.0.1:PORT bin/markets snapshot
    import argparse
    import signal

    parser = argparse.ArgumentParser(description="Serve the recorded fixtures, or answer 429 to everything.")
    parser.add_argument("--mode", choices=("ok", "429", "hang"), default="ok")
    parser.add_argument("--retry-after", type=int, default=60,
                        help="Retry-After header in 429 mode; above 8 the helper gives up at once")
    opts = parser.parse_args()
    srv = FakeServer()
    if opts.mode == "429":
        def throttled(query, path):
            return 429, {"Retry-After": str(opts.retry_after)}, b'{"status":{"error_message":"throttled"}}'
        srv.handler("*", throttled)
        srv.routes = _Everything(throttled)
    elif opts.mode == "hang":
        srv.routes = _Everything(hanging)
    else:
        frankfurter_routes(yahoo_routes(coingecko_routes(srv)))
    srv.start()
    print(srv.base_url, flush=True)
    signal.signal(signal.SIGINT, lambda *a: srv.stop())
    try:
        while srv._server is not None:
            signal.pause()
    except (KeyboardInterrupt, AttributeError):
        pass
    srv.stop()
