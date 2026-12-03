from curl_cffi import requests as cr
from urllib.parse import urlparse
from datetime import datetime, timedelta, timezone
from concurrent.futures import ThreadPoolExecutor, as_completed
import time, sys

BASE = "https://rakettv.win"
API  = f"{BASE}/api/sports-stream"
WIB  = timezone(timedelta(hours=7))
UA   = ("Mozilla/5.0 (Linux; Android 10; K) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/158.0.0.0 Mobile Safari/537.36")
MAX_WORKERS = 5
VALID_EXT   = (".m3u8", ".flv", ".mpd", ".ts", ".php")

PROXY_M3U8 = "https://exsample.d-n-s.name/proxy.m3u8"
PROXY_FLV  = "https://exsample.d-n-s.name/proxy.php"

SPORT_LABEL = {
    "0": "Football",
    "1": "Football",
    "2": "Basketball",
    "so-boxing": "Boxing",
    "so-volleyball": "Volleyball",
    "so-baseball": "Baseball",
    "so-tennis": "Tennis",
    "so-golf": "Golf",
    "so-f1": "Formula 1",
    "so-ufc": "UFC/MMA",
    "so-motogp": "MotoGP",
    "so-cricket": "Cricket",
    "so-hockey": "Hockey",
    "so-rugby": "Rugby",
    "so-nfl": "NFL",
    "so-snooker": "Snooker",
    "so-other": "Other",
}

HEADERS = {
    "Origin": BASE,
    "Referer": f"{BASE}/sports",
    "Content-Type": "application/json",
    "User-Agent": UA,
}


def api_post(body):
    try:
        r = cr.post(API, json=body, impersonate="chrome",
                    timeout=15, headers=HEADERS)
        if r.status_code != 200:
            return None
        return r.json()
    except Exception as e:
        print(f"  [!] {body.get('action','?')}: {e}")
        return None


def get_tabs():
    """Fetch sport tabs yang ada live."""
    data = api_post({"action": "sportsonline-tabs"})
    if not data:
        return []
    tabs = data.get("tabs", [])
    return [t["id"] for t in tabs if t.get("count", 0) > 0]


def api_live(st):
    body = {"action": "live", "sportType": st,
            "date": int(time.time() * 1000)}
    data = api_post(body)
    if not data:
        return []
    return data.get("matches", [])


def fetch_rbtv_streams(match):
    """Fallback: fetch stream via action rbtv saat sources kosong."""
    body = {
        "action": "rbtv",
        "home": match.get("homeName", ""),
        "away": match.get("awayName", ""),
        "date": match.get("date", 0),
        "matchId": match.get("id", ""),
    }
    data = api_post(body)
    if not data:
        return []
    return data.get("streams", [])


def wib_str(ts):
    if not ts:
        return "LIVE"
    return datetime.fromtimestamp(ts / 1000, tz=WIB).strftime(
        "%H:%M %d/%m/%y")


def fetch_all():
    # Step 1: Discover sport tabs
    print("  Fetching sport tabs...")
    tabs = get_tabs()
    print(f"  Active tabs: {tabs}\n")

    # Sport utama (selalu fetch)
    base_sports = ["0", "1", "2"]
    all_sports = list(set(base_sports + tabs))

    seen = {}
    with ThreadPoolExecutor(max_workers=MAX_WORKERS) as pool:
        futs = {pool.submit(api_live, st): st for st in all_sports}
        for fut in as_completed(futs):
            st = futs[fut]
            ms = fut.result()
            print(f"  [{st}] {len(ms)}")
            for m in ms:
                mid = m.get("id")
                if mid and mid not in seen:
                    seen[mid] = m

    # Step 2: Fetch rbtv untuk match yang sources kosong
    print("\n  Fetching RBTV streams (sources kosong)...")
    empty_matches = [m for m in seen.values()
                     if m.get("status") == "live"
                     and not m.get("sources")]

    with ThreadPoolExecutor(max_workers=MAX_WORKERS) as pool:
        futs = {pool.submit(fetch_rbtv_streams, m): m for m in empty_matches}
        for fut in as_completed(futs):
            m = futs[fut]
            streams = fut.result()
            if streams:
                m["sources"] = streams
                print(f"  [RBTV] {m.get('title','?')} -> {len(streams)} stream")

    return sorted(seen.values(), key=lambda x: x.get("date") or 0)


def build_m3u(matches, out="playlist.m3u"):
    lines = ["#EXTM3U"]
    count = 0

    for m in matches:
        if m.get("status") != "live":
            continue

        title = m.get("title", "?")
        cat   = m.get("category", "Other")
        logo  = m.get("homeBadge", "") or m.get("awayBadge", "")
        t     = wib_str(m.get("date"))
        mid   = m.get("id", "")

        sport = SPORT_LABEL.get(m.get("sportType", ""), "")
        prefix = f"{sport} - " if sport else ""
        full = f"{prefix}{title} [{t}]"

        for i, src in enumerate(m.get("sources", [])):
            url = src.get("url", "")
            if not url or not url.lower().endswith(VALID_EXT):
                continue

            if url.lower().endswith(".m3u8"):
                purl = f"{PROXY_M3U8}?id={mid}&ch={i}"
            else:
                purl = f"{PROXY_FLV}?id={mid}&ch={i}"

            ref = f"{urlparse(url).scheme}://{urlparse(url).netloc}/"

            lines.append(
                f'#EXTINF:-1,'
                f'group-title="{cat}",'
                f'tvg-logo="{logo}",'
                f'tvg-name="{title}",'
                f'{full}')
            lines.append(f"#EXTVLCOPT:http-user-agent={UA}")
            lines.append(f"#EXTVLCOPT:http-referrer={ref}")
            lines.append(purl)
            count += 1

    with open(out, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    print(f"\nSelesai: {count} entry → {out}")


def main():
    print("=== Raket TV Live Scraper ===\n")
    print("Step 1: Discover + Fetch semua sport...")
    matches = fetch_all()
    print(f"\nTotal match unik: {len(matches)}\n")

    if not matches:
        print("⚠️  Tidak ada match.")
        return

    print("Step 2: Build M3U (hanya LIVE)...")
    build_m3u(matches)


if __name__ == "__main__":
    main()   
