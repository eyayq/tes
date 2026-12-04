#!/usr/bin/env python3
"""
FCTV33 / RBTV+ Stream Resolver
pip install curl_cffi pycryptodome brotli zstandard
"""

import json
import re
import sys
import time
import base64
import hashlib
import random
import gzip
from datetime import datetime, timezone, timedelta
from urllib.parse import urlparse, urlunparse, quote, unquote
from concurrent.futures import ThreadPoolExecutor, as_completed

from curl_cffi import requests as cffi_requests

try:
    from Crypto.Cipher import AES
    from Crypto.Util.Padding import pad
    HAS_AES = True
except ImportError:
    try:
        from Cryptodome.Cipher import AES
        from Cryptodome.Util.Padding import pad
        HAS_AES = True
    except ImportError:
        HAS_AES = False

try:
    import brotli
except ImportError:
    brotli = None

try:
    import zstandard as zstd
except ImportError:
    zstd = None

# ==================== CONFIG ====================

DATA_URL = "https://apis-data10.tcpwe138stya.ru"
MAX_MATCHES = 50
TIMEOUT = 20
SPORT_TYPE = 0
LANGUAGE = 34
SITE_TYPE = 2001
CONTINENT = "AS"
COUNTRY = "ID"
DIGIT = "trd"
MAX_WORKERS = 5

REQUEST_DELAY = (0.3, 1.0)
MAX_RETRIES = 3
RETRY_BACKOFF = 4

AES_KEY = bytes.fromhex(
    "a7981cc9eb2f4d19dcfea57b101ecd89"
    "a7981cc9eb2f4d19dcfea57b101ecd89"
)
AES_IV = bytes.fromhex("8017d3a8f1400d2f")

WIB = timezone(timedelta(hours=7))

# Headers yang BENAR dari fetch asli (Android)
HEADERS = {
    "user-agent": (
        "Mozilla/5.0 (Linux; Android 10; K) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/158.0.0.0 Mobile Safari/537.36"
    ),
    "accept": "application/json, text/plain, */*",
    "accept-language": "id-ID,id;q=0.9",
    "origin": "https://www.rbtvplus.ws",
    "referer": "https://www.rbtvplus.ws/",
    "sec-ch-ua": '"Chromium";v="158", "Not.A/Brand";v="24", "Brave";v="158"',
    "sec-ch-ua-mobile": "?1",
    "sec-ch-ua-platform": '"Android"',
    "sec-gpc": "1",
    "sec-fetch-dest": "empty",
    "sec-fetch-mode": "cors",
    "sec-fetch-site": "cross-site",
    "priority": "u=1, i",
}

SPORT_NAMES = {
    1: "Football", 2: "Basketball", 3: "Tennis", 4: "Baseball",
    5: "Ice Hockey", 6: "Cricket", 7: "Volleyball", 8: "Badminton",
    9: "Table Tennis", 10: "Handball", 11: "Rugby", 12: "Golf",
    13: "Basketball", 14: "American Football", 15: "MMA", 16: "Boxing",
    17: "Cycling", 18: "Formula 1", 19: "Esports", 20: "Snooker",
    21: "Floorball", 22: "Hockey", 23: "Lacrosse", 24: "Netball",
    25: "Polo", 26: "Squash", 27: "Surfing", 28: "Swimming",
    29: "Weightlifting", 30: "Wrestling", 90: "Golf",
}

# curl_cffi session dengan impersonate chrome
# TLS fingerprint = Chrome, HTTP/2, auto-compress (gzip/br/zstd)
session = cffi_requests.Session(impersonate="chrome")
session.headers.update(HEADERS)


# ==================== DECOMPRESS ====================

def decompress(content: bytes) -> bytes:
    if not content:
        return content
    if content[:2] == b"\x1f\x8b":
        try:
            return gzip.decompress(content)
        except Exception:
            pass
    if content[:3] == b"\x28\xb5\x2f" and zstd:
        try:
            return zstd.ZstdDecompressor().decompress(content)
        except Exception:
            pass
    if brotli:
        try:
            return brotli.decompress(content)
        except Exception:
            pass
    return content


# ==================== SAFE GET ====================

def safe_get(url, **kwargs):
    for attempt in range(MAX_RETRIES):
        delay = random.uniform(*REQUEST_DELAY)
        if attempt > 0:
            delay += RETRY_BACKOFF * attempt
        time.sleep(delay)
        try:
            resp = session.get(url, timeout=TIMEOUT, **kwargs)
        except Exception:
            if attempt < MAX_RETRIES - 1:
                continue
            return None
        if resp.status_code in (429, 503):
            time.sleep(RETRY_BACKOFF * (attempt + 1) * 2)
            continue
        if resp.status_code != 200:
            return None
        return resp
    return None


