"""When prices are downloaded again: market hours, closing price, manual refresh. No network, frozen clock."""
import datetime as dt
import threading
import time as real_time
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace

import pytest

from app import db, prices


def utc(s):
    return dt.datetime.fromisoformat(s + "+00:00").timestamp()


class Market:
    """Fake Yahoo: counts the downloads; the last trade is `traded`, or now."""

    def __init__(self):
        self.now, self.calls, self.traded, self.fail, self.currency = 0, [], None, False, "EUR"

    def at(self, s):
        self.now = utc(s)
        return self

    def quote(self, sym):
        self.calls.append(sym)
        if self.fail:
            raise OSError("offline")
        cur = "EUR" if sym.endswith("=X") else self.currency
        return {"symbol": sym, "last": 10.0, "prev": 9.0, "currency": cur, "time": int(self.traded or self.now)}

    def history(self, sym, start):
        self.calls.append(sym)
        if self.fail:
            raise OSError("offline")
        day = dt.datetime.fromtimestamp(self.traded or self.now, dt.timezone.utc).date().isoformat()
        return [(sym, day, 10.0, 10.0)], "EUR"

    def asks(self, sym="AAA1.MI", **kw):
        """Does a request now cause a download?"""
        n = len(self.calls)
        prices.quotes([sym], **kw)
        return len(self.calls) > n

    def asks_history(self, sym="AAA1.MI", **kw):
        n = len(self.calls)
        prices.ensure_history([sym], **kw)
        return len(self.calls) > n


@pytest.fixture
def mk(monkeypatch):
    m = Market()
    monkeypatch.setattr(prices, "time", SimpleNamespace(time=lambda: m.now))
    monkeypatch.setattr(prices, "_quote_one", m.quote)
    monkeypatch.setattr(prices, "_fetch_one", m.history)
    db.init(local=False)

    def clean():
        prices._quotes.clear()
        prices._hist_failed.clear()
        with db.cache() as c:
            c.execute("DELETE FROM price_cache")
            c.execute("DELETE FROM cache_meta")
    clean()
    yield m
    clean()


# 2026-01-14 is a Wednesday; Milan is UTC+1 in winter: open 08:00-16:30 UTC, settled at 17:00 UTC
def test_open_market_reuses_quote_for_15_minutes(mk):
    assert mk.at("2026-01-14T10:00").asks()
    assert not mk.at("2026-01-14T10:14").asks()
    assert mk.at("2026-01-14T10:15").asks()


def test_one_quote_after_the_close_then_none_until_opening(mk):
    assert mk.at("2026-01-14T16:29").asks()
    assert mk.at("2026-01-14T16:50").asks()       # closed, but the official price may still be missing
    assert mk.at("2026-01-14T17:05").asks()       # this is the closing price
    assert not mk.at("2026-01-14T23:30").asks()
    assert not mk.at("2026-01-15T07:59").asks()
    assert mk.at("2026-01-15T08:00").asks()


def test_weekend_is_closed(mk):
    assert mk.at("2026-01-16T17:00").asks()       # Friday, settled
    assert not mk.at("2026-01-17T12:00").asks()
    assert not mk.at("2026-01-19T07:59").asks()
    assert mk.at("2026-01-19T08:00").asks()


def test_summer_time(mk):
    # Europe changes on 2026-03-29: Monday the 30th opens at 07:00 UTC, not 08:00
    assert mk.at("2026-03-27T17:00").asks()
    assert not mk.at("2026-03-30T06:59").asks()
    assert mk.at("2026-03-30T07:00").asks()


@pytest.mark.parametrize("sym, opens, settled", [
    ("AAA1.DE", "08:00", "17:00"), ("AAA1.PA", "08:00", "17:00"), ("AAA1.AS", "08:00", "17:00"),
    ("AAA1.L", "08:00", "17:00"), ("BIT:IT0000000000", "08:00", "17:00"), ("AAA1", "14:30", "21:30"),
    ("AAA-B", "14:30", "21:30"),
])
def test_hours_by_market(mk, sym, opens, settled):
    mk.at(f"2026-01-14T{settled}").asks(sym)
    assert prices._quotes[sym][1] == utc(f"2026-01-15T{opens}")
    prices._quotes.clear()
    mk.now -= 60
    mk.asks(sym)
    assert prices._quotes[sym][1] == mk.now + prices.QUOTE_TTL


def test_currencies_stop_at_weekend_crypto_and_unknown_markets_do_not_go_stale(mk):
    assert mk.at("2026-01-14T03:00").asks("USDEUR=X") and mk.at("2026-01-14T03:15").asks("USDEUR=X")
    assert mk.at("2026-01-17T01:00").asks("USDEUR=X") and not mk.at("2026-01-18T20:00").asks("USDEUR=X")
    assert mk.at("2026-01-17T12:00").asks("ZZZ-EUR") and mk.at("2026-01-17T12:15").asks("ZZZ-EUR")
    assert mk.at("2026-01-14T03:00").asks("AAA1.XX") and mk.at("2026-01-14T03:15").asks("AAA1.XX")


