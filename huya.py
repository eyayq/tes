#!/usr/bin/env python3
"""
M3U Playlist Generator - thuckhuyatv1.com
+ curl_cffi (bypass Cloudflare)
+ ThreadPoolExecutor (parallel fetch)
"""

import re
import time
import html as html_mod
from datetime import datetime, timezone, timedelta
from urllib.parse import urlparse, urljoin
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor, as_completed
from bs4 import BeautifulSoup
from curl_cffi import requests as cffi_requests

# ===================== KONFIG =====================
BASE = "https://thuckhuyatv1.com"
WIB = timezone(timedelta(hours=7))
OUTPUT_FILE = "playlist.m3u"
MAX_PAGES = 20
DELAY = 0.5
MAX_WORKERS = 5  # concurrent detail fetch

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

# TLS impersonation (Chrome 120)
IMPERSONATE = "chrome120"


# ===================== UTILS =====================

def clean(t: str) -> str:
    t = html_mod.unescape(t)
    t = t.replace(",", " ").replace('"', "'").strip()
    return re.sub(r"\s+", " ", t)


def get_stream_domain_referrer(url: str) -> str:
    p = urlparse(url)
    return f"{p.scheme}://{p.netloc}/"


def get_user_agent() -> str:
    return HEADERS["user-agent"]


def parse_match_time_vn(time_str: str) -> str:
    now = datetime.now(tz=WIB)
    m = re.match(
        r"(Hôm nay|Ngày mai|Hôm qua)\s+(\d{2}:\d{2})", time_str
    )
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
    ts = s.get("time_sort", 0)
    return (1 if ts == 0 else 0, ts)


# ===================== FETCH (curl_cffi) =====================

_session = cffi_requests.Session()


def fetch_page(url: str, retries: int = 3) -> str:
    for attempt in range(retries):
        try:
            r = _session.get(
                url,
                headers=HEADERS,
                impersonate=IMPERSONATE,
                timeout=30,
            )
            if r.status_code == 200:
                return r.text
            elif r.status_code == 429:
                wait = (attempt + 1) * 3
                print(f"        [!] Rate limited, tunggu {wait}s")
                time.sleep(wait)
                continue
            else:
                print(f"        [!] HTTP {r.status_code}: {url}")
                return ""
        except Exception as e:
            if attempt < retries - 1:
                time.sleep(2 * (attempt + 1))
            else:
                print(f"        [!] Gagal: {e}")
                return ""
    return ""


# ===================== SCRAPE LISTING =====================

def fetch_all_matches() -> list:
    print("[*] Mengambil daftar match...")
    all_items = []

    for page in range(1, MAX_PAGES + 1):
        url = f"{BASE}/today" if page == 1 else f"{BASE}/today?pageNum={page}"
        try:
            html = fetch_page(url)
            if not html:
                break
            soup = BeautifulSoup(html, "html.parser")
            items = soup.find_all("bongda")
            if not items:
                break

            for item in items:
                match = parse_match_item(item)
                if match:
                    all_items.append(match)

            print(f"    -> Page {page}: {len(items)} match")

            # Cek total
            tips = soup.find("div", id="pageTips")
            if tips:
                m = re.search(r"of\s+(\d+)\s+items", tips.get_text())
                if m and len(all_items) >= int(m.group(1)):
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
    try:
        title_div = item.find("div", class_="football_item_title")
        if not title_div:
            return None
        divs = title_div.find_all("div")
        league = divs[0].get_text(strip=True) if len(divs) > 0 else ""
        time_raw = divs[1].get_text(strip=True) if len(divs) > 1 else ""

        teams = item.find_all("div", class_="team-item")
        if len(teams) < 2:
            return None

        home_name, home_logo = "", ""
        away_name, away_logo = "", ""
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

        a_tag = item.find("a", class_="football_item_team_info")
        detail_url = ""
        if a_tag:
            href = a_tag.get("href", "")
            if href.startswith("/"):
                detail_url = f"{BASE}{href}"
            elif href.startswith("http"):
                detail_url = href

        time_label = parse_match_time_vn(time_raw)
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


# ===================== SCRAPE DETAIL (PARALLEL) =====================

