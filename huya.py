import requests
from bs4 import BeautifulSoup
import re
from datetime import datetime, timedelta, timezone
from urllib.parse import urljoin
import urllib3

urllib3.disable_warnings()

BASE_URL = "https://roxiestreams.su/"
SITE_DOMAIN = "https://roxiestreams.su"
HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                  "AppleWebKit/537.36 (KHTML, like Gecko) "
                  "Chrome/120.0.0.0 Safari/537.36",
    "Accept": "text/html,application/xhtml+xml",
    "Referer": SITE_DOMAIN,
}
WIB = timezone(timedelta(hours=7))
SITE_TZ = timezone.utc

CATEGORIES = [
    ("Soccer", "/soccer"),
    ("MLB", "/mlb"),
    ("NBA", "/nba"),
    ("NFL", "/nfl"),
    ("NHL", "/nhl"),
    ("Fighting", "/fighting"),
    ("Motorsports", "/motorsports"),
]

CATEGORY_LOGOS = {
    "Soccer": "https://commons.wikimedia.org/wiki/Special:FilePath/Soccer_ball.svg?width=200",
    "MLB": "https://commons.wikimedia.org/wiki/Special:FilePath/Major_League_Baseball_logo.svg?width=200",
    "NBA": "https://commons.wikimedia.org/wiki/Special:FilePath/Basketball_logo.png?width=200",
    "NFL": "https://commons.wikimedia.org/wiki/Special:FilePath/NFL_50th_anniversary_logo.png?width=200",
    "NHL": "https://commons.wikimedia.org/wiki/Special:FilePath/Logo_LNH_2025.png?width=200",
    "Fighting": "https://commons.wikimedia.org/wiki/Special:FilePath/UFC_Logo.png?width=200",
    "Motorsports": "https://commons.wikimedia.org/wiki/Special:FilePath/New_era_F1_logo.png?width=200",
}

GERMAN_MONTHS = {
    "Jan": 1, "Feb": 2, "Mar": 3, "Apr": 4,
    "Mai": 5, "Jun": 6, "Jul": 7, "Aug": 8,
    "Sep": 9, "Okt": 10, "Nov": 11, "Des": 12,
}


def fetch(url):
    r = requests.get(url, headers=HEADERS, timeout=20, verify=False)
    r.raise_for_status()
    return r.text


def parse_events(html):
    soup = BeautifulSoup(html, "html.parser")
    events = []
    for table in soup.find_all("table"):
        section = ""
        prev = table.find_previous(["h2", "h3"])
        if prev:
            section = prev.get_text(strip=True)
        for row in table.select("tbody tr"):
            cells = row.find_all("td")
            if len(cells) < 2:
                continue
            link_el = cells[0].select_one("a")
            if not link_el:
                continue
            name = link_el.get_text(strip=True)
            href = link_el.get("href", "").strip()
            if not href:
                continue
            time_str = ""
            for cell in cells[1:]:
                t = cell.get_text(strip=True)
                if re.match(r"^\d+d\s", t):
                    continue
                if re.search(r"(January|February|March|April|May|June|July|August|September|October|November|December|Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec|Des)\s+\d", t) or \
                   re.search(r"\d{1,2}:\d{2}\s*(AM|PM)?", t) or \
                   re.search(r"\d{1,2}[.:]\d{2}", t):
                    time_str = t
                    break
            if not time_str:
                continue
            events.append({
                "name": name,
                "href": urljoin(BASE_URL, href),
                "time_str": time_str,
                "section": section,
            })
    seen = set()
    unique = []
    for e in events:
        key = (e["name"], e["time_str"])
        if key not in seen:
            seen.add(key)
            unique.append(e)
    return unique


def parse_time_to_wib(time_str):
    try:
        dt = datetime.strptime(time_str, "%B %d, %Y %I:%M %p")
        dt = dt.replace(tzinfo=SITE_TZ)
        wib_dt = dt.astimezone(WIB)
        return wib_dt.strftime("%d/%m/%Y %H:%M"), wib_dt
    except:
        pass
    try:
        dt = datetime.strptime(time_str, "%b %d, %Y %I:%M %p")
        dt = dt.replace(tzinfo=SITE_TZ)
        wib_dt = dt.astimezone(WIB)
        return wib_dt.strftime("%d/%m/%Y %H:%M"), wib_dt
    except:
        pass
    m = re.match(r"(\d{1,2})\s+(\w{3})\s+(\d{4}),?\s+(\d{1,2})[.:](\d{2})", time_str)
    if m:
        day = int(m.group(1))
        month = GERMAN_MONTHS.get(m.group(2), 1)
        year = int(m.group(3))
        hour = int(m.group(4))
        minute = int(m.group(5))
        dt = datetime(year, month, day, hour, minute, tzinfo=SITE_TZ)
        wib_dt = dt.astimezone(WIB)
        return wib_dt.strftime("%d/%m/%Y %H:%M"), wib_dt
    return time_str, None


