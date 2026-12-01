#!/usr/bin/env python3
"""
NontonGP M3U Playlist Generator
Hanya scrape dari <source> dan <iframe>
"""

import re
import requests
from bs4 import BeautifulSoup
from datetime import datetime, timedelta, timezone
from urllib.parse import urlparse

# ─── KONFIGURASI ───────────────────────────────────────────
BASE_URL = "https://esp32.nontonx.com"
WIB = timezone(timedelta(hours=7))

TVC_LOGO = (
    "https://upload.wikimedia.org/wikipedia/commons/thumb/3/3e/"
    "MotoGP_logo_%282024%29.svg/512px-MotoGP_logo_%282024%29.svg.png"
)

CATEGORIES = {
    "MotoGP":   f"{BASE_URL}/mgpplayer2",
    "WorldSBK": f"{BASE_URL}/wsbkplayer1",
    "F1":       f"{BASE_URL}/formulaplayer1",
    "RandomTV": f"{BASE_URL}/randomplayer",
}

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                  "AppleWebKit/537.36 (KHTML, like Gecko) "
                  "Chrome/120.0.0.0 Safari/537.36",
    "Accept": "text/html,application/xhtml+xml",
    "Accept-Language": "id-ID,id;q=0.9,en;q=0.8",
}

# ─── FUNGSI ────────────────────────────────────────────────

def fetch_page(url: str) -> str:
    for attempt in range(3):
        try:
            r = requests.get(url, headers=HEADERS, timeout=15)
            r.raise_for_status()
            return r.text
        except Exception as e:
            if attempt == 2:
                print(f"  [WARN] Gagal fetch {url}: {e}")
    return ""


def is_proxy_url(url: str) -> bool:
    """Filter URL proxy base64 (path mengandung segmen >20 char)."""
    path = urlparse(url).path
    for seg in path.split("/"):
        if len(seg) > 20 and re.match(r'^[A-Za-z0-9+/=]+$', seg):
            return True
    return False


def extract_stream_urls(html: str) -> list:
    """
    HANYA ekstrak dari tag <source> dan <iframe>.
    Tidak dari JS array, regex, atau teks HTML lainnya.
    """
    soup = BeautifulSoup(html, "html.parser")
    urls = []

    # 1. <source> tag (di dalam <video>)
    for tag in soup.find_all("source"):
        val = tag.get("src", "")
        if val and (".m3u8" in val or ".flv" in val):
            urls.append(val)

    # 2. <iframe> tag
    for tag in soup.find_all("iframe"):
        val = tag.get("src", "")
        if val and (".m3u8" in val or ".flv" in val):
            urls.append(val)

    # Deduplikasi + filter proxy
    seen = set()
    filtered = []
    for u in urls:
        if u not in seen:
            seen.add(u)
            if not is_proxy_url(u):
                filtered.append(u)
            else:
                print(f"    [FILTER] proxy: {u[:60]}...")

    return filtered


def parse_datetime(text: str):
    month_map = {
        "Jan": 1, "Feb": 2, "Mar": 3, "Apr": 4, "Mei": 5,
        "Jun": 6, "Jul": 7, "Agu": 8, "Sep": 9,
        "Okt": 10, "Nov": 11, "Des": 12
    }
    patterns = [
        (r'(\d{1,2})\s+(Jan|Feb|Mar|Apr|Mei|Jun|Jul|Agu|Sep|Okt|Nov|Des)\w*\s+(\d{4})\s+(\d{1,2}):(\d{2})', "full"),
        (r'(\d{1,2})\s+(Jan|Feb|Mar|Apr|Mei|Jun|Jul|Agu|Sep|Okt|Nov|Des)\w*\s+(\d{1,2}):(\d{2})', "noyear"),
        (r'(\d{1,2}):(\d{2})\s*(?:WIB|wib)?', "time"),
    ]
    for pat, kind in patterns:
        m = re.search(pat, text)
        if m:
            try:
                if kind == "full":
                    d, mon, y, hh, mm = m.groups()
                    return datetime(int(y), month_map.get(mon, 1),
                                    int(d), int(hh), int(mm), tzinfo=WIB)
                elif kind == "noyear":
                    d, mon, hh, mm = m.groups()
                    now = datetime.now(WIB)
                    return datetime(now.year, month_map.get(mon, 1),
                                    int(d), int(hh), int(mm), tzinfo=WIB)
                else:
                    hh, mm = m.groups()
                    now = datetime.now(WIB)
                    return now.replace(hour=int(hh), minute=int(mm),
                                       second=0, microsecond=0)
            except (ValueError, KeyError):
                continue
    return None


