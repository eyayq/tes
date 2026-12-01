import re
import json
import base64
import threading
from urllib.parse import unquote, urlparse
from datetime import datetime, timedelta, timezone
from concurrent.futures import ThreadPoolExecutor, as_completed

from curl_cffi import requests as cffi_requests
from playwright.sync_api import sync_playwright

BASE_URL = "https://fawanewss.co.uk"
SITE_DOMAIN = "https://fawanewss.co.uk"
HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                  "AppleWebKit/537.36 (KHTML, like Gecko) "
                  "Chrome/120.0.0.0 Safari/537.36",
    "Accept": "text/html,application/xhtml+xml",
    "Referer": SITE_DOMAIN,
}
WIB = timezone(timedelta(hours=7))
UTC = timezone.utc

CATEGORY_LOGOS = {
    "Premiership": "https://commons.wikimedia.org/wiki/Special:FilePath/Soccer_ball.svg?width=200",
    "Championship": "https://commons.wikimedia.org/wiki/Special:FilePath/Soccer_ball.svg?width=200",
    "League": "https://commons.wikimedia.org/wiki/Special:FilePath/Soccer_ball.svg?width=200",
    "URC": "https://commons.wikimedia.org/wiki/Special:FilePath/Rugby_ball.svg?width=200",
    "England": "https://commons.wikimedia.org/wiki/Special:FilePath/Soccer_ball.svg?width=200",
    "Scotland": "https://commons.wikimedia.org/wiki/Special:FilePath/Soccer_ball.svg?width=200",
    "Spain": "https://commons.wikimedia.org/wiki/Special:FilePath/Soccer_ball.svg?width=200",
    "Italy": "https://commons.wikimedia.org/wiki/Special:FilePath/Soccer_ball.svg?width=200",
    "Germany": "https://commons.wikimedia.org/wiki/Special:FilePath/Soccer_ball.svg?width=200",
    "France": "https://commons.wikimedia.org/wiki/Special:FilePath/Soccer_ball.svg?width=200",
    "NBA": "https://commons.wikimedia.org/wiki/Special:FilePath/Basketball_logo.png?width=200",
    "NFL": "https://commons.wikimedia.org/wiki/Special:FilePath/NFL_50th_anniversary_logo.png?width=200",
    "NHL": "https://commons.wikimedia.org/wiki/Special:FilePath/Logo_LNH_2025.png?width=200",
    "MLB": "https://commons.wikimedia.org/wiki/Special:FilePath/Major_League_Baseball_logo.svg?width=200",
    "F1": "https://commons.wikimedia.org/wiki/Special:FilePath/New_era_F1_logo.png?width=200",
    "MotoGP": "https://commons.wikimedia.org/wiki/Special:FilePath/Motogp_logo.svg?width=200",
    "Cricket": "https://commons.wikimedia.org/wiki/Special:FilePath/Cricket_ball.svg?width=200",
    "Tennis": "https://commons.wikimedia.org/wiki/Special:FilePath/Tennis_ball.svg?width=200",
    "Snooker": "https://commons.wikimedia.org/wiki/Special:FilePath/Pool-8-ball.svg?width=200",
    "Horse": "https://commons.wikimedia.org/wiki/Special:FilePath/Horse_head.svg?width=200",
    "UFC": "https://commons.wikimedia.org/wiki/Special:FilePath/UFC_Logo.png?width=200",
    "Boxing": "https://commons.wikimedia.org/wiki/Special:FilePath/Boxing_gloves.svg?width=200",
    "Champions": "https://commons.wikimedia.org/wiki/Special:FilePath/Soccer_ball.svg?width=200",
    "Cup": "https://commons.wikimedia.org/wiki/Special:FilePath/Soccer_ball.svg?width=200",
    "World Cup": "https://commons.wikimedia.org/wiki/Special:FilePath/Soccer_ball.svg?width=200",
    "Volleyball": "https://commons.wikimedia.org/wiki/Special:FilePath/Volleyball.svg?width=200",
    "Handball": "https://commons.wikimedia.org/wiki/Special:FilePath/Handball.svg?width=200",
    "Hockey": "https://commons.wikimedia.org/wiki/Special:FilePath/Field_hockey.svg?width=200",
}

# ─── Playwright (singleton, thread-safe via lock) ───
_pw_instance = None
_browser = None
_pw_lock = threading.Lock()


