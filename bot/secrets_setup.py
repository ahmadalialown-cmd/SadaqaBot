"""Interactive token setup. The user pastes values into hidden prompts;
nothing is printed in full, nothing is written to tracked files.

Flow: short-lived user token + app id/secret -> long-lived user token
-> long-lived Page token -> instagram_business_account id.
Results go to GitHub Actions Secrets (gh secret set, via stdin) and to a local .env.
"""
import getpass
import re
import subprocess
import sys
from pathlib import Path

import requests
import yaml

GRAPH = "https://graph.facebook.com/v27.0"
ROOT = Path(__file__).resolve().parents[1]


def mask(v: str) -> str:
    return f"<{len(v)} chars>"


def g(path, **params):
    r = requests.get(f"{GRAPH}/{path}", params=params, timeout=30)
    data = r.json()
    if "error" in data:
        sys.exit(f"Graph error: {data['error'].get('message')}")
    return data


REPO = "ahmadalialown-cmd/SadaqaBot"


def gh_exe():
    import shutil
    for c in (shutil.which("gh"), r"C:\Program Files\GitHub CLI\gh.exe"):
        if c and Path(c).exists():
            return c
    sys.exit("✖ ما لقيت GitHub CLI (gh). سكّر PowerShell وافتحه من جديد، وجرّب مرة ثانية.")


def check_gh():
    r = subprocess.run([gh_exe(), "auth", "status"], capture_output=True, text=True)
    if r.returncode != 0:
        sys.exit("✖ GitHub ما وصل للسكربت. شغّله بهالطريقة:\n"
                 "   powershell -ExecutionPolicy Bypass -File C:\\SadaqaBot\\setup_secrets.ps1")
    print("  ✔ GitHub جاهز")


def gh_secret(name, value):
    subprocess.run([gh_exe(), "secret", "set", name, "--repo", REPO], input=value.encode(),
                   check=True, cwd=ROOT, stdout=subprocess.DEVNULL)
    print(f"  ✔ GitHub secret {name} = {mask(value)}")


DEFAULT_APP_ID = "1695505938779171"


def clipboard(value=None):
    if value is None:
        out = subprocess.run(["powershell", "-NoProfile", "-Command", "Get-Clipboard -Raw"],
                             capture_output=True, text=True, encoding="utf-8")
        return (out.stdout or "").strip()
    subprocess.run(["powershell", "-NoProfile", "-Command", "Set-Clipboard -Value ' '"], check=False)


def read_secret(label):
    """Hidden paste, or just press Enter to take it from the clipboard."""
    v = getpass.getpass(f"{label} (الصقه، أو انسخه واضغط Enter بس): ").strip()
    if not v:
        v = clipboard()
    if not v:
        sys.exit(f"ما وصلني {label}.")
    print(f"  ✔ وصل ({len(v)} حرف)")
    return v


SECRET_RE = re.compile(r"^[0-9a-fA-F]{32}$")
TOKEN_RE = re.compile(r"^EAA[0-9A-Za-z_\-]{50,}$")


def classify(a, b):
    """Return (app_secret, user_token) whatever order they were given in."""
    for s, t in ((a, b), (b, a)):
        if SECRET_RE.match(s) and TOKEN_RE.match(t):
            return s, t
    for v in (a, b):
        if not (SECRET_RE.match(v) or TOKEN_RE.match(v)):
            sys.exit(f"✖ فيه قيمة ({len(v)} حرف) شكلها غلط: لا هي App Secret (32 حرف/رقم) "
                     "ولا توكن (يبدأ بـ EAA). انسخها من جديد.")
    if SECRET_RE.match(a) and SECRET_RE.match(b):
        sys.exit("✖ القيمتين App Secret. انسخ التوكن من Graph API Explorer (زر النسخ جنب التوكن).")
    sys.exit("✖ القيمتين توكن. انسخ App Secret من إعدادات التطبيق ← أساسي ← Show.")


