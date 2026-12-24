"""What the browser may keep: hashed files for a year, the pages only after asking again."""
import re

import pytest
from starlette.testclient import TestClient

from app import main


@pytest.mark.parametrize("page", ["/", "/informazioni"])
def test_unchanged_page_is_not_sent_again(page):
    cl = TestClient(main.app, base_url="http://localhost")
    first = cl.get(page)
    assert first.status_code == 200 and first.headers["cache-control"] == "no-cache" and "text/html" in first.headers["content-type"]
    again = cl.get(page, headers={"If-None-Match": first.headers["etag"]})
    assert again.status_code == 304 and not again.content and "script-src" in again.headers["content-security-policy"]


def test_only_hashed_files_are_kept_for_a_year():
    cl = TestClient(main.app, base_url="http://localhost")
    files = re.findall(r'"(/static/dist/[^"]+)"', cl.get("/").text)
    assert files and all("immutable" in cl.get(f).headers["cache-control"] for f in files)
    assert cl.get("/static/icon.svg").headers["cache-control"] == "no-cache"
    assert "immutable" not in cl.get("/static/dist/gone-00000000.js").headers["cache-control"]
