import requests
import re
import json
from datetime import datetime, timedelta, timezone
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


def extract_matches(html):
    """Ekstrak JSON dari self.__next_f.push([1,"..."])"""
    matches = []

    # Ambil semua string di dalam self.__next_f.push([1,"..."])
    pattern = r'self\.__next_f\.push\(\[1,"(.*?)"\]\)'
    chunks = re.findall(pattern, html, re.DOTALL)

    # Join semua chunks jadi satu string besar
    full_text = ""
    for chunk in chunks:
        # Unescape JSON string
        full_text += chunk.replace('\\"', '"').replace("\\\\", "\\")

    # Cari semua objek JSON yang punya "home_en"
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

    # Dedup by name + time
    seen = set()
    unique = []
    for m in matches:
        key = (m["name"], m["match_time"])
        if key not in seen:
            seen.add(key)
            unique.append(m)
    return unique


def get_wib_dt(match):
    """Konversi startTime (unix ms) ke WIB"""
    st = match.get("startTime", 0)
    if st:
        dt_utc = datetime.fromtimestamp(st / 1000, tz=UTC)
        dt_wib = dt_utc.astimezone(WIB)
        return dt_wib.strftime("%d/%m/%Y %H:%M"), dt_wib

    # Fallback: match_time "15:00" → asumsikan UTC
    try:
        h, m = map(int, match["match_time"].split(":"))
        now = datetime.now(tz=UTC).replace(hour=h, minute=m, second=0, microsecond=0)
        dt_wib = now.astimezone(WIB)
        return dt_wib.strftime("%d/%m/%Y %H:%M"), dt_wib
    except:
        return match["match_time"], datetime.now(tz=WIB)


def parse_player_page(html):
    """Ekstrak URL streaming dari halaman player."""
    streams = []

    # Pattern 1: var d1="..." var d2="..." var d3="..." → concat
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
            resolved = resolved.replace('+', '')
            resolved = re.sub(r'\s+', '', resolved)
            if resolved and re.search(r'\.(m3u8|flv|mpd)', resolved):
                if resolved not in streams:
                    streams.append(resolved)

    # Pattern 2: URL langsung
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

    # Pattern 3: getRandomStream
    if not streams:
        btn_pattern = r"getRandomStream\('([^']+)',\s*'([^']+)'\)"
        btns = re.findall(btn_pattern, html)
        sub_default = re.search(r"var\s+subdomain\s*=\s*'([^']+)'", html)
        sub_default = sub_default.group(1) if sub_default else "admin2"
        dom_file = re.search(r"fetch\('([^']+\.txt)'\)", html)
        dom_file = dom_file.group(1) if dom_file else "domainsz77.txt"
        domains = []
        try:
            dom_html = fetch(dom_file if dom_file.startswith("http") else BASE_URL + "/" + dom_file)
            domains = [d.strip() for d in dom_html.strip().split('\n') if d.strip()]
        except:
            pass
        fallback = re.search(r"return\s+`https://\$\{subdomain\}\.([\w.-]+)/", html)
        fallback_domain = fallback.group(1) if fallback else ""
        if not domains and fallback_domain:
            domains = [fallback_domain]
        for stream_path, subdomain in btns:
            for domain in domains:
                url = f"https://{subdomain}.{domain}/{stream_path}"
                url = re.sub(r'\s+', '', url)
                if url not in streams:
                    streams.append(url)

    return streams


def get_logo(category, home_logo, league_logo):
    # Prioritas: logo dari data → kategori → empty
    if home_logo and home_logo != "$undefined":
        return home_logo
    if league_logo and league_logo != "$undefined":
        return league_logo
    for key, logo in CATEGORY_LOGOS.items():
        if key.lower() in category.lower():
            return logo
    return ""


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

    entries = []
    for i, match in enumerate(matches, 1):
        print(f"   [{i}/{len(matches)}] {match['name']} | {match['category']} | {match['match_time']}")
        if not match["stream_url"]:
            continue

        try:
            detail_html = fetch(match["stream_url"])
        except Exception as ex:
            print(f"      ⚠ {ex}")
            continue

        streams = parse_player_page(detail_html)
        if not streams:
            print(f"      ⚠ No stream")
            continue

        date_wib, wib_dt = get_wib_dt(match)
        ua = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
              "AppleWebKit/537.36 (KHTML, like Gecko) "
              "Chrome/120.0.0.0 Safari/537.36")
        logo = get_logo(match["category"], match["home_logo"], match["league_logo"])

        for stream in streams:
            entries.append({
                "name": match["name"],
                "category": match["category"],
                "date_wib": date_wib,
                "logo": logo,
                "stream_url": stream,
                "user_agent": ua,
                "referrer": SITE_DOMAIN,
                "sort_key": wib_dt,
            })
            print(f"      ✓ {stream}")

    entries.sort(key=lambda x: x["sort_key"])
    generate_m3u(entries)


if __name__ == "__main__":
    main()   