def check_token(app_id, app_secret, token):
    r = requests.get(f"{GRAPH}/debug_token", timeout=30, params={
        "input_token": token, "access_token": f"{app_id}|{app_secret}"}).json()
    if "error" in r:
        msg = r["error"].get("message", "")
        if "client secret" in msg.lower() or r["error"].get("code") in (1, 101):
            sys.exit("✖ الـ App Secret غلط أو مو حق تطبيق SadaqaBot. انسخه من جديد من الإعدادات ← أساسي.")
        sys.exit(f"✖ Meta رفضت الفحص: {msg}")
    d = r.get("data", {})
    if str(d.get("app_id")) != str(app_id):
        sys.exit("✖ التوكن مو حق تطبيق SadaqaBot. اختار SadaqaBot في Graph API Explorer وسوّ توكن جديد.")
    if not d.get("is_valid"):
        sys.exit("✖ التوكن منتهي أو ملغي. اضغط Generate Access Token من جديد وانسخه.")
    need = {"instagram_basic", "instagram_content_publish", "pages_show_list"}
    missing = need - set(d.get("scopes", []))
    if missing:
        sys.exit(f"✖ التوكن ناقصه صلاحيات: {', '.join(sorted(missing))}. سوّ توكن جديد ووافق عليها.")
    print("  ✔ التوكن صالح وفيه الصلاحيات المطلوبة")


EXPECTED_IG_ID = "17841446695660671"   # @9d8h0garyh


def main(first=None):
    """Facebook Login path: EAA user token (Graph API Explorer) + App Secret
    -> long-lived user token -> Page «صدقة جارية» -> its non-expiring Page token (used to publish)."""
    import json
    from datetime import datetime, timezone
    if first is None:
        check_gh()  # before asking for any value
    app_id = DEFAULT_APP_ID
    print(f"  App ID: {app_id}")
    if first is None:
        first = read_secret("القيمة الأولى (App Secret أو التوكن)")
    second = read_secret("App Secret (من إعدادات التطبيق ← أساسي ← Show)" if TOKEN_RE.match(first)
                         else "التوكن (يبدأ بـ EAA)")
    clipboard("")
    if first == second:
        sys.exit("✖ نسخت نفس القيمة مرتين. انسخ الثانية واضغط Enter.")
    app_secret, short = classify(first, second)
    check_token(app_id, app_secret, short)

    # 1) long-lived user token (60 d) — Page tokens derived from it don't expire
    ll = g("oauth/access_token", grant_type="fb_exchange_token",
           client_id=app_id, client_secret=app_secret, fb_exchange_token=short)["access_token"]
    print("  ✔ توكن المستخدم صار طويل المدى")

    # 2) GET /me/accounts -> the Page and its Page access token
    target = yaml.safe_load((ROOT / "config.yaml").read_text(encoding="utf-8"))["instagram_username"]
    pages = g("me/accounts", access_token=ll, fields="id,name,access_token")["data"]
    if not pages:
        sys.exit("✖ التوكن ما فيه أي صفحة فيسبوك. سوّ توكن جديد واختار صفحة «صدقة جارية» في النافذة.")
    print("  صفحاتك: " + " · ".join(f"{p['name']} ({p['id']})" for p in pages))

    # 3) GET /{page-id}?fields=instagram_business_account -> must be @9d8h0garyh (17841446695660671)
    match = None
    for p in pages:
        iba = g(p["id"], fields="instagram_business_account{id,username}",
                access_token=p["access_token"]).get("instagram_business_account")
        if iba and str(iba.get("id")) == EXPECTED_IG_ID:
            match = (p, iba)
            break
    if not match:
        sys.exit(f"✖ ولا صفحة مربوطة بـ @{target} ({EXPECTED_IG_ID}). اربط الحساب بصفحة «صدقة جارية» "
                 "(إعدادات الصفحة ← الحسابات المرتبطة ← Instagram) وسوّ توكن جديد.")
    page, iba = match
    page_token = page["access_token"]
    ig_id = str(iba["id"])
    if iba.get("username") != target:
        sys.exit(f"✖ الحساب المربوط @{iba.get('username')} مو @{target}. وقفت ولا حفظت شي.")
    print(f"  ✔ Instagram: @{target} (id {ig_id}) · الصفحة: {page['name']} ({page['id']})")

    # 4) the Page token can actually reach the publishing endpoint
    q = g(f"{ig_id}/content_publishing_limit", fields="quota_usage,config", access_token=page_token)
    print(f"  ✔ صلاحية النشر شغالة (المستخدم {q['data'][0].get('quota_usage')}/"
          f"{q['data'][0].get('config', {}).get('quota_total')} باليوم)")
    dbg = requests.get(f"{GRAPH}/debug_token", timeout=30, params={
        "input_token": page_token, "access_token": f"{app_id}|{app_secret}"}).json().get("data", {})
    exp = dbg.get("expires_at") or 0
    print("  ✔ توكن الصفحة " + ("ما ينتهي" if not exp else f"ينتهي {datetime.fromtimestamp(exp, timezone.utc):%Y-%m-%d}"))

    vals = {"IG_API": "facebook", "IG_USER_ID": ig_id, "PAGE_ID": page["id"], "IG_TOKEN": page_token,
            "META_APP_ID": app_id, "META_APP_SECRET": app_secret}
    for k, v in vals.items():
        gh_secret(k, v)
    (ROOT / ".env").write_text("".join(f"{k}={v}\n" for k, v in vals.items()), encoding="utf-8")
    now = datetime.now(timezone.utc)
    meta = {"api": "facebook", "app_id": app_id, "page_id": page["id"], "issued_at": now.isoformat(),
            "page_token_expires_at": exp or None,
            "data_access_expires_at": dbg.get("data_access_expires_at"), "scopes": dbg.get("scopes", [])}
    (ROOT / "state").mkdir(exist_ok=True)
    (ROOT / "state" / "token_meta.json").write_text(json.dumps(meta, indent=1), encoding="utf-8")
    print("  ✔ .env محلي (مو مرفوع على GitHub) + state/token_meta.json (تواريخ بس)")
    clipboard("")
    print("خلصنا. ارجع لـ Claude واكتب: تم")


