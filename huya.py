import requests
from bs4 import BeautifulSoup
import re
from datetime import datetime, timedelta, timezone
from urllib.parse import urljoin, urlparse
import urllib3

urllib3.disable_warnings()

BASE_URL = "http://www.fawanews.sc/"
HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                  "AppleWebKit/537.36 (KHTML, like Gecko) "
                  "Chrome/120.0.0.0 Safari/537.36",
    "Accept": "text/html,application/xhtml+xml",
    "Accept-Language": "en-US,en;q=0.9",
}
WIB = timezone(timedelta(hours=7))
SITE_TZ = timezone(timedelta(hours=1))


def fetch(url):
    r = requests.get(url, headers=HEADERS, timeout=20, verify=False)
    r.raise_for_status()
    return r.text


def parse_main_page(html):
    soup = BeautifulSoup(html, "html.parser")
    matches = []

    # Debug: cek berapa div.user-item yang ditemukan
    all_items = soup.select("div.user-item")
    print(f"  [DEBUG] Total div.user-item: {len(all_items)}")

    for item in all_items:
        name_el = item.select_one(".user-item__name")
        playing_el = item.select_one(".user-item__playing")
        logo_el = item.select_one(".user-item__avatar img")
        link_el = item.select_one("a[href]")

        # Debug
        if name_el:
            name = name_el.get_text(strip=True)
            playing = playing_el.get_text(strip=True) if playing_el else "N/A"
            print(f"  [DEBUG] name='{name}' | playing='{playing}'")

        if not name_el or not playing_el or not link_el:
            continue

        name = name_el.get_text(strip=True)
        playing = playing_el.get_text(strip=True)

        # Regex: ambil kategori + jam
        # Contoh: "World Cup U17 15:30" → cat="World Cup U17", time="15:30"
        m = re.search(r"(\d{1,2}:\d{2})\s*$", playing)
        if not m:
            print(f"  [SKIP] No time found in: '{playing}'")
            continue

        time_str = m.group(1)
        category = playing[:m.start()].strip()

        if not category:
            category = "General"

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
    player_domain = ""

    # Ambil semua var
    var_pattern = r'var\s+(\w+)\s*=\s*"([^"]*)"'
    variables = {}
    for m in re.finditer(var_pattern, html):
        variables[m.group(1)] = m.group(2)

    # Cari array [expr1, expr2, ...]
    arr_match = re.search(r'var\s+\w+\s*=\s*\[(.*?)\]', html, re.DOTALL)
    if arr_match:
        exprs = arr_match.group(1)
        for expr in exprs.split(','):
            expr = expr.strip()
            if not expr:
                continue
            resolved = re.sub(
                r'\b(\w+)\b',
                lambda m: variables.get(m.group(1), m.group(1)),
                expr
            )
            resolved = resolved.replace('+', '').strip()
            if resolved and re.search(r'\.(m3u8|flv|mpd)', resolved):
                if resolved not in streams:
                    streams.append(resolved)

    # Fallback: regex langsung
    if not streams:
        for pat in [
            r'https?://[^\s"\'<>]+\.m3u8[^\s"\'<>]*',
            r'https?://[^\s"\'<>]+\.flv[^\s"\'<>]*',
            r'https?://[^\s"\'<>]+\.mpd[^\s"\'<>]*',
        ]:
            for url in re.findall(pat, html):
                url = url.rstrip('",)')
                if url not in streams:
                    streams.append(url)

    if streams:
        p = urlparse(streams[0])
        player_domain = f"{p.scheme}://{p.netloc}"

    return streams, player_domain


def convert_to_wib(time_str):
    h, m = map(int, time_str.split(":"))
    dt = datetime(2026, 12, 1, h, m, tzinfo=SITE_TZ)
    wib_dt = dt.astimezone(WIB)
    return wib_dt.strftime("%d/%m/%Y %H:%M"), wib_dt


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
    print(f"   HTML length: {len(html)} chars")

    matches = parse_main_page(html)
    print(f"\n2. Match ditemukan: {len(matches)}")

    if not matches:
        print("   ⚠ Tidak ada match! Cek output [DEBUG] di atas.")
        return

    entries = []
    for i, match in enumerate(matches, 1):
        print(f"   [{i}/{len(matches)}] {match['name']} | {match['category']} | {match['time']}")
        try:
            detail_html = fetch(match["url"])
        except Exception as ex:
            print(f"      ⚠ Gagal: {ex}")
            continue

        streams, player_domain = parse_detail_page(detail_html)
        if not streams:
            print(f"      ⚠ No stream. Vars found: (cek HTML)")
            continue

        date_wib, wib_dt = convert_to_wib(match["time"])
        ua = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
              "AppleWebKit/537.36 (KHTML, like Gecko) "
              "Chrome/120.0.0.0 Safari/537.36")
        referrer = player_domain or match["url"]

        for stream in streams:
            entries.append({
                "name": match["name"],
                "category": match["category"],
                "date_wib": date_wib,
                "logo": match["logo"],
                "stream_url": stream,
                "user_agent": ua,
                "referrer": referrer,
                "sort_key": wib_dt,
            })
            print(f"      ✓ {stream}")

    entries.sort(key=lambda x: x["sort_key"])
    generate_m3u(entries)


if __name__ == "__main__":
    main()   
