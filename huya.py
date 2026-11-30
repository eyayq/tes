import re
import json
from curl_cffi import requests as cffi_requests

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Linux; Android 10; K) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/158.0.0.0 Mobile Safari/537.36",
    "Referer": "https://www.miguvideo.com/",
}

mgdbId = "120000584443"

# Step 1: matchDetail
url = f"https://m.miguvideo.com/m/live/home/{mgdbId}/matchDetail"
r = cffi_requests.get(url, headers=HEADERS,
                      impersonate="chrome", timeout=15)
m = re.search(
    r'window\.__INITIAL_BASIC_DATA__\s*=\s*(\{.*?\});',
    r.text, re.DOTALL
)
data = json.loads(m.group(1))
body = data[mgdbId]["body"]
multi = body["multiPlayList"]

print("=== multiPlayList keys ===")
print(list(multi.keys()))

# Cek liveList dan preList
for key in ["liveList", "preList", "replayList"]:
    items = multi.get(key, [])
    print(f"\n{key}: {len(items)} items")
    for item in items[:2]:
        print(f"  pID={item.get('pID','')} "
              f"prdpack_id={item.get('prdpack_id','')} "
              f"name={item.get('name','')}")

# Step 2: Coba playurl dengan pID dari replayList (pasti ada)
replays = multi.get("replayList", [])
if replays:
    pid = replays[0]["pID"]
    print(f"\n=== Testing playurl with pID={pid} ===")
    
    play_url = (
        f"https://webapi.miguvideo.com/gateway/playurl/"
        f"v3/play/playurl?contId={pid}&rateType=3&startPlay=true"
    )
    print(f"GET: {play_url}")
    
    r2 = cffi_requests.get(play_url, headers={
        **HEADERS,
        "Appcode": "miguvideo_default_www",
        "Appid": "miguvideo",
        "Channel": "H5",
        "x-up-client-channel-id": "0132_10010001005",
    }, impersonate="chrome", timeout=15)
    
    print(f"Status: {r2.status_code}")
    print(f"Response: {r2.text[:500]}")   
