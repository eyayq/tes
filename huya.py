import requests
from bs4 import BeautifulSoup
import re
from datetime import datetime, timedelta, timezone
from urllib.parse import urljoin, urlparse

BASE_URL = "http://www.fawanews.sc/"
HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                  "AppleWebKit/537.36 (KHTML, like Gecko) "
                  "Chrome/120.0.0.0 Safari/537.36"
}

# WIB = UTC+7
WIB = timezone(timedelta(hours=7))
# Situs menampilkan waktu GMT+1
SITE_TZ = timezone(timedelta(hours=1))


def fetch(url):
    r = requests.get(url, headers=HEADERS, timeout=15)
    r.raise_for_status()
    return r.text


def parse_main_page(html):
    """Ekstrak semua match dari halaman utama."""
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
        logo = logo_el["src"] if logo_el and logo_el.has_attr("src") else ""
        href = link_el["href"]

        # "World Cup U17 15:30" → category="World Cup U17", time="15:30"
        m = re.match(r"^(.*?)(\d{1,2}:\d{2})$", playing)
        if not m:
            continue
        category = m.group(1).strip()
        time_str = m.group(2)

        matches.append({
            "name": name,
            "category": category,
            "time": time_str,
            "logo": logo,
            "url": urljoin(BASE_URL, href),
        })
    return matches


def parse_detail_page(html, base_url):
    """Ekstrak semua URL streaming (m3u8, flv, mpd) dari halaman detail."""
    streams = []
    # Cari di atribut, text, dan script
    patterns = [
        r'https?://[^\s"\'<>]+\.m3u8[^\s"\'<>]*',
        r'https?://[^\s"\'<>]+\.flv[^\s"\'<>]*',
        r'https?://[^\s"\'<>]+\.mpd[^\s"\'<>]*',
    ]
    for pat in patterns:
        for url in re.findall(pat, html):
            url = url.rstrip('",)')
            if url not in streams:
                streams.append(url)

    # Deteksi domain player untuk user-agent & referrer
    player_domain = ""
    if streams:
        parsed = urlparse(streams[0])
        player_domain = f"{parsed.scheme}://{parsed.netloc}"

    return streams, player_domain


def convert_to_wib(time_str):
    """Konversi waktu GMT+1 → WIB (tambah 6 jam)."""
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
        if e["user_agent"]:
            lines.append(f'#EXTVLCOPT:http-user-agent={e["user_agent"]}')
        if e["referrer"]:
            lines.append(f'#EXTVLCOPT:http-referrer={e["referrer"]}')
        lines.append(e["stream_url"])
        lines.append("")

    with open(filename, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
    print(f"✅ {filename} dibuat ({len(entries)} stream)")


def main():
    print("Mengambil halaman utama...")
    html = fetch(BASE_URL)
    matches = parse_main_page(html)
    print(f"Temukan {len(matches)} match.")

    entries = []
    for i, match in enumerate(matches, 1):
        print(f"[{i}/{len(matches)}] {match['name']} ({match['category']})")
        try:
            detail_html = fetch(match["url"])
        except Exception as ex:
            print(f"  ⚠ Gagal fetch: {ex}")
            continue

        streams, player_domain = parse_detail_page(detail_html, match["url"])
        if not streams:
            print("  ⚠ Tidak ada stream ditemukan.")
            continue

        # Konversi waktu ke WIB
        date_wib, wib_dt = convert_to_wib(match["time"])

        # User-Agent & Referrer dari domain player
        ua = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) " \
             "AppleWebKit/537.36 (KHTML, like Gecko) " \
             "Chrome/120.0.0.0 Safari/537.36"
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
                "sort_key": wib_dt,  # untuk sorting
            })

    # Urutkan berdasarkan tanggal & jam WIB
    entries.sort(key=lambda x: x["sort_key"])

    generate_m3u(entries)


if __name__ == "__main__":
    main()   