def fetch_stream_urls(detail_url: str) -> list:
    if not detail_url:
        return []
    try:
        html = fetch_page(detail_url)
    except Exception:
        return []
    if not html:
        return []

    urls = []
    soup = BeautifulSoup(html, "html.parser")

    # <video src>
    for v in soup.find_all("video"):
        src = v.get("src", "")
        if src and (".m3u8" in src or ".flv" in src or ".mp4" in src):
            urls.append(src)
        for s in v.find_all("source"):
            src = s.get("src", "")
            if src and (".m3u8" in src or ".flv" in src or ".mp4" in src):
                urls.append(src)

    # <source>
    for s in soup.find_all("source"):
        src = s.get("src", "")
        if src and (".m3u8" in src or ".flv" in src):
            urls.append(src)

    # <iframe>
    for f in soup.find_all("iframe"):
        src = f.get("src", "")
        if src and (".m3u8" in src or ".flv" in src or "player" in src):
            urls.append(src)

    # Regex di HTML/JS
    patterns = [
        r'(https?://[^"\'\s\\]+\.m3u8[^"\'\s\\]*)',
        r'(https?://[^"\'\s\\]+\.flv[^"\'\s\\]*)',
        r'(https?://[^"\'\s\\]+\.mp4[^"\'\s\\]*)',
        r'src\s*[:=]\s*["\']([^"\']+\.m3u8[^"\']*)["\']',
        r'src\s*[:=]\s*["\']([^"\']+\.flv[^"\']*)["\']',
    ]
    for pat in patterns:
        for url in re.findall(pat, html):
            url = html_mod.unescape(url).strip()
            if url.startswith("http") and url not in urls:
                urls.append(url)

    # Fetch iframe player
    for f in soup.find_all("iframe"):
        src = f.get("src", "")
        if src and not src.startswith("http"):
            src = urljoin(detail_url, src)
        if src and src.startswith("http") and "player" in src.lower():
            try:
                iframe_html = fetch_page(src)
                for pat in patterns:
                    for url in re.findall(pat, iframe_html):
                        url = html_mod.unescape(url).strip()
                        if url.startswith("http") and url not in urls:
                            urls.append(url)
            except Exception:
                pass

    return urls


def worker(idx: int, match: dict) -> list:
    """Worker untuk 1 match (dipanggil di thread)."""
    title = (
        f"{match['league']} {match['home']} "
        f"VS {match['away']} [{match['time_label']}]"
    )
    logo = match["home_logo"] or match["away_logo"]
    entries = []

    stream_urls = fetch_stream_urls(match["detail_url"])

    if stream_urls:
        for url in stream_urls:
            entries.append({
                "title": clean(title),
                "logo": logo,
                "league": match["league"],
                "url": url,
                "time_sort": match["time_sort"],
            })
    else:
        # Fallback: URL detail page
        entries.append({
            "title": clean(title),
            "logo": logo,
            "league": match["league"],
            "url": match["detail_url"],
            "time_sort": match["time_sort"],
        })

    done = len(entries)
    print(f"  [{idx}/{total_matches}] "
          f"{match['home']} vs {match['away']} "
          f"-> {done} stream")
    return entries


# ===================== GENERATE M3U =====================

def generate_m3u(all_entries: list) -> str:
    all_entries.sort(key=sort_key)
    lines = ["#EXTM3U"]
    seen = set()
    for e in all_entries:
        url = e["url"]
        if url in seen:
            continue
        seen.add(url)
        t = e["title"]
        logo = e["logo"]
        grp = e["league"]
        ref = get_stream_domain_referrer(url)
        ua = get_user_agent()
        lines.append(
            f'#EXTINF:-1 '
            f'tvg-id="" '
            f'tvg-name="{t}" '
            f'tvg-logo="{logo}" '
            f'group-title="{grp}",{t}'
        )
        lines.append(url)
        lines.append(f"#EXTVLCOPT:http-referrer={ref}")
        lines.append(f"#EXTVLCOPT:http-user-agent={ua}")
    return "\n".join(lines) + "\n"


# ===================== MAIN =====================

total_matches = 0  # global untuk progress


def main():
    global total_matches

    print("=" * 45)
    print("  M3U Generator - thuckhuyatv1.com")
    print("  curl_cffi + ThreadPool")
    print("=" * 45)

    # 1. Listing
    matches = fetch_all_matches()
    total_matches = len(matches)

    # 2. Detail (parallel)
    all_entries = []
    with ThreadPoolExecutor(max_workers=MAX_WORKERS) as pool:
        futures = {
            pool.submit(worker, i + 1, m): i
            for i, m in enumerate(matches)
        }
        for fut in as_completed(futures):
            try:
                result = fut.result()
                all_entries.extend(result)
            except Exception as e:
                print(f"  [!] Error: {e}")

    print(f"\n[*] Total entry: {len(all_entries)}")

    # 3. Generate
    m3u = generate_m3u(all_entries)
    out = Path(OUTPUT_FILE)
    out.write_text(m3u, encoding="utf-8")
    print(f"[OK] {out.resolve()}")
    print(f"     {out.stat().st_size / 1024:.1f} KB, "
          f"{len(all_entries)} entry")


if __name__ == "__main__":
    main()   
