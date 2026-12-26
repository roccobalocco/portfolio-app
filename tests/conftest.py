import os
import tempfile

from starlette.testclient import TestClient

d = tempfile.mkdtemp()
os.environ["PORTFOLIO_DB"] = os.path.join(d, "p.db")
os.environ["PRICE_CACHE_DB"] = os.path.join(d, "c.db")
for k in ("FIREBASE_PROJECT_ID", "FIREBASE_API_KEY", "DATA_KEY", "PRIVACY_NAME", "PRIVACY_EMAIL"):
    os.environ.pop(k, None)

_init = TestClient.__init__


def _italian(self, *args, **kwargs):  # the tests read Italian texts
    _init(self, *args, **kwargs)
    self.headers.setdefault("Accept-Language", "it")


TestClient.__init__ = _italian
