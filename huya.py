#!/usr/bin/env python3
"""
M3U Playlist Generator - thuckhuyatv1.com
Scrape semua kategori, semua halaman, semua URL streaming
"""

import requests
import re
import time
import html as html_mod
from datetime import datetime, timezone, timedelta
from urllib.parse import urlparse, urljoin
from pathlib import Path
from bs4 import BeautifulSoup

# ===================== KONFIG =====================
BASE = "https://thuckhuyatv1.com"
WIB = timezone(timedelta(hours=7))
OUTPUT_FILE = "playlist.m3u"
PAGE_SIZE = 30  # item per page
MAX_PAGES = 20
DELAY = 1.0  # delay antar request (detik)

HEADERS = {
    "user-agent": (
        "Mozilla/5.0 (Linux; Android 10; K) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/158.0.0.0 Mobile Safari/537.36"
    ),
    "accept": (
        "text/html,application/xhtml+xml,application/xml;q=0.9,"
        "image/avif,image/webp,*/*;q=0.8"
    ),
    "accept-language": "id-ID,id;q=0.5",
    "cache-control": "max-age=0",
    "upgrade-insecure-requests": "1",
    "sec-ch-ua": '"Chromium";v="158", "Not.A/Brand";v="24", "Brave";v="158"',
    "sec-ch-ua-mobile": "?1",
    "sec-ch-ua-platform": '"Android"',
    "sec-fetch-dest": "document",
    "sec-fetch-mode": "navigate",
    "sec-fetch-site": "same-origin",
    "sec-fetch-user": "?1",
}


# ===================== UTILS =====================

def clean(t: str) -> str:
    """Bersihkan teks untuk M3U."""
    t = html_mod.unescape(t)
    t = t.replace(",", " ").replace('"', "'").strip()
    return re.sub(r"\s+", " ", t)


def get_stream_domain_referrer(url: str) -> str:
    """Ambil referrer dari domain URL stream (bukan domain web)."""
    p = urlparse(url)
    return f"{p.scheme}://{p.netloc}/"


def get_user_agent() -> str:
    return HEADERS["user-agent"]


def parse_match_time_vn(time_str: str) -> str:
    """
    Parse 'Hôm nay 00:00' / 'Ngày mai 01:00' → format WIB
    Server time = WIB (Vietnam = UTC+7 = same as WIB)
    """
    now = datetime.now(tz=WIB)
    m = re.match(r"(Hôm nay|Ngày mai|Hôm qua)\s+(\d{2}:\d{2})", time_str)
    if not m:
        return time_str

    day_word, hm = m.group(1), m.group(2)
    h, mi = map(int, hm.split(":"))

    if day_word == "Hôm nay":
        dt = now.replace(hour=h, minute=mi, second=0, microsecond=0)
    elif day_word == "Ngày mai":
        from datetime import timedelta
        dt = (now + timedelta(days=1)).replace(
            hour=h, minute=mi, second=0, microsecond=0
        )
    else:
        dt = now.replace(hour=h, minute=mi, second=0, microsecond=0)

    return dt.strftime("%Y-%m-%d %H:%M")


def sort_key(s: dict):
    """Sort: urut per waktu, LIVE di akhir."""
    ts = s.get("time_sort", 0)
    return (1 if ts == 0 else 0, ts)


# ===================== FETCH =====================

def fetch_page(url: str) -> str:
    """Fetch HTML page."""
    r = requests.get(url, headers=HEADERS, timeout=30)
    r.raise_for_status()
    return r.text


