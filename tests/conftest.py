import os
import tempfile

d = tempfile.mkdtemp()
os.environ["PORTFOLIO_DB"] = os.path.join(d, "p.db")
os.environ["PRICE_CACHE_DB"] = os.path.join(d, "c.db")
for k in ("FIREBASE_PROJECT_ID", "FIREBASE_API_KEY", "DATA_KEY", "PRIVACY_NAME", "PRIVACY_EMAIL"):
    os.environ.pop(k, None)
