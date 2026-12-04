#!/usr/bin/env python3
"""
Live Sports Stream Scraper - Fixed
Berdasarkan traffic browser aktual (Android Brave)
"""

import base64
import json
import re
import sys
import time
import random
from datetime import datetime, timezone, timedelta
from urllib.parse import urlparse, urlunparse, quote
from concurrent.futures import ThreadPoolExecutor, as_completed

from curl_cffi import requests

# ==================== CONFIG ====================

DATA_URLS = [
    "https://apis-data10.tcpwe138stya.ru",
    "https://apis-data-defra10.tcpwe138stya.ru",
]

MAX_MATCHES = 50
TIMEOUT = 20
SPORT_TYPE = 0
LANGUAGE = 34
SITE_TYPE = 2001
CONTINENT = "AS"
COUNTRY = "ID"
DIGIT = "trd"
MAX_WORKERS = 1

REQUEST_DELAY = (4.0, 6.0)
MAX_RETRIES = 4
RETRY_BACKOFF = 8

USE_PROXY = True
PROXY = "http://svr00000:bhns0000@198.23.243.226:6361"

# FIX: Headers sesuai traffic browser (Android Brave)
HEADERS_LIST = {
    "user-agent": "Mozilla/5.0 (Linux; Android 10; K) "
                  "AppleWebKit/537.36 (KHTML, like Gecko) "
                  "Chrome/158.0.0.0 Mobile Safari/537.36",
    "accept": "application/json, text/plain, */*",
    "sec-ch-ua": '"Chromium";v="158", "Not.A/Brand";v="24", "Brave";v="158"',
    "sec-ch-ua-mobile": "?1",
    "sec-ch-ua-platform": '"Android"',
    "sec-gpc": "1",
    "sec-fetch-site": "cross-site",
    "sec-fetch-mode": "cors",
    "sec-fetch-dest": "empty",
    "accept-encoding": "gzip, deflate, br, zstd",
    "accept-language": "id-ID,id;q=0.8",
    "priority": "u=1, i",
}

# FIX: Dua set origin/referer (list vs detail)
ORIGIN_LIST = "https://www.fctv33go.quest"
ORIGIN_DETAIL = "https://nadia89bc.mp77g69ainei3gx2voxygen.ru"

WIB = timezone(timedelta(hours=7))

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

session = requests.Session(impersonate="chrome")
if USE_PROXY:
    session.proxies = {"http": PROXY, "https": PROXY}


def _make_headers(origin: str) -> dict:
    """Build headers dengan origin/referer yang sesuai."""
    h = dict(HEADERS_LIST)
    h["origin"] = origin
    h["referer"] = origin + "/"
    return h


# ==================== SAFE GET ====================

def safe_get(url, label="", origin=ORIGIN_LIST):
    headers = _make_headers(origin)
    for attempt in range(MAX_RETRIES):
        delay = random.uniform(*REQUEST_DELAY)
        if attempt > 0:
            delay += RETRY_BACKOFF * attempt
        time.sleep(delay)
        try:
            resp = session.get(url, headers=headers, timeout=TIMEOUT)
        except Exception as e:
            if attempt < MAX_RETRIES - 1:
                continue
            print(f"    [NET] {label}: EXC {e}", flush=True)
            return None

        if resp.status_code != 200:
            print(f"    [NET] {label}: HTTP {resp.status_code} "
                  f"(att {attempt+1}/{MAX_RETRIES})", flush=True)

        if resp.status_code in (423, 429, 503):
            time.sleep(RETRY_BACKOFF * 2 * (attempt + 1))
            continue
        if resp.status_code == 403:
            time.sleep(RETRY_BACKOFF * 3 * (attempt + 1))
            continue
        if resp.status_code != 200:
            if attempt < MAX_RETRIES - 1:
                time.sleep(RETRY_BACKOFF)
                continue
            return None
        return resp
    return None


def safe_get_multi(path, label="", origin=ORIGIN_LIST):
    for base in DATA_URLS:
        url = f"{base}{path}"
        short_host = base.split("//")[1].split(".")[0]
        resp = safe_get(url, label=f"{label} [{short_host}]", origin=origin)
        if resp:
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
            matches.append({
                "name": name, "id": mid,
                "sport_type": stype or SPORT_TYPE,
                "timestamp": ts,
            })
    return matches


