import re
from curl_cffi import requests as cffi_requests

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Linux; Android 10; K) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/158.0.0.0 Mobile Safari/537.36",
}

# Semua chunk file dari live page
CHUNKS = [
    "262cf8f9.0ed59ec73b6e45958edb.js",
    "commons.b0ea6569e9f9acc8915b.js",
    "c1f4c691c2d0b5b09f801d33f584d0e6ff1d3057.295b1f3cf443cc24a97b.js",
    "4f1c548c70fb4b14bb7af1a1f6e046a6cc982a73.636bc2bd46872c764347.js",
    "61d209f8e08fbd13c8cce4eb604f936cf9597a11.507e517d5db6fd7f9131.js",
    "487144931a9ceef68e14e1f41ff27bd26fdc24be.653968ba865a25fd7fdb.js",
    "af75b8109889795ddbfa4e0c6ee00fdb45fc0b98.d3253eb187fd94202f56.js",
    "005b0fceab95ed5e0d74336e496612b1b031224f.ec1f21f558ac63ff49e0.js",
    "bb1820efbb7720289b90bcc8f7a869c8626b5695.7592c612c9f9028c4790.js",
    "8a33af3db61ca2c654df509f49615c06002e4e32.c35e9116c621f40f15d2.js",
    "9098883e98ca426acbabb7170856c47303c2431e.25371d71849ada03448b.js",
    "8369cab4bfeb7083d4e014e7435e51e29577f8ff.c3ddbb0062b2bdce5e45.js",
    "8518a492b5e08919a29e2fc119533a90a1a61778.ae2772147b463fe7bff9.js",
    "2e0c13cb923aa2e17f44f5823c0c3354ee7b2f5e.b94f7f00a9d1b0800b8f.js",
    "9c97748a6c0ac1f3f4ba8081c33a460c68d31537.8605b0e4be4518516870.js",
    "styles.11901e2aee3427c14eca.js",
]

BASE = "https://static.qiecdn.com/static-next/_next/static/chunks/"

# Keyword yang dicari
KEYWORDS = ["web_room", "sign", "rtmp_url", "rtmp_live", "swf_api"]

def scan():
    found = []
    for chunk in CHUNKS:
        url = BASE + chunk
        try:
            r = cffi_requests.get(url, headers=HEADERS,
                                  impersonate="chrome", timeout=15)
            text = r.text
        except Exception as e:
            print(f"[SKIP] {chunk}: {e}")
            continue

        hits = []
        for kw in KEYWORDS:
            for m in re.finditer(re.escape(kw), text):
                start = max(0, m.start() - 120)
                end = min(len(text), m.end() + 120)
                snippet = text[start:end]
                hits.append((kw, snippet))

        if hits:
            found.append((chunk, hits))
            print(f"\n{'='*60}")
            print(f"[HIT] {chunk} ({len(hits)} matches)")
            print(f"{'='*60}")
            for kw, snippet in hits[:5]:  # max 5 per file
                print(f"\n  --- [{kw}] ---")
                # Cetak snippet, wrap di 70 char
                for i in range(0, len(snippet), 70):
                    print(f"  {snippet[i:i+70]}")

    if not found:
        print("Tidak ada yang ketemu. Coba cari di _app.js atau live.js")

    return found

if __name__ == "__main__":
    scan()   