def extract_match_info(html: str, category: str) -> list:
    soup = BeautifulSoup(html, "html.parser")
    matches = []

    items = soup.find_all(
        class_=re.compile(r"(race|match|event|schedule|jadwal|pebalapan)", re.I)
    )
    for item in items:
        title = item.get_text(strip=True)
        if len(title) < 3:
            continue
        dt = parse_datetime(item.get_text(" ", strip=True))
        if dt:
            matches.append({"title": title[:80], "datetime": dt})

    if not matches:
        for h in soup.find_all(["h2", "h3", "h4"]):
            text = h.get_text(strip=True)
            if re.search(r"\d{1,2}:\d{2}", text):
                dt = parse_datetime(text)
                if dt:
                    matches.append({"title": text[:80], "datetime": dt})

    if not matches:
        for text in soup.find_all(string=re.compile(r"\d{1,2}:\d{2}")):
            parent = text.parent
            title = parent.get_text(strip=True)[:80] if parent else category
            dt = parse_datetime(title)
            if dt:
                matches.append({"title": title, "datetime": dt})

    return matches


def build_m3u_line(title: str, group: str, stream_url: str,
                   dt: datetime = None) -> str:
    referrer = f"{BASE_URL}/"

    display_title = title
    if dt:
        display_title = f"{title} [{dt.strftime('%d/%m %H:%M')} WIB]"

    extinf = (
        f'#EXTINF:-1 '
        f'tvg-logo="{TVC_LOGO}" '
        f'group-title="{group}",'
        f'{display_title}'
    )

    vlc_opts = (
        f'#EXTVLCOPT:http-user-agent={HEADERS["User-Agent"]}\n'
        f'#EXTVLCOPT:http-referrer={referrer}'
    )

    return f"{extinf}\n{vlc_opts}\n{stream_url}"


# ─── MAIN ──────────────────────────────────────────────────

def main():
    all_entries = []

    for category, url in CATEGORIES.items():
        print(f"[*] Scraping: {category}")
        html = fetch_page(url)
        if not html:
            continue

        stream_urls = extract_stream_urls(html)
        print(f"    Ditemukan {len(stream_urls)} URL dari <source>/<iframe>")

        matches = extract_match_info(html, category)
        print(f"    Ditemukan {len(matches)} info pertandingan")

        if matches and stream_urls:
            for i, match in enumerate(matches):
                stream = stream_urls[i % len(stream_urls)]
                all_entries.append({
                    "title": match["title"],
                    "group": category,
                    "url": stream,
                    "datetime": match["datetime"],
                })
        elif stream_urls:
            for i, stream in enumerate(stream_urls):
                all_entries.append({
                    "title": f"{category} Channel {i+1}",
                    "group": category,
                    "url": stream,
                    "datetime": datetime.now(WIB),
                })

    all_entries.sort(
        key=lambda x: x["datetime"] or datetime.min.replace(tzinfo=WIB)
    )

    m3u_lines = ["#EXTM3U"]
    for e in all_entries:
        if not e["url"]:
            continue
        m3u_lines.append(
            build_m3u_line(e["title"], e["group"], e["url"], e["datetime"])
        )

    output = "\n".join(m3u_lines) + "\n"

    with open("playlist.m3u", "w", encoding="utf-8") as f:
        f.write(output)

    print(f"\n[OK] playlist.m3u dibuat ({len(m3u_lines)-1} entri)")


if __name__ == "__main__":
    main()   
