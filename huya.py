#!/usr/bin/env python3
"""
M3U Playlist Generator - smzb365.com
Scrape semua kategori & streaming (m3u8/flv),
urutkan per waktu WIB, generate playlist.m3u
"""

import requests
import json
import time
import re
from datetime import datetime, timezone, timedelta
from urllib.parse import urlparse
from pathlib import Path

# ===================== KONFIG =====================
BASE = "https://smzb365.com"
WIB = timezone(timedelta(hours=7))
OUTPUT_FILE = "playlist.m3u"
PAGE_SIZE = 100
MAX_PAGES = 20  # safety limit

HEADERS = {
    "sec-ch-ua-platform": '"Android"',
    "lang": "en",
    "countryid": "25420",
    "sec-ch-ua": '"Chromium";v="158", "Not.A/Brand";v="24", "Brave";v="158"',
    "sysid": "120",
    "sec-ch-ua-mobile": "?1",
    "system-model": "h5-Android(K10)",
    "v": "default",
    "device": "IM90sqARSunv3k3jkG2v",
    "deviceid": "IM90sqARSunv3k3jkG2v",
    "accept": "application/json, text/plain, */*",
    "countryareaid": "27753",
    "brand": "Android",
    "devicename": "h5",
    "domain": BASE,
    "apiversion": "1",
    "domainname": BASE,
    "system-termanl": "h5",
    "terminals": "2",
    "encryption": "false",
    "user-agent": (
        "Mozilla/5.0 (Linux; Android 10; K) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/158.0.0.0 Mobile Safari/537.36"
    ),
    "clienttype": "0",
    "sec-gpc": "1",
    "sec-fetch-site": "same-origin",
    "sec-fetch-mode": "cors",
    "sec-fetch-dest": "empty",
    "referer": f"{BASE}/live",
    "accept-language": "id-ID,id;q=0.6",
    "priority": "u=1, i",
}

# Cookie (ganti jika expired)
COOKIE = {
    "_vid_t": (
        "VOAfk072UtieM7/utd73+eLN7mk/Mqx8cT3RqdN7IbX9ISej8pojiLU/"
        "O8oQXoPyrXmdOpmKgjTPCQ=="
    )
}


# ===================== UTILS =====================

def ts_to_wib(ts_ms: int) -> str:
    """Convert ms timestamp ke string WIB."""
    dt = datetime.fromtimestamp(ts_ms / 1000, tz=WIB)
    return dt.strftime("%Y-%m-%d %H:%M")


def get_domain_referrer(url: str) -> str:
    """Ambil referrer dari domain URL stream."""
    p = urlparse(url)
    return f"{p.scheme}://{p.netloc}/"


def get_user_agent() -> str:
    """User-agent default untuk EXVLCOPT."""
    return (
        "Mozilla/5.0 (Linux; Android 10; K) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/158.0.0.0 Mobile Safari/537.36"
    )


def clean_title(t: str) -> str:
    """Bersihkan karakter yang bisa merusak M3U."""
    t = t.replace(",", " ").replace('"', "'").strip()
    return re.sub(r"\s+", " ", t)


# ===================== FETCH =====================

def api_get(path: str, params: dict = None) -> dict:
    """GET request ke API."""
    url = f"{BASE}{path}"
    r = requests.get(url, headers=HEADERS, cookies=COOKIE,
                     params=params, timeout=30)
    r.raise_for_status()
    return r.json()


def api_post(path: str, body: dict) -> dict:
    """POST request ke API."""
    url = f"{BASE}{path}"
    h = {**HEADERS, "content-type": "application/json",
         "origin": BASE}
    r = requests.post(url, headers=h, cookies=COOKIE,
                      json=body, timeout=30)
    r.raise_for_status()
    return r.json()


# ===================== SCRAPE =====================

def fetch_categories() -> dict:
    """Ambil semua kategori (tag group)."""
    print("[*] Mengambil kategori...")
    try:
        data = api_get(
            "/userManager/api/c/tagGroup/getALLTagGroup/anchor",
            {"parentId": "4000001260", "searchTag": "1"}
        )
        cats = {}
        for g in data.get("data", []):
            gid = g.get("tagGroupId", "")
            name = g.get("groupName", "Other").strip()
            cats[gid] = name
        print(f"    -> {len(cats)} kategori")
        return cats
    except Exception as e:
        print(f"    [!] Gagal: {e}")
        return {}


