"""Builds app/demo.json, the sample portfolio offered to a new account: python -m scripts.demo

Invented purchases (1,000 euros a month, 60/20/20) at the real closing prices of the first trading day of each month.
Run it with a temporary PORTFOLIO_DB and PRICE_CACHE_DB: it only needs the public prices."""
import json
import re
from pathlib import Path

from app import analytics, db, insights, prices

START, END, MONTHLY = "2024-01", "2026-12", 1000
FUNDS = [  # weight %, then the fields of the asset
    (60, {"isin": "IE00BJ0KDQ92", "name": "Xtrackers MSCI World UCITS ETF 1C", "symbol": "XDWD.DE", "ter": 0.12,
          "asset_class": "Azionario", "area": "Sviluppati", "region": "Mondo sviluppato"}),
    (20, {"isin": "IE00BKM4GZ66", "name": "iShares Core MSCI EM IMI UCITS ETF", "symbol": "EIMI.MI", "ter": 0.18,
          "asset_class": "Azionario", "area": "Emergenti", "region": "Paesi emergenti"}),
    (20, {"isin": "LU0643975591", "name": "Xtrackers II Eurozone Government Bond UCITS ETF 1D", "symbol": "X03F.DE", "ter": 0.09,
          "asset_class": "Obbligazionario", "area": "Obbligazioni", "region": "Governativo Eurozona"}),
]


def main():
    db.init(local=False)
    symbols = [a["symbol"] for _, a in FUNDS]
    prices.ensure_history(symbols)
    closes = prices.closes(symbols, adjusted=False)
    out = []
    for w, a in FUNDS:
        s = closes[a["symbol"]].dropna()[START:END]
        txs, qty, spent = [], 0, 0.0
        for n, (day, price) in enumerate(s.groupby(s.index.to_period("M")).head(1).items(), 1):
            q = round((MONTHLY * n * w / 100 - spent) / price)  # whole units; the change goes to the next months
            if q > 0:
                qty, spent = qty + q, spent + q * price
                txs.append([day.date().isoformat(), "BUY", q, round(price, 4)])
        with db.cache() as c:
            r = c.execute("SELECT date, close, adjclose / close FROM price_cache WHERE symbol=? AND date>=? AND date<=? ORDER BY date",
                          (a["symbol"], START, END + "-31")).fetchall()
        for (_, before, x), (day, _, y) in zip(r, r[1:]):  # distributions, read from the adjusted closes as prices.distributions does
            if 1 - x / y > 0.001:
                held = sum(t[2] for t in txs if t[1] == "BUY" and t[0] < day)
                net = held * before * (1 - x / y) * (1 - insights.tax_rate({**a, "instrument": "ETF", "tax_rate": None}))
                txs.append([day, "DIV", 0, round(net, 2)])
        out.append({**a, "name": a["name"] + " (esempio)", "transactions": sorted(txs)})
        print(a["symbol"], qty, round(spent), "value", round(qty * s.iloc[-1]))
    data = {"about": "Portafoglio di esempio con acquisti inventati. Non è un consiglio di investimento.",
            "source": f"Prezzi di chiusura in euro pubblicati da Yahoo Finance, letti il {analytics.today()}. Distribuzioni nette stimate dagli stessi prezzi.",
            "strategy": {"name": "Esempio 60/20/20", "targets": {a["region"]: w for w, a in FUNDS}}, "assets": out}
    text = json.dumps(data, ensure_ascii=False, indent=1)
    text = re.sub(r'\[\s+("\d{4}-\d\d-\d\d"),\s+("\w+"),\s+([\d.]+),\s+([\d.]+)\s+\]', r"[\1, \2, \3, \4]", text)  # one line for each movement
    (Path(__file__).parents[1] / "app" / "demo.json").write_text(text + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
