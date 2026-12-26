"""Page about the app and privacy: readable before the login, and nothing taken from a font service."""
import re

import pytest
from fastapi.testclient import TestClient

from app import cloud, lang, main
from test_cloud import env  # noqa: F401 (fixture)
from test_lang import said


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


@pytest.mark.parametrize("code", lang.LANGS)
def test_controller_in_each_language(env, monkeypatch, code):  # noqa: F811
    monkeypatch.setattr(cloud, "CONTROLLER", ("Nome <Inventato> {1}", "titolare@example.com"))
    page = env[0].get("/informazioni", headers={"Accept-Language": code}).text
    want = said(code, 'Il titolare del trattamento è <b>{0}</b>. Per qualsiasi domanda o richiesta sui tuoi dati scrivi a <a href="mailto:{1}">{1}</a>.',
                "Nome &lt;Inventato&gt; {1}", "titolare@example.com")
    assert re.search(r'<section id="privacy">.*?<div>\s*<p>' + re.escape(want) + "</p>", page, re.S) and "titolare -->" not in page