# ==================== PROTOBUF ====================

def read_varint(data, i):
    result, shift = 0, 0
    while i < len(data) and shift < 35:
        b = data[i]
        result |= (b & 0x7F) << shift
        i += 1
        if not (b & 0x80):
            return result, i
        shift += 7
    return None, i


def parse_message(data, start=0, end=None):
    if end is None:
        end = len(data)
    fields, i = [], start
    while i < end:
        tag, i = read_varint(data, i)
        if tag is None or tag == 0 or i >= end:
            break
        fnum, wtype = tag >> 3, tag & 0x07
        if wtype == 0:
            val, i = read_varint(data, i)
            if val is None:
                break
            fields.append((fnum, 0, val))
        elif wtype == 1:
            if i + 8 > end:
                break
            fields.append((fnum, 1, data[i:i+8]))
            i += 8
        elif wtype == 2:
            length, i = read_varint(data, i)
            if length is None or length < 0 or i + length > end:
                break
            fields.append((fnum, 2, data[i:i+length]))
            i += length
        elif wtype == 5:
            if i + 4 > end:
                break
            fields.append((fnum, 5, data[i:i+4]))
            i += 4
        else:
            break
    return fields


def find_vs_name(data):
    m = re.search(rb'[\x20-\x7e]{2,} vs [\x20-\x7e]{2,}', data)
    if m:
        name = m.group().decode('utf-8', errors='replace').strip()
        return re.sub(r'^[^a-zA-Z\u00c0-\u024f]+', '', name)
    return None


def extract_matches_from_protobuf(data):
    top_fields = parse_message(data)
    field10 = None
    for fnum, wtype, val in top_fields:
        if fnum == 10 and wtype == 2 and len(val) > 500:
            field10 = val
            break
    if not field10:
        cands = [(f, v) for f, w, v in top_fields if w == 2 and len(v) > 500]
        if cands:
            cands.sort(key=lambda x: len(x[1]), reverse=True)
            field10 = cands[0][1]
    if not field10:
        return []

    matches = []
    for fnum, wtype, val in parse_message(field10):
        if wtype != 2 or len(val) < 20:
            continue
        mid, stype, ts = None, None, None
        for mf, mw, mv in parse_message(val):
            if mw == 0:
                if mf == 1 and mv > 1000 and mid is None:
                    mid = mv
                elif mf == 2 and 0 < mv < 200:
                    stype = mv
                elif mf == 3 and mv > 1_000_000_000_000:
                    ts = mv
        name = find_vs_name(val)
        if name and mid:
            matches.append({"name": name, "id": mid,
                            "sport_type": stype or SPORT_TYPE,
                            "timestamp": ts})
    return matches


def extract_stream_id(data, match_id=None, _depth=0):
    if _depth > 6 or not isinstance(data, bytes):
        return None
    fields = parse_message(data)
    if not fields:
        return None
    container = None
    for fnum, wtype, val in fields:
        if wtype == 2 and len(val) > 50:
            if fnum == 10:
                container = val
                break
            if container is None or len(val) > len(container):
                container = val
    if container:
        for fnum, wtype, val in parse_message(container):
            if wtype == 2 and fnum == 2 and 10 < len(val) < 200:
                for sf, sw, sv in parse_message(val):
                    if sw == 0 and sf == 1:
                        if sv != match_id and 100 < sv < 999999999:
                            return sv
    for fnum, wtype, val in fields:
        if wtype == 2 and 5 < len(val) < 2000:
            sub = parse_message(val)
            if sub:
                for sf, sw, sv in sub:
                    if sw == 0 and sf == 1:
                        if sv != match_id and 100 < sv < 999999999:
                            if len(sub) >= 3:
                                return sv
    return None


# ==================== CRYPTO ====================

def rot47_decode(s):
    if isinstance(s, bytes):
        s = s.decode('ascii', errors='ignore')
    return ''.join(
        chr((ord(c) - 33 + 47) % 94 + 33) if 33 <= ord(c) <= 126 else c
        for c in s
    )


def _check_rot47_url(raw):
    try:
        s = raw.decode('ascii')
    except (UnicodeDecodeError, ValueError):
        return None
    decoded = rot47_decode(s)
    if len(decoded) > 12 and "http" in decoded[8:16]:
        return s
    return None


def extract_obfuscated_url(data):
    if isinstance(data, bytes):
        for fnum, wtype, val in parse_message(data):
            if wtype == 2 and len(val) > 20:
                c = _check_rot47_url(val)
                if c:
                    return c
                for sf, sw, sv in parse_message(val):
                    if sw == 2 and len(sv) > 20:
                        c = _check_rot47_url(sv)
                        if c:
                            return c
        for c in sorted(re.findall(rb'[\x21-\x7e]{20,}', data),
                        key=len, reverse=True):
            r = _check_rot47_url(c)
            if r:
                return r
    elif isinstance(data, (dict, list)):
        for s in sorted(re.findall(r'"([^"]{20,})"', json.dumps(data)),
                        key=len, reverse=True):
            r = _check_rot47_url(s.encode())
            if r:
                return r
    return None


