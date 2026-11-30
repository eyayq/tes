import re
import json
import time
from datetime import datetime
from concurrent.futures import ThreadPoolExecutor, as_completed
from curl_cffi import requests as cffi_requests

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Linux; Android 10; K) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/158.0.0.0 Mobile Safari/537.36",
    "Referer": "https://www.miguvideo.com/",
}

API_HEADERS = {
    "User-Agent": HEADERS["User-Agent"],
    "Appcode": "miguvideo_default_www",
    "Appid": "miguvideo",
    "Channel": "H5",
    "x-up-client-channel-id": "0132_10010001005",
    "Referer": "https://www.miguvideo.com/",
}

def get_match_list():
    """Ambil list match hari ini"""
    url = ("https://vms-sc.miguvideo.com/vms-match/v6/"
           "staticcache/basic/match-list/normal-match-list/"
           "0/all/default/1/miguvideo")
    try:
        r = cffi_requests.get(url, headers=HEADERS,
                              impersonate="chrome", timeout=15)
        data = r.json()
        body = data.get("body", {})
        match_list = body.get("matchList", {})

        today = datetime.now().strftime("%Y%m%d")
        matches = []
        for date_key, items in match_list.items():
            if date_key > today:
                continue
            for m in items:
                matches.append({
                    "mgdbId": m.get("mgdbId", ""),
                    "pID": m.get("pID", ""),
                    "title": m.get("pkInfoTitle", m.get("keyword", "")),
                    "competition": m.get("competitionName", ""),
                    "startTime": m.get("startTime", ""),
                })
        return matches
    except Exception as e:
        print(f"Error match list: {e}")
        return []

def get_stream_url(mgdbId):
    """Ambil stream URL dari mgdbId via matchDetail page"""
    url = f"https://m.miguvideo.com/m/live/home/{mgdbId}/matchDetail"
    try:
        r = cffi_requests.get(url, headers=HEADERS,
                              impersonate="chrome", timeout=15)
        # Parse __INITIAL_BASIC_DATA__
        m = re.search(
            r'window\.__INITIAL_BASIC_DATA__\s*=\s*(\{.*?\});',
            r.text, re.DOTALL
        )
        if not m:
            return None, None, None

        data = json.loads(m.group(1))
        room_data = data.get(mgdbId, {})
        body = room_data.get("body", {})
        live_list = body.get("multiPlayList", {}).get("liveList", [])

        if not live_list:
            return None, None, None

        # Ambil stream pertama
        live = live_list[0]
        name = live.get("name", "")
        p_id = live.get("pID", "") or live.get("contId", "")

        if not p_id:
            return None, None, None

        # Call playurl API
        play_url = (
            f"https://webapi.miguvideo.com/gateway/playurl/v3/play/playurl"
            f"?contId={p_id}&rateType=3&startPlay=true"
        )
        r2 = cffi_requests.get(play_url, headers=API_HEADERS,
                               impersonate="chrome", timeout=15)
        play_data = r2.json()
        m3u8 = (play_data.get("body", {})
                .get("urlInfo", {})
                .get("url", ""))

        return m3u8, name, p_id
    except Exception as e:
        return None, None, None

def fetch_match(match, semaphore=None):
    """Fetch stream untuk 1 match"""
    mgdbId = match["mgdbId"]
    if not mgdbId:
        return None

    m3u8, stream_name, p_id = get_stream_url(mgdbId)
    if not m3u8:
        return None

    title = match["title"] or stream_name
    comp = match["competition"] or "Olahraga"

    line = (
        f'#EXTINF:-1 '
        f'tvg-id="migu.{mgdbId}" '
        f'tvg-name="{title}" '
        f'tvg-logo="" '
        f'group-title="{comp}",{title}'
    )
    return [line, m3u8]

def generate_m3u(output="playlist.m3u"):
    lines = ["#EXTM3U"]

    matches = get_match_list()
    print(f"Total match: {len(matches)}")

    if not matches:
        print("Tidak ada match")
        with open(output, "w") as f:
            f.write("#EXTM3U\n")
        return

    # Tampilkan match yang ditemukan
    for m in matches[:10]:
        print(f"  [{m['competition']}] {m['title']} "
              f"(mgdbId={m['mgdbId']})")
    if len(matches) > 10:
        print(f"  ... +{len(matches)-10} lainnya")

    success = 0
    with ThreadPoolExecutor(max_workers=5) as pool:
        futures = {
            pool.submit(fetch_match, m): m for m in matches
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
            if done % 10 == 0:
                print(f"  progress: {done}/{len(matches)} "
                      f"(sukses: {success})")

    with open(output, "w") as f:
        f.write("\n".join(lines))
    print(f"\nSelesai: {output} ({success} entries)")

if __name__ == "__main__":
    generate_m3u()   
