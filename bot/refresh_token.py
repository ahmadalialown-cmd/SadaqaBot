"""Auto-refresh the Instagram Login token (60-day lifetime) — runs weekly in Actions.

- Only in IG_API=instagram mode, only when the token is older than 7 days (Meta needs ≥24h).
- Saving the new token into the IG_TOKEN GitHub Secret needs a personal access token in the
  secret GH_PAT (fine-grained, this repo only, permission "Secrets: read and write").
  Without GH_PAT nothing is refreshed; the owner gets an email 14 days before expiry instead.
- The token is never printed or written to the repo; state/token_meta.json holds dates only.
"""
import json
import os
import subprocess
import sys
from datetime import datetime, timedelta, timezone

import graph
import health

REPO = os.environ.get("GITHUB_REPOSITORY", "ahmadalialown-cmd/SadaqaBot")


def main():
    if graph.mode() != "instagram":
        print("IG_API is not 'instagram' — nothing to refresh.")
        return 0
    meta = graph.token_meta()
    now = datetime.now(timezone.utc)
    issued = datetime.fromisoformat(meta["issued_at"]) if meta.get("issued_at") else None
    expires = datetime.fromisoformat(meta["expires_at"]) if meta.get("expires_at") else None
    days_left = (expires - now).days if expires else None
    print(f"token issued {issued}, expires {expires} ({days_left} days left)")
    if issued and now - issued < timedelta(days=7):
        print("token younger than 7 days — no refresh needed")
        return 0
    pat = os.environ.get("GH_PAT")
    if not pat:
        if days_left is not None and days_left < 14 and not meta.get("expiry_notified"):
            health.notify("⚠️ SadaqaBot: توكن انستقرام قرب ينتهي",
                          f"باقي {days_left} يوم. شغّل setup_secrets.ps1 (README_AR.md)، "
                          "أو أضف GH_PAT عشان يتجدد لحاله.")
            meta["expiry_notified"] = True
            graph.TOKEN_META.write_text(json.dumps(meta, indent=1), encoding="utf-8")
        print("no GH_PAT — can't store a refreshed token; skipping")
        return 0
    new, expires_in = graph.refresh_token()
    subprocess.run(["gh", "secret", "set", "IG_TOKEN", "--repo", REPO], input=new.encode(), check=True,
                   env={**os.environ, "GH_TOKEN": pat}, stdout=subprocess.DEVNULL)
    meta.update({"issued_at": now.isoformat(),
                 "expires_at": (now + timedelta(seconds=expires_in or 59 * 86400)).isoformat(),
                 "expiry_notified": False, "last_refresh": now.isoformat()})
    graph.TOKEN_META.write_text(json.dumps(meta, indent=1), encoding="utf-8")
    print(f"✔ token refreshed and saved to the IG_TOKEN secret (valid {expires_in // 86400} days)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