def test_missing_closing_price_is_asked_again(mk):
    mk.traded = utc("2026-01-13T16:00")           # Yahoo still shows the day before
    assert mk.at("2026-01-14T17:00").asks()
    assert not mk.at("2026-01-14T19:59").asks()
    assert mk.at("2026-01-14T20:00").asks()


def test_force_downloads_at_most_once_a_minute(mk):
    mk.at("2026-01-17T12:00")
    assert mk.asks() and not mk.asks(force=True)
    mk.now += 60
    assert not mk.asks() and mk.asks(force=True) and not mk.asks(force=True)


def test_failure_keeps_the_old_quote_and_waits_a_minute(mk):
    mk.at("2026-01-14T10:00").asks()
    mk.fail = True
    mk.at("2026-01-14T10:15")
    assert mk.asks() and not mk.asks()
    assert prices.quotes(["AAA1.MI"])["AAA1.MI"]["last"] == 10
    mk.now += 60
    assert mk.asks()


def test_exchange_rate_is_remembered_too(mk):
    mk.currency = "USD"
    mk.at("2026-01-14T15:00")
    assert prices.quotes(["AAA1", "AAA2"])["AAA1"]["last_eur"] == 100
    prices.quotes(["AAA1", "AAA2"])
    assert sorted(mk.calls) == ["AAA1", "AAA2", "USDEUR=X"]


def test_same_symbol_asked_together_is_downloaded_once(mk, monkeypatch):
    def slow(*a):
        real_time.sleep(0.05)
        return fetch(*a)
    for name, fetch_ in (("_quote_one", mk.quote), ("_fetch_one", mk.history)):
        fetch = fetch_
        monkeypatch.setattr(prices, name, slow)
        mk.at("2026-01-14T10:00").calls.clear()
        ask = prices.quotes if name == "_quote_one" else prices.ensure_history
        gate = threading.Barrier(6)
        with ThreadPoolExecutor(6) as ex:
            list(ex.map(lambda _: (gate.wait(), ask(["AAA1.MI"])), range(6)))
        assert mk.calls == ["AAA1.MI"]


def test_quote_memory_is_bounded(mk, monkeypatch):
    monkeypatch.setattr(prices, "MAX_QUOTES", 3)
    mk.at("2026-01-14T10:00")
    assert len(prices.quotes([f"AAA{i}.MI" for i in range(9)])) == 9
    assert len(prices._quotes) == 3


def test_seconds_until_prices_expire(mk):
    mk.at("2026-01-14T10:00")
    assert prices.quotes_expire_in([]) is None and prices.quotes_expire_in(["AAA1.MI"]) == 0
    mk.asks()
    mk.now += 100
    assert prices.quotes_expire_in(["AAA1.MI"]) == 800
    mk.at("2026-01-14T17:00").asks()
    assert prices.quotes_expire_in(["AAA1.MI"]) == 15 * 3600
    mk.currency = "USD"                            # New York closed, but the exchange rate still moves
    mk.at("2026-01-14T22:00").asks("AAA1")
    assert prices.quotes_expire_in(["AAA1"]) == 900


def test_history_waits_for_a_new_close(mk):
    assert mk.at("2026-01-14T10:00").asks_history()
    assert not mk.at("2026-01-14T16:59").asks_history()   # 7 hours later, no new close yet
    assert mk.at("2026-01-14T17:00").asks_history()
    assert not mk.at("2026-01-15T16:59").asks_history()
    assert mk.at("2026-01-16T17:00").asks_history()
    assert not mk.at("2026-01-19T16:59").asks_history()   # weekend and Monday's session


def test_history_retries_when_the_last_close_is_missing(mk):
    mk.traded = utc("2026-01-13T16:00")
    assert mk.at("2026-01-14T17:00").asks_history()
    assert not mk.at("2026-01-14T19:59").asks_history()
    assert mk.at("2026-01-14T20:00").asks_history()


def test_history_force_and_failure_wait_a_minute(mk):
    mk.at("2026-01-17T12:00")
    assert mk.asks_history() and not mk.asks_history(force=True)
    mk.now += 60
    assert mk.asks_history(force=True)
    mk.fail = True
    mk.now += 60
    assert mk.asks_history(force=True) and not mk.asks_history(force=True)
    assert mk.asks_history("AAA2.MI") and not mk.asks_history("AAA2.MI")


def test_history_stays_incremental(mk, monkeypatch):
    starts = []
    monkeypatch.setattr(prices, "_fetch_one", lambda s, st: (starts.append(st), mk.history(s, st))[1])
    mk.at("2026-01-14T17:00").asks_history()
    mk.at("2026-01-15T17:00").asks_history()
    assert starts == [prices.HIST_START, "2026-01-04"]