# ==================== CRYPTO (ROT47) ====================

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
        return None
    elif isinstance(data, (dict, list)):
        for s in sorted(re.findall(r'"([^"]{20,})"', json.dumps(data)),
                        key=len, reverse=True):
            r = _check_rot47_url(s.encode())
            if r:
                return r
    return None


# ==================== FIX: BUILD M3U8 URL ====================

def build_m3u8_url(obfuscated_url, token):
    """
    FIX: Token sekarang dari response, bukan hardcoded.
    Pattern: https://{cdn}/token-{token}{path}
    """
    decoded = rot47_decode(obfuscated_url)
    idx = decoded.find("http")
    if idx == -1:
        return None
    decoded = decoded[idx:]

    # Potong sampai .m3u8
    m3u8_idx = decoded.find('.m3u8')
    if m3u8_idx != -1:
        decoded = decoded[:m3u8_idx + 5]

    parsed = urlparse(decoded)
    encoded_path = quote(parsed.path, safe='/')
    token_segment = f"token-{token}"
    new_path = f"/{token_segment}{encoded_path}"
    return urlunparse(parsed._replace(path=new_path))


# ==================== FIX: EXTRACT TOKEN FROM RESPONSE ====================

def extract_token_from_response(resp):
    """
    FIX: Token bisa dari header rb-session atau dari body.
    """
    # Coba dari header
    rb_session = resp.headers.get("rb-session", "")
    if rb_session and len(rb_session) > 30:
        return rb_session

    # Coba dari body (pattern: string panjang dengan .b di akhir)
    content = resp.content
    m = re.search(rb'[A-Za-z0-9_\-]{40,}\.b', content)
    if m:
        return m.group().decode('ascii')

    return None


# ==================== FIX: PLAYER PAGE FETCH ====================

def fetch_player_page(player_url, match_id, sport_type):
    """
    FIX: Fetch player HTML page untuk extract CDN + stream path.
    mdata = base64("{matchId}_{sportType}")
    """
    # Build mdata
    mdata_raw = f"{match_id}_{sport_type}".encode()
    mdata = base64.b64encode(mdata_raw).decode()

    # Player URL pattern dari traffic:
    # https://{domain}/id/player.html?mdata={mdata}&ilang=id
    # Tapi domain sudah ada di player_url
    parsed = urlparse(player_url)
    player_domain = f"{parsed.scheme}://{parsed.netloc}"

    # Jika player_url sudah lengkap, pakai langsung
    if "mdata=" in player_url:
        fetch_url = player_url
    else:
        fetch_url = f"{player_domain}/id/player.html?mdata={mdata}&ilang=id"

    headers = _make_headers(ORIGIN_DETAIL)
    headers["accept"] = "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8"
    headers["sec-fetch-mode"] = "navigate"
    headers["sec-fetch-dest"] = "iframe"

    for attempt in range(MAX_RETRIES):
        delay = random.uniform(*REQUEST_DELAY)
        if attempt > 0:
            delay += RETRY_BACKOFF * attempt
        time.sleep(delay)
        try:
            resp = session.get(fetch_url, headers=headers, timeout=TIMEOUT)
            if resp.status_code == 200:
                return resp
        except Exception as e:
            if attempt < MAX_RETRIES - 1:
                continue
            print(f"    [PLAYER] EXC: {e}", flush=True)
            return None
    return None


