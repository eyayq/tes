#!/usr/bin/env python3
"""
Scrape yalla-shoot.xin → playlist.m3u
pip install curl_cffi
"""

import time
from datetime import datetime, timezone, timedelta
from urllib.parse import urlparse

from curl_cffi import requests as cffi_requests

# ─── Config ────────────────────────────────────────────────
BASE = "https://yalla-shoot.xin"
OUTPUT = "playlist.m3u"
WIB = timezone(timedelta(hours=7))
UA_PC = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
         "AppleWebKit/537.36 (KHTML, like Gecko) "
         "Chrome/158.0.0.0 Safari/537.36")

HEADERS = {
    "lan": "in",
    "devicetype": "android",
    "appversion": "1.0.1",
    "user-agent": ("Mozilla/5.0 (Linux; Android 10; K) "
                   "AppleWebKit/537.36 (KHTML, like Gecko) "
                   "Chrome/158.0.0.0 Mobile Safari/537.36"),
    "accept": "*",
    "content-type": "application/x-www-form-urlencoded",
    "systype": "PC",
    "referer": f"{BASE}/home/home",
    "accept-language": "id-ID,id;q=0.5",
    "cookie": "language=in-IN",
}


def get_headers(referer: str = None) -> dict:
    h = dict(HEADERS)
    if referer:
        h["referer"] = referer
    return h


def init_session():
    """Ambil cookie SERVERID dari homepage."""
    r = cffi_requests.get(
        f"{BASE}/home/home",
        headers=get_headers(),
        impersonate="chrome",
        timeout=15
    )
    cookies = r.cookies
    if cookies:
        HEADERS["cookie"] = "; ".join(
            f"{k}={v}" for k, v in cookies.items()
        )
        print(f"   Cookie OK: {list(cookies.keys())}")
    return cookies


def fetch_json(url: str, method: str = "GET", body: dict = None,
               referer: str = None):
    h = get_headers(referer)
    if method == "POST":
        r = cffi_requests.post(
            url, json=body, headers=h,
            impersonate="chrome", timeout=15
        )
    else:
        r = cffi_requests.get(
            url, headers=h,
            impersonate="chrome", timeout=15
        )
    r.raise_for_status()
    return r.json()


def get_game_tabs() -> list:
    data = fetch_json(f"{BASE}/v3/nobarlive/gameTabs?live=true")
    result = data.get("result")
    return result if result else []


def get_matches(game_id: int, page: int = 0, size: int = 50) -> list:
    data = fetch_json(
        f"{BASE}/v3/match/getPCGameMatchByCondition",
        method="POST",
        body={"pageIndex": page, "pageSize": size,
              "gameId": [game_id], "flag": 0}
    )
    result = data.get("result")
    if not result:
        return []
    return result.get("records", [])


def get_match_detail(match_id: int, game_id: int) -> dict:
    referer = f"{BASE}/livepage?matchId={match_id}&gameId={game_id}"
    data = fetch_json(
        f"{BASE}/v3/match/detail/{match_id}/{game_id}?type=",
        referer=referer
    )
    return data.get("result") or {}


def stream_domain(url: str) -> str:
    p = urlparse(url)
    return f"{p.scheme}://{p.netloc}"


def to_wib(ts: int) -> str:
    dt = datetime.fromtimestamp(ts, tz=WIB)
    return dt.strftime("%d %b %Y %H:%M")


def build_m3u(entries: list) -> str:
    lines = ["#EXTM3U", ""]
    for e in entries:
        dom = stream_domain(e["url"])
        extinf = (
            f'#EXTINF:-1,'
            f'tvg-logo="{e["logo"]}",'
            f'group-title="{e["group"]}",'
            f'tvg-name="{e["name"]}",'
            f'{e["title"]} [{e["time_wib"]}]'
        )
        lines.append(extinf)
        lines.append(e["url"])
        lines.append(
            f'#EXTVLCOPT:http-user-agent={UA_PC}'
        )
        lines.append(
            f'#EXTVLCOPT:http-referrer={dom}/'
        )
        lines.append("")
    return "\n".join(lines)


def main():
    print("⏳ Init session...")
    init_session()

    print("⏳ Mengambil daftar kategori...")
    tabs = get_game_tabs()
    if not tabs:
        print("❌ Tidak ada kategori (cookie mungkin expired)")
        return
    print(f"   Ditemukan {len(tabs)} kategori: "
          f"{', '.join(t['tabName'] for t in tabs)}")

    all_matches = []

    for tab in tabs:
        gid = tab["gameId"]
        name = tab["tabName"]
        print(f"\n⏳ Scraping [{name}] (gameId={gid})...")

        matches = get_matches(gid)
        if not matches:
            print(f"   ⚠️ Tidak ada match")
            continue
        print(f"   Total match: {len(matches)}")

        for m in matches:
            if not m.get("liveUrls"):
                continue
            match_id = m["matchId"]
            home = m.get("homeName", "?")
            away = m.get("awayName", "?")
            print(f"   🔴 {home} vs {away}")

            try:
                detail = get_match_detail(match_id, gid)
            except Exception as ex:
                print(f"      ⚠️ Gagal: {ex}")
                continue

            live_urls = detail.get("liveUrls", [])
            if not live_urls:
                continue

            start_ts = detail.get("startTime", 0)
            time_wib = to_wib(start_ts) if start_ts else "N/A"
            league = detail.get("leagueName", name)
            logo = detail.get("leagueLogo", "") or \
                   detail.get("homeLogo", "")
            match_title = f"{home} vs {away}"
            group = f"{name} - {league}"

            for lu in live_urls:
                url_m3u8 = lu.get("liveUrl", "")
                if url_m3u8:
                    all_matches.append({
                        "ts": start_ts,
                        "time_wib": time_wib,
                        "name": f"{match_title} ({league})",
                        "title": match_title,
                        "group": group,
                        "logo": logo,
                        "url": url_m3u8,
                    })

                url_flv = lu.get("liveUrlFlv", "")
                if url_flv:
                    all_matches.append({
                        "ts": start_ts,
                        "time_wib": time_wib,
                        "name": f"{match_title} ({league}) [FLV]",
                        "title": f"{match_title} [FLV]",
                        "group": group,
                        "logo": logo,
                        "url": url_flv,
                    })

    # ─── Sort by time ──────────────────────────────────────
    all_matches.sort(key=lambda x: x["ts"])

    # ─── Write ─────────────────────────────────────────────
    content = build_m3u(all_matches)
    with open(OUTPUT, "w", encoding="utf-8") as f:
        f.write(content)

    print(f"\n✅ Selesai! {len(all_matches)} stream → {OUTPUT}")


if __name__ == "__main__":
    main()   
