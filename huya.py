import requests
import re
import json
import base64
from urllib.parse import unquote
from datetime import datetime, timedelta, timezone
from concurrent.futures import ThreadPoolExecutor, as_completed
import urllib3

urllib3.disable_warnings()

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
}


def fetch(url):
    r = requests.get(url, headers=HEADERS, timeout=20, verify=False)
    r.raise_for_status()
    return r.text


def _decode_stream(encoded):
    try:
        raw = base64.b64decode(encoded).decode('utf-8')
        return unquote(raw)
    except:
        try:
            return base64.b64decode(encoded).decode('utf-8')
        except:
            return None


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
        home = obj.get("home_en", "")
        away = obj.get("away_en", "")
        league = obj.get("league_en", "")
        match_time = obj.get("match_time", "")
        stream_url = obj.get("stream_url", "")
        start_time = obj.get("startTime", 0)
        home_logo = obj.get("home_logo", "")
        league_logo = obj.get("league_logo", "")
        if not home or not away:
            continue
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
    seen = set()
    unique = []
    for m in matches:
        key = (m["name"], m["match_time"])
        if key not in seen:
            seen.add(key)
            unique.append(m)
    return unique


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


def parse_player_page(html):
    streams = []

    # 1. loadStream('base64', this)
    btn_pattern = r"loadStream\('([^']+)',\s*this\)"
    for encoded in re.findall(btn_pattern, html):
        decoded = _decode_stream(encoded)
        if decoded and decoded not in streams:
            streams.append(decoded)

    # 2. __secure_nav
    nav_pattern = r"window\.__secure_nav\['[^']+'\]\s*=\s*\"([^\"]+)\""
    for encoded in re.findall(nav_pattern, html):
        decoded = _decode_stream(encoded)
        if decoded and decoded not in streams:
            streams.append(decoded)

    # 3. ACE stream
    ace_pattern = r"window\.__ace_urls\['[^']+'\]\s*=\s*\"([^\"]+)\""
    for ace_url in re.findall(ace_pattern, html):
        if ace_url and ace_url not in streams:
            streams.append(ace_url)

    # 4. Fallback: var JS concat
    if not streams:
        var_pattern = r'var\s+(\w+)\s*=\s*"([^"]*)"'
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
                if resolved and re.search(r'\.(m3u8|flv|mpd)', resolved):
                    if resolved not in streams:
                        streams.append(resolved)

    # 5. Fallback: URL langsung
    if not streams:
        for pat in [
            r'https?://[^\s"\'<>]+\.m3u8[^\s"\'<>]*',
            r'https?://[^\s"\'<>]+\.flv[^\s"\'<>]*',
            r'https?://[^\s"\'<>]+\.mpd[^\s"\'<>]*',
        ]:
            for url in re.findall(pat, html):
                url = re.sub(r'\s+', '', url).rstrip('",)')
                if url and url not in streams:
                    streams.append(url)

    return streams


def resolve_stream(url):
    """Fetch URL p2p/iframe → extract m3u8/flv/mpd langsung."""
    try:
        r = requests.get(url, headers=HEADERS, timeout=15, verify=False,
                         allow_redirects=True)
        html = r.text

        # 1. URL langsung
        for pat in [
            r'https?://[^\s"\'<>]+\.m3u8[^\s"\'<>]*',
            r'https?://[^\s"\'<>]+\.flv[^\s"\'<>]*',
            r'https?://[^\s"\'<>]+\.mpd[^\s"\'<>]*',
        ]:
            for s in re.findall(pat, html):
                s = re.sub(r'\s+', '', s).rstrip('",)')
                if s:
                    return s

        # 2. Var JS concat
        var_pattern = r'var\s+(\w+)\s*=\s*"([^"]*)"'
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
                if resolved and re.search(r'\.(m3u8|flv|mpd)', resolved):
                    return resolved

        # 3. Base64 layer lagi
        b64_pattern = r'(?:loadStream|src|source)[^"]*"([A-Za-z0-9+/=]{20,})"'
        for encoded in re.findall(b64_pattern, html):
            decoded = _decode_stream(encoded)
            if decoded and re.search(r'\.(m3u8|flv|mpd)', decoded):
                return decoded

        # 4. Redirect
        if r.url and re.search(r'\.(m3u8|flv|mpd)', r.url):
            return r.url

    except:
        pass
    return None


def get_logo(category, home_logo, league_logo):
    if home_logo and home_logo != "$undefined":
        return home_logo
    if league_logo and league_logo != "$undefined":
        return league_logo
    for key, logo in CATEGORY_LOGOS.items():
        if key.lower() in category.lower():
            return logo
    return ""


def process_match(match):
    if not match["stream_url"]:
        return None
    try:
        detail_html = fetch(match["stream_url"])
    except Exception as ex:
        print(f"      ⚠ {match['name']}: {ex}")
        return None

    raw_streams = parse_player_page(detail_html)
    if not raw_streams:
        print(f"      ⚠ {match['name']}: No stream")
        return None

    # Resolve tiap URL → m3u8/flv asli
    resolved_streams = []
    for s in raw_streams:
        if re.search(r'\.(m3u8|flv|mpd)', s):
            resolved_streams.append(s)
        else:
            real = resolve_stream(s)
            if real:
                resolved_streams.append(real)
                print(f"      ✓ {s[:50]}... → {real[:60]}")
            else:
                resolved_streams.append(s)
                print(f"      ⚠ {s[:50]}... (unresolved)")

    if not resolved_streams:
        return None

    date_wib, wib_dt = get_wib_dt(match)
    logo = get_logo(match["category"], match["home_logo"], match["league_logo"])

    return {
        "name": match["name"],
        "category": match["category"],
        "date_wib": date_wib,
        "logo": logo,
        "streams": resolved_streams,
        "wib_dt": wib_dt,
    }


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


def main():
    print("1. Fetch halaman utama...")
    html = fetch(BASE_URL + "/")
    matches = extract_matches(html)
    print(f"2. Match ditemukan: {len(matches)}")
    if not matches:
        print("   ⚠ Tidak ada match!")
        return

    ua = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
          "AppleWebKit/537.36 (KHTML, like Gecko) "
          "Chrome/120.0.0.0 Safari/537.36")

    entries = []
    with ThreadPoolExecutor(max_workers=50) as pool:
        futures = {pool.submit(process_match, m): m for m in matches}
        for future in as_completed(futures):
            match = futures[future]
            try:
                result = future.result()
            except Exception as ex:
                print(f"   ⚠ {match['name']}: {ex}")
                continue
            if not result:
                continue
            for stream in result["streams"]:
                entries.append({
                    "name": result["name"],
                    "category": result["category"],
                    "date_wib": result["date_wib"],
                    "logo": result["logo"],
                    "stream_url": stream,
                    "user_agent": ua,
                    "referrer": SITE_DOMAIN,
                    "sort_key": result["wib_dt"],
                })

    entries.sort(key=lambda x: x["sort_key"])
    generate_m3u(entries)


if __name__ == "__main__":
    main()   
