"""manifest.json is the only place the settings are typed and bounded (the
shell does not render its schema; the Settings page and the helper repeat
the lists by hand). These tests tie the three copies together so a drift
between them fails here, not in a user's bar."""

import json
import os
import re
import tempfile
import unittest

import _paths  # noqa: F401
from _paths import ROOT
from marketslib import LEGACY_PLUGIN_IDS, PLUGIN_ID, fmt, repo
from marketslib.models import Instrument
from marketslib.repo import Repository, Settings
from test_repo import FakeCrypto

with open(os.path.join(ROOT, "manifest.json"), encoding="utf-8") as f:
    MANIFEST = json.load(f)
WIDGET = MANIFEST["barWidget"]
SCHEMA = {e["key"]: e for e in WIDGET["schema"]}
# Store.qml's helperSettingKeys: what the panel sends the helper.
HELPER_KEYS = ["strip", "stripShowPrice", "stripMax", "portfolioCurrency", "showRateLimitErrors"]


def read(name):
    with open(os.path.join(ROOT, name), encoding="utf-8") as f:
        return f.read()


class ManifestMatchesTheHelper(unittest.TestCase):
    def test_defaults_are_the_helpers_defaults(self):
        for key, value in repo.SETTING_DEFAULTS.items():
            self.assertEqual(WIDGET["defaults"][key], value, key)
            self.assertEqual(SCHEMA[key]["defaultValue"], value, key)
        self.assertEqual(list(WIDGET["defaults"]), [e["key"] for e in WIDGET["schema"]])
        self.assertEqual(WIDGET["defaults"]["refreshMinutes"], 10)

    def test_schema_covers_every_key_the_store_sends(self):
        self.assertTrue(set(HELPER_KEYS) <= set(SCHEMA), set(HELPER_KEYS) - set(SCHEMA))
        self.assertEqual(set(HELPER_KEYS), set(repo.SETTING_DEFAULTS))
        self.assertEqual(set(SCHEMA) - set(HELPER_KEYS), {"refreshMinutes"})

    def test_currency_options_are_the_codes_fmt_prints(self):
        options = SCHEMA["portfolioCurrency"]["options"]
        self.assertEqual(set(options), set(fmt.SYMBOLS))
        self.assertEqual(len(options), len(set(options)))
        self.assertEqual(options[0], "USD")

    def test_strip_options_are_the_modes_the_helper_builds(self):
        expected = {
            "favorites": ["BTC", "ETH", "SOL"],
            "watchlist": ["AAPL", "MSFT", "NVDA", "BTC", "ETH", "SOL", "EURUSD", "GBPUSD", "USDJPY"],
            "portfolio": ["PORTFOLIO"],
            "favorites+portfolio": ["PORTFOLIO", "BTC", "ETH", "SOL"],
        }
        self.assertEqual(list(expected), SCHEMA["strip"]["options"])
        with tempfile.TemporaryDirectory() as tmp:
            for mode, symbols in expected.items():
                r = Repository(Settings({"strip": mode, "stripMax": 12}), directory=tmp)
                r.providers = [FakeCrypto()]
                r.portfolio.set(Instrument("BTC", "Bitcoin", "crypto"), 1)
                doc = r.snapshot(now=1000, max_age=0)
                self.assertEqual([e["symbol"] for e in doc["strip"]], symbols, mode)

    def test_integer_bounds_match_the_page(self):
        self.assertEqual((SCHEMA["stripMax"]["min"], SCHEMA["stripMax"]["max"]), (1, 12))
        self.assertEqual((SCHEMA["refreshMinutes"]["min"], SCHEMA["refreshMinutes"]["max"]), (0, 120))
        for key in ("stripMax", "refreshMinutes"):
            self.assertEqual(SCHEMA[key]["type"], "integer")
        for key in ("stripShowPrice", "showRateLimitErrors"):
            self.assertEqual(SCHEMA[key]["type"], "boolean")
        for key in ("strip", "portfolioCurrency"):
            self.assertEqual(SCHEMA[key]["type"], "enum")


