#!/usr/bin/env python3
"""
M3U Playlist Generator v2 - smzb365.com
+ touristListTabList (kategori)
+ getMatchAnchorLiveList (logo tim)
+ tvg-logo fix (homeLogo/awayLogo full URL)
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
MAX_PAGES = 20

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
    "countryareaid": "25420",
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
    "accept-language": "id-ID,id;q=0.9",
    "priority": "u=1, i",
}

COOKIE = {
    "_vid_t": (
        "VOAfk072UtieM7/utd73+eLN7mk/Mqx8cT3RqdN7IbX9ISej8pojiLU/"
        "O8oQXoPyrXmdOpmKgjTPCQ=="
    ),
    "p_h5_u": "A58DF6A6-3552-42AC-8CE0-B3D702D4C65C",
}


# ===================== UTILS =====================

def ts_to_wib(ts_ms: int) -> str:
    dt = datetime.fromtimestamp(ts_ms / 1000, tz=WIB)
    return dt.strftime("%Y-%m-%d %H:%M")


def str_time_to_wib(s: str) -> str:
    """Convert '2026-12-03 22:40:00' (server time = WIB) ke label."""
    try:
        dt = datetime.strptime(s, "%Y-%m-%d %H:%M:%S")
        return dt.strftime("%Y-%m-%d %H:%M")
    except Exception:
        return s


def get_domain_referrer(url: str) -> str:
    p = urlparse(url)
    return f"{p.scheme}://{p.netloc}/"


def get_user_agent() -> str:
    return (
        "Mozilla/5.0 (Linux; Android 10; K) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/158.0.0.0 Mobile Safari/537.36"
    )


def clean_title(t: str) -> str:
    t = t.replace(",", " ").replace('"', "'").strip()
    return re.sub(r"\s+", " ", t)


def full_url(path: str) -> str:
    """Prefix BASE jika path relatif."""
    if not path:
        return ""
    if path.startswith("http"):
        return path
    return f"{BASE}{path}"


# ===================== FETCH =====================

def api_get(path: str, params: dict = None) -> dict:
    url = f"{BASE}{path}"
    r = requests.get(url, headers=HEADERS, cookies=COOKIE,
                     params=params, timeout=30)
    r.raise_for_status()
    return r.json()


def api_post(path: str, body: dict) -> dict:
    url = f"{BASE}{path}"
    h = {**HEADERS, "content-type": "application/json",
         "origin": BASE}
    r = requests.post(url, headers=h, cookies=COOKIE,
                      json=body, timeout=30)
    r.raise_for_status()
    return r.json()


# ===================== SCRAPE =====================

def fetch_tab_categories() -> dict:
    """
    Ambil kategori dari touristListTabList.
    Return: {tagGroupId: groupName}
    """
    print("[*] Mengambil kategori (touristListTabList)...")
    try:
        data = api_get(
            "/liveServer/api/c/liveNewInfo/touristListTabList",
            {"sysId": 120}
        )
        cats = {}
        tab_list = data.get("data", {}).get("tabList", [])
        for tab in tab_list:
            for tg in tab.get("tagList", []):
                gid = tg.get("tagGroupId", "")
                name = tg.get("groupName", "Other").strip()
                if gid and gid not in cats:
                    cats[gid] = name
        print(f"    -> {len(cats)} kategori")
        return cats
    except Exception as e:
        print(f"    [!] Gagal: {e}")
        return {}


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
            print(f"    -> Page {page}: {len(items)} (total: {total})")
            if len(rooms) >= total:
                break
            time.sleep(0.5)
        except Exception as e:
            print(f"    [!] Page {page}: {e}")
            break
    print(f"    Total rooms: {len(rooms)}")
    return rooms


def fetch_anchor_matches(anchor_ids: list) -> list:
    """
    Ambil detail match + logo tim dari getMatchAnchorLiveList.
    Return: list of match dicts
    """
    if not anchor_ids:
        return []
    print(f"[*] Mengambil anchor matches ({len(anchor_ids)} anchors)...")
    try:
        data = api_post(
            "/sports/api/c/anchorMatch/getMatchAnchorLiveList",
            {"anchorIds": anchor_ids, "sysId": 120, "lang": "en"}
        )
        matches = data.get("data", [])
        print(f"    -> {len(matches)} match detail")
        return matches
    except Exception as e:
        print(f"    [!] Gagal: {e}")
        return []


def fetch_sports_streams() -> list:
    """Scrape semua stream olahraga (paginated)."""
    print("[*] Mengambil sports stream pages...")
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
            print(f"    -> Page {page}: {len(items)} (total: {total})")
            if len(matches) >= total:
                break
            time.sleep(0.5)
        except Exception as e:
            print(f"    [!] Page {page}: {e}")
            break
    print(f"    Total sports streams: {len(matches)}")
    return matches


# ===================== PARSE =====================

def parse_sports_streams(sports_list: list, cats: dict,
                         anchor_match_map: dict) -> list:
    """
    Parse streamLives dari getMatchStreamPages.
    anchor_match_map: {matchId: anchor_match_dict} untuk logo.
    """
    streams = []
    for m in sports_list:
        stream_lives_raw = m.get("streamLives", "")
        if not stream_lives_raw:
            continue

        try:
            stream_lives = json.loads(stream_lives_raw)
        except (json.JSONDecodeError, TypeError):
            continue

        home = m.get("homeName", "?")
        away = m.get("awayName", "?")
        comp = m.get("competitionName", "")
        match_id = m.get("matchId", "")
        match_time = int(m.get("matchTime", 0))

        # === FIX TVG-LOGO ===
        # Prioritas: homeLogo dari anchor_match_map (full URL tim)
        # Fallback: competitionLogo
        logo = ""
        am = anchor_match_map.get(match_id)
        if am:
            logo = am.get("homeLogo", "") or am.get("awayLogo", "")
        if not logo:
            logo = m.get("competitionLogo", "")
        # Pastikan full URL
        logo = full_url(logo)

        # Category
        tag_gid = m.get("tagGroupId", "")
        category = cats.get(tag_gid, "Sports")

        # Time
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
            qlabel = f" {resolution}" if resolution else ""

            for url in [u for u in [m3u8, flv] if u]:
                streams.append({
                    "title": clean_title(title + qlabel),
                    "logo": logo,
                    "category": category,
                    "time_ms": match_time,
                    "url": url,
                    "referrer": get_domain_referrer(url),
                })

    return streams


def parse_live_room_streams(rooms: list, cats: dict,
                            anchor_match_map: dict) -> list:
    """
    Parse pullUrlRsp dari live rooms.
    """
    streams = []
    for room in rooms:
        pull = room.get("pullUrlRsp", {})
        lines = pull.get("lines", [])
        if not lines:
            continue

        # Title
        title_raw = room.get("roomTitle", "")
        title_json = room.get("roomTitleJson", {})
        if title_json:
            d = title_json.get("default", {})
            title_raw = d.get("en", title_raw)

        # Category
        new_live_type = room.get("newLiveType", "")
        tag_gid = new_live_type.split("-")[0] if "-" in new_live_type else ""
        category = cats.get(tag_gid, "Live")

        # === FIX TVG-LOGO ===
        # Coba ambil dari anchor_match_map (homeLogo = tim)
        user_id = room.get("userId", "")
        logo = ""
        am = anchor_match_map_by_anchor.get(user_id)
        if am:
            logo = am.get("homeLogo", "") or am.get("awayLogo", "")
        if not logo:
            # Fallback: roomCover (relative -> full)
            cover = room.get("roomCover", "")
            logo = full_url(cover)

        # Time: live room = LIVE
        time_label = "LIVE"
        title = f"{title_raw} [{time_label}]"

        for line in lines:
            # playUrlList (untuk stream HTTP)
            play_urls = line.get("playUrlList", {})
            for quality, qdata in play_urls.items():
                if isinstance(qdata, dict):
                    m3u8 = qdata.get("M3U8", "") or qdata.get("m3u8", "")
                    flv = qdata.get("FLV", "") or qdata.get("flv", "")
                    for url in [u for u in [m3u8, flv] if u]:
                        streams.append({
                            "title": clean_title(title),
                            "logo": logo,
                            "category": category,
                            "time_ms": 0,
                            "url": url,
                            "referrer": get_domain_referrer(url),
                        })

            # subDataMap (TRTC - biasanya rtmp push, skip)
            sub_data = line.get("subDataMap", {})
            for q, qd in sub_data.items():
                if isinstance(qd, dict):
                    m3u8 = qd.get("M3U8", "") or qd.get("m3u8", "")
                    flv = qd.get("FLV", "") or qd.get("flv", "")
                    for url in [u for u in [m3u8, flv] if u]:
                        streams.append({
                            "title": clean_title(title),
                            "logo": logo,
                            "category": category,
                            "time_ms": 0,
                            "url": url,
                            "referrer": get_domain_referrer(url),
                        })

    return streams


# Global untuk parse_live_room_streams
anchor_match_map_by_anchor = {}


# ===================== GENERATE M3U =====================

def generate_m3u(all_streams: list) -> str:
    sorted_streams = sorted(
        all_streams,
        key=lambda x: (x["time_ms"] == 0, x["time_ms"])
    )

    lines = ["#EXTM3U"]
    seen = set()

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

        extinf = (
            f'#EXTINF:-1 '
            f'tvg-id="" '
            f'tvg-name="{title}" '
            f'tvg-logo="{logo}" '
            f'group-title="{group}",{title}'
        )
        lines.append(extinf)
        lines.append(url)
        lines.append(f"#EXTVLCOPT:http-referrer={referrer}")
        lines.append(f"#EXTVLCOPT:http-user-agent={ua}")

    return "\n".join(lines) + "\n"


# ===================== MAIN =====================

def main():
    print("=" * 50)
    print("  M3U Playlist Generator v2 - smzb365.com")
    print("=" * 50)

    # 1. Kategori
    cats = fetch_tab_categories()

    # 2. Live rooms
    rooms = fetch_live_rooms()

    # 3. Extract anchorIds dari rooms
    anchor_ids = list({r.get("userId", "") for r in rooms if r.get("userId")})

    # 4. Anchor matches (untuk logo tim)
    anchor_matches = fetch_anchor_matches(anchor_ids)

    # Build maps
    global anchor_match_map_by_anchor
    anchor_match_map_by_anchor = {}
    anchor_match_map = {}  # matchId -> match
    for am in anchor_matches:
        mid = am.get("id", "")
        aid = am.get("anchorId", "")
        anchor_match_map[mid] = am
        anchor_match_map_by_anchor[aid] = am

    # 5. Sports streams (getMatchStreamPages)
    sports_list = fetch_sports_streams()

    # 6. Parse semua
    all_streams = []
    all_streams.extend(parse_sports_streams(sports_list, cats,
                                            anchor_match_map))
    all_streams.extend(parse_live_room_streams(rooms, cats,
                                               anchor_match_map))

    print(f"\n[*] Total stream URL: {len(all_streams)}")

    # 7. Generate & save
    m3u_content = generate_m3u(all_streams)
    out = Path(OUTPUT_FILE)
    out.write_text(m3u_content, encoding="utf-8")
    print(f"[OK] Tersimpan: {out.resolve()}")
    print(f"     Ukuran: {out.stat().st_size / 1024:.1f} KB")
    print(f"     Entry:  {len(all_streams)} stream")


if __name__ == "__main__":
    main()   
