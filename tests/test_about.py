"""Page about the app and privacy: readable before the login, and nothing taken from a font service."""
import re

from fastapi.testclient import TestClient

from app import main
from test_cloud import env  # noqa: F401 (fixture)


def check(cl):
    r = cl.get("/informazioni")
    assert r.status_code == 200 and "Non è consulenza finanziaria" in r.text
    assert "/informazioni" in cl.get("/").text
    csp = r.headers["content-security-policy"]
    assert "font-src 'self'" in csp and "fonts.g" not in csp
    style = re.search(r'href="(/static/dist/style-[^"]+)"', r.text)[1]
    fonts = re.findall(r"url\((/static/fonts/[^)]+)\)", cl.get(style).text)
    assert len(fonts) == 3 and all(cl.get(f).content[:4] == b"wOF2" for f in fonts)
    assert "set-cookie" not in r.headers


def test_local():
    check(TestClient(main.app, base_url="http://127.0.0.1"))


def test_online_without_login(env):  # noqa: F811
    cl, _ = env
    check(cl)
    assert cl.get("/api/portfolio").status_code == 401