def fetch_sports_matches() -> list:
    """Scrape semua match olahraga (paginated)."""
    print("[*] Mengambil match olahraga...")
    matches = []
    for page in range(1, MAX_PAGES + 1):
        try:
            data = api_get(
                "/sports/api/c/live/getMatchStreamPages",
                {
                    "page": page,
                    "pageSize": PAGE_SIZE,
                    "type": 0,
                    "lang": "en",
                    "sysId": 120,
                }
            )
            items = data.get("data", {}).get("list", [])
            if not items:
                break
            matches.extend(items)
            total = data["data"].get("total", 0)
            print(f"    -> Page {page}: {len(items)} items "
                  f"(total: {total})")
            if len(matches) >= total:
                break
            time.sleep(0.5)
        except Exception as e:
            print(f"    [!] Page {page}: {e}")
            break
    print(f"    Total match: {len(matches)}")
    return matches


def fetch_live_rooms() -> list:
    """Scrape semua live room (paginated)."""
    print("[*] Mengambil live rooms...")
    rooms = []
    for page in range(1, MAX_PAGES + 1):
        try:
            data = api_get(
                "/liveServer/api/c/liveNewInfo/liveStreamingListNoLogin",
                {
                    "page": page,
                    "pageSize": PAGE_SIZE,
                    "sysId": 120,
                    "lang": "en",
                }
            )
            items = data.get("data", {}).get("list", [])
            if not items:
                break
            rooms.extend(items)
            total = data["data"].get("total", 0)
            print(f"    -> Page {page}: {len(items)} items "
                  f"(total: {total})")
            if len(rooms) >= total:
                break
            time.sleep(0.5)
        except Exception as e:
            print(f"    [!] Page {page}: {e}")
            break
    print(f"    Total rooms: {len(rooms)}")
    return rooms


# ===================== PARSE STREAMS =====================

def parse_sports_streams(match: dict, cats: dict) -> list:
    """
    Parse streamLives dari match olahraga.
    Return list of dicts: {title, logo, category, time, urls}
    """
    streams = []
    stream_lives_raw = match.get("streamLives", "")
    if not stream_lives_raw:
        return streams

    try:
        stream_lives = json.loads(stream_lives_raw)
    except (json.JSONDecodeError, TypeError):
        return streams

    home = match.get("homeName", "?")
    away = match.get("awayName", "?")
    comp = match.get("competitionName", "")
    match_time = int(match.get("matchTime", 0))
    logo = match.get("competitionLogo", "")
    tag_gid = match.get("tagGroupId", "")
    category = cats.get(tag_gid, "Sports")

    # Time label
    if match_time:
        time_label = ts_to_wib(match_time)
    else:
        time_label = "LIVE"

    title_base = f"{comp} {home} VS {away}"
    title = f"{title_base} [{time_label}]"

    for idx, s in enumerate(stream_lives):
        if not s.get("status"):
            continue
        m3u8 = s.get("m3u8", "")
        flv = s.get("flv", "")
        resolution = s.get("resolution", "")
        quality_label = f" {resolution}" if resolution else ""

        for url in [u for u in [m3u8, flv] if u]:
            streams.append({
                "title": clean_title(title + quality_label),
                "logo": logo,
                "category": category,
                "time_ms": match_time,
                "url": url,
                "referrer": get_domain_referrer(url),
            })

    return streams


