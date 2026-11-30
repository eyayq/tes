import re
import json
from playwright.sync_api import sync_playwright
from curl_cffi import requests as cffi_requests
from concurrent.futures import ThreadPoolExecutor, as_completed
import time

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Linux; Android 10; K) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/158.0.0.0 Mobile Safari/537.36",
}

CAT_MAP = {
    "颜值": "Kecantikan", "NBA": "NBA", "篮球": "Basket",
    "足球": "Sepak Bola", "网球/排球": "Tenis/Voli",
    "棒球/橄榄球/冰球": "Baseball/Hoki", "台球": "Biliar",
    "搏击": "Tinju/MLM", "综合": "Umum", "棋牌/游戏": "Catur/Game",
}

def get_categories():
    url = "https://www.qie.tv/api/ajax/get_column_category"
    try:
        r = cffi_requests.get(url, headers=HEADERS,
                              impersonate="chrome", timeout=10)
        data = r.json()
        return [(c["short_name"], c["tag_name"])
                for c in data.get("data", {}).get("leftNav", [])]
    except:
        return []

def get_rooms(category, page=1):
    url = (f"https://www.qie.tv/api/live/vlist"
           f"?page_size=60&shortName={category}&page={page}")
    try:
        r = cffi_requests.get(url, headers=HEADERS,
                              impersonate="chrome", timeout=10)
        data = r.json()
        if not isinstance(data, dict):
            return []
        return data.get("data", {}).get("result", []) or []
    except:
        return []

def get_flv_url(browser, room_id):
    """1 browser instance, 1 page per room, intercept web_room"""
    page = browser.new_page()
    flv = None

    def on_response(response):
        nonlocal flv
        if "swf_api/web_room" in response.url:
            try:
                data = response.json()
                if data.get("error") == 0:
                    d = data["data"]
                    rtmp_url = d.get("rtmp_url", "")
                    rtmp_live = d.get("rtmp_live", "")
                    if rtmp_url and rtmp_live:
                        flv = f"{rtmp_url}/{rtmp_live}"
            except:
                pass

    page.on("response", on_response)
    try:
        page.goto(f"https://www.qie.tv/{room_id}",
                  wait_until="domcontentloaded", timeout=15000)
        page.wait_for_timeout(3000)
    except:
        pass
    finally:
        page.close()

    return flv

def generate_m3u(output="playlist.m3u"):
    lines = ["#EXTM3U"]
    all_rooms = []

    categories = get_categories()
    if not categories:
        print("Gagal ambil kategori")
        return
    print(f"Kategori: {len(categories)}")

    for sn, tn in categories:
        rooms = get_rooms(sn)
        for r in rooms:
            all_rooms.append((r, sn, tn))
        print(f"[{CAT_MAP.get(tn, tn)}] {len(rooms)} rooms")

    if not all_rooms:
        print("Tidak ada room")
        with open(output, "w") as f:
            f.write("#EXTM3U\n")
        return

    success = 0
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)

        for i, (room, sn, tn) in enumerate(all_rooms):
            room_id = str(room["room_id"])
            name = room["room_name"].strip()
            logo = room.get("room_src", "")
            group = CAT_MAP.get(tn, tn)

            flv = get_flv_url(browser, room_id)
            if flv:
                lines.append(
                    f'#EXTINF:-1 '
                    f'tvg-id="qie.{sn.lower()}.{room_id}" '
                    f'tvg-name="{name}" '
                    f'tvg-logo="{logo}" '
                    f'group-title="{group}",{name}'
                )
                lines.append(flv)
                success += 1

            if (i + 1) % 10 == 0:
                print(f"  {i+1}/{len(all_rooms)} (sukses: {success})")

        browser.close()

    with open(output, "w") as f:
        f.write("\n".join(lines))
    print(f"\nSelesai: {output} ({success} entries)")

if __name__ == "__main__":
    generate_m3u()   