def build_tokenized_url(obfuscated, rb_session):
    decoded = rot47_decode(obfuscated)
    idx = decoded.find("http")
    if idx == -1:
        return None
    decoded = decoded[idx:]
    m3u8_idx = decoded.find('.m3u8')
    if m3u8_idx != -1:
        decoded = decoded[:m3u8_idx + 5]
    if not HAS_AES:
        return None
    try:
        cipher = AES.new(AES_KEY, AES.MODE_CBC, AES_IV)
        token = base64.urlsafe_b64encode(
            cipher.encrypt(pad(rb_session.encode(), 16))
        ).decode()
    except Exception:
        return None
    parsed = urlparse(decoded)
    new_path = f"/token-{token}{quote(parsed.path, safe='/')}"
    return urlunparse(parsed._replace(path=new_path))


# ==================== API ====================

def get_signing_key(match_id=None, sport_type=None):
    if match_id:
        url = (f"{DATA_URL}/api/common/bs"
               f"?code=102&matchId={match_id}"
               f"&sportType={sport_type}&stream=true")
    else:
        url = (f"{DATA_URL}/api/common/bs"
               f"?code=100&sportType={sport_type or 0}&stream=true")
    resp = safe_get(url)
    if not resp:
        return None
    content = decompress(resp.content)
    m = re.search(rb'[a-g][a-f0-9]{32}', content)
    if m:
        return m.group().decode()
    m = re.search(rb'[a-f0-9]{32}', content)
    return m.group().decode() if m else None


def get_geo_info():
    resp = safe_get(f"{DATA_URL}/api-cf/user/info")
    if not resp:
        return CONTINENT, COUNTRY
    content = decompress(resp.content)
    continent, country = CONTINENT, COUNTRY
    for _, w, v in parse_message(content):
        if w == 2:
            try:
                t = v.decode()
                if t in ("AS", "EU", "NA", "SA", "AF", "OC"):
                    continent = t
                elif t.isalpha() and len(t) == 2:
                    country = t.upper()
            except Exception:
                pass
    return continent, country


def get_live_matches(signKey):
    url = (f"{DATA_URL}/sfver{signKey}/api/match/live"
           f"?sportType={SPORT_TYPE}&language={LANGUAGE}&stream=true")
    resp = safe_get(url)
    if not resp:
        return []
    content = decompress(resp.content)
    fmt, data = try_json_or_protobuf(content)
    if fmt == "json":
        raw = (data.get("data") or data.get("list") or []) \
            if isinstance(data, dict) else (data if isinstance(data, list) else [])
        return [
            {"name": m.get("name") or m.get("matchName")
             or f"{m.get('homeTeam','?')} vs {m.get('awayTeam','?')}",
             "id": m.get("id") or m.get("matchId"),
             "sport_type": m.get("sportType") or 0,
             "timestamp": m.get("timestamp") or m.get("startTime")}
            for m in raw if isinstance(m, dict)
        ]
    return extract_matches_from_protobuf(content)


def process_match(match, fallback_key):
    mid, stype = match["id"], match["sport_type"]
    name, ts = match["name"], match.get("timestamp")

    key = get_signing_key(match_id=mid, sport_type=stype) or fallback_key
    if not key:
        return None

    resp = safe_get(
        f"{DATA_URL}/sfver{key}/api/match/detail"
        f"?matchId={mid}&sportType={stype}"
        f"&language={LANGUAGE}&stream=true"
    )
    if not resp:
        return None

    content = decompress(resp.content)
    fmt, data = try_json_or_protobuf(content)
    stream_id = None
    if fmt == "protobuf":
        stream_id = extract_stream_id(data, match_id=mid)
    else:
        stream_id = _find_json(data, ["streamId", "stream_id"])
    if not stream_id:
        return None

    s_resp = safe_get(
        f"{DATA_URL}/api/stream/detail"
        f"?streamId={stream_id}&siteType={SITE_TYPE}"
        f"&continent={CONTINENT}&country={COUNTRY}"
        f"&digit={DIGIT}&matchId={mid}&sportType={stype}"
    )
    if not s_resp:
        return None

    s_content = decompress(s_resp.content)
    rb_session = s_resp.headers.get("rb-session", "")
    if not rb_session:
        return None

    s_fmt, s_data = try_json_or_protobuf(s_content)
    obfuscated = None
    if isinstance(s_data, bytes):
        obfuscated = extract_obfuscated_url(s_data)
    else:
        for k in ("url", "streamUrl", "playUrl", "hlsUrl", "src",
                  "link", "f4", "f5", "f6"):
            if k in s_data and isinstance(s_data[k], str):
                obfuscated = s_data[k]
                break
        if not obfuscated:
            obfuscated = extract_obfuscated_url(s_data)
    if not obfuscated:
        return None

    final_url = build_tokenized_url(obfuscated, rb_session)
    if not final_url:
        return None

    p = urlparse(final_url)
    return {"name": name, "url": final_url,
            "cdn_domain": f"{p.scheme}://{p.netloc}",
            "sport_type": stype, "timestamp": ts}