def parse_live_room_streams(room: dict, cats: dict) -> list:
    """
    Parse pullUrlRsp dari live room.
    Return list of dicts.
    """
    streams = []
    pull = room.get("pullUrlRsp", {})
    lines = pull.get("lines", [])
    if not lines:
        return streams

    title_raw = room.get("roomTitle", "")
    # Coba ambil English title
    title_json = room.get("roomTitleJson", {})
    if title_json:
        default = title_json.get("default", {})
        title_raw = default.get("en", title_raw)

    # Category dari newLiveType "groupId-tagId"
    new_live_type = room.get("newLiveType", "")
    tag_gid = new_live_type.split("-")[0] if "-" in new_live_type else ""
    category = cats.get(tag_gid, "Live")

    # Logo: pakai roomCover
    cover = room.get("roomCover", "")
    if cover and cover.startswith("/"):
        cover = f"{BASE}{cover}"

    # Live room tidak punya matchTime, pakai "LIVE"
    time_label = "LIVE"
    title = f"{title_raw} [{time_label}]"

    for line in lines:
        play_urls = line.get("playUrlList", {})
        for quality, qdata in play_urls.items():
            if isinstance(qdata, dict):
                m3u8 = qdata.get("M3U8", "") or qdata.get("m3u8", "")
                flv = qdata.get("FLV", "") or qdata.get("flv", "")
                for url in [u for u in [m3u8, flv] if u]:
                    streams.append({
                        "title": clean_title(title),
                        "logo": cover,
                        "category": category,
                        "time_ms": 0,  # LIVE
                        "url": url,
                        "referrer": get_domain_referrer(url),
                    })

        # Juga cek subDataMap (untuk TRTC streams yang punya
        # playUrlList di subDataMap)
        sub_data = line.get("subDataMap", {})
        for q, qd in sub_data.items():
            if isinstance(qd, dict):
                m3u8 = qd.get("M3U8", "") or qd.get("m3u8", "")
                flv = qd.get("FLV", "") or qd.get("flv", "")
                for url in [u for u in [m3u8, flv] if u]:
                    streams.append({
                        "title": clean_title(title),
                        "logo": cover,
                        "category": category,
                        "time_ms": 0,
                        "url": url,
                        "referrer": get_domain_referrer(url),
                    })

    return streams


# ===================== GENERATE M3U =====================

def generate_m3u(all_streams: list) -> str:
    """Generate konten M3U dari list streams."""
    # Urutkan: LIVE dulu (time_ms=0) di akhir,
    # sisanya urut ascending per time_ms
    sorted_streams = sorted(
        all_streams,
        key=lambda x: (x["time_ms"] == 0, x["time_ms"])
    )

    lines = ["#EXTM3U"]
    seen = set()  # dedup URL

    for s in sorted_streams:
        url = s["url"]
        if url in seen:
            continue
        seen.add(url)

        title = s["title"]
        logo = s["logo"]
        group = s["category"]
        referrer = s["referrer"]
        ua = get_user_agent()

        # #EXTINF line
        extinf = (
            f'#EXTINF:-1 '
            f'tvg-id="" '
            f'tvg-name="{title}" '
            f'tvg-logo="{logo}" '
            f'group-title="{group}",{title}'
        )
        lines.append(extinf)
        lines.append(url)

        # EXVLCOPT
        lines.append(f"#EXTVLCOPT:http-referrer={referrer}")
        lines.append(f"#EXTVLCOPT:http-user-agent={ua}")

    return "\n".join(lines) + "\n"


# ===================== MAIN =====================

def main():
    print("=" * 50)
    print("  M3U Playlist Generator - smzb365.com")
    print("=" * 50)

    # 1. Ambil kategori
    cats = fetch_categories()

    # 2. Ambil sports matches
    matches = fetch_sports_matches()

    # 3. Ambil live rooms
    rooms = fetch_live_rooms()

    # 4. Parse semua streams
    all_streams = []

    for m in matches:
        all_streams.extend(parse_sports_streams(m, cats))

    for r in rooms:
        all_streams.extend(parse_live_room_streams(r, cats))

    print(f"\n[*] Total stream URL: {len(all_streams)}")

    # 5. Generate M3U
    m3u_content = generate_m3u(all_streams)

    # 6. Simpan
    out = Path(OUTPUT_FILE)
    out.write_text(m3u_content, encoding="utf-8")
    print(f"[✓] Tersimpan: {out.resolve()}")
    print(f"    Ukuran: {out.stat().st_size / 1024:.1f} KB")
    print(f"    Entry:  {len(all_streams)} stream")


if __name__ == "__main__":
    main()   
