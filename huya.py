import re
import time
import random
import hashlib
from concurrent.futures import ThreadPoolExecutor, as_completed
from curl_cffi import requests as cffi_requests

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Linux; Android 10; K) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/158.0.0.0 Mobile Safari/537.36",
    "Referer": "https://www.qie.tv/",
    "Accept": "application/json, text/plain, */*",
}

# Map kategori China → Indonesia
CAT_MAP = {
    "颜值": "Kecantikan",
    "NBA": "NBA",
    "篮球": "Basket",
    "足球": "Sepak Bola",
    "网球/排球": "Tenis/Voli",
    "棒球/橄榄球/冰球": "Bola Base/Amerika/Hoki",
    "台球": "Biliar",
    "搏击": "Tinju/MLM",
    "综合": "Umum",
    "棋牌/游戏": "Catur/Game",
}

def get_categories():
    url = "https://www.qie.tv/api/ajax/get_column_category"
    try:
        r = cffi_requests.get(url, headers=HEADERS,
                              impersonate="chrome", timeout=10)
        data = r.json()
        nav = data.get("data", {}).get("leftNav", [])
        return [(c["short_name"], c["tag_name"]) for c in nav]
    except Exception:
        return []

def get_rooms(category, page=1):
    url = (f"https://www.qie.tv/api/live/vlist"
           f"?page_size=60&shortName={category}&page={page}")
    try:
        r = cffi_requests.get(url, headers=HEADERS,
                              impersonate="chrome", timeout=10)
        data = r.json()
        if isinstance(data, str) or not isinstance(data, dict):
            return []
        return data.get("data", {}).get("result", []) or []
    except Exception:
        return []

def get_flv_url(room_id):
    _t = random.randint(10000000, 99999999)
    # Coba beberapa kemungkinan sign
    candidates = [
        hashlib.md5(f"{room_id}{_t}".encode()).hexdigest(),
        hashlib.md5(f"cdn=ws&nofan=yes&_t={_t}".encode()).hexdigest(),
        hashlib.md5(f"{room_id}&cdn=ws&nofan=yes&_t={_t}".encode()).hexdigest(),
    ]
    for sign in candidates:
        url = (f"https://www.qie.tv/swf_api/web_room/{room_id}"
               f"?cdn=ws&nofan=yes&_t={_t}&sign={sign}")
        try:
            r = cffi_requests.get(url, headers=HEADERS,
                                  impersonate="chrome", timeout=10)
            data = r.json()
            if data.get("error") != 0:
                continue
            d = data.get("data", {})
            rtmp_url = d.get("rtmp_url", "")
            rtmp_live = d.get("rtmp_live", "")
            if rtmp_url and rtmp_live:
                return f"{rtmp_url}/{rtmp_live}"
        except Exception:
            continue

    # Fallback: scrape HTML page
    try:
        url = f"https://www.qie.tv/{room_id}"
        r = cffi_requests.get(url, headers=HEADERS,
                              impersonate="chrome", timeout=10)
        m = re.search(r'"rtmp_url"\s*:\s*"(.*?)"', r.text)
        m2 = re.search(r'"rtmp_live"\s*:\s*"(.*?)"', r.text)
        if m and m2:
            return f"{m.group(1)}/{m.group(2)}"
    except Exception:
        pass
    return None

def fetch_room(room, short_name, tag_name):
    room_id = str(room["room_id"])
    name = room["room_name"].strip()
    logo = room.get("room_src", "")
    # Terjemahkan group-title
    group = CAT_MAP.get(tag_name, tag_name)

    flv = get_flv_url(room_id)
    if not flv:
        return None

    line = (
        f'#EXTINF:-1 '
        f'tvg-id="qie.{short_name.lower()}.{room_id}" '
        f'tvg-name="{name}" '
        f'tvg-logo="{logo}" '
        f'group-title="{group}",{name}'
    )
    return [line, flv]

def generate_m3u(output="playlist.m3u"):
    lines = ["#EXTM3U"]
    all_rooms = []

    categories = get_categories()
    if not categories:
        categories = [
            ("YZ", "颜值"), ("NBA", "NBA"),
            ("Basketball", "篮球"), ("Football", "足球"),
            ("Tennis", "网球/排球"), ("MLB", "棒球/橄榄球/冰球"),
            ("Billiards", "台球"), ("Fight", "搏击"),
            ("Others", "综合"), ("Game", "棋牌/游戏"),
        ]
    print(f"Kategori: {len(categories)}")

    for short_name, tag_name in categories:
        rooms = get_rooms(short_name)
        for r in rooms:
            all_rooms.append((r, short_name, tag_name))
        group = CAT_MAP.get(tag_name, tag_name)
        print(f"[{group}] {len(rooms)} rooms")

    if not all_rooms:
        print("Tidak ada room")
        with open(output, "w") as f:
            f.write("#EXTM3U\n")
        return

    success = 0
    with ThreadPoolExecutor(max_workers=5) as pool:
        futures = {
            pool.submit(fetch_room, room, sn, tn): (room, sn, tn)
            for room, sn, tn in all_rooms
        }
        done = 0
        for fut in as_completed(futures):
            done += 1
            try:
                result = fut.result()
                if result:
                    lines.extend(result)
                    success += 1
            except Exception:
                pass
            if done % 20 == 0:
                print(f"  progress: {done}/{len(all_rooms)} "
                      f"(sukses: {success})")

    with open(output, "w") as f:
        f.write("\n".join(lines))
    print(f"\nSelesai: {output} ({success} entries)")

if __name__ == "__main__":
    generate_m3u()   
