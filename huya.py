import re
from curl_cffi import requests as cffi_requests

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Linux; Android 10; K) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/158.0.0.0 Mobile Safari/537.36",
}

BASE = "https://static.qiecdn.com/static-next/_next/static/"
BUILD = "build_2.0.43_MWXCMGTW"

# File yang perlu di-scan
FILES = [
    f"{BUILD}/pages/_app.js",
    "chunks/commons.b0ea6569e9f9acc8915b.js",
    "chunks/487144931a9ceef68e14e1f41ff27bd26fdc24be.653968ba865a25fd7fdb.js",
]

# Keyword: cari .wasm, WebAssembly, sign lib
KEYWORDS = [".wasm", "WebAssembly", "sign_lib", "signLib", "wasm"]

for f in FILES:
    url = BASE + f
    try:
        r = cffi_requests.get(url, headers=HEADERS,
                              impersonate="chrome", timeout=20)
        text = r.text
    except Exception as e:
        print(f"[FAIL] {f}: {e}")
        continue

    print(f"\n{'='*60}")
    print(f"FILE: {f}")
    print(f"{'='*60}")

    for kw in KEYWORDS:
        for m in re.finditer(re.escape(kw), text):
            start = max(0, m.start() - 200)
            end = min(len(text), m.end() + 200)
            snippet = text[start:end]
            print(f"\n  --- [{kw}] @ {m.start()} ---")
            for i in range(0, len(snippet), 70):
                print(f"  {snippet[i:i+70]}")   
