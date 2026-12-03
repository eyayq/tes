from playwright.sync_api import sync_playwright
from concurrent.futures import ThreadPoolExecutor, as_completed
import base64, time, sys, json
from datetime import datetime, timezone, timedelta
from urllib.parse import urlparse

BASE = "https://www.qiuba002.vip"
WIB  = timezone(timedelta(hours=7))
UA   = ("Mozilla/5.0 (Linux; Android 10; K) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/158.0.0.0 Mobile Safari/537.36")
MAX_WORKERS = 5
PROXY = "http://fz9k6u2ct9z0:bq2e2bjsa7w657l@104.207.56.172:3129"

# ─── Shared browser context ───
_browser = None
_ctx = None


def init_browser():
    global _browser, _ctx
    _browser = sync_playwright().start()
    _ctx = _browser.new_context(
        user_agent=UA,
        proxy={"server": PROXY},
        locale="id-ID",
        viewport={"width": 390, "height": 844},
    )
    _ctx.set_extra_http_headers({
        "Accept-Language": "id-ID,id;q=0.7",
    })


def close_browser():
    global _browser
    if _browser:
        _browser.stop()


def fetch_api(path, method="GET", data=None, params=None):
    """Fetch via Playwright request context (JS-capable)."""
    url = f"{BASE}{path}"
    if params:
        from urllib.parse import urlencode
        url += "?" + urlencode(params)

    try:
        if method == "GET":
            r = _ctx.request.get(url, timeout=30000)
        else:
            r = _ctx.request.post(
                url, data=data, timeout=30000,
                headers={"Content-Type": "application/json"})
        if r.ok:
            return r.json()
    except Exception as e:
        print(f"  [!] {path}: {e}")
    return None


def get_all_matches():
    matches, page = [], 1
    while True:
        data = fetch_api("/api/matches", params={
            "view": "home", "page": page,
            "page_size": 50, "hot_first": 0,
        })
        if not data:
            break
        items = data.get("items", [])
        if not items:
            break
        matches.extend(items)
        if len(items) < 50:
            break
        page += 1
        time.sleep(0.5)
    return matches


def decode_url(enc):
    if not enc:
        return None
    for prefix in ("crawler_b64:", "b64:", "enc:"):
        if enc.startswith(prefix):
            enc = enc[len(prefix):]
            break
    try:
        return base64.b64decode(enc).decode().strip()
    except Exception:
        return enc if enc.startswith("http") else None


def get_stream_url(source_id):
    data = fetch_api("/api/play/session", method="POST",
                     data=json.dumps({"source_id": source_id}))
    if not data:
        return None
    return decode_url(data.get("real_url_encrypted", ""))


def get_signal_source(match_id):
    data = fetch_api(f"/api/matches/{match_id}/signal-recommend")
    if not data:
        return None
    p = data.get("primary")
    if p and p.get("enabled"):
        return p["source_id"]
    for b in data.get("backup", []):
        if b.get("enabled"):
            return b["source_id"]
    return None


def to_wib(iso):
    try:
        return datetime.fromisoformat(
            iso.replace("Z", "+00:00")
        ).astimezone(WIB)
    except Exception:
        return datetime.now(WIB)


def sport_label(m):
    comp = (m.get("competition", {}).get("name", "") or "").lower()
    if "basket" in comp: return "Basketball"
    if "tennis" in comp: return "Tennis"
    if "volley" in comp: return "Volleyball"
    if "baseball" in comp: return "Baseball"
    if "hockey" in comp: return "Hockey"
    if "rugby" in comp: return "Rugby"
    if "snooker" in comp or "billiard" in comp: return "Snooker"
    if "ufc" in comp or "mma" in comp or "boxing" in comp: return "UFC/Boxing"
    if "f1" in comp or "formula" in comp: return "Formula 1"
    return "Football"


def process_match(m):
    mid = m["id"]
    try:
        sid = get_signal_source(mid)
        if not sid:
            return None
        url = get_stream_url(sid)
        if not url or not url.startswith("http"):
            return None
        return {"match": m, "url": url}
    except Exception as e:
        print(f"  [skip] {mid}: {e}")
        return None


def build_playlist(matches):
    live = [m for m in matches if m.get("status") == "live"]
    live.sort(key=lambda m: m.get("start_time", ""))

    print(f"  Live: {len(live)} match, fetch stream...")
    results = []
    for m in live:
        res = process_match(m)
        if res:
            results.append(res)
        time.sleep(0.3)

    results.sort(key=lambda r: r["match"].get("start_time", ""))

    lines = ["#EXTM3U"]
    count = 0
    for res in results:
        m, url = res["match"], res["url"]
        p = urlparse(url)
        ref = f"{p.scheme}://{p.netloc}/"
        home = m["home_team"]["name"]
        away = m["away_team"]["name"]
        comp = m["competition"]["name"]
        logo = (m["home_team"].get("logo")
                or m["away_team"].get("logo") or "")
        dt = to_wib(m["start_time"])
        ts = dt.strftime("%H:%M")
        ds = dt.strftime("%d/%m")
        sp = sport_label(m)
        title = f"{sp} - {home} vs {away} [{comp}] ({ts} {ds} WIB)"

        lines.append(
            f'#EXTINF:-1,'
            f'group-title="{comp}",'
            f'tvg-logo="{logo}",'
            f'tvg-name="{home} vs {away}",'
            f'{title}')
        lines.append(f"#EXTVLCOPT:http-user-agent={UA}")
        lines.append(f"#EXTVLCOPT:http-referrer={ref}")
        lines.append(url)
        count += 1

    return "\n".join(lines) + "\n", count


def main():
    print("=== Qiuba Live Scraper (Playwright) ===\n")
    print("Init browser + proxy...")
    init_browser()

    try:
        print("Step 1: Fetch matches...")
        matches = get_all_matches()
        print(f"Total: {len(matches)}\n")

        if not matches:
            print("⚠️  Tidak ada match.")
            return

        print("Step 2: Build M3U...")
        content, count = build_playlist(matches)
        with open("playlist.m3u", "w", encoding="utf-8") as f:
            f.write(content)
        print(f"\nSelesai: {count} entry → playlist.m3u")
    finally:
        close_browser()


if __name__ == "__main__":
    main()   
