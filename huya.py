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

# Extract KEDUA object mapping dari b.src function
# Pattern: b.src=function(e){return i.p+"static/chunks/"+({name_map}[e]||e)+"."+({hash_map}[e]+".js"
# Cari semua object literal di dalam b.src
src_func_start = wr.find('b.src=function')
src_func_end = wr.find('};', src_func_start + 200)
src_func = wr[src_func_start:src_func_end]
print("b.src function:")
print(src_func[:500])
print("...")

# Extract semua key:value pairs
# Object 1 (name): {0:"styles",4:"4f1c...",323:"31d6cfe0",...}
# Object 2 (hash): {0:"11901e...",4:"636bc...",323:"XXXXXXXX",...}

# Cari semua object di dalam src_func
objects = re.findall(r'\{(\d+:"[^"]+",?\s*)+\}', src_func)
print(f"\nObjects found: {len(objects)}")

for i, obj in enumerate(objects):
    # Parse key:value
    pairs = dict(re.findall(r'(\d+):"([^"]+)"', obj))
    if "323" in pairs:
        print(f"\nObject {i}: chunk 323 = {pairs['323']}")
        # Print semua untuk konteks
        for k, v in sorted(pairs.items(), key=lambda x: int(x[0])):
            print(f"  {k}: {v}")

# Construct URL
name_323 = None
hash_323 = None
for obj in objects:
    pairs = dict(re.findall(r'(\d+):"([^"]+)"', obj))
    if "323" in pairs:
        if name_323 is None:
            name_323 = pairs["323"]
        else:
            hash_323 = pairs["323"]

if name_323 and hash_323:
    url = f"{BASE}chunks/{name_323}.{hash_323}.js"
    print(f"\n✅ URL: {url}")
    
    r = cffi_requests.get(url, headers=HEADERS,
                          impersonate="chrome", timeout=20)
    print(f"Status: {r.status_code}, Size: {len(r.text)}")
    
    if r.status_code == 200 and len(r.text) > 500:
        text = r.text
        for kw in [".wasm", "WebAssembly", "wasm", "zpEF", "sign",
                   "instantiate", "base64", "binary"]:
            for m in re.finditer(re.escape(kw), text):
                start = max(0, m.start() - 150)
                end = min(len(text), m.end() + 150)
                snippet = text[start:end]
                print(f"\n  --- [{kw}] ---")
                for i2 in range(0, len(snippet), 70):
                    print(f"  {snippet[i2:i2+70]}")
else:
    print(f"\nname_323={name_323}, hash_323={hash_323}")
    print("Chunk 323 tidak ada di mapping. Cek apakah lazy load berbeda.")   
