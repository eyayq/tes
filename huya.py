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


def fetch(url):
    r = requests.get(url, headers=HEADERS, timeout=20, verify=False)
    r.raise_for_status()
    return r.text


def parse_events(html):
    """Parse table events dari halaman kategori."""
    soup = BeautifulSoup(html, "html.parser")
    events = []
    table = soup.select_one("#eventsTable")
    if not table:
        return events
    for row in table.select("tbody tr"):
        link_el = row.select_one("td a")
        time_el = row.select_one("td.event-start-time")
        if not (link_el and time_el):
            continue
        name = link_el.get_text(strip=True)
        href = link_el["href"].strip()
        time_str = time_el.get_text(strip=True)
        events.append({
            "name": name,
            "href": urljoin(BASE_URL, href),
            "time_str": time_str,
        })
    return events


def parse_time_to_wib(time_str):
    try:
        dt = datetime.strptime(time_str, "%b %d, %Y %I:%M %p")
        dt = dt.replace(tzinfo=SITE_TZ)
        wib_dt = dt.astimezone(WIB)
        return wib_dt.strftime("%d/%m/%Y %H:%M"), wib_dt
    except:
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
            if url not in streams:
                streams.append(url)

    if not streams:
        auto_load = re.search(r"getRandomStream\('([^']+)'\)", html)
        if auto_load:
            for domain in domains:
                url = f"https://{sub_default}.{domain}/{auto_load.group(1)}"
                if url not in streams:
                    streams.append(url)

    return streams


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
    entries = []

    for cat_name, cat_path in CATEGORIES:
        cat_url = urljoin(BASE_URL, cat_path)
        print(f"\n📂 {cat_name} ({cat_url})")
        try:
            html = fetch(cat_url)
        except Exception as ex:
            print(f"   ⚠ Gagal fetch: {ex}")
            continue

        events = parse_events(html)
        if not events:
            print(f"   ⚠ Tidak ada event")
            continue

        for i, ev in enumerate(events, 1):
            print(f"   [{i}/{len(events)}] {ev['name']} | {ev['time_str']}")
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

            for stream in streams:
                entries.append({
                    "name": ev["name"],
                    "category": cat_name,
                    "date_wib": date_wib,
                    "logo": "",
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
