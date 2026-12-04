import json
import re
import sys
import time
import base64
import random
from datetime import datetime, timezone, timedelta
from urllib.parse import urlparse, urlunparse, quote
from concurrent.futures import ThreadPoolExecutor, as_completed

from curl_cffi import requests

# ==================== CONFIG ====================

DATA_URLS = [
    "https://apis-data-defra10.tcpwe138stya.ru",
]

MAX_MATCHES = 60
TIMEOUT = 20
SPORT_TYPE = 0
LANGUAGE = 34
SITE_TYPE = 2001
CONTINENT = "AS"
COUNTRY = "ID"
DIGIT = "trd"
MAX_WORKERS = 10

REQUEST_DELAY = (5.0, 5.0)
MAX_RETRIES = 1
RETRY_BACKOFF = 2

USE_PROXY = True
PROXY = "http://svr00000:bhns0000@198.23.243.226:6361"

HARDCODED_TOKEN = (
    "J0QvkuWTL6OGv20qy_Y5nW2AlJvUhiHjbSb-xvQfEzX37rSeHUFT"
    "ApQurwtKWE8GRXza3zVnmvlydJVJVUYX7Y8mT0y0MIU.b"
)

LOGO_BASE = "https://logos1.tcpwe138stya.ru/aelogo"

HEADERS = {
    "user-agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                  "AppleWebKit/537.36 (KHTML, like Gecko) "
                  "Chrome/120.0.0.0 Safari/537.36",
    "accept": "application/json, text/plain, */*",
    "accept-language": "id-ID,id;q=0.6,en-US;q=0.9",
    "origin": "https://www.fctv33go.quest",
    "referer": "https://www.fctv33go.quest/",
    "sec-ch-ua": '"Not_A Brand";v="8", "Chromium";v="120", '
                 '"Google Chrome";v="120"',
    "sec-ch-ua-mobile": "?0",
    "sec-ch-ua-platform": '"Windows"',
    "sec-fetch-dest": "empty",
    "sec-fetch-mode": "cors",
    "sec-fetch-site": "cross-site",
}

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
session.headers.update(HEADERS)
if USE_PROXY:
    session.proxies = {"http": PROXY, "https": PROXY}


# ==================== SAFE GET ====================

def safe_get(url, label=""):
    for attempt in range(MAX_RETRIES):
        delay = random.uniform(*REQUEST_DELAY)
        if attempt > 0:
            delay += RETRY_BACKOFF * attempt
        time.sleep(delay)
        try:
            resp = session.get(url, timeout=TIMEOUT)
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


def safe_get_multi(path, label=""):
    for base in DATA_URLS:
        url = f"{base}{path}"
        short_host = base.split("//")[1].split(".")[0]
        resp = safe_get(url, label=f"{label} [{short_host}]")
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
            matches.append({"name": name, "id": mid,
                            "sport_type": stype or SPORT_TYPE,
                            "timestamp": ts})
    return matches


# ==================== STREAM ID + LOGO ====================

def extract_stream_id_and_logos(data, match_id=None, sport_type=None):
    if not isinstance(data, bytes):
        return None, None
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

    logo_url = _find_logo_in_raw(data, sport_type=sport_type)

    if not stream_id:
        for fnum, wtype, val in fields:
            if wtype == 2 and 5 < len(val) < 2000:
                sub = parse_message(val)
                if sub:
                    for sf, sw, sv in sub:
                        if sw == 0 and sf == 1:
                            if sv != match_id and 100 < sv < 999999999:
                                if len(sub) >= 3:
                                    stream_id = sv
                                    break
                    if stream_id:
                        break
    return stream_id, logo_url


def _find_logo_in_raw(data, sport_type=None):
    if not isinstance(data, bytes):
        return None
    if sport_type is not None:
        sport_name = SPORT_NAMES.get(sport_type, "football").lower()
        team_ids = re.findall(rb'[a-f0-9]{32}', data)
        if team_ids:
            tid = team_ids[0].decode('ascii')
            return f"{LOGO_BASE}/{sport_name}/team/{tid}.png!w80"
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
        if '/img/' in lower or '/logo/' in lower or '/static/' in lower:
            return text
    return None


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


