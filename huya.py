import requests
from bs4 import BeautifulSoup
import re
from datetime import datetime, timedelta, timezone
from urllib.parse import urljoin
import urllib3

urllib3.disable_warnings()

BASE_URL = "https://fawanewss.co.uk/"
SITE_DOMAIN = "https://fawanewss.co.uk"
HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                  "AppleWebKit/537.36 (KHTML, like Gecko) "
                  "Chrome/120.0.0.0 Safari/537.36",
    "Accept": "text/html,application/xhtml+xml",
    "Referer": SITE_DOMAIN,
}
WIB = timezone(timedelta(hours=7))
SITE_TZ = timezone(timedelta(hours=1))  # GMT+1

CATEGORY_LOGOS = {
    "Soccer": "https://commons.wikimedia.org/wiki/Special:FilePath/Soccer_ball.svg?width=200",
    "MLB": "https://commons.wikimedia.org/wiki/Special:FilePath/Major_League_Baseball_logo.svg?width=200",
    "NBA": "https://commons.wikimedia.org/wiki/Special:FilePath/Basketball_logo.png?width=200",
    "NFL": "https://commons.wikimedia.org/wiki/Special:FilePath/NFL_50th_anniversary_logo.png?width=200",
    "NHL": "https://commons.wikimedia.org/wiki/Special:FilePath/Logo_LNH_2025.png?width=200",
    "Fighting": "https://commons.wikimedia.org/wiki/Special:FilePath/UFC_Logo.png?width=200",
    "Motorsports": "https://commons.wikimedia.org/wiki/Special:FilePath/New_era_F1_logo.png?width=200",
    "Cricket": "https://commons.wikimedia.org/wiki/Special:FilePath/Cricket_ball.svg?width=200",
    "Snooker": "https://commons.wikimedia.org/wiki/Special:FilePath/Pool-8-ball.svg?width=200",
    "Horse Racing": "https://commons.wikimedia.org/wiki/Special:FilePath/Horse_head.svg?width=200",
}


def fetch(url):
    r = requests.get(url, headers=HEADERS, timeout=20, verify=False)
    r.raise_for_status()
    return r.text


def parse_main_page(html):
    soup = BeautifulSoup(html, "html.parser")
    matches = []
    for item in soup.select("div.user-item"):
        name_el = item.select_one(".user-item__name")
        playing_el = item.select_one(".user-item__playing")
        logo_el = item.select_one(".user-item__avatar img")
        link_el = item.select_one("a[href]")

        if not (name_el and playing_el and link_el):
            continue

        name = name_el.get_text(strip=True)
        playing = playing_el.get_text(strip=True)

        m = re.search(r"(\d{1,2}:\d{2})\s*$", playing)
        if not m:
            continue

        time_str = m.group(1)
        category = playing[:m.start()].strip() or "General"
        logo = logo_el["src"] if logo_el and logo_el.has_attr("src") else ""
        href = link_el["href"].strip()

        matches.append({
            "name": name,
            "category": category,
            "time": time_str,
            "logo": logo,
            "url": urljoin(BASE_URL, href),
        })
    return matches


def parse_detail_page(html):
    streams = []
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


def convert_to_wib(time_str):
    h, m = map(int, time_str.split(":"))
    dt = datetime(2026, 12, 1, h, m, tzinfo=SITE_TZ)
    wib_dt = dt.astimezone(WIB)
    return wib_dt.strftime("%d/%m/%Y %H:%M"), wib_dt


def get_logo(category):
    if category in CATEGORY_LOGOS:
        return CATEGORY_LOGOS[category]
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
    html = fetch(BASE_URL)
    matches = parse_main_page(html)
    print(f"2. Match ditemukan: {len(matches)}")

    if not matches:
        print("   ⚠ Tidak ada match!")
        return

    entries = []
    for i, match in enumerate(matches, 1):
        print(f"   [{i}/{len(matches)}] {match['name']} | {match['category']} | {match['time']}")
        try:
            detail_html = fetch(match["url"])
        except Exception as ex:
            print(f"      ⚠ {ex}")
            continue

        streams = parse_detail_page(detail_html)
        if not streams:
            print(f"      ⚠ No stream")
            continue

        date_wib, wib_dt = convert_to_wib(match["time"])
        ua = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
              "AppleWebKit/537.36 (KHTML, like Gecko) "
              "Chrome/120.0.0.0 Safari/537.36")
        logo = match["logo"] if match["logo"] else get_logo(match["category"])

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