def fetch_all_matches() -> list:
    """Scrape semua halaman /today untuk dapat list match."""
    print("[*] Mengambil daftar match...")
    all_items = []

    for page in range(1, MAX_PAGES + 1):
        if page == 1:
            url = f"{BASE}/today"
        else:
            url = f"{BASE}/today?pageNum={page}"

        try:
            html = fetch_page(url)
            soup = BeautifulSoup(html, "html.parser")
            items = soup.find_all("bongda")

            if not items:
                break

            for item in items:
                match = parse_match_item(item)
                if match:
                    all_items.append(match)

            print(f"    -> Page {page}: {len(items)} match")

            # Cek pagination
            total_text = soup.find("div", id="pageTips")
            if total_text:
                m = re.search(r"of\s+(\d+)\s+items", total_text.get_text())
                if m:
                    total = int(m.group(1))
                    if len(all_items) >= total:
                        break

            if len(items) < 5:
                break

            time.sleep(DELAY)

        except Exception as e:
            print(f"    [!] Page {page}: {e}")
            break

    print(f"    Total match: {len(all_items)}")
    return all_items


def parse_match_item(item) -> dict:
    """Parse 1 elemen <bongda> jadi dict match."""
    try:
        # League & time
        title_div = item.find("div", class_="football_item_title")
        if not title_div:
            return None

        divs = title_div.find_all("div")
        league = divs[0].get_text(strip=True) if len(divs) > 0 else ""
        time_raw = divs[1].get_text(strip=True) if len(divs) > 1 else ""

        # Teams
        teams = item.find_all("div", class_="team-item")
        if len(teams) < 2:
            return None

        home_name = ""
        home_logo = ""
        away_name = ""
        away_logo = ""

        img1 = teams[0].find("img")
        name1 = teams[0].find("div", class_="team-name")
        if img1:
            home_logo = img1.get("src", "")
        if name1:
            home_name = name1.get_text(strip=True)

        img2 = teams[1].find("img")
        name2 = teams[1].find("div", class_="team-name")
        if img2:
            away_logo = img2.get("src", "")
        if name2:
            away_name = name2.get_text(strip=True)

        # Detail URL
        a_tag = item.find("a", class_="football_item_team_info")
        detail_url = ""
        if a_tag:
            href = a_tag.get("href", "")
            if href.startswith("/"):
                detail_url = f"{BASE}{href}"
            elif href.startswith("http"):
                detail_url = href

        # Parse time
        time_label = parse_match_time_vn(time_raw)
        # Untuk sort: parse ke timestamp
        time_sort = 0
        try:
            dt = datetime.strptime(
                time_label, "%Y-%m-%d %H:%M"
            ).replace(tzinfo=WIB)
            time_sort = int(dt.timestamp())
        except Exception:
            pass

        return {
            "league": clean(league),
            "home": clean(home_name),
            "away": clean(away_name),
            "home_logo": home_logo,
            "away_logo": away_logo,
            "time_label": time_label,
            "time_sort": time_sort,
            "detail_url": detail_url,
        }

    except Exception:
        return None


# ===================== SCRAPE DETAIL (STREAM) =====================