def build_tokenized_url(obfuscated_url, rb_session):
    decoded = rot47_decode(obfuscated_url)
    idx = decoded.find("http")
    if idx == -1:
        return None
    decoded = decoded[idx:]
    m3u8_idx = decoded.find('.m3u8')
    if m3u8_idx != -1:
        decoded = decoded[:m3u8_idx + 5]
    parsed = urlparse(decoded)
    encoded_path = quote(parsed.path, safe='/')
    token_segment = f"token-{HARDCODED_TOKEN}"
    new_path = f"/{token_segment}{encoded_path}"
    return urlunparse(parsed._replace(path=new_path))


# ==================== DECODE ====================

def decode_api_response(resp) -> bytes:
    return resp.content


def try_json_or_protobuf(content):
    try:
        text = content.decode('utf-8').strip()
        if text[0] in '{[':
            return ('json', json.loads(text))
    except Exception:
        pass
    return ('protobuf', content)


def extract_sfver_from_response(resp):
    content = decode_api_response(resp)
    m = re.search(rb'[a-g][a-f0-9]{32}', content)
    if m:
        return m.group().decode()
    m = re.search(rb'[a-f0-9]{32}', content)
    if m:
        return m.group().decode()
    return None


# ==================== API ====================

def get_signing_key(match_id=None, sport_type=None):
    if match_id:
        resp = safe_get_multi(
            f"/api/common/bs/match?matchId={match_id}"
            f"&sportType={sport_type}",
            label=f"bs/match id={match_id}")
        if resp:
            key = extract_sfver_from_response(resp)
            if key:
                return key

        resp = safe_get_multi(
            f"/api/common/bs?code=102&code=103&code=104&code=105"
            f"&matchId={match_id}&sportType={sport_type}&stream=true",
            label=f"bs?code=102 id={match_id}")
        if resp:
            key = extract_sfver_from_response(resp)
            if key:
                return key

        resp = safe_get_multi(
            f"/api/common/bs/home?sportType={sport_type}&stream=true",
            label=f"bs/home stream=true id={match_id}")
        if resp:
            key = extract_sfver_from_response(resp)
            if key:
                return key

        return None
    else:
        resp = safe_get_multi(
            f"/api/common/bs?code=100"
            f"&sportType={sport_type or 0}&stream=true",
            label="bs?code=100")
        if resp:
            key = extract_sfver_from_response(resp)
            if key:
                return key

        resp = safe_get_multi(
            f"/api/common/bs/home?sportType={sport_type or 0}",
            label="bs/home")
        if resp:
            key = extract_sfver_from_response(resp)
            if key:
                return key

        return None


def get_live_matches(md5):
    path = (f"/sfverg00a4b5b34ef087a82c4d52c692ac81491/api/match/live"
            f"?sportType={SPORT_TYPE}&language={LANGUAGE}&stream=true")
    resp = safe_get_multi(path, label="match/live")
    if resp is None:
        return []
    content = decode_api_response(resp)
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