def get_browser():
    global _pw_instance, _browser
    with _pw_lock:
        if _browser is None:
            _pw_instance = sync_playwright().start()
            _browser = _pw_instance.chromium.launch(
                headless=True,
                args=["--no-sandbox", "--disable-dev-shm-usage"]
            )
        return _browser


def close_browser():
    global _pw_instance, _browser
    with _pw_lock:
        if _browser:
            _browser.close()
            _pw_instance.stop()
            _browser = None
            _pw_instance = None


# ─── Fetch ───
def fetch(url, referer=None):
    h = {**HEADERS}
    if referer:
        h["Referer"] = referer
    r = cffi_requests.get(url, headers=h, timeout=20, impersonate="chrome120")
    r.raise_for_status()
    return r.text


def fetch_main_page():
    browser = get_browser()
    context = browser.new_context(
        user_agent=HEADERS["User-Agent"],
        ignore_https_errors=True,
    )
    page = context.new_page()
    page.goto(BASE_URL + "/", wait_until="networkidle", timeout=30000)
    page.wait_for_timeout(5000)
    html = page.content()
    context.close()
    return html


def fetch_playwright(url, timeout=15000):
    """Fetch URL dengan Playwright (sequential, thread-safe)."""
    with _pw_lock:
        browser = get_browser()
        context = browser.new_context(
            user_agent=HEADERS["User-Agent"],
            ignore_https_errors=True,
        )
        page = context.new_page()
        try:
            page.goto(url, wait_until="networkidle", timeout=timeout)
            page.wait_for_timeout(3000)
            html = page.content()
            context.close()
            return html
        except:
            context.close()
            return None


# ─── Decode ───
def _decode_stream(encoded):
    try:
        raw = base64.b64decode(encoded).decode('utf-8')
        return unquote(raw)
    except:
        try:
            return base64.b64decode(encoded).decode('utf-8')
        except:
            return None


# ─── Extract matches (HANYA LIVE) ───
def extract_matches(html):
    matches = []
    pattern = r'self\.__next_f\.push\(\[1,"(.*?)"\]\)'
    chunks = re.findall(pattern, html, re.DOTALL)
    full_text = ""
    for chunk in chunks:
        full_text += chunk.replace('\\"', '"').replace("\\\\", "\\")

    obj_pattern = r'\{[^{}]*"home_en"[^{}]*\}'
    for m in re.finditer(obj_pattern, full_text):
        try:
            obj = json.loads(m.group(0))
        except:
            continue
        if obj.get("status") != 1:
            continue
        home = obj.get("home_en", "")
        away = obj.get("away_en", "")
        league = obj.get("league_en", "")
        match_time = obj.get("match_time", "")
        stream_url = obj.get("stream_url", "")
        start_time = obj.get("startTime", 0)
        home_logo = obj.get("home_logo", "")
        away_logo = obj.get("away_logo", "")
        league_logo = obj.get("league_logo", "")
        if not home or not away:
            continue
        if home_logo == "$undefined":
            home_logo = ""
        if away_logo == "$undefined":
            away_logo = ""
        if league_logo == "$undefined":
            league_logo = ""
        matches.append({
            "name": f"{home} vs {away}",
            "category": league,
            "match_time": match_time,
            "stream_url": stream_url,
            "startTime": start_time,
            "home_logo": home_logo,
            "away_logo": away_logo,
            "league_logo": league_logo,
        })
    seen = set()
    unique = []
    for m in matches:
        key = (m["name"], m["match_time"])
        if key not in seen:
            seen.add(key)
            unique.append(m)
    return unique


# ─── Waktu ───
def get_wib_dt(match):
    st = match.get("startTime", 0)
    if st:
        dt_utc = datetime.fromtimestamp(st / 1000, tz=UTC)
        dt_wib = dt_utc.astimezone(WIB)
        return dt_wib.strftime("%d/%m/%Y %H:%M"), dt_wib
    try:
        h, m = map(int, match["match_time"].split(":"))
        now = datetime.now(tz=UTC).replace(hour=h, minute=m, second=0, microsecond=0)
        dt_wib = now.astimezone(WIB)
        return dt_wib.strftime("%d/%m/%Y %H:%M"), dt_wib
    except:
        return match["match_time"], datetime.now(tz=WIB)


