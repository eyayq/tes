import requests
from curl_cffi import requests as cffi_requests
from concurrent.futures import ThreadPoolExecutor, as_completed
import re
import time

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Linux; Android 8.1.0)",
    "Referer": "https://live.qq.com/"
}

CATEGORIES = [
    "Basketball", "Football", "NBA", "CBA",
    "Billiards", "Fight", "Tennis", "Game",
    "MLB", "Others"
]

def get_rooms(category, page=1):
    url = (f"https://live.qq.com/api/live/vlist"
           f"?page_size=60&shortName={category}&page={page}")
    r = cffi_requests.get(url, headers=HEADERS,
                          impersonate="chrome", timeout=10)
    return r.json().get("data", {}).get("result", [])

def get_hls_url(room_id):
    url = f"https://m.live.qq.com/{room_id}"
    r = cffi_requests.get(url, headers=HEADERS,
                          impersonate="chrome", timeout=10)
    m = re.search(r'"hls_url":"(.*?)"', r.text)
    return m.group(1) if m else None

def fetch_room(room, category):
    """Fetch hls_url untuk satu room (dipanggil parallel)"""
    room_id = room["room_id"]
    name = room["room_name"].strip()
    logo = room.get("room_src", "")
    game = room.get("game_name", category).strip()

    hls = get_hls_url(room_id)
    if not hls:
        return None

    line = (
        f'#EXTINF:-1 '
        f'tvg-id="qie.{category.lower()}.{room_id}" '
        f'tvg-name="{name}" '
        f'tvg-logo="{logo}" '
        f'group-title="{category}",{name}'
    )
    return [line, hls]

def generate_m3u(output="playlist.m3u"):
    lines = ["#EXTM3U"]
    all_rooms = []

    # 1. Fetch semua room list (sekuensial, cepat)
    for cat in CATEGORIES:
        rooms = get_rooms(cat)
        for r in rooms:
            all_rooms.append((r, cat))
        print(f"[{cat}] {len(rooms)} rooms")

    # 2. Fetch hls_url parallel (5 thread)
    with ThreadPoolExecutor(max_workers=5) as pool:
        futures = {
            pool.submit(fetch_room, room, cat): (room, cat)
            for room, cat in all_rooms
        }
        done = 0
        for fut in as_completed(futures):
            done += 1
            result = fut.result()
            if result:
                lines.extend(result)
            if done % 20 == 0:
                print(f"  progress: {done}/{len(all_rooms)}")

    with open(output, "w") as f:
        f.write("\n".join(lines))
    print(f"\n✅ Selesai: {output} ({len(lines)-1} entries)")

if __name__ == "__main__":
    generate_m3u()   