def process_match(match, fallback_md5):
    name = match["name"]
    match_id = match["id"]
    sport_type = match["sport_type"]
    timestamp = match.get("timestamp")
    short = name[:40]

    detail_md5 = get_signing_key(match_id=match_id, sport_type=sport_type)
    if not detail_md5:
        detail_md5 = fallback_md5
    if not detail_md5:
        print(f"  [A] {short}: no sfver", flush=True)
        return None

    path = (f"/sfverg00a4b5b34ef087a82c4d52c692ac81491/api/match/detail"
            f"?matchId={match_id}&sportType={sport_type}"
            f"&language={LANGUAGE}&stream=true")
    resp = safe_get_multi(path, label=f"detail id={match_id}")
    if resp is None:
        if detail_md5 != fallback_md5:
            path2 = (f"/sfverg00a4b5b34ef087a82c4d52c692ac81491/api/match/detail"
                     f"?matchId={match_id}&sportType={sport_type}"
                     f"&language={LANGUAGE}&stream=true")
            resp = safe_get_multi(path2, label=f"detail id={match_id} fb")
        if resp is None:
            print(f"  [B] {short}: FAIL", flush=True)
            return None

    content = decode_api_response(resp)
    fmt, data = try_json_or_protobuf(content)

    stream_id = None
    logo_url = None
    if fmt == "protobuf" and isinstance(data, bytes):
        stream_id, logo_url = extract_stream_id_and_logos(
            data, match_id=match_id, sport_type=sport_type)
    elif fmt == "json" and isinstance(data, dict):
        def _find(d, keys, depth=0):
            if depth > 5:
                return None
            if isinstance(d, dict):
                for k in keys:
                    if k in d:
                        return d[k]
                for v in d.values():
                    r = _find(v, keys, depth + 1)
                    if r is not None:
                        return r
            elif isinstance(d, list):
                for item in d:
                    r = _find(item, keys, depth + 1)
                    if r is not None:
                        return r
            return None
        stream_id = _find(data, ["streamId", "stream_id"])
        logo_url = _find(data, ["logo", "logoUrl", "teamLogo", "homeLogo"])

    if not stream_id:
        print(f"  [C] {short}: no stream_id (len={len(content)})",
              flush=True)
        return None

    s_path = (f"/api/stream/detail?streamId={stream_id}"
              f"&siteType={SITE_TYPE}&continent={CONTINENT}"
              f"&country={COUNTRY}&digit={DIGIT}"
              f"&matchId={match_id}&sportType={sport_type}")
    s_resp = safe_get_multi(s_path, label=f"stream/detail id={stream_id}")
    if s_resp is None:
        print(f"  [D] {short}: FAIL", flush=True)
        return None

    s_content = decode_api_response(s_resp)
    rb_session = s_resp.headers.get("rb-session", "")
    if not rb_session:
        print(f"  [D] {short}: no rb-session", flush=True)
        return None

    s_fmt, s_data = try_json_or_protobuf(s_content)
    obfuscated = None
    if isinstance(s_data, bytes):
        obfuscated = extract_obfuscated_url(s_data)
    elif isinstance(s_data, dict):
        for key in ("url", "streamUrl", "playUrl", "hlsUrl", "src",
                    "link", "obfuscatedUrl", "encodedUrl", "f4"):
            if key in s_data and isinstance(s_data[key], str):
                obfuscated = s_data[key]
                break
        if not obfuscated:
            obfuscated = extract_obfuscated_url(s_data)

    if not obfuscated:
        print(f"  [E] {short}: no obf (fmt={s_fmt} "
              f"len={len(s_content)})", flush=True)
        return None

    final_url = build_tokenized_url(obfuscated, rb_session)
    if not final_url:
        print(f"  [F] {short}: build_url=None", flush=True)
        return None

    p = urlparse(final_url)
    cdn_domain = f"{p.scheme}://{p.netloc}"

    return {
        "name": name,
        "url": final_url,
        "cdn_domain": cdn_domain,
        "sport_type": sport_type,
        "timestamp": timestamp,
        "logo": logo_url or "",
    }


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
        lines.append(
            '#EXTVLCOPT:http-user-agent=Mozilla/5.0 (Linux; Android 10; K) '
            'AppleWebKit/537.36 (KHTML, like Gecko) '
            'Chrome/158.0.0.0 Mobile Safari/537.36'
        )
        lines.append(
            '#EXTVLCOPT:http-origin=https://morgan01bp.l3qeezeachv2i683fast.cfd')
        lines.append(
            '#EXTVLCOPT:http-referrer=https://morgan01bp.l3qeezeachv2i683fast.cfd/')
        lines.append(e["url"])
    return "\n".join(lines) + "\n"


# ==================== MAIN ====================

