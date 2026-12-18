"""Daily token health check (2 light API calls). Emails the owner (GitHub issue) the moment
the token breaks, and again when it works again. Never prints the token.

state/token.json: {"ok": bool, "since": iso, "last_check": iso, "reason": str|null}
If the token works again while publishing is auto-paused for auth/permission, resume now
(instead of waiting for the 24 h probe)."""
import json
import sys
from datetime import datetime
from pathlib import Path

import yaml

import envload
import graph
import health
from prayer import TZ

ROOT = Path(__file__).resolve().parents[1]
STATE = ROOT / "state" / "token.json"


def check(cfg):
    try:
        ok, warn = graph.token_status()          # debug_token: valid? expiry?
        if not ok:
            return False, "التوكن منتهي أو ملغي", None
        who = graph.username()                   # page token can still reach the IG account?
        if who != cfg["instagram_username"]:
            return False, f"التوكن يوصل لـ @{who} مو @{cfg['instagram_username']}", warn
        return True, None, warn
    except graph.GraphError as e:
        return False, str(e)[:300], None


def main():
    cfg = yaml.safe_load((ROOT / "config.yaml").read_text(encoding="utf-8"))
    if cfg.get("paused"):
        print("paused: true — no check.")
        return 0
    envload.load()
    now = datetime.now(TZ).isoformat()
    prev = json.loads(STATE.read_text(encoding="utf-8")) if STATE.exists() else {"ok": True}
    ok, reason, warn = check(cfg)
    print("token ok" if ok else f"token BROKEN: {reason}")
    if prev.get("ok", True) and not ok:
        health.notify("🔴 SadaqaBot: التوكن خربان — النشر واقف",
                      f"السبب: {reason}\n\nالحل: لوحة تطبيق SadaqaBot ← Instagram ← API setup with Instagram login ← "
                      "Generate token جنب @9d8h0garyh ← شغّل setup_secrets.ps1 (شوف README_AR.md).")
    if ok and not prev.get("ok", True):
        health.notify("🟢 SadaqaBot: التوكن رجع يشتغل", "رجع الفحص سليم، والنشر يكمل لحاله.")
    if ok:
        h = health.load()
        if (h.get("auto_paused") or {}).get("kind") in ("auth", "permission"):
            health.resume(h, "فحص التوكن اليومي سليم.")
    if warn:
        print(warn)
    STATE.parent.mkdir(parents=True, exist_ok=True)
    STATE.write_text(json.dumps({"ok": ok, "since": now if ok != prev.get("ok", True) else prev.get("since", now),
                                 "last_check": now, "reason": reason}, ensure_ascii=False, indent=1),
                     encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
