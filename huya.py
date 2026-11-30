import re
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from curl_cffi import requests as cffi_requests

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
    url = f"https://m.live.qq.com/{room_id}"
    try:
        r = cffi_requests.get(url, headers=HEADERS,
                              impersonate="chrome", timeout=10)
        # Coba ambil flv_url langsung
        m = re.search(r'"flv_url":"(.*?)"', r.text)
        if m:
            return m.group(1)
        # Fallback: derive dari hls_url
        m = re.search(r'"hls_url":"(.*?)"', r.text)
        if m:
            return m.group(1).replace(".m3u8", ".flv")
        return None
    except Exception:
        return None

def fetch_room(room, category):
    room_id = room["room_id"]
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
        f'group-title="{category}",{name}'
    )
    return [line, flv]

def generate_m3u(output="playlist.m3u"):
    lines = ["#EXTM3U"]
    all_rooms = []

    for cat in CATEGORIES:
        rooms = get_rooms(cat)
        for r in rooms:
            all_rooms.append((r, cat))
        print(f"[{cat}] {len(rooms)} rooms")

    if not all_rooms:
        print("⚠️  Tidak ada room live saat ini")
        with open(output, "w") as f:
            f.write("#EXTM3U\n")
        return

    with ThreadPoolExecutor(max_workers=5) as pool:
        futures = {
            pool.submit(fetch_room, room, cat): (room, cat)
            for room, cat in all_rooms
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