# ─── Parse player page ───
def parse_player_page(html):
    streams = []

    # Ch 1, Ch 2, Ch 3... dari loadStream
    for encoded in re.findall(r"loadStream\('([^']+)',\s*this\)", html):
        decoded = _decode_stream(encoded)
        if decoded and decoded not in streams:
            streams.append(decoded)

    # Redirect Stream 1, 2, 3... dari __secure_nav
    for encoded in re.findall(r"window\.__secure_nav\['[^']+'\]\s*=\s*\"([^\"]+)\"", html):
        decoded = _decode_stream(encoded)
        if decoded and decoded not in streams:
            streams.append(decoded)

    # ACE stream
    for ace_url in re.findall(r"window\.__ace_urls\['[^']+'\]\s*=\s*\"([^\"]+)\"", html):
        if ace_url and ace_url not in streams:
            streams.append(ace_url)

    # Fallback: var JS concat
    if not streams:
        var_pattern = r'var\s+(\w+)\s*=\s*["\']([^"\']+)["\']'
        variables = {}
        for m in re.finditer(var_pattern, html):
            variables[m.group(1)] = m.group(2)
        arr_match = re.search(r'var\s+\w+\s*=\s*\[(.*?)\]', html, re.DOTALL)
        if arr_match:
            for expr in arr_match.group(1).split(','):
                expr = expr.strip()
                if not expr:
                    continue
                resolved = re.sub(
                    r'\b(\w+)\b',
                    lambda m: variables.get(m.group(1), m.group(1)),
                    expr
                )
                resolved = resolved.replace('+', '').replace(' ', '')
                if re.search(r'\.(m3u8|flv|mpd)', resolved):
                    if resolved not in streams:
                        streams.append(resolved)

    # Fallback: URL langsung
    if not streams:
        for pat in [
            r'https?://[^\s"\'<>\\]+?\.(?:m3u8|flv|mpd)[^\s"\'<>\\]*',
        ]:
            for url in re.findall(pat, html):
                url = url.replace('\\/', '/').replace('\\u002F', '/')
                url = re.sub(r'\s+', '', url).rstrip('",)')
                if url and len(url) > 10 and url not in streams:
                    streams.append(url)

    return streams


# ─── Extract m3u8/flv/mpd dari HTML ───
def _extract_from_html(html):
    # 1. URL langsung
    all_urls = re.findall(
        r'https?://[^\s"\'<>\\]+?\.(?:m3u8|flv|mpd)[^\s"\'<>\\]*', html
    )
    for s in all_urls:
        s = s.replace('\\/', '/').replace('\\u002F', '/').replace('\\u0026', '&')
        s = re.sub(r'\s+', '', s).rstrip('",)')
        if s and len(s) > 10:
            return s

    # 2. Var JS concat
    var_pattern = r'var\s+(\w+)\s*=\s*["\']([^"\']+)["\']'
    variables = {}
    for m in re.finditer(var_pattern, html):
        variables[m.group(1)] = m.group(2)
    arr_match = re.search(r'var\s+\w+\s*=\s*\[(.*?)\]', html, re.DOTALL)
    if arr_match:
        for expr in arr_match.group(1).split(','):
            expr = expr.strip()
            if not expr:
                continue
            resolved = re.sub(
                r'\b(\w+)\b',
                lambda m: variables.get(m.group(1), m.group(1)),
                expr
            )
            resolved = resolved.replace('+', '').replace(' ', '')
            if re.search(r'\.(m3u8|flv|mpd)', resolved):
                return resolved

    # 3. Base64
    for encoded in re.findall(r'["\']([A-Za-z0-9+/=]{30,})["\']', html):
        decoded = _decode_stream(encoded)
        if decoded and re.search(r'\.(m3u8|flv|mpd)', decoded):
            return decoded

    # 4. src="..." di video/iframe
    src_match = re.search(r'(?:src|source)\s*=\s*["\'](https?://[^"\']+?\.(?:m3u8|flv|mpd))["\']', html)
    if src_match:
        return src_match.group(1)

    return None


# ─── Resolve stream (curl_cffi → Playwright) ───
def resolve_stream(url):
    parsed = urlparse(url)
    referer = f"{parsed.scheme}://{parsed.netloc}/"

    # Step 1: curl_cffi (fast)
    try:
        html = fetch(url, referer=referer)
        stream = _extract_from_html(html)
        if stream:
            return stream
    except:
        pass

    # Step 2: Playwright (render JS)
    try:
        html = fetch_playwright(url)
        if html:
            stream = _extract_from_html(html)
            if stream:
                return stream
    except:
        pass

    return None


# ─── Filter ───
def is_playable(url):
    if not url:
        return False
    if url.startswith("acestream://"):
        return False
    if "youtube.com" in url or "youtu.be" in url:
        return False
    return True