class ManifestMatchesThePanel(unittest.TestCase):
    """Panel.qml repeats the defaults, the options and the provider links."""

    def setUp(self):
        self.panel = read("Panel.qml")

    def test_panel_defaults_are_the_manifest_defaults(self):
        m = re.search(r"settingsDefaults:\s*\(\{(.*?)\}\)", self.panel, re.S)
        self.assertIsNotNone(m, "Panel.qml has no settingsDefaults literal")
        literal = "{" + re.sub(r"(\w+)\s*:", r'"\1":', m.group(1)) + "}"
        self.assertEqual(json.loads(literal), WIDGET["defaults"])

    def test_panel_offers_every_manifest_option(self):
        for code in SCHEMA["portfolioCurrency"]["options"]:
            self.assertIn(f'value: "{code}"', self.panel, code)
        for mode in SCHEMA["strip"]["options"]:
            self.assertIn(f'value: "{mode}"', self.panel, mode)
        for lo, hi in ((SCHEMA["stripMax"]["min"], SCHEMA["stripMax"]["max"]),
                       (SCHEMA["refreshMinutes"]["min"], SCHEMA["refreshMinutes"]["max"])):
            self.assertIn(f"from: {lo}; to: {hi}", self.panel)

    def test_panel_credits_every_provider_by_its_own_url(self):
        from marketslib.providers.coingecko import CoinGecko
        from marketslib.providers.frankfurter import Frankfurter
        from marketslib.providers.yahoo import Yahoo
        for provider in (Yahoo, CoinGecko, Frankfurter):
            self.assertIn(provider.attribution["url"], self.panel, provider.id)
            self.assertIn(provider.attribution["label"], self.panel, provider.id)


class GlyphsSurviveEditing(unittest.TestCase):
    """Nerd Font glyphs are private-use characters; some editors and tools
    strip them and leave an empty string behind with no error. The strip's
    class glyph and pause mark were empty from 0.2.0 to 1.0.1 that way."""

    PUA = re.compile("[\ue000-\uf8ff]")

    def test_panel_keeps_its_literal_glyphs(self):
        self.assertEqual(len(self.PUA.findall(read("Panel.qml"))), 9)

    def test_bar_glyphs_are_escapes_and_not_empty(self):
        bar = read("BarWidget.qml")
        glyph = re.search(r'property string glyph: "([^"]*)"', bar)
        pause = re.search(r'property string pauseMark: "([^"]*)"', bar)
        self.assertEqual(glyph.group(1), "\\uf201")
        self.assertEqual(pause.group(1), " \\uf04c ")
        self.assertIn('advanceWidth(pauseMark)', bar)
        self.assertIn('text: pauseMark', bar)


class PluginIdIsOneValue(unittest.TestCase):
    """The ID names the IPC target and the state dir, and the marketplace
    retires a delisted one for good (`costafot.markets`, December 2026)."""

    def test_helper_and_qml_use_the_manifest_id(self):
        self.assertEqual(MANIFEST["id"], PLUGIN_ID)
        bar = read("BarWidget.qml")
        self.assertIn('moduleName: "%s"' % PLUGIN_ID, bar)
        self.assertIn('target: "%s"' % PLUGIN_ID, bar)
        self.assertIn('moduleName: "%s"' % PLUGIN_ID, read("Panel.qml"))

    def test_the_retired_id_is_gone_from_the_code(self):
        self.assertNotIn(PLUGIN_ID, LEGACY_PLUGIN_IDS)
        for name in ("BarWidget.qml", "Panel.qml", "Store.qml", "Chart.qml"):
            for old in LEGACY_PLUGIN_IDS:
                self.assertNotIn('"%s"' % old, read(name), name)


class ColorIsQualified(unittest.TestCase):
    """Qt 6.12 (Omarchy 4.5 / 4.6+) has its own QtQuick `Color` that shadows
    qs.Commons' singleton. The marketplace's compat check
    (`qt612-unqualified-color`) fails any bare `Color.*` outside comments
    and strings, and that failure is what got 1.1.0 delisted."""

    BARE = re.compile(r"(?<![.\w$])Color\.\w")

    @staticmethod
    def code(text):
        """The text with comments removed and string literals emptied."""
        out, i, n = [], 0, len(text)
        while i < n:
            c = text[i]
            if text.startswith("//", i):
                i = text.find("\n", i)
                i = n if i < 0 else i
            elif text.startswith("/*", i):
                i = text.find("*/", i + 2)
                i = n if i < 0 else i + 2
            elif c in "\"'`":
                j = i + 1
                while j < n and text[j] != c:
                    j += 2 if text[j] == "\\" else 1
                out.append(c + c)
                i = j + 1
            else:
                out.append(c)
                i += 1
        return "".join(out)

    def test_no_bare_color_in_any_qml(self):
        for name in sorted(f for f in os.listdir(ROOT) if f.endswith(".qml")):
            text = read(name)
            self.assertIsNone(self.BARE.search(self.code(text)), name)
            if "Commons.Color." in text:
                self.assertIn("import qs.Commons as Commons", text, name)


if __name__ == "__main__":
    unittest.main()