def main():
    global SPORT_TYPE
    t0 = time.time()
    all_entries = []
    pending = []

    for sport_type in [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10,
                       11, 12, 13, 14, 15, 16, 17, 18, 19]:
        SPORT_TYPE = sport_type
        print(f"\n{'='*50}", flush=True)
        print(f"=== sportType={sport_type} ===", flush=True)
        print(f"{'='*50}", flush=True)

        print("Step 1: Signing key...", flush=True)
        md5 = get_signing_key(sport_type=sport_type)
        if not md5:
            print("  no sfver, skip", flush=True)
            continue
        print(f"  {md5}", flush=True)

        # --- Retry pending dari sport_type sebelumnya ---
        if pending:
            print(f"  [RETRY] {len(pending)} match...", flush=True)
            still_failed = []
            with ThreadPoolExecutor(max_workers=MAX_WORKERS) as ex:
                futs = {ex.submit(process_match, m, md5): m
                        for m in pending}
                for f in as_completed(futs):
                    m = futs[f]
                    try:
                        r = f.result()
                        if r:
                            all_entries.append(r)
                            print(f"  [RETRY] {r['name'][:40]} OK",
                                  flush=True)
                        else:
                            still_failed.append(m)
                            print(f"  [RETRY] {m['name'][:40]} FAIL",
                                  flush=True)
                    except Exception as e:
                        still_failed.append(m)
                        print(f"  [RETRY] {m['name'][:40]} ERR: {e}",
                              flush=True)
            pending = still_failed

        # --- Fetch matches baru ---
        print("Step 2: Live matches...", flush=True)
        matches = get_live_matches(md5)[:MAX_MATCHES]
        print(f"  {len(matches)} found", flush=True)

        if not matches and not pending:
            continue

        for m in matches[:5]:
            print(f"    - {m['name'][:50]} (id={m['id']})", flush=True)

        if matches:
            print(f"Step 3: Streams ({MAX_WORKERS} thread, "
                  f"delay {REQUEST_DELAY[0]}-{REQUEST_DELAY[1]}s)...",
                  flush=True)
            entries = []
            completed = 0
            total = len(matches)

            with ThreadPoolExecutor(max_workers=MAX_WORKERS) as ex:
                futs = {ex.submit(process_match, m, md5): m
                        for m in matches}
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
                            pending.append(m)
                            print(f"  [{completed}/{total}] "
                                  f"{m['name'][:40]} FAIL", flush=True)
                    except Exception as e:
                        pending.append(m)
                        print(f"  [{completed}/{total}] "
                              f"{m['name'][:40]} ERR: {e}", flush=True)

            all_entries.extend(entries)

    # --- Final retry: sisa pending coba sportType=0 ---
    if pending:
        print(f"\n{'='*50}", flush=True)
        print(f"[FINAL] {len(pending)} match, sportType=0", flush=True)
        print(f"{'='*50}", flush=True)
        SPORT_TYPE = 0
        md5 = get_signing_key(sport_type=0)
        if md5:
            with ThreadPoolExecutor(max_workers=MAX_WORKERS) as ex:
                futs = {ex.submit(process_match, m, md5): m
                        for m in pending}
                for f in as_completed(futs):
                    m = futs[f]
                    try:
                        r = f.result()
                        if r:
                            all_entries.append(r)
                            print(f"  [FINAL] {r['name'][:40]} OK",
                                  flush=True)
                        else:
                            print(f"  [FINAL] {m['name'][:40]} FAIL",
                                  flush=True)
                    except Exception as e:
                        print(f"  [FINAL] {m['name'][:40]} ERR: {e}",
                              flush=True)

    elapsed = time.time() - t0
    print(f"\n{'='*50}", flush=True)
    print(f"Total: {len(all_entries)} streams in {elapsed:.1f}s",
          flush=True)

    m3u = build_m3u(all_entries)
    open("a/fctv.gif", "w").write(m3u)
    print(m3u[:2000], flush=True)
    print(f"Saved: a/fctv.gif", flush=True)


if __name__ == "__main__":
    main()   
