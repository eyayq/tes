#!/usr/bin/env python3
"""
Scrape yalla-shoot.xin → playlist.m3u
Gunakan: pip install curl_cffi
"""

import json
import time
from datetime import datetime, timezone, timedelta
from urllib.parse import urlparse

from curl_cffi import requests as cffi_requests

# ─── Konfigurasi ───────────────────────────────────────────
BASE = "https://yalla-shoot.xin"
OUTPUT = "playlist.m3u"
WIB = timezone(timedelta(hours=7))

HEADERS = {
    "lan": "in",
    "devicetype": "android",
    "appversion": "1.0.1",
    "user-agent": (
        "Mozilla/5.0 (Linux; Android 10; K) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/158.0.0.0 Mobile Safari/537.36"
    ),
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


def fetch_json(url: str, method: str = "GET", body: dict = None):
    """Fetch JSON dengan curl_cffi (impersonate chrome)."""
    if method == "POST":
        r = cffi_requests.post(
            url, json=body, headers=get_headers(),
            impersonate="chrome", timeout=15
        )
    else:
        r = cffi_requests.get(
            url, headers=get_headers(),
            impersonate="chrome", timeout=15
        )
    r.raise_for_status()
    return r.json()


def get_game_tabs() -> list:
    """Ambil semua kategori olahraga."""
    data = fetch_json(f"{BASE}/v3/nobarlive/gameTabs?live=true")
    return data.get("result", [])


def get_matches(game_id: int, page: int = 0, size: int = 50) -> list:
    """Ambil match per kategori (gameId)."""
    data = fetch_json(
        f"{BASE}/v3/match/getPCGameMatchByCondition",
        method="POST",
        body={"pageIndex": page, "pageSize": size, "gameId": [game_id], "flag": 0}
    )
    return data.get("result", {}).get("records", [])


def get_match_detail(match_id: int, game_id: int) -> dict:
    """Ambil detail match (URL stream terbaru)."""
    referer = f"{BASE}/livepage?matchId={match_id}&gameId={game_id}"
    data = fetch_json(
        f"{BASE}/v3/match/detail/{match_id}/{game_id}?type=",
        referer=referer
    )
    return data.get("result", {})


def stream_domain(url: str) -> str:
    """Ekstrak domain dari URL stream."""
    p = urlparse(url)
    return f"{p.scheme}://{p.netloc}"


def to_wib(ts: int) -> str:
    """Konversi unix timestamp → format WIB."""
    dt = datetime.fromtimestamp(ts, tz=WIB)
    return dt.strftime("%d %b %Y %H:%M")


def build_m3u(entries: list) -> str:
    """Build konten M3U dari list entry."""
    lines = ["#EXTM3U", ""]

    for e in entries:
        # EXVLCOPT dari domain stream (bukan web player)
        dom = stream_domain(e["url"])
        ua = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/158.0.0.0 Safari/537.36"

        extinf = (
            f'#EXTINF:-1,'
            f'tvg-logo="{e["logo"]}",'
            f'group-title="{e["group"]}",'
            f'tvg-name="{e["name"]}",'
            f'{e["title"]} [{e["time_wib"]}]'
        )
        lines.append(extinf)
        lines.append(
            f'{e["url"]}'
            f'#EXTVLCOPT:http-user-agent={ua}'
        )
        lines.append(
            f'#EXTVLCOPT:http-referrer={dom}/'
        )
        lines.append("")

    return "\n".join(lines)


def main():
    print("⏳ Mengambil daftar kategori...")
    tabs = get_game_tabs()
    print(f"   Ditemukan {len(tabs)} kategori: "
          f"{', '.join(t['tabName'] for t in tabs)}")

    all_matches = []

    for tab in tabs:
        gid = tab["gameId"]
        name = tab["tabName"]
        print(f"\n⏳ Scraping [{name}] (gameId={gid})...")

        matches = get_matches(gid)
        print(f"   Total match: {len(matches)}")

        for m in matches:
            if not m.get("liveUrls"):
                continue
            match_id = m["matchId"]
            print(f"   🔴 {m['homeName']} vs {m['awayName']} "
                  f"→ ambil detail...")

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

            home = detail.get("homeName", "?")
            away = detail.get("awayName", "?")
            league = detail.get("leagueName", name)
            logo = detail.get("leagueLogo", "") or detail.get("homeLogo", "")

            match_title = f"{home} vs {away}"
            group = f"{name} - {league}"

            for lu in live_urls:
                # m3u8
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

                # flv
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

    # ─── Urutkan berdasarkan waktu ─────────────────────────
    all_matches.sort(key=lambda x: x["ts"])

    # ─── Tulis file ────────────────────────────────────────
    content = build_m3u(all_matches)
    with open(OUTPUT, "w", encoding="utf-8") as f:
        f.write(content)

    print(f"\n✅ Selesai! {len(all_matches)} stream → {OUTPUT}")


if __name__ == "__main__":
    main()   
