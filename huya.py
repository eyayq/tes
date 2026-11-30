import re
import asyncio
from playwright.async_api import async_playwright
from curl_cffi import requests as cffi_requests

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

async def get_flv_url(context, room_id, semaphore):
    async with semaphore:
        page = await context.new_page()
        flv = None

        async def on_response(response):
            nonlocal flv
            if "swf_api/web_room" in response.url:
                try:
                    data = await response.json()
                    if data.get("error") == 0:
                        d = data["data"]
                        rtmp_url = d.get("rtmp_url", "")
                        rtmp_live = d.get("rtmp_live", "")
                        if rtmp_url and rtmp_live:
                            flv = f"{rtmp_url}/{rtmp_live}"
                except:
                    pass

        page.on("response", lambda r: asyncio.ensure_future(
            _handle_response(r, flv_holder)
        ))

        # Simpler: use event
        flv_event = asyncio.Event()
        flv_holder = {"url": None}

        async def _handle_response(response, holder):
            nonlocal flv_event
            if "swf_api/web_room" in response.url:
                try:
                    data = await response.json()
                    if data.get("error") == 0:
                        d = data["data"]
                        rtmp_url = d.get("rtmp_url", "")
                        rtmp_live = d.get("rtmp_live", "")
                        if rtmp_url and rtmp_live:
                            holder["url"] = f"{rtmp_url}/{rtmp_live}"
                            flv_event.set()
                except:
                    pass

        page.on("response", lambda r: asyncio.ensure_future(
            _handle_response(r, flv_holder)
        ))

        try:
            await page.goto(f"https://www.qie.tv/{room_id}",
                            wait_until="domcontentloaded", timeout=15000)
            await asyncio.wait_for(flv_event.wait(), timeout=8)
        except:
            pass
        finally:
            await page.close()

        return flv_holder["url"]

async def main():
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
        with open("playlist.m3u", "w") as f:
            f.write("#EXTM3U\n")
        return

    semaphore = asyncio.Semaphore(5)
    success = 0

    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        context = await browser.new_context(
            user_agent=HEADERS["User-Agent"]
        )

        tasks = []
        for room, sn, tn in all_rooms:
            tasks.append(process_room(context, room, sn, tn, semaphore))

        done = 0
        for coro in asyncio.as_completed(tasks):
            result = await coro
            done += 1
            if result:
                lines.extend(result)
                success += 1
            if done % 10 == 0:
                print(f"  {done}/{len(all_rooms)} (sukses: {success})")

        await browser.close()

    with open("playlist.m3u", "w") as f:
        f.write("\n".join(lines))
    print(f"\nSelesai: playlist.m3u ({success} entries)")

async def process_room(context, room, sn, tn, semaphore):
    room_id = str(room["room_id"])
    name = room["room_name"].strip()
    logo = room.get("room_src", "")
    group = CAT_MAP.get(tn, tn)

    async with semaphore:
        page = await context.new_page()
        flv = None
        flv_event = asyncio.Event()

        async def on_response(response):
            nonlocal flv
            if "swf_api/web_room" in response.url:
                try:
                    data = await response.json()
                    if data.get("error") == 0:
                        d = data["data"]
                        rtmp_url = d.get("rtmp_url", "")
                        rtmp_live = d.get("rtmp_live", "")
                        if rtmp_url and rtmp_live:
                            flv = f"{rtmp_url}/{rtmp_live}"
                            flv_event.set()
                except:
                    pass

        page.on("response", lambda r: asyncio.ensure_future(
            on_response(r)
        ))

        try:
            await page.goto(f"https://www.qie.tv/{room_id}",
                            wait_until="domcontentloaded", timeout=15000)
            await asyncio.wait_for(flv_event.wait(), timeout=8)
        except:
            pass
        finally:
            await page.close()

    if not flv:
        return None

    return [
        f'#EXTINF:-1 '
        f'tvg-id="qie.{sn.lower()}.{room_id}" '
        f'tvg-name="{name}" '
        f'tvg-logo="{logo}" '
        f'group-title="{group}",{name}',
        flv
    ]

if __name__ == "__main__":
    asyncio.run(main())   