# ─── Logo ───
def get_logo(category, home_logo, league_logo):
    if home_logo and home_logo != "$undefined":
        return home_logo
    if league_logo and league_logo != "$undefined":
        return league_logo
    for key, logo in CATEGORY_LOGOS.items():
        if key.lower() in category.lower():
            return logo
    return ""


# ─── Phase 1: Fetch player pages (parallel) ───
def fetch_player_page(match):
    """Fetch player page & extract raw stream URLs (parallel-safe)."""
    if not match["stream_url"]:
        return None
    try:
        detail_html = fetch(match["stream_url"])
    except Exception as ex:
        print(f"      ⚠ {match['name']}: {ex}")
        return None

    raw_streams = parse_player_page(detail_html)
    if not raw_streams:
        return None

    # Filter yang nggak playable
    playable = [s for s in raw_streams if is_playable(s)]
    if not playable:
        return None

    return {
        "name": match["name"],
        "category": match["category"],
        "match_time": match["match_time"],
        "startTime": match["startTime"],
        "home_logo": match["home_logo"],
        "league_logo": match["league_logo"],
        "raw_streams": playable,
    }


# ─── Phase 2: Resolve URLs (sequential, Playwright-safe) ───
def resolve_all(entries):
    """Resolve semua raw stream URLs → m3u8/flv (sequential)."""
    print(f"\n3. Resolve stream URLs...")
    total = sum(len(e["raw_streams"]) for e in entries)
    count = 0

    for e in entries:
        resolved = []
        for s in e["raw_streams"]:
            count += 1
            if re.search(r'\.(m3u8|flv|mpd)', s):
                resolved.append(s)
            else:
                real = resolve_stream(s)
                if real:
                    resolved.append(real)
                    print(f"   [{count}/{total}] ✓ {s[:45]} → {real[:55]}")
                else:
                    resolved.append(s)
                    print(f"   [{count}/{total}] ⚠ {s[:45]} (unresolved)")
        e["resolved_streams"] = resolved

    return entries


# ─── Generate M3U ───
def generate_m3u(entries, filename="playlist.m3u"):
    lines = ["#EXTM3U"]
    for e in entries:
        title = f'{e["name"]} - {e["date_wib"]}'
        inf = (
            f'#EXTINF:-1 '
            f'tvg-logo="{e["logo"]}" '
            f'group-title="{e["category"]}" '
            f'tvg-name="{e["name"]}",{title}'
        )
        lines.append(inf)
        lines.append(f'#EXTVLCOPT:http-user-agent={e["user_agent"]}')
        lines.append(f'#EXTVLCOPT:http-referrer={e["referrer"]}')
        lines.append(e["stream_url"])
        lines.append("")
    with open(filename, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
    print(f"\n✅ {filename} → {len(entries)} stream")


# ─── Main ───
def main():
    print("1. Fetch halaman utama (Playwright)...")
    html = fetch_main_page()
    matches = extract_matches(html)
    print(f"2. Match LIVE: {len(matches)}")
    if not matches:
        print("   ⚠ Tidak ada match live!")
        close_browser()
        return

    ua = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
          "AppleWebKit/537.36 (KHTML, like Gecko) "
          "Chrome/120.0.0.0 Safari/537.36")

    # Phase 1: Parallel fetch player pages
    print(f"\n   Fetching {len(matches)} player pages (7 threads)...")
    entries = []
    with ThreadPoolExecutor(max_workers=20) as pool:
        futures = {pool.submit(fetch_player_page, m): m for m in matches}
        for future in as_completed(futures):
            try:
                result = future.result()
            except Exception as ex:
                match = futures[future]
                print(f"   ⚠ {match['name']}: {ex}")
                continue
            if not result:
                continue
            entries.append(result)

    print(f"   Got {len(entries)} matches with streams.")

    # Phase 2: Sequential resolve (Playwright-safe)
    entries = resolve_all(entries)

    # Build final entries
    final_entries = []
    for e in entries:
        date_wib, wib_dt = get_wib_dt(e)
        logo = get_logo(e["category"], e["home_logo"], e["league_logo"])
        for stream in e["resolved_streams"]:
            final_entries.append({
                "name": e["name"],
                "category": e["category"],
                "date_wib": date_wib,
                "logo": logo,
                "stream_url": stream,
                "user_agent": ua,
                "referrer": SITE_DOMAIN,
                "sort_key": wib_dt,
            })

    close_browser()
    final_entries.sort(key=lambda x: x["sort_key"])
    generate_m3u(final_entries)


if __name__ == "__main__":
    main()   