def fetch_stream_urls(detail_url: str) -> list:
    """
    Fetch halaman detail dan ekstrak semua URL streaming
    (m3u8, flv, mp4).
    """
    if not detail_url:
        return []

    try:
        html = fetch_page(detail_url)
    except Exception as e:
        print(f"        [!] Gagal fetch detail: {e}")
        return []

    urls = []

    # 1. Cari di attribute src/href
    soup = BeautifulSoup(html, "html.parser")

    # <video src="...">
    for v in soup.find_all("video"):
        src = v.get("src", "")
        if src and (".m3u8" in src or ".flv" in src or ".mp4" in src):
            urls.append(src)
        # source child
        for s in v.find_all("source"):
            src = s.get("src", "")
            if src and (".m3u8" in src or ".flv" in src or ".mp4" in src):
                urls.append(src)

    # <source src="...">
    for s in soup.find_all("source"):
        src = s.get("src", "")
        if src and (".m3u8" in src or ".flv" in src):
            urls.append(src)

    # <iframe src="...">
    for f in soup.find_all("iframe"):
        src = f.get("src", "")
        if src and (".m3u8" in src or ".flv" in src or "player" in src):
            urls.append(src)

    # 2. Cari di JavaScript / inline text
    patterns = [
        r'(https?://[^"\'\s\\]+\.m3u8[^"\'\s\\]*)',
        r'(https?://[^"\'\s\\]+\.flv[^"\'\s\\]*)',
        r'(https?://[^"\'\s\\]+\.mp4[^"\'\s\\]*)',
        r'src\s*[:=]\s*["\']([^"\']+\.m3u8[^"\']*)["\']',
        r'src\s*[:=]\s*["\']([^"\']+\.flv[^"\']*)["\']',
    ]

    for pat in patterns:
        found = re.findall(pat, html)
        for url in found:
            url = html_mod.unescape(url).strip()
            if url.startswith("http") and url not in urls:
                urls.append(url)

    # 3. Cek iframe player → fetch isi iframe
    iframes = soup.find_all("iframe")
    for f in iframes:
        src = f.get("src", "")
        if src and not src.startswith("http"):
            src = urljoin(detail_url, src)
        if src and src.startswith("http") and "player" in src.lower():
            try:
                iframe_html = fetch_page(src)
                for pat in patterns:
                    found = re.findall(pat, iframe_html)
                    for url in found:
                        url = html_mod.unescape(url).strip()
                        if url.startswith("http") and url not in urls:
                            urls.append(url)
            except Exception:
                pass

    return urls


# ===================== GENERATE M3U =====================

def generate_m3u(all_entries: list) -> str:
    """Generate konten M3U."""
    # Urutkan per waktu
    all_entries.sort(key=sort_key)

    lines = ["#EXTM3U"]
    seen = set()

    for e in all_entries:
        title = e["title"]
        logo = e["logo"]
        group = e["league"]
        url = e["url"]
        referrer = get_stream_domain_referrer(url)
        ua = get_user_agent()

        if url in seen:
            continue
        seen.add(url)

        lines.append(
            f'#EXTINF:-1 '
            f'tvg-id="" '
            f'tvg-name="{title}" '
            f'tvg-logo="{logo}" '
            f'group-title="{group}",{title}'
        )
        lines.append(url)
        lines.append(f"#EXTVLCOPT:http-referrer={referrer}")
        lines.append(f"#EXTVLCOPT:http-user-agent={ua}")

    return "\n".join(lines) + "\n"


# ===================== MAIN =====================

def main():
    print("=" * 45)
    print("  M3U Generator - thuckhuyatv1.com")
    print("  Semua kategori & halaman")
    print("=" * 45)

    # 1. Ambil semua match dari listing
    matches = fetch_all_matches()

    # 2. Untuk tiap match, fetch detail page → stream URL
    all_entries = []
    for i, m in enumerate(matches):
        title = f"{m['league']} {m['home']} VS {m['away']} [{m['time_label']}]"
        logo = m["home_logo"] or m["away_logo"]

        print(f"  [{i+1}/{len(matches)}] {m['home']} vs {m['away']}")

        stream_urls = fetch_stream_urls(m["detail_url"])

        if not stream_urls:
            # Tidak ada stream → tetap tambahkan dengan URL detail
            # (user bisa buka manual)
            all_entries.append({
                "title": clean(title),
                "logo": logo,
                "league": m["league"],
                "url": m["detail_url"],
                "time_sort": m["time_sort"],
            })
        else:
            for url in stream_urls:
                all_entries.append({
                    "title": clean(title),
                    "logo": logo,
                    "league": m["league"],
                    "url": url,
                    "time_sort": m["time_sort"],
                })

        time.sleep(DELAY)

    print(f"\n[*] Total entry: {len(all_entries)}")

    # 3. Generate M3U
    m3u = generate_m3u(all_entries)
    out = Path(OUTPUT_FILE)
    out.write_text(m3u, encoding="utf-8")
    print(f"[OK] {out.resolve()}")
    print(f"     {out.stat().st_size / 1024:.1f} KB, "
          f"{len(all_entries)} entry")


if __name__ == "__main__":
    main()   
