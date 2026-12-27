"""The browser must always pick up a new build: the page is re-checked on every
visit, while content-hashed build files can be cached for good."""

import dataclasses

from fastapi.testclient import TestClient

from tumi.app import create_app
from tumi.config import load_settings


def test_new_builds_are_never_hidden_by_the_browser_cache(tmp_path):
    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text('<script src="/assets/index-abc123.js"></script>')
    (dist / "assets" / "index-abc123.js").write_text("console.log(1)")
    (dist / "favicon.svg").write_text("<svg/>")
    settings = dataclasses.replace(load_settings(), mode="live", data_dir=tmp_path, frontend_dist=dist,
                                   database_url=f"sqlite:///{(tmp_path / 'c.db').as_posix()}")
    client = TestClient(create_app(settings))
    for page in ("/", "/login", "/handovers", "/favicon.svg"):
        r = client.get(page)
        assert r.status_code == 200 and r.headers["cache-control"] == "no-cache", page
    asset = client.get("/assets/index-abc123.js")
    assert asset.status_code == 200 and "immutable" in asset.headers["cache-control"]
    health = client.get("/api/health")
    assert health.headers["cache-control"] == "no-store"
    assert health.json() == {"ok": True, "mode": "live", "version": "0.2.0"}