def extract_cdn_and_stream_from_player(html_text):
    """
    FIX: Extract CDN domain, token, dan stream path dari player HTML.
    """
    # Cari m3u8 URL di dalam HTML
    m3u8_matches = re.findall(
        r'https?://[^\s"\'<>]+\.m3u8[^\s"\'<>]*', html_text
    )
    if m3u8_matches:
        return m3u8_matches[0]

    # Cari token pattern
    token_match = re.search(r'token-([A-Za-z0-9_\-]{40,}\.b)', html_text)
    token = token_match.group(1) if token_match else None

    # Cari CDN domain
    cdn_match = re.search(
        r'https?://([a-z0-9\-]+\.[a-z0-9\.\-]+)/', html_text
    )
    cdn_domain = cdn_match.group(0).rstrip('/') if cdn_match else None

    # Cari stream path
    path_match = re.search(
        r'(/cfall/[^"\']+|/v3b/[^"\']+|/super/[^"\']+)', html_text
    )
    stream_path = path_match.group(1) if path_match else None

    return {
        "m3u8_url": m3u8_matches[0] if m3u8_matches else None,
        "token": token,
        "cdn_domain": cdn_domain,
        "stream_path": stream_path,
    }


# ==================== API ====================

def get_signing_key(match_id=None, sport_type=None):
    """
    FIX: Flow sesuai traffic browser:
    - Untuk list: /api/common/bs/home?sportType=X&stream=true
    - Untuk detail: /api/common/bs/match?matchId=X&sportType=Y
    """
    if match_id:
        # FIX: Untuk per-match, pakai bs/match (bukan bs/home)
        resp = safe_get_multi(
            f"/api/common/bs/match?matchId={match_id}"
            f"&sportType={sport_type}",
            label=f"bs/match id={match_id}",
            origin=ORIGIN_DETAIL,  # FIX: origin detail
        )
        if resp:
            key = extract_sfver_from_response(resp)
            if key:
                return key
        return None
    else:
        # Untuk list: bs/home
        resp = safe_get_multi(
            f"/api/common/bs/home?sportType={sport_type or 0}&stream=true",
            label="bs/home",
            origin=ORIGIN_LIST,  # FIX: origin list
        )
        if resp:
            key = extract_sfver_from_response(resp)
            if key:
                return key
        return None


def get_live_matches(md5):
    path = (f"/sfver{md5}/api/match/live"
            f"?sportType={SPORT_TYPE}&language={LANGUAGE}&stream=true")
    resp = safe_get_multi(path, label="match/live", origin=ORIGIN_LIST)
    if resp is None:
        return []
    content = resp.content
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
                    "name": m.get("name") or m.get("matchName")
                            or m.get("homeTeam", "?") + " vs "
                            + m.get("awayTeam", "?"),
                    "id": m.get("id") or m.get("matchId") or m.get("match_id"),
                    "sport_type": m.get("sportType") or m.get("sport_type") or 0,
                    "timestamp": m.get("timestamp") or m.get("startTime")
                                 or m.get("kickOffTime"),
                })
        return matches
    return extract_matches_from_protobuf(content)


def extract_sfver_from_response(resp):
    """Extract sfver (32-char hex) dari response."""
    content = resp.content
    m = re.search(rb'[a-g][a-f0-9]{31}', content)
    if m:
        return m.group().decode()
    m = re.search(rb'[a-f0-9]{32}', content)
    if m:
        return m.group().decode()
    return None


def try_json_or_protobuf(content):
    try:
        text = content.decode('utf-8').strip()
        if text[0] in '{[':
            return ('json', json.loads(text))
    except Exception:
        pass
    return ('protobuf', content)


# ==================== FIX: PROCESS MATCH ====================