def _find_json(d, keys, depth=0):
    if depth > 5:
        return None
    if isinstance(d, dict):
        for k in keys:
            if k in d:
                return d[k]
        for v in d.values():
            r = _find_json(v, keys, depth + 1)
            if r:
                return r
    elif isinstance(d, list):
        for item in d:
            r = _find_json(item, keys, depth + 1)
            if r:
                return r
    return None


def try_json_or_protobuf(content):
    try:
        t = content.decode('utf-8').strip()
        if t[0] in '{[':
            return ('json', json.loads(t))
    except Exception:
        pass
    return ('protobuf', content)


# ==================== M3U ====================

def fmt_wib(ts):
    if not ts:
        return ""
    try:
        if ts > 1_000_000_000_000:
            ts //= 1000
        dt = datetime.fromtimestamp(ts, tz=WIB)
        return f"[{dt:%H:%M} WIB {dt:%d-%m-%Y}]"
    except Exception:
        return ""


def build_m3u(entries):
    entries.sort(key=lambda x: x.get("timestamp") or 0)
    lines = ["#EXTM3U"]
    for e in entries:
        g = SPORT_NAMES.get(e["sport_type"], f"Sport {e['sport_type']}")
        t = fmt_wib(e.get("timestamp"))
        title = f"{e['name']} {t}".strip()
        tid = re.sub(r'[^a-zA-Z0-9_]', '_', e["name"])
        cdn = e.get("cdn_domain", "")
        lines.append(f'#EXTINF:-1 tvg-id="{tid}" group-title="{g}",{title}')
        lines.append(f'#EXTVLCOPT:http-origin={cdn}')
        lines.append(f'#EXTVLCOPT:http-referrer={cdn}/')
        lines.append(
            '#EXTVLCOPT:http-user-agent='
            'Mozilla/5.0 (Linux; Android 10; K) AppleWebKit/537.36 '
            '(KHTML, like Gecko) Chrome/158.0.0.0 Mobile Safari/537.36'
        )
        lines.append(e["url"])
    return "\n".join(lines) + "\n"


# ==================== MAIN ====================

def main():
    t0 = time.time()
    if not HAS_AES:
        print("ERROR: pip install pycryptodome", file=sys.stderr)
        sys.exit(1)

    print("Step 0: Geo...", flush=True)
    try:
        CONTINENT, COUNTRY = get_geo_info()
        print(f"  {CONTINENT}/{COUNTRY}", flush=True)
    except Exception:
        pass

    print("Step 1: Signing key...", flush=True)
    key = get_signing_key(sport_type=SPORT_TYPE)
    if not key:
        print("ERROR: no signing key", file=sys.stderr)
        sys.exit(1)
    print(f"  {key}", flush=True)

    print("Step 2: Live matches...", flush=True)
    matches = get_live_matches(key)[:MAX_MATCHES]
    print(f"  {len(matches)} found", flush=True)
    if not matches:
        open("playlist.m3u", "w").write("#EXTM3U\n")
        sys.exit(0)
    for m in matches[:5]:
        print(f"    - {m['name']} ({fmt_wib(m.get('timestamp'))})", flush=True)

    print(f"Step 3: Streams ({MAX_WORKERS} threads)...", flush=True)
    entries, done, total = [], 0, len(matches)
    with ThreadPoolExecutor(max_workers=MAX_WORKERS) as ex:
        futs = {ex.submit(process_match, m, key): m for m in matches}
        for f in as_completed(futs):
            done += 1
            m = futs[f]
            try:
                r = f.result()
                if r:
                    entries.append(r)
                    print(f"  [{done}/{total}] {r['name']} OK", flush=True)
                else:
                    print(f"  [{done}/{total}] {m['name']} FAIL", flush=True)
            except Exception as e:
                print(f"  [{done}/{total}] {m['name']} ERR: {e}", flush=True)

    print(f"\n{len(entries)} streams in {time.time()-t0:.1f}s", flush=True)
    m3u = build_m3u(entries)
    open("playlist.m3u", "w").write(m3u)
    print(m3u[:2000], flush=True)
    print(f"Saved: playlist.m3u", flush=True)


if __name__ == "__main__":
    main()   
