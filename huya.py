#!/usr/bin/env python3
"""Test: GET .ts via proxy residential"""

from curl_cffi import requests
from urllib.parse import urlparse

PROXY = "http://svr00000:bhns0000@64.137.96.74:6641"
PLDM = "dervlin.me"
TS_URL = (
    "https://s-a3.mhys.ink/pavel/"
    "1az0rawos0robu4ozigi_1i5uvovojopaku606um0/"
    "1795904976/"
    "sv2.f4ff37086f6b4e41e1ccef0476f01f557e4b9ef4ea2e67e59efcedcc5a0cbec6/"
    "0ccae93ecc4e6502db140bf7fc7ff377/"
    "manifest.ts?u_id=stlev-91d9e2834fd49835932cdba7088e56bf313bc4ab3976a2935def0bb072048eab"
)

UA = (
    "Mozilla/5.0 (Linux; Android 10; K) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/158.0.0.0 Mobile Safari/537.36"
)

s = requests.Session(impersonate="chrome")
s.headers.update({"User-Agent": UA})
s.proxies = {"https": PROXY, "http": PROXY}

hdrs = {
    "Origin": f"https://{PLDM}",
    "Referer": f"https://{PLDM}/",
    "Accept": "*/*",
}

print(f"GET via proxy: {TS_URL[:60]}...")
r = s.get(TS_URL, headers=hdrs, timeout=20,
          allow_redirects=False)

print(f"Status: {r.status_code}")

if r.status_code in (301, 302, 307, 308):
    loc = r.headers["Location"]
    if loc.startswith("/"):
        p = urlparse(TS_URL)
        final = f"{p.scheme}://{p.netloc}{loc}"
    else:
        final = loc
    print(f"✓ M3U8: {final}")
elif r.status_code == 401:
    print("401 — CF masih block (proxy IP sudah dipakai?)")
elif r.status_code == 200:
    print(f"200, CT={r.headers.get('content-type')}")
    print(f"Body: {r.text[:200]}")
else:
    print(f"Body: {r.text[:200]}")   
