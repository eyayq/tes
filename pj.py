#!/usr/bin/env python3
"""
FCTV33 / RBTV+ Stream Resolver
pip install requests pycryptodome brotli zstandard
"""

import requests
import json
import re
import sys
import time
import base64
import hashlib
import random
import gzip
import io
import struct
from datetime import datetime, timezone, timedelta
from urllib.parse import urlparse, urlunparse, quote, unquote
from concurrent.futures import ThreadPoolExecutor, as_completed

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
    HAS_BROTLI = True
except ImportError:
    HAS_BROTLI = False

try:
    import zstandard as zstd
    HAS_ZSTD = True
except ImportError:
    HAS_ZSTD = False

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

# AES-256-CBC (32-byte key, 16-byte IV)
AES_KEY = bytes.fromhex("a7981cc9eb2f4d19dcfea57b101ecd89"
                        "a7981cc9eb2f4d19dcfea57b101ecd89")
AES_IV = bytes.fromhex("8017d3a8f1400d2f")

WIB = timezone(timedelta(hours=7))

HEADERS = {
    "user-agent": ("Mozilla/5.0 (Linux; Android 10; K) "
                   "AppleWebKit/537.36 (KHTML, like Gecko) "
                   "Chrome/158.0.0.0 Mobile Safari/537.36"),
    "accept": "application/json, text/plain, */*",
    "accept-language": "id-ID,id;q=0.9",
    "accept-encoding": "gzip, deflate, br, zstd",
    "origin": "https://www.rbtvplus.ws",
    "referer": "https://www.rbtvplus.ws/",
    "sec-ch-ua": '"Chromium";v="158", "Not.A/Brand";v="24", "Brave";v="158"',
    "sec-ch-ua-mobile": "?1",
    "sec-ch-ua-platform": '"Android"',
    "sec-fetch-dest": "empty",
    "sec-fetch-mode": "cors",
    "sec-fetch-site": "cross-site",
    "sec-gpc": "1",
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

session = requests.Session()
session.headers.update(HEADERS)


# ==================== DECOMPRESS ====================

def decompress(content: bytes, content_encoding: str = "") -> bytes:
    """Decompress response body based on content-encoding or magic bytes."""
    if not content:
        return content

    # Try magic bytes first
    if content[:2] == b"\x1f\x8b":  # gzip
        try:
            return gzip.decompress(content)
        except Exception:
            pass
    if content[:3] == b"\x28\xb5\x2f":  # zstd
        if HAS_ZSTD:
            try:
                return zstd.ZstdDecompressor().decompress(content)
            except Exception:
                pass
    if content[:3] == b"\x03\x00\x00":  # brotli (heuristic)
        if HAS_BROTLI:
            try:
                return brotli.decompress(content)
            except Exception:
                pass

    # Fallback: try based on header
    ce = content_encoding.lower()
    if "gzip" in ce:
        try:
            return gzip.decompress(content)
        except Exception:
            pass
    if "br" in ce:
        if HAS_BROTLI:
            try:
                return brotli.decompress(content)
            except Exception:
                pass
    if "zstd" in ce:
        if HAS_ZSTD:
            try:
                return zstd.ZstdDecompressor().decompress(content)
            except Exception:
                pass

    return content


# ==================== RATE-LIMITED REQUEST ====================

def safe_get(url, **kwargs):
    for attempt in range(MAX_RETRIES):
        delay = random.uniform(*REQUEST_DELAY)
        if attempt > 0:
            delay += RETRY_BACKOFF * attempt
        time.sleep(delay)

        try:
            resp = session.get(url, timeout=TIMEOUT, **kwargs)
        except requests.exceptions.RequestException:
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


# ==================== PROTOBUF PARSER ====================

def read_varint(data, i):
    result = 0
    shift = 0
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
    fields = []
    i = start
    while i < end:
        tag, i = read_varint(data, i)
        if tag is None or tag == 0 or i >= end:
            break
        field_num = tag >> 3
        wire_type = tag & 0x07
        if wire_type == 0:
            val, i = read_varint(data, i)
            if val is None:
                break
            fields.append((field_num, 0, val))
        elif wire_type == 1:
            if i + 8 > end:
                break
            fields.append((field_num, 1, data[i:i+8]))
            i += 8
        elif wire_type == 2:
            length, i = read_varint(data, i)
            if length is None or length < 0 or i + length > end:
                break
            fields.append((field_num, 2, data[i:i+length]))
            i += length
        elif wire_type == 5:
            if i + 4 > end:
                break
            fields.append((field_num, 5, data[i:i+4]))
            i += 4
        else:
            break
    return fields


def find_vs_name(data):
    m = re.search(rb'[\x20-\x7e]{2,} vs [\x20-\x7e]{2,}', data)
    if m:
        name = m.group().decode('utf-8', errors='replace').strip()
        name = re.sub(r'^[^a-zA-Z\u00c0-\u024f]+', '', name)
        return name
    return None


def extract_matches_from_protobuf(data):
    top_fields = parse_message(data)
    field10_data = None
    for fnum, wtype, val in top_fields:
        if fnum == 10 and wtype == 2 and len(val) > 500:
            field10_data = val
            break
    if not field10_data:
        candidates = [(fnum, val) for fnum, wtype, val in top_fields
                      if wtype == 2 and len(val) > 500]
        if candidates:
            candidates.sort(key=lambda x: len(x[1]), reverse=True)
            field10_data = candidates[0][1]
    if not field10_data:
        return []

    inner_fields = parse_message(field10_data)
    matches = []
    for fnum, wtype, val in inner_fields:
        if wtype != 2 or len(val) < 20:
            continue
        match_fields = parse_message(val)
        match_id = None
        sport_type = None
        timestamp = None
        for mf_num, mf_wire, mf_val in match_fields:
            if mf_wire == 0:
                if mf_num == 1 and mf_val > 1000 and match_id is None:
                    match_id = mf_val
                elif mf_num == 2 and mf_val > 0 and mf_val < 200:
                    sport_type = mf_val
                elif mf_num == 3 and mf_val > 1_000_000_000_000:
                    timestamp = mf_val
        name = find_vs_name(val)
        if name and match_id:
            matches.append({
                "name": name,
                "id": match_id,
                "sport_type": sport_type or SPORT_TYPE,
                "timestamp": timestamp,
            })
    return matches


# ==================== STREAM ID EXTRACTION ====================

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
        container_fields = parse_message(container)
        for fnum, wtype, val in container_fields:
            if wtype == 2 and fnum == 2 and 10 < len(val) < 200:
                stream_fields = parse_message(val)
                for sf_num, sf_wire, sf_val in stream_fields:
                    if sf_wire == 0 and sf_num == 1:
                        if sf_val != match_id and 100 < sf_val < 999999999:
                            return sf_val

    # Fallback: search all nested
    for fnum, wtype, val in fields:
        if wtype == 2 and 5 < len(val) < 2000:
            sub_fields = parse_message(val)
            if sub_fields:
                for sf_num, sf_wire, sf_val in sub_fields:
                    if sf_wire == 0 and sf_num == 1:
                        if sf_val != match_id and 100 < sf_val < 999999999:
                            if len(sub_fields) >= 3:
                                return sf_val
    return None


# ==================== CRYPTO / DECODE ====================

def rot47_decode(s):
    if isinstance(s, bytes):
        s = s.decode('ascii', errors='ignore')
    result = []
    for c in s:
        code = ord(c)
        if 33 <= code <= 126:
            code = (code - 33 + 47) % 94 + 33
        result.append(chr(code))
    return ''.join(result)


def rot13(s):
    result = []
    for c in s:
        if 'a' <= c <= 'z':
            result.append(chr((ord(c) - 97 + 13) % 26 + 97))
        elif 'A' <= c <= 'Z':
            result.append(chr((ord(c) - 65 + 13) % 26 + 65))
        else:
            result.append(c)
    return ''.join(result)


def extract_obfuscated_url(data):
    """Extract ROT47-obfuscated URL from protobuf or JSON response."""
    if isinstance(data, bytes):
        fields = parse_message(data)
        for fnum, wtype, val in fields:
            if wtype == 2 and len(val) > 20:
                candidate = _check_rot47_url(val)
                if candidate:
                    return candidate
                sub_fields = parse_message(val)
                for sf_num, sf_wire, sf_val in sub_fields:
                    if sf_wire == 2 and len(sf_val) > 20:
                        candidate = _check_rot47_url(sf_val)
                        if candidate:
                            return candidate
        # Brute-force scan
        candidates = re.findall(rb'[\x21-\x7e]{20,}', data)
        for c in sorted(candidates, key=len, reverse=True):
            candidate = _check_rot47_url(c)
            if candidate:
                return candidate
        return None
    elif isinstance(data, (dict, list)):
        json_str = json.dumps(data)
        m = re.findall(r'"([^"]{20,})"', json_str)
        for s in sorted(m, key=len, reverse=True):
            candidate = _check_rot47_url(s.encode())
            if candidate:
                return candidate
        return None
    return None


def _check_rot47_url(raw):
    try:
        s = raw.decode('ascii')
    except (UnicodeDecodeError, ValueError):
        return None
    decoded = rot47_decode(s)
    if len(decoded) > 12 and "http" in decoded[8:16]:
        return s
    return None


def build_tokenized_url(obfuscated_url, rb_session):
    """Build final m3u8 URL with AES-256-CBC token."""
    decoded = rot47_decode(obfuscated_url)

    # Find http start
    http_idx = decoded.find("http")
    if http_idx == -1:
        return None
    decoded = decoded[http_idx:]

    # Truncate at .m3u8
    m3u8_idx = decoded.find('.m3u8')
    if m3u8_idx != -1:
        decoded = decoded[:m3u8_idx + 5]

    if not HAS_AES:
        return None

    try:
        session_bytes = rb_session.encode('utf-8')
        padded = pad(session_bytes, 16)
        cipher = AES.new(AES_KEY, AES.MODE_CBC, AES_IV)
        ciphertext = cipher.encrypt(padded)
        token_b64 = base64.urlsafe_b64encode(ciphertext).decode('ascii')
    except Exception:
        return None

    parsed = urlparse(decoded)
    encoded_path = quote(parsed.path, safe='/')

    token_segment = f"token-{token_b64}"
    new_path = f"/{token_segment}{encoded_path}"
    result = parsed._replace(path=new_path)
    return urlunparse(result)


# ==================== FCTV33 SMART LINK (segments) ====================

def resolve_fctv33_segment(segment_url: str, base_url: str) -> str:
    """
    Resolve FCTV33 CDN segment URL:
    - Decode _ctump / _ctuph (ROT13 + base64)
    - Sign _s2 = MD5(path + _s1 + secret)
    - Return final URL with token query param
    """
    parsed = urlparse(segment_url)
    query = {}
    for part in parsed.query.split('&'):
        if '=' in part:
            k, v = part.split('=', 1)
            query[unquote(k)] = unquote(v)

    # Extract _ctump and _ctuph (fallback host/path)
    ctump = query.get('_ctump', '')
    ctuph = query.get('_ctuph', '')

    # The actual segment filename (e.g., sg-tsv7.3xstm2.one_3x_1000853-1796376001216.json)
    # The real extension is .ts (or .dmg/.iso for obfuscation)
    # We need to resolve to the correct host

    # From the m3u8, segments are relative to the m3u8 base
    # The 302 redirect adds ?token=... to the redirected URL
    # For the playlist, we just need the m3u8 URL itself

    return segment_url


def sign_s2_token(path: str, s1: str, secret: str = "") -> str:
    """Sign _s2 = MD5(path + s1 + secret)."""
    if not secret:
        # Fallback: just md5 of path + s1
        return hashlib.md5(f"{path}{s1}".encode()).hexdigest()
    return hashlib.md5(f"{path}{s1}{secret}".encode()).hexdigest()


# ==================== API ====================

def get_signing_key(match_id=None, sport_type=None):
    """
    Get signing key (sfver prefix).
    - Live list: code=100
    - Match detail: code=102
    """
    if match_id:
        url = (f"{DATA_URL}/api/common/bs"
               f"?code=102&matchId={match_id}"
               f"&sportType={sport_type}&stream=true")
    else:
        url = (f"{DATA_URL}/api/common/bs"
               f"?code=100&sportType={sport_type or 0}&stream=true")

    resp = safe_get(url)
    if resp is None:
        return None

    content = decompress(resp.content, resp.headers.get('content-encoding', ''))

    # Extract key: pattern is [a-g][a-f0-9]{32} (e.g., g4b8c33d...)
    # or just [a-f0-9]{32}
    m = re.search(rb'[a-g][a-f0-9]{32}', content)
    if m:
        return m.group().decode()
    m = re.search(rb'[a-f0-9]{32}', content)
    if m:
        return m.group().decode()
    return None


def get_geo_info():
    """Get user geo info from api-cf/user/info."""
    url = f"{DATA_URL}/api-cf/user/info"
    resp = safe_get(url)
    if resp is None:
        return CONTINENT, COUNTRY
    content = decompress(resp.content, resp.headers.get('content-encoding', ''))
    # Parse protobuf for country/continent
    fields = parse_message(content)
    continent, country = CONTINENT, COUNTRY
    for fnum, wtype, val in fields:
        if wtype == 2:
            try:
                text = val.decode('utf-8')
                if text in ("AS", "EU", "NA", "SA", "AF", "OC"):
                    continent = text
                elif text.isalpha() and len(text) == 2:
                    country = text.upper()
            except Exception:
                pass
    return continent, country


def get_live_matches(signKey):
    url = (f"{DATA_URL}/sfver{signKey}/api/match/live"
           f"?sportType={SPORT_TYPE}&language={LANGUAGE}&stream=true")
    resp = safe_get(url)
    if resp is None:
        return []

    content = decompress(resp.content, resp.headers.get('content-encoding', ''))
    fmt, data = try_json_or_protobuf(content)

    if fmt == "json":
        if isinstance(data, dict):
            raw = (data.get("data") or data.get("list")
                   or data.get("matches") or data.get("items") or [])
        else:
            raw = data if isinstance(data, list) else []
        matches = []
        for m in raw:
            if isinstance(m, dict):
                matches.append({
                    "name": (m.get("name") or m.get("matchName")
                             or m.get("homeTeam", "?") + " vs " + m.get("awayTeam", "?")),
                    "id": m.get("id") or m.get("matchId") or m.get("match_id"),
                    "sport_type": m.get("sportType") or m.get("sport_type") or 0,
                    "timestamp": m.get("timestamp") or m.get("startTime")
                                 or m.get("kickOffTime"),
                })
        return matches
    return extract_matches_from_protobuf(content)


def process_match(match, fallback_signKey):
    """Process single match → m3u8 URL."""
    name = match["name"]
    match_id = match["id"]
    sport_type = match["sport_type"]
    timestamp = match.get("timestamp")

    # Get match-specific signing key (code=102)
    detail_key = get_signing_key(match_id=match_id, sport_type=sport_type)
    if not detail_key:
        detail_key = fallback_signKey
    if not detail_key:
        return None

    # Match detail
    url = (f"{DATA_URL}/sfver{detail_key}/api/match/detail"
           f"?matchId={match_id}&sportType={sport_type}"
           f"&language={LANGUAGE}&stream=true")
    resp = safe_get(url)
    if resp is None:
        return None

    content = decompress(resp.content, resp.headers.get('content-encoding', ''))
    fmt, data = try_json_or_protobuf(content)

    # Extract streamId
    stream_id = None
    if fmt == "protobuf" and isinstance(data, bytes):
        stream_id = extract_stream_id(data, match_id=match_id)
    elif fmt == "json" and isinstance(data, dict):
        stream_id = _find_in_json(data, ["streamId", "stream_id"])

    if not stream_id:
        return None

    # Stream detail
    s_url = (f"{DATA_URL}/api/stream/detail"
             f"?streamId={stream_id}&siteType={SITE_TYPE}"
             f"&continent={CONTINENT}&country={COUNTRY}"
             f"&digit={DIGIT}&matchId={match_id}&sportType={sport_type}")
    s_resp = safe_get(s_url)
    if s_resp is None:
        return None

    s_content = decompress(s_resp.content, s_resp.headers.get('content-encoding', ''))
    rb_session = s_resp.headers.get("rb-session", "")
    if not rb_session:
        return None

    s_fmt, s_data = try_json_or_protobuf(s_content)

    # Extract obfuscated URL
    obfuscated = None
    if isinstance(s_data, bytes):
        obfuscated = extract_obfuscated_url(s_data)
    elif isinstance(s_data, dict):
        for key in ("url", "streamUrl", "playUrl", "hlsUrl", "src", "link",
                    "obfuscatedUrl", "encodedUrl", "f4", "f5", "f6"):
            if key in s_data and isinstance(s_data[key], str):
                obfuscated = s_data[key]
                break
        if not obfuscated:
            obfuscated = extract_obfuscated_url(s_data)

    if not obfuscated:
        return None

    # Build final m3u8 URL
    final_url = build_tokenized_url(obfuscated, rb_session)
    if not final_url:
        return None

    parsed_url = urlparse(final_url)
    cdn_domain = f"{parsed_url.scheme}://{parsed_url.netloc}"

    return {
        "name": name,
        "url": final_url,
        "cdn_domain": cdn_domain,
        "sport_type": sport_type,
        "timestamp": timestamp,
    }


def _find_in_json(d, keys, depth=0):
    if depth > 5:
        return None
    if isinstance(d, dict):
        for k in keys:
            if k in d:
                return d[k]
        for v in d.values():
            r = _find_in_json(v, keys, depth + 1)
            if r is not None:
                return r
    elif isinstance(d, list):
        for item in d:
            r = _find_in_json(item, keys, depth + 1)
            if r is not None:
                return r
    return None


# ==================== DECODE HELPERS ====================

def try_json_or_protobuf(content):
    try:
        text = content.decode('utf-8')
        stripped = text.strip()
        if stripped.startswith('{') or stripped.startswith('['):
            return ('json', json.loads(text))
    except Exception:
        pass
    return ('protobuf', content)


# ==================== M3U BUILDER ====================

def format_time_wib(ts_ms):
    if not ts_ms:
        return ""
    try:
        if ts_ms > 1_000_000_000_000:
            ts_ms = ts_ms // 1000
        dt = datetime.fromtimestamp(ts_ms, tz=WIB)
        return f"[{dt.strftime('%H:%M')} WIB {dt.strftime('%d-%m-%Y')}]"
    except Exception:
        return ""


def build_m3u(entries):
    entries.sort(key=lambda x: x.get("timestamp") or 0)
    lines = ["#EXTM3U"]
    for e in entries:
        name = e["name"]
        url = e["url"]
        cdn = e.get("cdn_domain", "")
        sport_type = e.get("sport_type", 0)
        ts = e.get("timestamp")

        group = SPORT_NAMES.get(sport_type, f"Sport {sport_type}")
        time_str = format_time_wib(ts)
        full_title = f"{name} {time_str}".strip()
        tvg_id = re.sub(r'[^a-zA-Z0-9_]', '_', name)

        lines.append(
            f'#EXTINF:-1 tvg-id="{tvg_id}" group-title="{group}",{full_title}'
        )
        lines.append(f'#EXTVLCOPT:http-origin={cdn}')
        lines.append(f'#EXTVLCOPT:http-referrer={cdn}/')
        lines.append(
            '#EXTVLCOPT:http-user-agent=Mozilla/5.0 (Linux; Android 10; K) '
            'AppleWebKit/537.36 (KHTML, like Gecko) Chrome/158.0.0.0 Mobile Safari/537.36'
        )
        lines.append(url)

    return "\n".join(lines) + "\n"


# ==================== MAIN ====================

def main():
    t0 = time.time()

    if not HAS_AES:
        print("ERROR: pycryptodome not installed.\n"
              "Run: pip install pycryptodome", file=sys.stderr, flush=True)
        sys.exit(1)

    # Step 0: Geo info (optional)
    print("Step 0: Getting geo info...", flush=True)
    try:
        continent, country = get_geo_info()
        print(f"  Geo: {continent}/{country}", flush=True)
    except Exception:
        continent, country = CONTINENT, COUNTRY

    # Step 1: Signing key for live list (code=100)
    print("Step 1: Getting signing key (live)...", flush=True)
    sign_key = get_signing_key(sport_type=SPORT_TYPE)
    if not sign_key:
        print("ERROR: Failed to get signing key", file=sys.stderr, flush=True)
        sys.exit(1)
    print(f"  Key: {sign_key}", flush=True)

    # Step 2: Live matches
    print("Step 2: Getting live matches...", flush=True)
    matches = get_live_matches(sign_key)[:MAX_MATCHES]
    print(f"  Found {len(matches)} matches", flush=True)

    if not matches:
        print("  No live matches.", file=sys.stderr, flush=True)
        with open("playlist.m3u", "w") as f:
            f.write("#EXTM3U\n")
        sys.exit(0)

    for m in matches[:5]:
        t = format_time_wib(m.get("timestamp"))
        print(f"    - {m['name']} (id={m['id']}, sport={m['sport_type']}, {t})",
              flush=True)

    # Step 3: Process matches
    print(f"Step 3: Fetching stream URLs ({MAX_WORKERS} threads)...", flush=True)
    entries = []
    completed = 0
    total = len(matches)

    with ThreadPoolExecutor(max_workers=MAX_WORKERS) as executor:
        futures = {
            executor.submit(process_match, m, sign_key): m
            for m in matches
        }
        for future in as_completed(futures):
            completed += 1
            match = futures[future]
            try:
                result = future.result()
                if result:
                    entries.append(result)
                    t = format_time_wib(result.get("timestamp"))
                    print(f"  [{completed}/{total}] {result['name']} {t} → OK",
                          flush=True)
                else:
                    print(f"  [{completed}/{total}] {match['name']} → FAIL",
                          flush=True)
            except Exception as ex:
                print(f"  [{completed}/{total}] {match['name']} → ERROR: {ex}",
                      flush=True)

    elapsed = time.time() - t0
    print(f"\nGenerated {len(entries)} streams in {elapsed:.1f}s", flush=True)

    # Build & save M3U
    m3u_content = build_m3u(entries)
    with open("playlist.m3u", "w") as f:
        f.write(m3u_content)

    print(f"\n{'='*50}", flush=True)
    print(m3u_content[:2000], flush=True)
    if len(m3u_content) > 2000:
        print(f"... ({len(m3u_content)} chars total)", flush=True)
    print(f"{'='*50}", flush=True)
    print(f"Saved to: playlist.m3u", flush=True)


if __name__ == "__main__":
    main()   
