import re
from curl_cffi import requests as cffi_requests

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Linux; Android 10; K) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/158.0.0.0 Mobile Safari/537.36",
}

url = ("https://static.qiecdn.com/static-next/_next/static/"
       "build_2.0.43_MWXCMGTW/pages/_app.js")

r = cffi_requests.get(url, headers=HEADERS,
                      impersonate="chrome", timeout=20)
text = r.text

# Cari posisi GET_RTMP yang di-concat dengan sign
idx = text.find('&sign=").concat(o)')
if idx == -1:
    idx = text.find('"&sign="')

# Ambil 2000 char sebelum (untuk lihat function call)
start = max(0, idx - 2000)
end = min(len(text), idx + 200)
snippet = text[start:end]

print("=" * 60)
print("KONTEKS SEBELUM sign (2000 char):")
print("=" * 60)
print(snippet)
print()

# Juga cari function yang generate sign
# Cari pattern: function yang return string 32 hex
print("=" * 60)
print("CARI FUNCTION GENERATOR SIGN:")
print("=" * 60)
for m in re.finditer(r'function\s+\w+\s*\([^)]*\)\s*\{[^}]{0,500}(?:md5|hmac|sha|hex|digest|encrypt)[^}]{0,500}\}', text, re.I):
    print(f"\n--- offset {m.start()} ---")
    print(m.group(0)[:500])

# Cari variable yang di-assign ke sign
for m in re.finditer(r'(?:sign|token2|secret)\s*[:=]\s*[^,;]{1,200}', text):
    s = m.group(0)
    if 'Object.assign' not in s and 'CSS' not in s:
        print(f"\n--- sign assign @ {m.start()} ---")
        print(s[:200])   