@pytest.mark.parametrize("name,kind,country,expected", [
    ("Vanguard FTSE All-World UCITS ETF USD Accumulation", "ETF", None, ("Azionario", "Globale", "Mondo")),
    ("Xtrackers MSCI World UCITS ETF Class 1C Acc", "ETF", None, ("Azionario", "Sviluppati", "Mondo sviluppato")),
    ("iShares Core MSCI EM IMI UCITS ETF USD (Acc)", "ETF", None, ("Azionario", "Emergenti", "Paesi emergenti")),
    ("Xtrackers II Eurozone Government Bond UCITS ETF 1D EUR", "ETF", None, ("Obbligazionario", "Obbligazioni", "Governativo Eurozona")),
    ("iShares J.P. Morgan USD EM Bond UCITS ETF", "ETF", None, ("Obbligazionario", "Obbligazioni", "Obbligazioni")),
    ("Vanguard S&P 500 UCITS ETF", "ETF", None, ("Azionario", "Sviluppati", "Stati Uniti")),
    ("Xtrackers MSCI Brazil UCITS ETF", "ETF", None, ("Azionario", "Emergenti", "America Latina")),
    ("Invesco Physical Gold ETC", "ETF", None, ("Materie prime", "Altro", "Materie prime")),
    ("VanEck Gold Miners UCITS ETF", "ETF", None, ("Azionario", "Globale", "Mondo")),
    ("Apple Inc.", "EQUITY", "United States", ("Azionario", "Sviluppati", "Stati Uniti")),
    ("World Kinect Corporation", "EQUITY", None, None),  # a company: the words of the funds do not count
    ("Fondo Senza Indizi", "ETF", None, None)])
def test_class_and_region_are_guessed_from_the_name(name, kind, country, expected):
    assert prices._classify(name, kind, country) == expected


def test_details_survive_a_yahoo_that_refuses(monkeypatch):
    class Refused:
        def __init__(self, sym):
            pass

        @property
        def info(self):
            raise OSError("401")

        def get_history_metadata(self):
            return {"longName": "Fondo Inventato MSCI World", "instrumentType": "ETF"}
    monkeypatch.setattr(prices.yf, "Ticker", Refused)
    d = prices.details("AAA1.MI")
    assert (d["name"], d["instrument"], d["ter"], d["region"]) == ("Fondo Inventato MSCI World", "ETF", None, "Mondo sviluppato")
    monkeypatch.setattr(Refused, "get_history_metadata", lambda self: {})
    assert prices.details("AAA1.MI") == {}


def test_milan_answers_when_yahoo_does_not(monkeypatch):
    def refused(sym):
        raise OSError("429")
    asked = []
    monkeypatch.setattr(prices, "_yahoo_quote", refused)
    monkeypatch.setattr(prices, "currency_of", lambda s: "EUR")
    monkeypatch.setattr(prices, "_bit_series", lambda key, sample, frame, market="MOT": asked.append((key, market)) or ([("2026-01-13", 9.0), ("2026-01-14", 10.0)] if sample == "1d" else []))
    q = prices._quote_one("AAA1.MI")
    assert (q["symbol"], q["last"], q["prev"], q["currency"]) == ("AAA1.MI", 10.0, 9.0, "EUR") and asked[0] == ("AAA1", "MTA")
    assert prices._quote_one("AAA1.DE") is None  # another exchange: never the price of Milan in its place


def test_old_price_is_marked_when_nobody_answers(mk):
    assert mk.at("2026-01-14T10:00").asks() and not prices.late(["AAA1.MI"])
    mk.fail = True
    assert mk.at("2026-01-14T10:20").asks() and prices.late(["AAA1.MI", "BBB1.MI"]) == {"AAA1.MI"}
    assert prices.quotes(["AAA1.MI"])["AAA1.MI"]["last"] == 10.0
    mk.fail = False
    assert mk.at("2026-01-14T10:40").asks() and not prices.late(["AAA1.MI"])


def test_no_answer_is_not_the_same_as_not_found(monkeypatch):
    class Search:
        def __init__(self, q, max_results=8):
            if q == "GIU":
                raise OSError("down")
            self.quotes = [{"symbol": "MUTO.MI"}] if q == "MUTO" else []
    monkeypatch.setattr(prices.yf, "Search", Search)
    monkeypatch.setattr(prices, "_load_quotes", lambda s, force=False: {x: None for x in s})
    assert prices.resolve("NIENTE", strict=True) == [] and prices.resolve("GIU") == []
    for q in ("GIU", "MUTO"):
        with pytest.raises(prices.NoAnswer):
            prices.resolve(q, strict=True)


def test_isin_is_found_in_milan_without_yahoo(monkeypatch):
    def down(*a, **k):
        raise OSError("down")
    monkeypatch.setattr(prices.yf, "Search", down)
    monkeypatch.setattr(prices, "_milan_symbols", lambda isin: ["AAA1.MI"])
    monkeypatch.setattr(prices, "_load_quotes", lambda s, force=False: {x: {"last": 5.0, "currency": "EUR"} if x == "AAA1.MI" else None for x in s})
    assert [c["symbol"] for c in prices.resolve("IE0000000001", strict=True)] == ["AAA1.MI"]
