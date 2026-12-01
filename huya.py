#!/usr/bin/env python3
"""
NontonGP M3U Playlist Generator
Scrape semua kategori → ekstrak m3u8/flv → generate playlist.m3u
"""

import re
import json
import requests
from bs4 import BeautifulSoup
from datetime import datetime, timedelta, timezone
from urllib.parse import urlparse

# ─── KONFIGURASI ───────────────────────────────────────────
BASE_URL = "https://esp32.nontonx.com"
WIB = timezone(timedelta(hours=7))

CATEGORIES = {
    "MotoGP":     f"{BASE_URL}/mgpplayer2",
    "WorldSBK":   f"{BASE_URL}/wsbkplayer1",
    "F1":         f"{BASE_URL}/formulaplayer1",
    "RandomTV":   f"{BASE_URL}/randomplayer",
}

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                  "AppleWebKit/537.36 (KHTML, like Gecko) "
                  "Chrome/120.0.0.0 Safari/537.36",
    "Accept": "text/html,application/xhtml+xml",
    "Accept-Language": "id-ID,id;q=0.9,en;q=0.8",
}

LOGO_MAP = {
    "MotoGP":   "https://www.motogp.com/assets/img/motogp-logo.png",
    "WorldSBK": "https://www.worldsbk.com/assets/img/worldsbk-logo.png",
    "F1":       "https://www.formula1.com/content/dam/fom-website/default-icon.png",
    "RandomTV": "https://i.imgur.com/placeholder.png",
}

# ─── FUNGSI ────────────────────────────────────────────────

def fetch_page(url: str) -> str:
    """Fetch halaman dengan retry."""
    for attempt in range(3):
        try:
            r = requests.get(url, headers=HEADERS, timeout=15)
            r.raise_for_status()
            return r.text
        except Exception as e:
            if attempt == 2:
                print(f"  [WARN] Gagal fetch {url}: {e}")
                return ""
    return ""


def extract_stream_urls(html: str) -> list:
    """
    Ekstrak semua URL m3u8/flv dari HTML.
    Cek: <script>, <iframe>, <source>, atribut data-*, inline JS.
    """
    urls = set()
    patterns = [
        r'https?://[^\s"\'<>]+?\.m3u8[^\s"\'<>]*',
        r'https?://[^\s"\'<>]+?\.flv[^\s"\'<>]*',
        r'https?://[^\s"\'<>]+?/live/[^\s"\'<>]+',
    ]
    for pat in patterns:
        urls.update(re.findall(pat, html))

    # Cek atribut src, data-src, data-url
    soup = BeautifulSoup(html, "html.parser")
    for tag in soup.find_all(["iframe", "source", "video"]):
        for attr in ("src", "data-src", "data-url", "data-hls"):
            val = tag.get(attr, "")
            if val and (".m3u8" in val or ".flv" in val):
                urls.add(val)

    return list(urls)


def extract_match_info(html: str, category: str) -> list:
    """
    Ekstrak info pertandingan: title, tanggal, jam WIB.
    Cari dari elemen-elemen umum di halaman player.
    """
    soup = BeautifulSoup(html, "html.parser")
    matches = []

    # Strategi 1: cari elemen dengan class yang mengandung "race", "match", "event"
    items = soup.find_all(
        class_=re.compile(r"(race|match|event|schedule|jadwal|pebalapan)", re.I)
    )

    for item in items:
        title = item.get_text(strip=True)
        if len(title) < 3:
            continue

        # Cari tanggal/jam di dalam item atau parent
        text_block = item.get_text(" ", strip=True)
        dt = parse_datetime(text_block)
        if dt:
            matches.append({
                "title": title[:80],
                "datetime": dt,
            })

    # Strategi 2: cari dari <h2>, <h3>, <h4> yang mengandung angka
    if not matches:
        for h in soup.find_all(["h2", "h3", "h4"]):
            text = h.get_text(strip=True)
            if re.search(r"\d{1,2}:\d{2}", text) or re.search(
                r"\d{1,2}\s+(Jan|Feb|Mar|Apr|Mei|Jun|Jul|Agu|Sep|Okt|Nov|Des)", text, re.I
            ):
                dt = parse_datetime(text)
                if dt:
                    matches.append({"title": text[:80], "datetime": dt})

    # Strategi 3: fallback — ambil semua teks dengan pola jam
    if not matches:
        for text in soup.find_all(string=re.compile(r"\d{1,2}:\d{2}")):
            parent = text.parent
            title = parent.get_text(strip=True)[:80] if parent else category
            dt = parse_datetime(title)
            if dt:
                matches.append({"title": title, "datetime": dt})

    return matches