def process_match(match, fallback_md5):
    name = match["name"]
    match_id = match["id"]
    sport_type = match["sport_type"]
    timestamp = match.get("timestamp")
    short = name[:40]

    # === STEP A: sfver per-match (FIX: origin detail) ===
    detail_md5 = get_signing_key(match_id=match_id, sport_type=sport_type)
    if not detail_md5:
        detail_md5 = fallback_md5
    if not detail_md5:
        print(f"  [A] {short}: no sfver", flush=True)
        return None

    # === STEP B: match detail (FIX: origin detail) ===
    path = (f"/sfver{detail_md5}/api/match/detail"
            f"?matchId={match_id}&sportType={sport_type}"
            f"&language={LANGUAGE}&stream=true")
    resp = safe_get_multi(path, label=f"detail id={match_id}",
                          origin=ORIGIN_DETAIL)
    if resp is None:
        if detail_md5 != fallback_md5:
            path2 = (f"/sfver{fallback_md5}/api/match/detail"
                     f"?matchId={match_id}&sportType={sport_type}"
                     f"&language={LANGUAGE}&stream=true")
            resp = safe_get_multi(path2, label=f"detail fb id={match_id}",
                                  origin=ORIGIN_DETAIL)
        if resp is None:
            print(f"  [B] {short}: FAIL", flush=True)
            return None

    content = resp.content
    fmt, data = try_json_or_protobuf(content)

    # === STEP C: extract player URL + stream info ===
    player_url = None
    stream_id = None
    token = None
    logo_url = None

    if fmt == "protobuf" and isinstance(data, bytes):
        # Cari player URL (domain + /id/player.html)
        player_url = _find_player_url(data)
        stream_id, logo_url = _extract_stream_id(data, match_id)
        # FIX: Extract token dari response
        token = extract_token_from_response(resp)
    elif fmt == "json" and isinstance(data, dict):
        player_url = _find_in_dict(data, ["playerUrl", "player_url", "iframe"])
        stream_id = _find_in_dict(data, ["streamId", "stream_id"])
        token = extract_token_from_response(resp)

    if not player_url and not stream_id:
        print(f"  [C] {short}: no player/stream (len={len(content)})",
              flush=True)
        return None

    # === STEP D: FIX - Fetch player page jika ada ===
    final_url = None
    cdn_domain = ""

    if player_url:
        player_resp = fetch_player_page(player_url, match_id, sport_type)
        if player_resp:
            html = player_resp.text
            result = extract_cdn_and_stream_from_player(html)

            if result.get("m3u8_url"):
                final_url = result["m3u8_url"]
                p = urlparse(final_url)
                cdn_domain = f"{p.scheme}://{p.netloc}"
            elif result.get("token") and result.get("stream_path"):
                # Build dari parts
                if not token:
                    token = result["token"]
                cdn = result.get("cdn_domain", "")
                if cdn and token:
                    final_url = f"{cdn}/token-{token}{result['stream_path']}"
                    cdn_domain = cdn
        else:
            print(f"  [D] {short}: player page FAIL", flush=True)

    # Fallback: jika tidak dari player page, coba dari obfuscated URL
    if not final_url:
        obfuscated = extract_obfuscated_url(content)
        if obfuscated and token:
            final_url = build_m3u8_url(obfuscated, token)
            if final_url:
                p = urlparse(final_url)
                cdn_domain = f"{p.scheme}://{p.netloc}"

    if not final_url:
        print(f"  [D] {short}: no final_url "
              f"(player={bool(player_url)}, token={bool(token)})",
              flush=True)
        return None

    p = urlparse(final_url)
    if not cdn_domain:
        cdn_domain = f"{p.scheme}://{p.netloc}"

    return {
        "name": name,
        "url": final_url,
        "cdn_domain": cdn_domain,
        "sport_type": sport_type,
        "timestamp": timestamp,
        "logo": logo_url or "",
    }


def _find_player_url(data):
    """Cari URL player.html di protobuf data."""
    urls = re.findall(rb'https?://[\x21-\x7e]{10,300}', data)
    for url in urls:
        try:
            text = url.decode('ascii')
        except (UnicodeDecodeError, ValueError):
            continue
        if 'player.html' in text or '/id/player' in text:
            return text
    return None


def _extract_stream_id(data, match_id=None):
    """Extract stream_id dan logo dari protobuf."""
    fields = parse_message(data)
    if not fields:
        return None, None

    stream_id = None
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
                            stream_id = sv
                            break
                if stream_id:
                    break

    logo_url = _find_logo_in_raw(data)
    return stream_id, logo_url


def _find_logo_in_raw(data):
    if not isinstance(data, bytes):
        return None
    urls = re.findall(rb'https?://[\x21-\x7e]{10,200}', data)
    for url in urls:
        try:
            text = url.decode('ascii')
        except (UnicodeDecodeError, ValueError):
            continue
        lower = text.lower()
        if any(x in lower for x in ('.js', '.css', '.html', '.json')):
            continue
        if any(ext in lower for ext in ('.png', '.jpg', '.jpeg', '.webp', '.gif')):
            return text
        if 'logo' in lower or 'team' in lower or 'icon' in lower:
            return text
    return None


