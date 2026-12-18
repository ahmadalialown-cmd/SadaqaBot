"""Offline tests for the Instagram Login mode of bot/graph.py (requests is mocked)."""
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "bot"))

import graph  # noqa: E402


class Resp:
    def __init__(self, data):
        self._d = data

    def json(self):
        return self._d


def test_instagram_mode_hosts_and_publish():
    os.environ.update(IG_API="instagram", IG_TOKEN="IGAAfake", IG_USER_ID="17841446695660671")
    calls = []

    def req(method, url, params=None, timeout=None):
        calls.append((method, url))
        if url.endswith("/me"):
            return Resp({"user_id": "17841446695660671", "username": "9d8h0garyh"})
        if url.endswith("/media"):
            return Resp({"id": "C1"})
        if url.endswith("/C1"):
            return Resp({"status_code": "FINISHED"})
        if url.endswith("/media_publish"):
            return Resp({"id": "M1"})
        if url.endswith("/content_publishing_limit"):
            return Resp({"data": [{"quota_usage": 2, "config": {"quota_total": 50}}]})
        return Resp({"error": {"code": 100, "message": "unexpected " + url}})
    old = graph.requests.request
    graph.requests.request = req
    try:
        assert graph.token_status()[0] is True
        assert graph.username() == "9d8h0garyh"
        assert graph.publish(image_url="https://x/y.png", caption="c", kind="story") == "M1"
        assert graph.publishing_quota() == (2, 50)
        assert all(u.startswith("https://graph.instagram.com/") for _, u in calls), calls
    finally:
        graph.requests.request = old


def test_facebook_mode_still_uses_graph_facebook():
    os.environ["IG_API"] = "facebook"
    try:
        assert graph.base().startswith("https://graph.facebook.com/")
    finally:
        os.environ["IG_API"] = "instagram"


def test_fb_crosspost_refused_in_instagram_mode():
    os.environ["IG_API"] = "instagram"
    try:
        graph.fb_photo("u", "c")
        assert False
    except graph.GraphError as e:
        assert e.kind == "permission"


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
