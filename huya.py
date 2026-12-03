from curl_cffi import requests as cr
from urllib.parse import urlparse
from datetime import datetime, timedelta, timezone
from concurrent.futures import ThreadPoolExecutor, as_completed
import time, json, sys

BASE = "https://rakettv.win"
API = f"{BASE}/api/sports-stream"
WIB = timezone(timedelta(hours=7))
UA = ("Mozilla/5.0 (Linux; Android 10; K) "
      "AppleWebKit/537.36 (KHTML, like Gecko) "
      "Chrome/158.0.0.0 Mobile Safari/537.36")
MAX_WORKERS = 5
VALID_EXT = (".m3u8", ".flv", ".mpd", ".ts", ".php")

SPORTS = [
    "0", "1", "2",
    "so-boxing", "so-volleyball", "so-baseball",
    "so-tennis", "so-golf", "so-f1", "so-ufc",
    "so-motogp", "so-cricket", "so-hockey",
    "so-rugby", "so-other",
]

HEADERS = {
    "Origin": BASE,
    "Referer": f"{BASE}/sports",
    "Content-Type": "application/json",
    "User-Agent": UA,
}


def api_live(sport_type):
    """Fetch live matches untuk 1 sport type."""
    body = {
        "action": "live",
        "sportType": sport_type,
        "date": int(time.time() * 1000),
    }
    try:
        r = cr.post(API, json=body, impersonate="chrome",
                    timeout=15, headers=HEADERS)
        if r.status_code != 200:
            return []
        data = r.json()
        return data.get("matches", [])
    except Exception as e:
        print(f"  [!] {sport_type}: {e}")
        return []


def wib_str(ts):
    if not ts:
        return "LIVE"
    return datetime.fromtimestamp(ts / 1000, tz=WIB).strftime("%H:%M %d/%m/%y")


def domain_of(url):
    p = urlparse(url)
    return f"{p.scheme}://{p.netloc}/"


def fetch_all():
    """Fetch semua sport type paralel, kumpulkan match unik."""
    seen = {}
    with ThreadPoolExecutor(max_workers=MAX_WORKERS) as pool:
        futures = {pool.submit(api_live, st): st for st in SPORTS}
        for fut in as_completed(futures):
            st = futures[fut]
            matches = fut.result()
            print(f"  [{st}] {len(matches)} match")
            for m in matches:
                mid = m.get("id")
                if mid and mid not in seen:
                    seen[mid] = m
    return sorted(seen.values(), key=lambda x: x.get("date") or 0)


def build_m3u(matches, out="playlist.m3u"):
    lines = ["#EXTM3U"]
    count = 0

    for m in matches:
        title = m.get("title", "?")
        cat = m.get("category", "Other")
        logo = m.get("homeBadge", "")
        t = wib_str(m.get("date"))
        full_title = f"{title} [{t}]"

        for src in m.get("sources", []):
            url = src.get("url", "")
            if not url or not url.lower().endswith(VALID_EXT):
                continue

            ref = domain_of(url)
            lines.append(
                f'#EXTINF:-1,'
                f'group-title="{cat}",'
                f'tvg-logo="{logo}",'
                f'tvg-name="{title}",'
                f'{full_title}'
            )
            lines.append(f"#EXTVLCOPT:http-user-agent={UA}")
            lines.append(f"#EXTVLCOPT:http-referrer={ref}")
            lines.append(url)
            count += 1

    with open(out, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    print(f"\nSelesai: {count} entry → {out}")


def main():
    print("=== Raket TV Live Scraper ===\n")
    print("Step 1: Fetch semua sport type...")
    matches = fetch_all()
    print(f"Total match unik: {len(matches)}\n")

    if not matches:
        print("⚠️  Tidak ada match ditemukan.")
        return

    print("Step 2: Build M3U...")
    build_m3u(matches)


if __name__ == "__main__":
    main()   