def parse_player_page(html, page_url):
    streams = []
    btn_pattern = r"getRandomStream\('([^']+)',\s*'([^']+)'\)"
    btns = re.findall(btn_pattern, html)

    sub_default = re.search(r"var\s+subdomain\s*=\s*'([^']+)'", html)
    sub_default = sub_default.group(1) if sub_default else "admin2"

    dom_file = re.search(r"fetch\('([^']+\.txt)'\)", html)
    dom_file = dom_file.group(1) if dom_file else "domainsz77.txt"

    domains = []
    try:
        dom_html = fetch(urljoin(page_url, dom_file))
        domains = [d.strip() for d in dom_html.strip().split('\n') if d.strip()]
    except:
        pass

    fallback = re.search(r"return\s+`https://\$\{subdomain\}\.([\w.-]+)/", html)
    fallback_domain = fallback.group(1) if fallback else "shadow-ran.online"
    if not domains:
        domains = [fallback_domain]

    for stream_path, subdomain in btns:
        for domain in domains:
            url = f"https://{subdomain}.{domain}/{stream_path}"
            url = re.sub(r'\s+', '', url)
            if url not in streams:
                streams.append(url)

    if not streams:
        auto_load = re.search(r"getRandomStream\('([^']+)'\)", html)
        if auto_load:
            for domain in domains:
                url = f"https://{sub_default}.{domain}/{auto_load.group(1)}"
                url = re.sub(r'\s+', '', url)
                if url not in streams:
                    streams.append(url)

    return streams


def get_logo(group):
    if group in CATEGORY_LOGOS:
        return CATEGORY_LOGOS[group]
    for key, logo in CATEGORY_LOGOS.items():
        if key.lower() in group.lower():
            return logo
    return ""


def generate_m3u(entries, filename="playlist.m3u"):
    lines = ["#EXTM3U"]
    for e in entries:
        title = f'{e["name"]} - {e["date_wib"]}'
        inf = (
            f'#EXTINF:-1 '
            f'tvg-logo="{e["logo"]}" '
            f'group-title="live & nantikan" '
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
    entries = []
    for cat_name, cat_path in CATEGORIES:
        cat_url = urljoin(BASE_URL, cat_path)
        print(f"\n📂 {cat_name}")
        try:
            html = fetch(cat_url)
        except Exception as ex:
            print(f"   ⚠ {ex}")
            continue

        events = parse_events(html)
        if not events:
            print(f"   ⚠ Tidak ada match")
            continue

        for i, ev in enumerate(events, 1):
            print(f"   [{i}] {ev['name']} | {ev['time_str']}")
            if not ev["href"]:
                continue
            try:
                detail_html = fetch(ev["href"])
            except Exception as ex:
                print(f"      ⚠ {ex}")
                continue

            streams = parse_player_page(detail_html, ev["href"])
            if not streams:
                print(f"      ⚠ No stream")
                continue

            date_wib, wib_dt = parse_time_to_wib(ev["time_str"])
            ua = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                  "AppleWebKit/537.36 (KHTML, like Gecko) "
                  "Chrome/120.0.0.0 Safari/537.36")
            group = ev["section"] if ev.get("section") else cat_name
            logo = get_logo(group)

            for stream in streams:
                entries.append({
                    "name": ev["name"],
                    "category": group,
                    "date_wib": date_wib,
                    "logo": logo,
                    "stream_url": stream,
                    "user_agent": ua,
                    "referrer": SITE_DOMAIN,
                    "sort_key": wib_dt or datetime.now(tz=WIB),
                })
                print(f"      ✓ {stream}")

    entries.sort(key=lambda x: x["sort_key"])
    generate_m3u(entries)


if __name__ == "__main__":
    main()   
