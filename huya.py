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

# ─── Playwright singleton ───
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
                args=[
                    "--no-sandbox",
                    "--disable-dev-shm-usage",
                    "--disable-gpu",
                    "--disable-extensions",
                    "--disable-background-networking",
                    "--disable-sync",
                    "--disable-translate",
                    "--metrics-recording-only",
                    "--mute-audio",
                ]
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
    r = cffi_requests.get(url, headers=h, timeout=15, impersonate="chrome120")
    r.raise_for_status()
    return r.text


def fetch_main_page():
    browser = get_browser()
    context = browser.new_context(
        user_agent=HEADERS["User-Agent"],
        ignore_https_errors=True,
    )
    page = context.new_page()
    page.goto(BASE_URL + "/", wait_until="domcontentloaded", timeout=20000)
    page.wait_for_timeout(3000)
    html = page.content()
    context.close()
    return html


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

    # Pattern: object dengan status=1
    obj_pattern = (
        r'\{[^{}]*?"home_en"\s*:\s*"[^"]*"'
        r'[^{}]*?"status"\s*:\s*1[^{}]*?\}'
    )
    for m in re.finditer(obj_pattern, full_text):
        try:
            obj = json.loads(m.group(0))
        except:
            continue
        home = obj.get("home_en", "")
        away = obj.get("away_en", "")
        if not home or not away:
            continue
        league = obj.get("league_en", "")
        match_time = obj.get("match_time", "")
        stream_url = obj.get("stream_url", "")
        start_time = obj.get("startTime", 0)
        home_logo = obj.get("home_logo", "")
        league_logo = obj.get("league_logo", "")
        if home_logo == "$undefined":
            home_logo = ""
        if league_logo == "$undefined":
            league_logo = ""
        matches.append({
            "name": f"{home} vs {away}",
            "category": league,
            "match_time": match_time,
            "stream_url": stream_url,
            "startTime": start_time,
            "home_logo": home_logo,
            "league_logo": league_logo,
        })

    # Fallback: regex longgar kalau masih 0
    if not matches:
        for m in re.finditer(
            r'"home_en"\s*:\s*"([^"]+)"[^}]*?'
            r'"away_en"\s*:\s*"([^"]+)"[^}]*?'
            r'"league_en"\s*:\s*"([^"]*)"[^}]*?'
            r'"match_time"\s*:\s*"([^"]*)"[^}]*?'
            r'"stream_url"\s*:\s*"([^"]*)"[^}]*?'
            r'"startTime"\s*:\s*(\d+)',
            full_text
        ):
            home, away, league, mtime, surl, st = m.groups()
            if not home or not away:
                continue
            matches.append({
                "name": f"{home} vs {away}",
                "category": league,
                "match_time": mtime,
                "stream_url": surl,
                "startTime": int(st),
                "home_logo": "",
                "league_logo": "",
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

    for encoded in re.findall(r"loadStream\('([^']+)',\s*this\)", html):
        decoded = _decode_stream(encoded)
        if decoded and decoded not in streams:
            streams.append(decoded)

    for encoded in re.findall(
        r"window\.__secure_nav\['[^']+'\]\s*=\s*\"([^\"]+)\"", html
    ):
        decoded = _decode_stream(encoded)
        if decoded and decoded not in streams:
            streams.append(decoded)

    for ace_url in re.findall(
        r"window\.__ace_urls\['[^']+'\]\s*=\s*\"([^\"]+)\"", html
    ):
        if ace_url and ace_url not in streams:
            streams.append(ace_url)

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


# ─── Intercept: langsung keluar saat dapat stream ───
def resolve_stream(url):
    with _pw_lock:
        browser = get_browser()
        context = browser.new_context(
            user_agent=HEADERS["User-Agent"],
            ignore_https_errors=True,
        )
        page = context.new_page()
        captured = []
        done = threading.Event()

        def on_request(request):
            if done.is_set():
                return
            req_url = request.url
            if re.search(r'\.(m3u8|flv|mpd)', req_url):
                captured.append(req_url)
                done.set()

        page.on("request", on_request)

        try:
            page.goto(url, wait_until="domcontentloaded", timeout=8000)
            done.wait(timeout=5)
        except:
            pass
        finally:
            context.close()

        return captured[0] if captured else None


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


# ─── Phase 1: Fetch player page ───
def fetch_player_page(match):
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

    return {
        "name": match["name"],
        "category": match["category"],
        "match_time": match["match_time"],
        "startTime": match["startTime"],
        "home_logo": match["home_logo"],
        "league_logo": match["league_logo"],
        "raw_streams": raw_streams,
    }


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
    print(f"   HTML length: {len(html)} chars")
    print(f"   Contains __next_f: {'__next_f' in html}")
    print(f"   Contains home_en: {'home_en' in html}")

    matches = extract_matches(html)
    print(f"2. Match LIVE: {len(matches)}")
    if not matches:
        if 'home_en' in html:
            idx = html.find('home_en')
            print(f"   DEBUG: ...{html[idx-20:idx+100]}...")
        close_browser()
        return

    ua = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
          "AppleWebKit/537.36 (KHTML, like Gecko) "
          "Chrome/120.0.0.0 Safari/537.36")

    # Phase 1: Parallel fetch
    print(f"\n   Phase 1: Fetch {len(matches)} player pages (7 threads)...")
    entries = []
    with ThreadPoolExecutor(max_workers=7) as pool:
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

    print(f"   Got {len(entries)} matches.")

    # Phase 2: Intercept streams (sequential)
    total = sum(len(e["raw_streams"]) for e in entries)
    print(f"\n   Phase 2: Intercept {total} streams...")
    count = 0

    for e in entries:
        resolved = []
        for s in e["raw_streams"]:
            count += 1
            if s.startswith("acestream://") or "youtube.com" in s or "youtu.be" in s:
                resolved.append(s)
                print(f"   [{count}/{total}] ✓ {s[:50]}")
            elif re.search(r'\.(m3u8|flv|mpd)', s):
                resolved.append(s)
                print(f"   [{count}/{total}] ✓ {s[:55]}")
            else:
                real = resolve_stream(s)
                if real:
                    resolved.append(real)
                    print(f"   [{count}/{total}] ✓ {s[:35]} → {real[:50]}")
                else:
                    print(f"   [{count}/{total}] ✗ {s[:40]} (no stream)")
        e["resolved_streams"] = resolved

    # Build M3U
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