IG = "https://graph.instagram.com/v27.0"
IG_SCOPES = ["instagram_business_basic", "instagram_business_content_publish",
             "instagram_business_manage_insights", "instagram_business_manage_comments"]


def main_instagram(tok=None):
    """Instagram API with Instagram Login: one long-lived token from the App Dashboard
    (Instagram use case → API setup with Instagram login → Generate token). No Page, no app secret."""
    import json
    from datetime import datetime, timedelta, timezone
    target = yaml.safe_load((ROOT / "config.yaml").read_text(encoding="utf-8"))["instagram_username"]
    if tok is None:
        check_gh()
        tok = read_secret("توكن انستقرام (من زر Generate token في لوحة التطبيق)")
    clipboard("")
    if not re.match(r"^IG[A-Za-z0-9]{50,}$", tok):
        sys.exit("✖ هذا مو توكن انستقرام (المفروض يبدأ بـ IG). انسخ التوكن من زر Generate token وجرّب ثاني.")
    r = requests.get(f"{IG}/me", timeout=30,
                     params={"fields": "user_id,username,account_type", "access_token": tok}).json()
    if "error" in r:
        sys.exit(f"✖ انستقرام رفض التوكن: {r['error'].get('message')}")
    if r.get("username") != target:
        sys.exit(f"✖ التوكن لحساب @{r.get('username')}، والمطلوب @{target}. ما حفظت شي.")
    ig_id = str(r["user_id"])
    print(f"  ✔ Instagram: @{r['username']}  (id {ig_id}, {r.get('account_type')})")
    q = requests.get(f"{IG}/{ig_id}/content_publishing_limit", timeout=30,
                     params={"fields": "quota_usage,config", "access_token": tok}).json()
    if "error" in q:
        sys.exit(f"✖ التوكن ما فيه صلاحية النشر (instagram_business_content_publish): {q['error'].get('message')}")
    print(f"  ✔ صلاحية النشر شغالة (الحد: {q['data'][0].get('config', {}).get('quota_total')} باليوم)")
    for k, v in {"IG_TOKEN": tok, "IG_USER_ID": ig_id, "IG_API": "instagram"}.items():
        gh_secret(k, v)
    (ROOT / ".env").write_text(f"IG_API=instagram\nIG_TOKEN={tok}\nIG_USER_ID={ig_id}\n", encoding="utf-8")
    now = datetime.now(timezone.utc)
    meta = {"api": "instagram", "app_id": DEFAULT_APP_ID, "issued_at": now.isoformat(),
            "expires_at": (now + timedelta(days=59)).isoformat(), "scopes": IG_SCOPES}
    (ROOT / "state").mkdir(exist_ok=True)
    (ROOT / "state" / "token_meta.json").write_text(json.dumps(meta, indent=1), encoding="utf-8")
    print("  ✔ .env محلي (مو مرفوع على GitHub) + state/token_meta.json (تواريخ بس، بدون التوكن)")
    print("خلصنا. ارجع لـ Claude واكتب: تم")


def main_auto():
    """Detect the token type: IG... -> Instagram Login; EAA... (+ App Secret) -> Facebook Login."""
    check_gh()
    first = read_secret("التوكن أو الـ App Secret")
    if first.startswith("IG"):
        return main_instagram(first)
    return main(first)


if __name__ == "__main__":
    main_auto()
