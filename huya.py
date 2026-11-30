import re
import time
import random
import hashlib
from concurrent.futures import ThreadPoolExecutor, as_completed
from curl_cffi import requests as cffi_requests

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Linux; Android 10; K) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/158.0.0.0 Mobile Safari/537.36",
    "Referer": "https://www.qie.tv/",
    "Accept": "application/json, text/plain, */*",
}

def get_categories():
    """Fetch semua kategori dari API"""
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
    """Fetch list room per kategori"""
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
    """Fetch FLV URL via web_room API"""
    _t = random.randint(10000000, 99999999)
    url = (f"https://www.qie.tv/swf_api/web_room/{room_id}"
           f"?cdn=ws&nofan=yes&_t={_t}")
    try:
        r = cffi_requests.get(url, headers=HEADERS,
                              impersonate="chrome", timeout=10)
        data = r.json()
        if data.get("error") != 0:
            return None
        d = data.get("data", {})
        rtmp_url = d.get("rtmp_url", "")
        rtmp_live = d.get("rtmp_live", "")
        if not rtmp_url or not rtmp_live:
            return None
        return f"{rtmp_url}/{rtmp_live}"
    except Exception:
        return None

def fetch_room(room, category, tag_name):
    """Fetch FLV untuk satu room (parallel)"""
    room_id = str(room["room_id"])
    name = room["room_name"].strip()
    logo = room.get("room_src", "")

    flv = get_flv_url(room_id)
    if not flv:
        return None

    line = (
        f'#EXTINF:-1 '
        f'tvg-id="qie.{category.lower()}.{room_id}" '
        f'tvg-name="{name}" '
        f'tvg-logo="{logo}" '
        f'group-title="{tag_name}",{name}'
    )
    return [line, flv]

def generate_m3u(output="playlist.m3u"):
    lines = ["#EXTM3U"]
    all_rooms = []

    # 1. Ambil kategori dinamis dari API
    categories = get_categories()
    if not categories:
        categories = [
            ("Basketball", "篮球"), ("Football", "足球"),
            ("NBA", "NBA"), ("Billiards", "台球"),
            ("Fight", "搏击"), ("Tennis", "网球/排球"),
            ("MLB", "棒球/橄榄球/冰球"), ("Game", "棋牌/游戏"),
            ("Others", "综合"), ("YZ", "颜值"),
        ]
    print(f"Kategori: {len(categories)}")

    # 2. Fetch semua room per kategori
    for short_name, tag_name in categories:
        rooms = get_rooms(short_name)
        for r in rooms:
            all_rooms.append((r, short_name, tag_name))
        print(f"[{tag_name}] {len(rooms)} rooms")

    if not all_rooms:
        print("⚠️  Tidak ada room saat ini")
        with open(output, "w") as f:
            f.write("#EXTM3U\n")
        return

    # 3. Fetch FLV URL parallel (5 thread)
    with ThreadPoolExecutor(max_workers=5) as pool:
        futures = {
            pool.submit(fetch_room, room, cat, tag): (room, cat, tag)
            for room, cat, tag in all_rooms
        }
        done = 0
        for fut in as_completed(futures):
            done += 1
            try:
                result = fut.result()
                if result:
                    lines.extend(result)
            except Exception:
                pass
            if done % 20 == 0:
                print(f"  progress: {done}/{len(all_rooms)}")

    with open(output, "w") as f:
        f.write("\n".join(lines))
    print(f"\n✅ Selesai: {output} ({len(lines) - 1} entries)")

if __name__ == "__main__":
    generate_m3u()   
