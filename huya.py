import re
from curl_cffi import requests as cffi_requests

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Linux; Android 10; K) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/158.0.0.0 Mobile Safari/537.36",
}

BASE = "https://static.qiecdn.com/static-next/_next/static/"
wr_url = f"{BASE}runtime/webpack-95e49a85f92c92d1519b.js"
r = cffi_requests.get(wr_url, headers=HEADERS,
                      impersonate="chrome", timeout=15)
wr = r.text

# Extract b.src function secara lengkap
start = wr.find('b.src=function')
# Cari closing }; yang match
depth = 0
end = start
for i in range(start, len(wr)):
    if wr[i] == '{':
        depth += 1
    elif wr[i] == '}':
        depth -= 1
        if depth == 0:
            end = i + 1
            break

src_func = wr[start:end]
print(f"b.src length: {len(src_func)}")

# Extract semua key:value dari kedua object
# Object 1: {0:"styles",4:"4f1c...",323:"31d6cfe0",...}
# Object 2: {0:"11901e...",4:"636bc...",323:"xxxxx",...}
# Split by "||e)+." untuk dapat kedua object
parts = src_func.split('||e)')
print(f"Parts: {len(parts)}")

# Object 1 (name) - sebelum ||e)
obj1_str = parts[0]
pairs1 = dict(re.findall(r'(\d+):"([^"]+)"', obj1_str))

# Object 2 (hash) - setelah ||e)+.
if len(parts) > 1:
    obj2_str = parts[1]
    pairs2 = dict(re.findall(r'(\d+):"([^"]+)"', obj2_str))
else:
    pairs2 = {}

print(f"\nObject 1 (name): {len(pairs1)} chunks")
print(f"Object 2 (hash): {len(pairs2)} chunks")

# Cari chunk 323
if "323" in pairs1:
    name = pairs1["323"]
    print(f"\n✅ Chunk 323 name: {name}")
else:
    print(f"\n❌ 323 tidak di object 1")
    print(f"Keys available: {sorted(pairs1.keys(), key=int)}")
    raise SystemExit

if "323" in pairs2:
    h = pairs2["323"]
    print(f"✅ Chunk 323 hash: {h}")
    url = f"{BASE}chunks/{name}.{h}.js"
else:
    print(f"❌ 323 tidak di object 2")
    print(f"Keys available: {sorted(pairs2.keys(), key=int)}")
    # Mungkin format berbeda: name.js tanpa hash
    url = f"{BASE}chunks/{name}.js"

print(f"\nURL: {url}")
r = cffi_requests.get(url, headers=HEADERS,
                      impersonate="chrome", timeout=20)
print(f"Status: {r.status_code}, Size: {len(r.text)} bytes")

if r.status_code == 200 and len(r.text) > 500:
    text = r.text
    print(f"\n{'='*50}")
    print(f"CONTENTS ({len(text)} bytes):")
    print(f"{'='*50}")
    
    # Print first 500 chars
    print(text[:500])
    print("...")
    
    for kw in [".wasm", "wasm", "zpEF", "sign", "instantiate",
               "WebAssembly", "base64", "binary", "module"]:
        for m in re.finditer(re.escape(kw), text):
            s = max(0, m.start() - 100)
            e = min(len(text), m.end() + 100)
            print(f"\n  --- [{kw}] ---")
            print(text[s:e])
else:
    print("Gagal download. Coba URL alternatif:")
    # Mungkin tanpa dots
    alt = f"{BASE}chunks/{name}.js"
    print(f"  {alt}")
    r2 = cffi_requests.get(alt, headers=HEADERS,
                           impersonate="chrome", timeout=10)
    print(f"  Status: {r2.status_code}, Size: {len(r2.text)}")   