def _find_in_dict(d, keys, depth=0):
    if depth > 5:
        return None
    if isinstance(d, dict):
        for k in keys:
            if k in d:
                return d[k]
        for v in d.values():
            r = _find_in_dict(v, keys, depth + 1)
            if r is not None:
                return r
    elif isinstance(d, list):
        for item in d:
            r = _find_in_dict(item, keys, depth + 1)
            if r is not None:
                return r
    return None


# ==================== M3U ====================

def format_time_wib(ts_ms):
    if not ts_ms:
        return ""
    try:
        if ts_ms > 1_000_000_000_000:
            ts_ms = ts_ms // 1000
        dt = datetime.fromtimestamp(ts_ms, tz=WIB)
        return f"[{dt:%H:%M} WIB {dt:%d-%m-%Y}]"
    except Exception:
        return ""


def build_m3u(entries):
    entries.sort(key=lambda x: x.get("timestamp") or 0)
    lines = ["#EXTM3U"]
    for e in entries:
        g = SPORT_NAMES.get(e["sport_type"], f"Sport {e['sport_type']}")
        t = format_time_wib(e.get("timestamp"))
        title = f"{e['name']} {t}".strip()
        tid = re.sub(r'[^a-zA-Z0-9_]', '_', e["name"])
        cdn = e.get("cdn_domain", "")
        logo = e.get("logo", "")
        lines.append(
            f'#EXTINF:-1 tvg-id="{tid}" tvg-logo="{logo}" '
            f'group-title="{g}",{title}'
        )
        if cdn:
            lines.append(f'#EXTVLCOPT:http-origin={cdn}')
            lines.append(f'#EXTVLCOPT:http-referrer={cdn}/')
        lines.append(
            '#EXTVLCOPT:http-user-agent=Mozilla/5.0 (Linux; Android 10; K) '
            'AppleWebKit/537.36 (KHTML, like Gecko) '
            'Chrome/158.0.0.0 Mobile Safari/537.36'
        )
        lines.append(e["url"])
    return "\n".join(lines) + "\n"


# ==================== MAIN ====================

def main():
    t0 = time.time()

    print("Step 1: Signing key...", flush=True)
    md5 = get_signing_key(sport_type=SPORT_TYPE)
    if not md5:
        print("ERROR: no sfver", file=sys.stderr)
        sys.exit(1)
    print(f"  sfver={md5}", flush=True)

    print("Step 2: Live matches...", flush=True)
    matches = get_live_matches(md5)[:MAX_MATCHES]
    print(f"  {len(matches)} found", flush=True)

    if not matches:
        open("playlist.m3u", "w").write("#EXTM3U\n")
        sys.exit(0)

    for m in matches[:5]:
        print(f"    - {m['name'][:50]} (id={m['id']})", flush=True)

    print(f"Step 3: Streams ({MAX_WORKERS} thread, "
          f"delay {REQUEST_DELAY[0]}-{REQUEST_DELAY[1]}s)...",
          flush=True)
    entries = []
    completed = 0
    total = len(matches)

    with ThreadPoolExecutor(max_workers=MAX_WORKERS) as ex:
        futs = {ex.submit(process_match, m, md5): m for m in matches}
        for f in as_completed(futs):
            completed += 1
            m = futs[f]
            try:
                r = f.result()
                if r:
                    entries.append(r)
                    print(f"  [{completed}/{total}] "
                          f"{r['name'][:40]} OK", flush=True)
                else:
                    print(f"  [{completed}/{total}] "
                          f"{m['name'][:40]} FAIL", flush=True)
            except Exception as e:
                print(f"  [{completed}/{total}] "
                      f"{m['name'][:40]} ERR: {e}", flush=True)

    elapsed = time.time() - t0
    print(f"\n{len(entries)}/{total} streams in {elapsed:.1f}s",
          flush=True)

    m3u = build_m3u(entries)
    with open("playlist.m3u", "w") as f:
        f.write(m3u)
    print(m3u[:2000], flush=True)
    print(f"Saved: playlist.m3u", flush=True)


if __name__ == "__main__":
    main()   
