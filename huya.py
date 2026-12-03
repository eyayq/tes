#!/usr/bin/env python3
"""
Scrape yalla-shoot.xin → playlist.m3u
pip install curl_cffi
"""

import json as _json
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
PAGE_SIZE = 50

HEADERS = {
    "lan": "in",
    "devicetype": "android",
    "appversion": "1.0.1",
    "user-agent": ("Mozilla/5.0 (Linux; Android 10; K) "
                   "AppleWebKit/537.36 (KHTML, like Gecko) "
                   "Chrome/158.0.0.0 Mobile Safari/537.36"),
    "accept": "*",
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


def fetch_json(url: str, method: str = "GET", body: dict = None,
               referer: str = None):
    h = get_headers(referer)
    if method == "POST":
        h["content-type"] = "application/json"
        h["origin"] = BASE
        r = cffi_requests.post(
            url, data=_json.dumps(body), headers=h,
            impersonate="chrome", timeout=15
        )
    else:
        r = cffi_requests.get(
            url, headers=h,
            impersonate="chrome", timeout=15
        )
    r.raise_for_status()
    data = r.json()
    # Debug
    if "getPCGameMatch" in url:
        res = data.get("result")
        print(f"     [DEBUG] {r.status_code} "
              f"result={'null' if res is None else len(res.get('records',[]))} recs")
    return data


# ─── API ───────────────────────────────────────────────────

def get_game_tabs() -> list:
    data = fetch_json(f"{BASE}/v3/nobarlive/gameTabs?live=true")
    return data.get("result") or []


def get_leagues(game_id: int) -> list:
    data = fetch_json(
        f"{BASE}/v3/match/getItemsByLeagueId"
        f"?gameId={game_id}&flag=2"
    )
    result = data.get("result") or {}
    return result.get("matchSortList", [])


def get_match_summary(game_id: int) -> dict:
    data = fetch_json(
        f"{BASE}/v3/match/pcHomeMatchSum"
        f"?gameId={game_id}&leagueId="
    )
    return data.get("result") or {}


def get_matches_page(game_id: int, page: int, size: int) -> tuple:
    data = fetch_json(
        f"{BASE}/v3/match/getPCGameMatchByCondition",
        method="POST",
        body={"pageIndex": page, "pageSize": size,
              "gameId": [game_id], "flag": 0}
    )
    result = data.get("result") or {}
    return result.get("records", []), result.get("total", 0)


def get_all_matches(game_id: int) -> list:
    all_records = []
    page = 0
    while True:
        records, total = get_matches_page(game_id, page, PAGE_SIZE)
        if not records:
            break
        all_records.extend(records)
        print(f"     Page {page+1}: {len(records)} (total: {total})")
        if len(all_records) >= total:
            break
        page += 1
    return all_records


def get_match_detail(match_id: int, game_id: int) -> dict:
    referer = f"{BASE}/livepage?matchId={match_id}&gameId={game_id}"
    data = fetch_json(
        f"{BASE}/v3/match/detail/{match_id}/{game_id}?type=",
        referer=referer
    )
    return data.get("result") or {}


# ─── Helpers ───────────────────────────────────────────────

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
        lines.append(f'#EXTVLCOPT:http-user-agent={UA_PC}')
        lines.append(f'#EXTVLCOPT:http-referrer={dom}/')
        lines.append("")
    return "\n".join(lines)


# ─── Main ──────────────────────────────────────────────────

def main():
    print("⏳ Init session...")
    init_session()

    print("⏳ Mengambil daftar kategori...")
    tabs = get_game_tabs()
    if not tabs:
        print("❌ Tidak ada kategori")
        return
    print(f"   Ditemukan {len(tabs)} kategori: "
          f"{', '.join(t['tabName'] for t in tabs)}")

    all_matches = []

    for tab in tabs:
        gid = tab["gameId"]
        name = tab["tabName"]
        print(f"\n⏳ [{name}] (gameId={gid})")

        leagues = get_leagues(gid)
        print(f"   Liga: {len(leagues)}")

        summary = get_match_summary(gid)
        live_total = summary.get("liveMatchTotal", 0)
        all_total = summary.get("allMatchTotal", 0)
        print(f"   Live: {live_total} | Total: {all_total}")

        if live_total == 0:
            print(f"   ⚠️ Skip")
            continue

        print(f"   Mengambil match...")
        records = get_all_matches(gid)
        if not records:
            print(f"   ⚠️ Tidak ada match")
            continue

        for m in records:
            if not m.get("liveUrls"):
                continue
            match_id = m["matchId"]
            home = m.get("homeName", "?")
            away = m.get("awayName", "?")
            print(f"   🔴 {home} vs {away}")

            try:
                detail = get_match_detail(match_id, gid)
            except Exception as ex:
                print(f"      ⚠️ {ex}")
                continue

            live_urls = detail.get("liveUrls", [])
            if not live_urls:
                continue

            start_ts = detail.get("startTime", 0)
            time_wib = to_wib(start_ts) if start_ts else "N/A"
            league = detail.get("leagueName", name)
            logo = (detail.get("leagueLogo", "")
                    or detail.get("homeLogo", ""))
            match_title = f"{home} vs {away}"
            group = f"{name} - {league}"

            for lu in live_urls:
                url_m3u8 = lu.get("liveUrl", "")
                if url_m3u8:
                    all_matches.append({
                        "ts": start_ts, "time_wib": time_wib,
                        "name": f"{match_title} ({league})",
                        "title": match_title, "group": group,
                        "logo": logo, "url": url_m3u8,
                    })
                url_flv = lu.get("liveUrlFlv", "")
                if url_flv:
                    all_matches.append({
                        "ts": start_ts, "time_wib": time_wib,
                        "name": f"{match_title} ({league}) [FLV]",
                        "title": f"{match_title} [FLV]",
                        "group": group, "logo": logo, "url": url_flv,
                    })

    all_matches.sort(key=lambda x: x["ts"])

    content = build_m3u(all_matches)
    with open(OUTPUT, "w", encoding="utf-8") as f:
        f.write(content)

    print(f"\n✅ Selesai! {len(all_matches)} stream → {OUTPUT}")


if __name__ == "__main__":
    main()   