def parse_datetime(text: str):
    """Parses tanggal/jam dari teks, asumsikan WIB."""
    # Pola: "12:30", "14:00 WIB", "1 Jan 2025 14:00", dll
    patterns = [
        (r'(\d{1,2})\s+(Jan|Feb|Mar|Apr|Mei|Jun|Jul|Agu|Sep|Okt|Nov|Des)\w*\s+(\d{4})\s+(\d{1,2}):(\d{2})',
         "d Mon yyyy HH:MM"),
        (r'(\d{1,2})\s+(Jan|Feb|Mar|Apr|Mei|Jun|Jul|Agu|Sep|Okt|Nov|Des)\w*\s+(\d{1,2}):(\d{2})',
         "d Mon yyyy HH:MM"),
        (r'(\d{1,2}):(\d{2})\s*(?:WIB|wib)?', "HH:MM"),
    ]
    month_map = {
        "Jan": 1, "Feb": 2, "Mar": 3, "Apr": 4, "Mei": 5, "Jun": 6,
        "Jul": 7, "Agu": 8, "Sep": 9, "Okt": 10, "Nov": 11, "Des": 12
    }

    for pat, _ in patterns:
        m = re.search(pat, text)
        if m:
            try:
                if "yyyy" in _:
                    day, mon, year, hh, mm = m.groups()
                    return datetime(int(year), month_map.get(mon, 1),
                                    int(day), int(hh), int(mm), tzinfo=WIB)
                else:
                    hh, mm = m.groups()
                    now = datetime.now(WIB)
                    return now.replace(hour=int(hh), minute=int(mm),
                                       second=0, microsecond=0)
            except (ValueError, KeyError):
                continue
    return None


def get_player_domain(stream_url: str) -> str:
    """Dapatkan domain dari URL streaming (bukan domain web)."""
    parsed = urlparse(stream_url)
    return f"{parsed.scheme}://{parsed.netloc}"


def build_m3u_line(title: str, group: str, logo: str,
                   stream_url: str, dt: datetime = None) -> str:
    """Bangun satu baris #EXTINF + URL untuk M3U."""
    player_domain = get_player_domain(stream_url)
    referrer = player_domain + "/"

    # Format judul + waktu
    display_title = title
    if dt:
        dt_str = dt.strftime("%d/%m %H:%M")
        display_title = f"{title} [{dt_str} WIB]"

    extinf = (
        f'#EXTINF:-1,'
        f'tvg-logo="{logo}",'
        f'group-title="{group}",'
        f'{display_title}'
    )

    # EXVLCOPT untuk user-agent & referrer
    vlc_opts = (
        f'#EXTVLCOPT:http-user-agent={HEADERS["User-Agent"]}\n'
        f'#EXTVLCOPT:http-referrer={referrer}'
    )

    return f"{extinf}\n{vlc_opts}\n{stream_url}"


# ─── MAIN ──────────────────────────────────────────────────

def main():
    all_entries = []

    for category, url in CATEGORIES.items():
        print(f"[*] Scraping: {category} → {url}")
        html = fetch_page(url)
        if not html:
            continue

        # Ekstrak URL streaming
        stream_urls = extract_stream_urls(html)
        print(f"    Ditemukan {len(stream_urls)} URL streaming")

        # Ekstrak info pertandingan
        matches = extract_match_info(html, category)
        print(f"    Ditemukan {len(matches)} info pertandingan")

        logo = LOGO_MAP.get(category, "")

        # Gabungkan: kalau ada match info, pair dengan URL
        if matches and stream_urls:
            for i, match in enumerate(matches):
                stream = stream_urls[i % len(stream_urls)]
                all_entries.append({
                    "title": match["title"],
                    "group": category,
                    "logo": logo,
                    "url": stream,
                    "datetime": match["datetime"],
                })
        elif stream_urls:
            # Tanpa info match — pakai nama kategori
            for i, stream in enumerate(stream_urls):
                all_entries.append({
                    "title": f"{category} Channel {i+1}",
                    "group": category,
                    "logo": logo,
                    "url": stream,
                    "datetime": datetime.now(WIB),
                })
        elif matches:
            # Ada info match tapi tidak ada URL (mungkin di JS dinamis)
            for match in matches:
                all_entries.append({
                    "title": match["title"],
                    "group": category,
                    "logo": logo,
                    "url": "",  # placeholder
                    "datetime": match["datetime"],
                })

    # Urutkan berdasarkan datetime
    all_entries.sort(key=lambda x: x["datetime"] or datetime.min.replace(tzinfo=WIB))

    # Generate M3U
    m3u_lines = ["#EXTM3U"]
    for e in all_entries:
        if not e["url"]:
            continue
        m3u_lines.append(
            build_m3u_line(
                e["title"], e["group"], e["logo"],
                e["url"], e["datetime"]
            )
        )

    output = "\n".join(m3u_lines) + "\n"

    with open("playlist.m3u", "w", encoding="utf-8") as f:
        f.write(output)

    print(f"\n[✓] playlist.m3u berhasil dibuat ({len(m3u_lines)-1} entri)")


if __name__ == "__main__":
    main()   
