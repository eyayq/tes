import re
import time
import random
import hashlib
from concurrent.futures import ThreadPoolExecutor, as_completed
from curl_cffi.requests import Session

# ===== KONFIGURASI PROXY =====
PROXY_HOST = "64.137.96.74"
PROXY_PORT = 6641
PROXY_USER = "svr00000"
PROXY_PASS = "bhns0000"

# ===== MAP KATEGORI =====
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

HEADERS = {
    "Referer": "https://www.qie.tv/",
    "Accept": "application/json, text/plain, */*",
}


def make_session():
    """Buat session dengan proxy + impersonate chrome."""
    return Session(
        impersonate="chrome",
        proxy=f"http://{PROXY_HOST}:{PROXY_PORT}",
        proxy_auth=(PROXY_USER, PROXY_PASS),
        timeout=15,
    )


def sanitize(name: str) -> str:
    """Bersihkan karakter yang merusak M3U."""
    return name.replace('"', "'").replace(',', ' ')


def get_categories(s: Session):
    """Ambil daftar kategori dari API."""
    url = "https://www.qie.tv/api/ajax/get_column_category"
    try:
        r = s.get(url, headers=HEADERS)
        data = r.json()
        nav = data.get("data", {}).get("leftNav", [])
        return [(c["short_name"], c["tag_name"]) for c in nav]
    except Exception as e:
        print(f"  [!] get_categories error: {e}")
        return []


def get_rooms(s: Session, category, max_pages=3):
    """Ambil daftar room per kategori (dengan pagination)."""
    all_rooms = []
    for page in range(1, max_pages + 1):
        url = (f"https://www.qie.tv/api/live/vlist"
               f"?page_size=60&shortName={category}&page={page}")
        try:
            r = s.get(url, headers=HEADERS)
            data = r.json()
            if not isinstance(data, dict):
                break
            rooms = data.get("data", {}).get("result", []) or []
            if not rooms:
                break
            all_rooms.extend(rooms)
        except Exception:
            break
        time.sleep(0.3)
    return all_rooms


def get_flv_url(s: Session, room_id):
    """Scrape halaman room untuk dapat URL stream."""
    try:
        url = f"https://www.qie.tv/{room_id}"
        r = s.get(url, headers=HEADERS)
        if r.status_code != 200:
            return None
        html = r.text

        # Pola 1: flv_url / stream_url / play_url di JSON
        m = re.search(
            r'"(?:flv_url|stream_url|play_url|flv)"\s*:\s*"([^"]+)"', html)
        if m:
            return m.group(1)

        # Pola 2: rtmp_url + rtmp_live
        m1 = re.search(r'"rtmp_url"\s*:\s*"([^"]+)"', html)
        m2 = re.search(r'"rtmp_live"\s*:\s*"([^"]+)"', html)
        if m1 and m2:
            return f"{m1.group(1)}/{m2.group(1)}"

        # Pola 3: URL .flv langsung
        m = re.search(r'(https?://[^"\s]+\.flv[^"\s]*)', html)
        if m:
            return m.group(1)

        # Pola 4: URL .m3u8
        m = re.search(r'(https?://[^"\s]+\.m3u8[^"\s]*)', html)
        if m:
            return m.group(1)

        # Pola 5: rtmp://
        m = re.search(r'(rtmp://[^"\s]+)', html)
        if m:
            return m.group(1)

    except Exception:
        pass
    return None


def fetch_room(room, short_name, tag_name):
    """Fetch 1 room: buat session baru per thread (thread-safe)."""
    room_id = str(room["room_id"])
    name = sanitize(room["room_name"].strip())
    logo = room.get("room_src", "")
    group = CAT_MAP.get(tag_name, tag_name)

    s = make_session()
    flv = get_flv_url(s, room_id)
    s.close()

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


def generate_m3u(output="playlist.m3u", max_workers=3):
    """Generate playlist M3U lengkap."""
    lines = ["#EXTM3U"]
    all_rooms = []

    # Buat session untuk fetch kategori & room list
    s = make_session()

    # Test koneksi proxy
    print("Menguji koneksi proxy...")
    try:
        r = s.get("https://api.ipify.org")
        print(f"  Proxy OK, IP keluar: {r.text}")
    except Exception as e:
        print(f"  [!] PROXY GAGAL: {e}")
        return

    categories = get_categories(s)
    if not categories:
        categories = [
            ("YZ", "颜值"), ("NBA", "NBA"),
            ("Basketball", "篮球"), ("Football", "足球"),
            ("Tennis", "网球/排球"), ("MLB", "棒球/橄榄球/冰球"),
            ("Billiards", "台球"), ("Fight", "搏击"),
            ("Others", "综合"), ("Game", "棋牌/游戏"),
        ]
    print(f"Kategori: {len(categories)}\n")

    for short_name, tag_name in categories:
        rooms = get_rooms(s, short_name)
        for r in rooms:
            all_rooms.append((r, short_name, tag_name))
        group = CAT_MAP.get(tag_name, tag_name)
        print(f"  [{group}] {len(rooms)} rooms")
    s.close()

    if not all_rooms:
        print("Tidak ada room ditemukan.")
        with open(output, "w") as f:
            f.write("#EXTM3U\n")
        return

    print(f"\nTotal: {len(all_rooms)} rooms → fetch stream URL...\n")

    success = 0
    with ThreadPoolExecutor(max_workers=max_workers) as pool:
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

    with open(output, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
    print(f"\n✓ Selesai: {output} ({success}/{len(all_rooms)} entries)")


if __name__ == "__main__":
    generate_m3u()   
