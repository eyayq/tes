#!/usr/bin/env python3
"""
M3U Playlist Generator v4 - smzb365.com
Semua kategori, semua halaman, bahasa Indonesia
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
IMG_BASE = "https://img.smzb365.com"
WIB = timezone(timedelta(hours=7))
OUTPUT_FILE = "playlist.m3u"
PAGE_SIZE = 100
MAX_PAGES = 30
SPORT_TYPES = [0, 1, 2, 3]  # semua type olahraga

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

# ===================== TERJEMAHAN =====================
CAT_ID = {
    "football": "Sepak Bola",
    "足球": "Sepak Bola",
    "basketball": "Basket",
    "篮球": "Basket",
    "game": "Game",
    "游戏": "Game",
    "electronic": "Elektronik",
    "电子": "Elektronik",
    "real-life games": "Live Casino",
    "真人": "Live Casino",
    "chess and cards": "Catur & Kartu",
    "棋牌": "Catur & Kartu",
    "slot machines": "Slot",
    "老虎机": "Slot",
    "esports": "Esports",
    "电竞": "Esports",
    "photoshoot": "Foto",
    "写真": "Foto",
    "activity": "Aktivitas",
    "活动": "Aktivitas",
    "match highlights": "Highlight",
    "赛事集锦": "Highlight",
    "race set": "Highlight",
    "赛集": "Highlight",
    "hd": "HD",
    "高清": "HD",
    "badminton": "Badminton",
    "羽毛球": "Badminton",
    "water sports": "Olahraga Air",
    "taekwondo": "Taekwondo",
    "racing": "Balapan",
    "mahjong": "Mahjong",
    "billiards": "Biliar",
    "gymnastics": "Senam",
    "national games": "Olahraga Nasional",
    "snooker": "Snooker",
    "f1": "F1",
    "volleyball": "Voli",
    "puck": "Hoki Es",
    "baseball": "Baseball",
    "tennis": "Tenis",
    "table tennis": "Tenis Meja",
    "olives": "Olahraga",
    "橄榄": "Olahraga",
    "african champions league tier 2 draw": "AFC CL",
    "publicity": "Promo",
    "宣传": "Promo",
    "beautiful woman photo": "Foto",
    "美女写真": "Foto",
}

COMP_ID = {
    "saudi professional league": "Liga Pro Saudi",
    "ksa professional league": "Liga Pro Saudi",
    "united arab emirates adnoc pro-league": "Liga Pro UAE",
    "uae adnoc pro-league": "Liga Pro UAE",
    "qatar stars league": "Liga Bintang Qatar",
    "qat stars league": "Liga Bintang Qatar",
    "iraq stars league": "Liga Bintang Irak",
    "fifa u17 world cup": "Piala Dunia U17",
    "russia woman's cup": "Kup Wanita Rusia",
    "russia wrc": "Kup Wanita Rusia",
    "premier league": "Premier League",
    "la liga": "La Liga",
    "bundesliga": "Bundesliga",
    "serie a": "Serie A",
    "ligue 1": "Ligue 1",
    "champions league": "Champions League",
    "europa league": "Europa League",
    "epl": "Premier League",
    "afcon": "Piala Afrika",
    "copa libertadores": "Copa Libertadores",
    "mls": "MLS",
    "j-league": "J-League",
    "k-league": "K-League",
    "a-league": "A-League",
    "eredivisie": "Eredivisie",
    "primeira liga": "Primeira Liga",
    "super league": "Super League",
    "chinese super league": "Liga Super Tiongkok",
    "indonesian super league": "Liga 1 Indonesia",
    "brazilian serie a": "Seri A Brasil",
    "argentine primera": "Primera Argentina",
    "uruguayan primera": "Primera Uruguay",
    "colombian primera": "Primera Kolombia",
    "peruvian primera": "Primera Peru",
    "chilean primera": "Primera Cile",
    "mexican ligue mx": "Liga MX",
    "japan l-league": "J-League",
    "australia a-league": "A-League",
    "india i-league": "I-League",
    "thai league 1": "Liga 1 Thailand",
    "vietnam v-league": "V-League",
    "philippines pl": "Philippines PL",
    "malaysia super league": "Liga Super Malaysia",
    "singapore premier": "Singapore Premier",
}


def translate_category(name: str) -> str:
    key = name.strip().lower()
    if key in CAT_ID:
        return CAT_ID[key]
    key2 = key.replace(" ", "")
    for k, v in CAT_ID.items():
        if k.replace(" ", "") == key2:
            return v
    return name


def translate_competition(name: str) -> str:
    key = name.strip().lower()
    if key in COMP_ID:
        return COMP_ID[key]
    return name


# ===================== UTILS =====================

def ts_to_wib(ts_ms: int) -> str:
    dt = datetime.fromtimestamp(ts_ms / 1000, tz=WIB)
    return dt.strftime("%Y-%m-%d %H:%M")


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
    if not path:
        return ""
    if path.startswith("http"):
        return path
    if path.startswith("/scUpload/"):
        return f"{IMG_BASE}{path}"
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
    """Kategori dari touristListTabList."""
    print("[*] Mengambil kategori (tabList)...")
    try:
        data = api_get(
            "/liveServer/api/c/liveNewInfo/touristListTabList",
            {"sysId": 120}
        )
        cats = {}
        for tab in data.get("data", {}).get("tabList", []):
            for tg in tab.get("tagList", []):
                gid = tg.get("tagGroupId", "")
                name = tg.get("groupName", "Lainnya").strip()
                if gid and gid not in cats:
                    cats[gid] = translate_category(name)
        print(f"    -> {len(cats)} kategori")
        return cats
    except Exception as e:
        print(f"    [!] Gagal: {e}")
        return {}


def fetch_all_tag_groups() -> dict:
    """SEMUA kategori termasuk HD, dari getALLTagGroup."""
    print("[*] Mengambil semua tag group...")
    try:
        data = api_get(
            "/userManager/api/c/tagGroup/getALLTagGroup/anchor",
            {"parentId": "4000001260", "searchTag": "1"}
        )
        cats = {}
        for g in data.get("data", []):
            gid = g.get("tagGroupId", "")
            name = g.get("groupName", "Lainnya").strip()
            if gid:
                cats[gid] = translate_category(name)
        print(f"    -> {len(cats)} kategori")
        return cats
    except Exception as e:
        print(f"    [!] Gagal: {e}")
        return {}


def fetch_live_rooms() -> list:
    """Semua live room (paginated)."""
    print("[*] Mengambil live rooms...")
    rooms = []
    for page in range(1, MAX_PAGES + 1):
        try:
            data = api_get(
                "/liveServer/api/c/liveNewInfo/liveStreamingListNoLogin",
                {"page": page, "pageSize": PAGE_SIZE,
                 "sysId": 120, "lang": "en"}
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
    """Detail match + logo tim."""
    if not anchor_ids:
        return []
    print(f"[*] Anchor matches ({len(anchor_ids)} anchors)...")
    try:
        data = api_post(
            "/sports/api/c/anchorMatch/getMatchAnchorLiveList",
            {"anchorIds": anchor_ids, "sysId": 120, "lang": "en"}
        )
        matches = data.get("data", [])
        print(f"    -> {len(matches)} match")
        return matches
    except Exception as e:
        print(f"    [!] Gagal: {e}")
        return []


def fetch_sports_streams() -> list:
    """Semua sports stream, semua type (0-3)."""
    print("[*] Mengambil sports streams (semua type)...")
    matches = []
    for st in SPORT_TYPES:
        for page in range(1, MAX_PAGES + 1):
            try:
                data = api_get(
                    "/sports/api/c/live/getMatchStreamPages",
                    {"page": page, "pageSize": PAGE_SIZE,
                     "type": st, "lang": "en", "sysId": 120}
                )
                items = data.get("data", {}).get("list", [])
                if not items:
                    break
                matches.extend(items)
                total = data["data"].get("total", 0)
                print(f"    -> Type {st} page {page}: "
                      f"{len(items)} (total: {total})")
                if len(items) < PAGE_SIZE:
                    break
                time.sleep(0.3)
            except Exception:
                break
    print(f"    Total sports: {len(matches)}")
    return matches


# ===================== PARSE =====================

_am_by_anchor = {}


def parse_sports_streams(sports_list, cats, am_map) -> list:
    streams = []
    for m in sports_list:
        raw = m.get("streamLives", "")
        if not raw:
            continue
        try:
            sl = json.loads(raw)
        except (json.JSONDecodeError, TypeError):
            continue

        home = m.get("homeName", "?")
        away = m.get("awayName", "?")
        comp = translate_competition(m.get("competitionName", ""))
        mid = m.get("matchId", "")
        mt = int(m.get("matchTime", 0))

        # Logo: homeLogo > competitionLogo
        logo = ""
        am = am_map.get(mid)
        if am:
            logo = am.get("homeLogo", "") or am.get("awayLogo", "")
        if not logo:
            logo = m.get("competitionLogo", "")
        logo = full_url(logo)

        # Kategori
        gid = m.get("tagGroupId", "")
        cat = cats.get(gid, "Olahraga")

        # Waktu
        tl = ts_to_wib(mt) if mt else "LIVE"
        title = f"{comp} {home} VS {away} [{tl}]"

        for s in sl:
            if not s.get("status"):
                continue
            m3u8 = s.get("m3u8", "")
            flv = s.get("flv", "")
            res = s.get("resolution", "")
            ql = f" {res}" if res else ""
            for url in [u for u in [m3u8, flv] if u]:
                streams.append({
                    "title": clean_title(title + ql),
                    "logo": logo,
                    "category": cat,
                    "time_ms": mt,
                    "url": url,
                    "referrer": get_domain_referrer(url),
                })
    return streams


def parse_live_room_streams(rooms, cats) -> list:
    streams = []
    for room in rooms:
        pull = room.get("pullUrlRsp", {})
        lines = pull.get("lines", [])
        if not lines:
            continue

        # Title
        tr = room.get("roomTitle", "")
        tj = room.get("roomTitleJson", {})
        if tj:
            d = tj.get("default", {})
            tr = d.get("en", tr)

        # Kategori
        nlt = room.get("newLiveType", "")
        gid = nlt.split("-")[0] if "-" in nlt else ""
        cat = cats.get(gid, "Live")

        # Logo
        uid = room.get("userId", "")
        logo = ""
        am = _am_by_anchor.get(uid)
        if am:
            logo = am.get("homeLogo", "") or am.get("awayLogo", "")
        if not logo:
            logo = full_url(room.get("roomCover", ""))

        title = f"{tr} [LIVE]"

        for line in lines:
            pu = line.get("playUrlList", {})
            for q, qd in pu.items():
                if isinstance(qd, dict):
                    m3u8 = qd.get("M3U8", "") or qd.get("m3u8", "")
                    flv = qd.get("FLV", "") or qd.get("flv", "")
                    for url in [u for u in [m3u8, flv] if u]:
                        streams.append({
                            "title": clean_title(title),
                            "logo": logo,
                            "category": cat,
                            "time_ms": 0,
                            "url": url,
                            "referrer": get_domain_referrer(url),
                        })
            sd = line.get("subDataMap", {})
            for q, qd in sd.items():
                if isinstance(qd, dict):
                    m3u8 = qd.get("M3U8", "") or qd.get("m3u8", "")
                    flv = qd.get("FLV", "") or qd.get("flv", "")
                    for url in [u for u in [m3u8, flv] if u]:
                        streams.append({
                            "title": clean_title(title),
                            "logo": logo,
                            "category": cat,
                            "time_ms": 0,
                            "url": url,
                            "referrer": get_domain_referrer(url),
                        })
    return streams


# ===================== GENERATE M3U =====================

def generate_m3u(all_streams: list) -> str:
    sorted_s = sorted(
        all_streams,
        key=lambda x: (x["time_ms"] == 0, x["time_ms"])
    )
    lines = ["#EXTM3U"]
    seen = set()
    for s in sorted_s:
        url = s["url"]
        if url in seen:
            continue
        seen.add(url)
        t = s["title"]
        logo = s["logo"]
        grp = s["category"]
        ref = s["referrer"]
        ua = get_user_agent()
        lines.append(
            f'#EXTINF:-1 '
            f'tvg-id="" '
            f'tvg-name="{t}" '
            f'tvg-logo="{logo}" '
            f'group-title="{grp}",{t}'
        )
        lines.append(url)
        lines.append(f"#EXTVLCOPT:http-referrer={ref}")
        lines.append(f"#EXTVLCOPT:http-user-agent={ua}")
    return "\n".join(lines) + "\n"


# ===================== MAIN =====================

def main():
    print("=" * 45)
    print("  M3U Generator v4 - smzb365.com")
    print("  Semua kategori & halaman")
    print("=" * 45)

    # 1. Kategori (merge 2 sumber)
    cats = fetch_tab_categories()
    cats.update(fetch_all_tag_groups())
    print(f"    Total kategori: {len(cats)}")

    # 2. Live rooms
    rooms = fetch_live_rooms()

    # 3. Anchor IDs
    anchor_ids = list(
        {r.get("userId", "") for r in rooms if r.get("userId")}
    )

    # 4. Anchor matches (logo tim)
    anchor_matches = fetch_anchor_matches(anchor_ids)

    global _am_by_anchor
    _am_by_anchor = {}
    am_map = {}
    for am in anchor_matches:
        am_map[am.get("id", "")] = am
        _am_by_anchor[am.get("anchorId", "")] = am

    # 5. Sports streams (semua type)
    sports_list = fetch_sports_streams()

    # 6. Parse semua
    all_streams = []
    all_streams.extend(
        parse_sports_streams(sports_list, cats, am_map)
    )
    all_streams.extend(parse_live_room_streams(rooms, cats))

    print(f"\n[*] Total stream: {len(all_streams)}")

    # 7. Generate & simpan
    m3u = generate_m3u(all_streams)
    out = Path(OUTPUT_FILE)
    out.write_text(m3u, encoding="utf-8")
    print(f"[OK] {out.resolve()}")
    print(f"     {out.stat().st_size / 1024:.1f} KB, "
          f"{len(all_streams)} entry")


if __name__ == "__main__":
    main()   
