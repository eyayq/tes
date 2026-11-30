import re
from curl_cffi import requests as cffi_requests

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Linux; Android 10; K) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/158.0.0.0 Mobile Safari/537.36",
}

BASE = "https://static.qiecdn.com/static-next/_next/static/"
BUILD = "build_2.0.43_MWXCMGTW"

# 1. Ambil buildManifest untuk dapat filename chunk 323
url = f"{BASE}{BUILD}/_buildManifest.js"
r = cffi_requests.get(url, headers=HEADERS,
                      impersonate="chrome", timeout=15)
text = r.text

# Cari chunk 323 - pattern: "323":"xxx.hash.js"
m = re.search(r'"323"\s*:\s*"([^"]+)"', text)
if not m:
    # Coba pattern lain
    m = re.search(r'323:"([^"]+)"', text)

if m:
    chunk_name = m.group(1)
    print(f"Chunk 323: {chunk_name}")
else:
    print("Chunk 323 tidak ditemukan di buildManifest")
    # Coba cari langsung di chunks folder
    # Pattern: 323.xxx.js
    import glob
    # Scan webpack runtime untuk mapping
    wr_url = f"{BASE}runtime/webpack-95e49a85f92c92d1519b.js"
    r2 = cffi_requests.get(wr_url, headers=HEADERS,
                           impersonate="chrome", timeout=15)
    wr = r2.text
    m = re.search(r'323:\s*"([^"]+)"', wr)
    if m:
        chunk_name = m.group(1)
        print(f"Chunk 323 (dari webpack): {chunk_name}")
    else:
        # Print semua mapping di webpack runtime
        print("Mapping chunks di webpack runtime:")
        for mm in re.finditer(r'(\d+):\s*"([^"]+)"', wr):
            print(f"  {mm.group(1)}: {mm.group(2)}")
        raise SystemExit

# 2. Download chunk 323
chunk_url = f"{BASE}chunks/{chunk_name}"
print(f"\nDownload: {chunk_url}")
r = cffi_requests.get(chunk_url, headers=HEADERS,
                      impersonate="chrome", timeout=20)
chunk_text = r.text
print(f"Size: {len(chunk_text)} bytes")

# 3. Cari WASM URL atau binary
print(f"\n{'='*60}")
print("CARI WASM:")
print(f"{'='*60}")

for kw in [".wasm", "WebAssembly", "wasm", "zpEF", "sign"]:
    for m in re.finditer(re.escape(kw), chunk_text):
        start = max(0, m.start() - 150)
        end = min(len(chunk_text), m.end() + 150)
        snippet = chunk_text[start:end]
        print(f"\n  --- [{kw}] @ {m.start()} ---")
        for i in range(0, len(snippet), 70):
            print(f"  {snippet[i:i+70]}")

# 4. Kalau ada base64 WASM inline
m = re.search(r'(?:wasm|binary|module)\s*[:=]\s*["\']([A-Za-z0-9+/=]{100,})', chunk_text)
if m:
    print(f"\n\n[BASE64 WASM FOUND] length={len(m.group(1))}")
    import base64
    wasm_bytes = base64.b64decode(m.group(1))
    with open("sign.wasm", "wb") as f:
        f.write(wasm_bytes)
    print("Saved: sign.wasm")   
