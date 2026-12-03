from curl_cffi import requests as cffi_requests
from concurrent.futures import ThreadPoolExecutor, as_completed
import base64, time, sys
from datetime import datetime, timezone, timedelta
from urllib.parse import urlparse

BASE = "https://www.qiuba002.vip"
WIB  = timezone(timedelta(hours=7))
UA   = ("Mozilla/5.0 (Linux; Android 10; K) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/158.0.0.0 Mobile Safari/537.36")
MAX_WORKERS = 5

session = cffi_requests.Session(impersonate="chrome124")
session.headers.update({
    "User-Agent": UA,
    "Accept": "*/*",
    "Accept-Language": "id-ID,id;q=0.7",
    "Sec-Fetch-Site": "same-origin",
    "Sec-Fetch-Mode": "cors",
    "Sec-Fetch-Dest": "empty",
    "Sec-GPC": "1",
    "sec-ch-ua": '"Chromium";v="158", "Not.A/Brand";v="24", "Brave";v="158"',
    "sec-ch-ua-mobile": "?1",
    "sec-ch-ua-platform": '"Android"',
    "Referer": BASE + "/",
    "Origin": BASE,
})
session.proxies = {
    "http":  "http://fz9k6u2ct9z0:bq2e2bjsa7w657l@104.207.56.172:3129",
    "https": "http://fz9k6u2ct9z0:bq2e2bjsa7w657l@104.207.56.172:3129",
}


def fetch(url, method="GET", **kw):
    for i in range(3):
        try:
            r = session.request(method, url, timeout=30, **kw)
            r.raise_for_status()
            return r
        except Exception as e:
            if i == 2:
                return None
            time.sleep(2 * (i + 1))


def get_all_matches():
    matches, page = [], 1
    while True:
        r = fetch(
            f"{BASE}/api/matches",
            params={"view": "home", "page": page,
                    "page_size": 50, "hot_first": 0},
        )
        if not r:
            break
        try:
            items = r.json().get("items", [])
        except Exception:
            break
        if not items:
            break
        matches.extend(items)
        if len(items) < 50:
            break
        page += 1
        time.sleep(0.5)
    return matches


def decode_url(enc):
    """Decode real_url_encrypted (support multiple prefix)."""
    if not enc:
        return None
    for prefix in ("crawler_b64:", "b64:", "enc:"):
        if enc.startswith(prefix):
            enc = enc[len(prefix):]
            break
    try:
        return base64.b64decode(enc).decode().strip()
    except Exception:
        # Mungkin sudah plain URL
        return enc if enc.startswith("http") else None


def get_stream_url(source_id):
    r = fetch(
        f"{BASE}/api/play/session",
        method="POST",
        json={"source_id": source_id},
    )
    if not r:
        return None
    try:
        data = r.json()
    except Exception:
        return None
    enc = data.get("real_url_encrypted", "")
    return decode_url(enc)


def get_signal_source(match_id):
    r = fetch(f"{BASE}/api/matches/{match_id}/signal-recommend")
    if not r:
        return None
    try:
        data = r.json()
    except Exception:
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
    """Tebak sport dari competition name."""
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
    """Fetch stream untuk 1 match. Return dict atau None."""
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

    print(f"  Live: {len(live)} match, fetch stream (paralel)...")
    results = []
    with ThreadPoolExecutor(max_workers=MAX_WORKERS) as pool:
        futs = {pool.submit(process_match, m): m for m in live}
        for fut in as_completed(futs):
            res = fut.result()
            if res:
                results.append(res)

    # Sort ulang by time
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
    print("=== Qiuba Live Scraper ===\n")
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


if __name__ == "__main__":
    main()   
