from curl_cffi import requests as cffi_requests

pid = "969777345"

# Coba beberapa variasi header & parameter
tests = [
    # 1. Basic
    {
        "url": f"https://webapi.miguvideo.com/gateway/playurl/v3/play/playurl?contId={pid}&rateType=3&startPlay=true",
        "headers": {
            "User-Agent": "Mozilla/5.0 (Linux; Android 10; K) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/158.0.0.0 Mobile Safari/537.36",
            "Referer": "https://www.miguvideo.com/",
        }
    },
    # 2. Dengan app headers
    {
        "url": f"https://webapi.miguvideo.com/gateway/playurl/v3/play/playurl?contId={pid}&rateType=3&startPlay=true",
        "headers": {
            "User-Agent": "Mozilla/5.0 (Linux; Android 10; K) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/158.0.0.0 Mobile Safari/537.36",
            "Referer": "https://www.miguvideo.com/",
            "Appcode": "miguvideo_default_www",
            "Appid": "miguvideo",
            "Channel": "H5",
            "x-up-client-channel-id": "0132_10010001005",
        }
    },
    # 3. rateType=2 (SD)
    {
        "url": f"https://webapi.miguvideo.com/gateway/playurl/v3/play/playurl?contId={pid}&rateType=2&startPlay=true",
        "headers": {
            "User-Agent": "Mozilla/5.0 (Linux; Android 10; K) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/158.0.0.0 Mobile Safari/537.36",
            "Referer": "https://www.miguvideo.com/",
            "Appcode": "miguvideo_default_www",
            "Appid": "miguvideo",
            "Channel": "H5",
            "x-up-client-channel-id": "0132_10010001005",
        }
    },
    # 4. Mobile endpoint
    {
        "url": f"https://m.miguvideo.com/api/playurl?contId={pid}&rateType=3",
        "headers": {
            "User-Agent": "Mozilla/5.0 (Linux; Android 10; K) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/158.0.0.0 Mobile Safari/537.36",
            "Referer": f"https://m.miguvideo.com/m/live/home/120000584443/matchDetail",
        }
    },
]

for i, t in enumerate(tests, 1):
    print(f"\n{'='*50}")
    print(f"TEST {i}")
    print(f"URL: {t['url']}")
    print(f"{'='*50}")
    try:
        r = cffi_requests.get(t["url"], headers=t["headers"],
                              impersonate="chrome", timeout=15)
        print(f"Status: {r.status_code}")
        print(f"Body: {r.text[:500]}")
    except Exception as e:
        print(f"Error: {e}")   
