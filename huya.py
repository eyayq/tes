import re
from curl_cffi import requests as cffi_requests

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Linux; Android 10; K) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/158.0.0.0 Mobile Safari/537.36",
}

BASE = "https://static.qiecdn.com/static-next/_next/static/"
BUILD = "build_2.0.43_MWXCMGTW"

# 1. Download webpack runtime
wr_url = f"{BASE}runtime/webpack-95e49a85f92c92d1519b.js"
r = cffi_requests.get(wr_url, headers=HEADERS,
                      impersonate="chrome", timeout=15)
wr = r.text
print(f"Webpack runtime size: {len(wr)}")

# 2. Cari function yang construct chunk URL
# Biasanya pattern: u = function(e) { return "..." + e + "." + hash + ".js" }
# atau: function(e){return""+(t[e]||e)+"."+{...}[e]+".js"}

# Cari semua object mapping chunk id → hash
m = re.search(r'\{(\d+:\s*"[^"]+",?\s*)+\}', wr)
if m:
    print(f"\nChunk mapping:\n{m.group(0)[:500]}")

# Cari pattern URL construction
# Cari "static/chunks" atau "_next/static/chunks"
for mm in re.finditer(r'.{0,100}static/chunks.{0,100}', wr):
    print(f"\n--- URL pattern @ {mm.start()} ---")
    print(mm.group(0))

# 3. Cari function `u` yang build URL
# Pattern umum Next.js:
# u = function(e) { return "" + (t[e] || e) + "." + {hashes}[e] + ".js" }
# atau
# u = function(e) { return "" + e + "." + {hashes}[e] + ".js" }

# Cari semua function yang return string dengan .js
for mm in re.finditer(r'function\(\w\)\{return[^}]{0,200}\.js[^}]*\}', wr):
    print(f"\n--- URL function @ {mm.start()} ---")
    print(mm.group(0))

# 4. Alternatif: coba langsung beberapa URL pattern
print("\n" + "=" * 60)
print("CUBA URL PATTERN:")
print("=" * 60)

hash_323 = "31d6cfe0"
candidates = [
    f"{BASE}chunks/323.{hash_323}.js",
    f"{BASE}chunks/{hash_323}.js",
    f"{BASE}{BUILD}/chunks/323.{hash_323}.js",
    f"{BASE}chunks/323.31d6cfe0.js",
]

for url in candidates:
    try:
        r = cffi_requests.get(url, headers=HEADERS,
                              impersonate="chrome", timeout=10)
        size = len(r.text)
        status = r.status_code
        print(f"\n[{status}] {url}")
        print(f"  Size: {size}")
        if size > 1000 and status == 200:
            # Ini yang bener!
            text = r.text
            print(f"  ✅ FOUND! Scanning...")
            
            for kw in [".wasm", "WebAssembly", "wasm", "zpEF",
                       "sign", "instantiate"]:
                for m2 in re.finditer(re.escape(kw), text):
                    start = max(0, m2.start() - 150)
                    end = min(len(text), m2.end() + 150)
                    snippet = text[start:end]
                    print(f"\n  --- [{kw}] ---")
                    for i in range(0, len(snippet), 70):
                        print(f"  {snippet[i:i+70]}")
            break
    except Exception as e:
        print(f"[ERR] {url}: {e}")   
