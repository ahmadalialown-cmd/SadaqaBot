"""Schedule posts + stories through Buffer (no Facebook Page needed).

Runs daily: fills the free Buffer queue (10 waiting posts) with the next calm-mode items at
their prayer times; Buffer publishes them. Needs the secret BUFFER_TOKEN; stop it with
buffer_paused: true in config.yaml. --dry-run only prints. State: state/buffer.json
"""
import argparse
import os
import sys
from datetime import datetime, timedelta, timezone

import requests
import yaml

import health
import ramp
from prayer import TZ
from publish import ROOT, ensure_media, load_json, save_json

STATE = ROOT / "state" / "buffer.json"
QUEUE_MAX = 10          # free plan: waiting posts per channel
LEAD = timedelta(minutes=20)
HORIZON = timedelta(days=4)
FEED_FROM = "2027-01-23"   # feed posts up to 2027-01-22 are already scheduled inside Instagram
CREATE = """mutation($input: CreatePostInput!) { createPost(input: $input) {
  ... on PostActionSuccess { post { id } } ... on MutationError { message } } }"""
POSTS = """query($input: PostsInput!) { posts(input: $input) {
  edges { node { id dueAt status } } } }"""


def gql(query, **variables):
    r = requests.post("https://api.buffer.com", timeout=60, json={"query": query, "variables": variables},
                      headers={"Authorization": f"Bearer {os.environ['BUFFER_TOKEN'].strip()}"})
    try:
        d = r.json()
    except ValueError:
        raise RuntimeError(f"Buffer HTTP {r.status_code}")
    if d.get("errors") or not d.get("data"):
        raise RuntimeError(f"Buffer HTTP {r.status_code}: {str(d.get('errors') or d)[:300]}")
    return d["data"]


def find_channel(username):
    seen = []
    for o in gql("{ account { organizations { id } } }")["account"]["organizations"]:
        q = "query($input: ChannelsInput!) { channels(input: $input) { id name service } }"
        for c in gql(q, input={"organizationId": o["id"]})["channels"]:
            seen.append(f"{c['service']}:{c['name']}")
            if c["service"] == "instagram" and (c["name"] or "").lstrip("@").lower() == username.lower():
                return o["id"], c["id"]
    raise RuntimeError(f"@{username} is not connected in Buffer (found: {seen})")


def posts(org, ch, statuses, direction):
    d = gql(POSTS, input={"organizationId": org, "sort": [{"field": "dueAt", "direction": direction}],
                          "filter": {"status": statuses, "channelIds": [ch]}})
    return [e["node"] for e in d["posts"]["edges"]]


def minute(iso):
    return datetime.fromisoformat(iso.replace("Z", "+00:00")).astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M")


def pick(items, done, taken, now, room):
    out = [x for x in items if ramp.calm_allowed(x) and x["status"] != "rejected" and x["id"] not in done
           and (x["kind"] == "story" or x["date"] >= FEED_FROM)
           and minute(x["time"]) not in taken
           and now + LEAD <= datetime.fromisoformat(x["time"]) <= now + HORIZON]
    return sorted(out, key=lambda x: x["time"])[:max(room, 0)]


def post_input(x, ch):
    story = x["kind"] == "story"
    return {"channelId": ch, "text": "" if story else x.get("caption", "").replace("وَغَسِلْهُ", "وَاغْسِلْهُ"),
            "schedulingType": "automatic", "mode": "customScheduled",
            "dueAt": minute(x["time"]) + ":00.000Z", "assets": [{"image": {"url": x["_url"]}}],
            "metadata": {"instagram": {"type": "story" if story else "post", "shouldShareToFeed": not story}}}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    cfg = yaml.safe_load((ROOT / "config.yaml").read_text(encoding="utf-8"))
    if cfg.get("buffer_paused") or not os.environ.get("BUFFER_TOKEN"):
        print("buffer_paused or no BUFFER_TOKEN — nothing to do.")
        return 0
    if not a.dry_run:
        import topup
        topup.main()
    bank = load_json(ROOT / "data" / "bank.json", {"items": []})
    state = load_json(STATE, {"sent": {}, "reported": []})
    org, ch = find_channel(cfg["instagram_username"])
    waiting = posts(org, ch, ["scheduled", "sending"], "asc")
    recent = posts(org, ch, ["sent", "error"], "desc")
    bad = [p["id"] for p in recent if p["status"] == "error" and p["id"] not in state["reported"]]
    if bad and not a.dry_run:
        health.notify("⚠️ SadaqaBot: منشور ما نزل من Buffer", f"عدد {len(bad)} — افتح Buffer وشوف السبب.")
        state["reported"] += bad
    taken = {minute(p["dueAt"]) for p in waiting + recent if p.get("dueAt")}
    todo = pick(bank["items"], state["sent"], taken, datetime.now(TZ), QUEUE_MAX - len(waiting))
    print(f"channel ok — waiting in Buffer: {len(waiting)}, adding: {len(todo)}")
    if a.dry_run:
        for x in todo:
            print(f"  DRY {x['time'][:16]} {x['kind']} {x['id']}")
        return 0
    failed = 0
    if todo:
        ensure_media(todo, push=bool(os.environ.get("GITHUB_ACTIONS")))
    for x in todo:
        try:
            if requests.head(x["_url"], timeout=20).status_code != 200:
                raise RuntimeError("image URL is not public yet")
            r = gql(CREATE, input=post_input(x, ch))["createPost"]
            if not r.get("post"):
                raise RuntimeError(r.get("message", "unknown error"))
            state["sent"][x["id"]] = r["post"]["id"]
            print(f"  ✔ {x['time'][:16]} {x['kind']} {x['id']}")
        except Exception as e:
            failed += 1
            print(f"  ✖ {x['id']}: {str(e)[:300]}")
            if failed >= 2:     # don't hammer
                break
        finally:
            save_json(STATE, state)
    save_json(STATE, state)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
