import re
import json
from curl_cffi import requests as cffi_requests

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Linux; Android 10; K) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/158.0.0.0 Mobile Safari/537.36",
}

BASE = "https://static.qiecdn.com/static-next/_next/static/"
BUILD = "build_2.0.43_MWXCMGTW"

KEYWORDS = [
    "web_room", "GET_RTMP", "rtmp_url", "rtmp_live",
    "md5", "hmac", "crypto", "sha1", "sha256",
    "sign", "_t=", "token2",
]

def get_all_chunks():
    """Ambil semua chunk dari _buildManifest.js"""
    url = f"{BASE}{BUILD}/_buildManifest.js"
    r = cffi_requests.get(url, headers=HEADERS,
                          impersonate="chrome", timeout=15)
    text = r.text

    # Extract semua .js filenames dari buildManifest
    chunks = set(re.findall(r'"([^"]+\.js)"', text))

    # Tambah chunk yang sudah kita tahu
    known = [
        "262cf8f9.0ed59ec73b6e45958edb.js",
        "commons.b0ea6569e9f9acc8915b.js",
        "487144931a9ceef68e14e1f41ff27bd26fdc24be.653968ba865a25fd7fdb.js",
    ]
    chunks.update(known)

    # Also scan _app.js and live.js
    chunks.add(f"pages/_app.js")
    chunks.add(f"pages/live.js")

    return chunks

def scan_file(url, name):
    """Scan 1 file, return hits"""
    try:
        r = cffi_requests.get(url, headers=HEADERS,
                              impersonate="chrome", timeout=15)
        text = r.text
    except Exception as e:
        print(f"[FAIL] {name}: {e}")
        return []

    hits = []
    for kw in KEYWORDS:
        for m in re.finditer(re.escape(kw), text):
            start = max(0, m.start() - 150)
            end = min(len(text), m.end() + 150)
            snippet = text[start:end]
            hits.append((kw, snippet))
    return hits

def main():
    chunks = get_all_chunks()
    print(f"Total chunks: {len(chunks)}\n")

    for name in sorted(chunks):
        # Build URL
        if name.startswith("pages/"):
            url = f"{BASE}{BUILD}/{name}"
        elif "/" in name:
            url = f"{BASE}{name}"
        else:
            url = f"{BASE}chunks/{name}"

        hits = scan_file(url, name)

        # Filter: hanya tampilkan yang relevan (bukan Object.assign)
        relevant = []
        for kw, snippet in hits:
            if "Object.assign" in snippet and kw == "sign":
                continue  # skip false positive
            relevant.append((kw, snippet))

        if relevant:
            print(f"{'='*60}")
            print(f"[HIT] {name} ({len(relevant)} matches)")
            print(f"{'='*60}")
            for kw, snippet in relevant[:8]:
                print(f"\n  --- [{kw}] ---")
                for i in range(0, len(snippet), 70):
                    print(f"  {snippet[i:i+70]}")
            print()

if __name__ == "__main__":
    main()   
