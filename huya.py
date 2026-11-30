import re
import json
from curl_cffi import requests as cffi_requests

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Linux; Android 10; K) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/158.0.0.0 Mobile Safari/537.36",
    "Referer": "https://www.miguvideo.com/",
}

mgdbId = "120000584443"  # 昂热 vs 朗斯

# Step 1: matchDetail page
url = f"https://m.miguvideo.com/m/live/home/{mgdbId}/matchDetail"
print(f"GET: {url}\n")
r = cffi_requests.get(url, headers=HEADERS,
                      impersonate="chrome", timeout=15)
print(f"Status: {r.status_code}, Size: {len(r.text)}")

# Cari __INITIAL_BASIC_DATA__
m = re.search(
    r'window\.__INITIAL_BASIC_DATA__\s*=\s*(\{.*?\});',
    r.text, re.DOTALL
)
if m:
    print(f"\n✅ __INITIAL_BASIC_DATA__ FOUND (len={len(m.group(1))})")
    data = json.loads(m.group(1))
    print(f"Keys: {list(data.keys())[:5]}")

    room_data = data.get(mgdbId, {})
    if room_data:
        body = room_data.get("body", {})
        print(f"body keys: {list(body.keys())[:10]}")

        # Cari semua field yang mengandung "play" atau "live"
        for k, v in body.items():
            if "play" in k.lower() or "live" in k.lower() or "url" in k.lower():
                print(f"\n  {k}: {str(v)[:200]}")

        multi = body.get("multiPlayList", {})
        if multi:
            print(f"\nmultiPlayList: {json.dumps(multi, ensure_ascii=False)[:500]}")
        else:
            print("\n❌ multiPlayList KOSONG")

        # Coba cari di level lain
        for k in data.keys():
            v = data[k]
            if isinstance(v, dict):
                s = json.dumps(v, ensure_ascii=False)
                if "playUrl" in s or "m3u8" in s or "flv" in s:
                    print(f"\n[FOUND in {k}]: {s[:300]}")
    else:
        print(f"\n❌ mgdbId '{mgdbId}' tidak ada di data")
        print(f"Available keys: {list(data.keys())[:10]}")
else:
    print("\n❌ __INITIAL_BASIC_DATA__ TIDAK DITEMUKAN")
    # Coba pattern lain
    for pattern in [
        r'__INITIAL_DATA__',
        r'__NEXT_DATA__',
        r'window\.__data',
        r'"playUrl"',
        r'"m3u8"',
        r'"flv"',
        r'"contId"',
        r'"pID"',
    ]:
        m2 = re.search(pattern, r.text)
        if m2:
            s = max(0, m2.start() - 50)
            e = min(len(r.text), m2.end() + 200)
            print(f"\n  [{pattern}]: {r.text[s:e]}")

    # Print 1000 char pertama
    print(f"\n--- HTML first 1000 chars ---")
    print(r.text[:1000])   
