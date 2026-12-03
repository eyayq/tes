#!/usr/bin/env python3
"""
Scraper M3U Yalla Shoot
- curl_cffi untuk fetch cepat
- Playwright sebagai fallback (Cloudflare/JS challenge)
- ThreadPoolExecutor untuk paralel
- Hanya output m3u8 / flv / mpd
"""

import re
import time
import threading
from datetime import datetime, timedelta, timezone
from concurrent.futures import ThreadPoolExecutor, as_completed
from bs4 import BeautifulSoup
from curl_cffi import requests
from urllib.parse import urlparse

# ─── Konfigurasi ──────────────────────────────────────────
UA = ("Mozilla/5.0 (Linux; Android 10; K) "
      "AppleWebKit/537.36 (KHTML, like Gecko) "
      "Chrome/158.0.0.0 Mobile Safari/537.36")
BASE_URL = "https://yalla-shoot.direct"
MATCHES_URL = f"{BASE_URL}/matches-today/"
OUTPUT = "playlist.m3u"
DELAY = 1.0
MAX_WORKERS = 5  # jumlah thread paralel

# Riyadh = UTC+3, WIB = UTC+7
RIYADH_TZ = timezone(timedelta(hours=3))
WIB_TZ = timezone(timedelta(hours=7))

# ─── Regex ────────────────────────────────────────────────
STREAM_RE = re.compile(
    r'(https?://[^\s"\'<>\\]+\.(?:m3u8|flv|mpd)(?:\?[^\s"\'<>\\]*)?)',
    re.IGNORECASE
)
PHP_RE = re.compile(
    r'(https?://[^\s"\'<>\\]+\.php(?:\?[^\s"\'<>\\]*)?)',
    re.IGNORECASE
)

# ─── Sesi curl_cffi ───────────────────────────────────────
session = requests.Session(impersonate="chrome")
session.headers.update({
    "User-Agent": UA,
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "id-ID,id;q=0.8",
})

# ─── Playwright (fallback) ────────────────────────────────
_playwright_lock = threading.Lock()
_pw = None
_browser = None


def get_browser():
    """Inisialisasi Playwright (lazy, thread-safe)."""
    global _pw, _browser
    with _playwright_lock:
        if _browser is None:
            from playwright.sync_api import sync_playwright
            _pw = sync_playwright().start()
            _browser = _pw.chromium.launch(
                headless=True,
                args=["--disable-blink-features=AutomationControlled"]
            )
        return _browser


def fetch_playwright(url: str, referer: str = None) -> str:
    """Fetch halaman dengan Playwright (bypass Cloudflare/JS)."""
    browser = get_browser()
    context = browser.new_context(
        user_agent=UA,
        extra_http_headers={"Referer": referer} if referer else {}
    )
    page = context.new_page()
    try:
        page.goto(url, wait_until="networkidle", timeout=30000)
        html = page.content()
    finally:
        page.close()
        context.close()
    return html


# ─── Fetch utama ──────────────────────────────────────────
def fetch(url: str, referer: str = None) -> str:
    """Fetch dengan curl_cffi, fallback ke Playwright."""
    try:
        headers = {}
        if referer:
            headers["Referer"] = referer
        r = session.get(url, headers=headers, timeout=15)
        r.raise_for_status()
        # Deteksi Cloudflare challenge
        if "cf-challenge" in r.text or "Just a moment" in r.text:
            print(f"    [CF] Fallback ke Playwright: {url}")
            return fetch_playwright(url, referer)
        time.sleep(DELAY)
        return r.text
    except Exception as e:
        print(f"    [WARN] curl gagal, coba Playwright: {url}")
        try:
            return fetch_playwright(url, referer)
        except Exception as e2:
            raise RuntimeError(f"Gagal fetch {url}: {e2}")


# ─── Parse waktu ──────────────────────────────────────────
def parse_waktu_riyadh(time_str: str) -> datetime:
    """Konversi '11:00 PM' (Riyadh) → datetime WIB."""
    dt = datetime.strptime(time_str.strip(), "%I:%M %p")
    now = datetime.now(RIYADH_TZ)
    dt = dt.replace(year=now.year, month=now.month,
                    day=now.day, tzinfo=RIYADH_TZ)
    return dt.astimezone(WIB_TZ)


# ─── Scraping match ───────────────────────────────────────
def scrape_matches() -> list[dict]:
    """Ambil semua match dari halaman utama."""
    html = fetch(MATCHES_URL, referer=BASE_URL + "/")
    soup = BeautifulSoup(html, "html.parser")
    matches = []

    for card in soup.select("div.AY_Match"):
        teams = card.select("div.TM_Name")
        if len(teams) < 2:
            continue

        team1 = teams[0].get_text(strip=True)
        team2 = teams[1].get_text(strip=True)

        logos = card.select("div.TM_Logo img")
        logo = logos[0].get("data-src", "") if logos else ""

        time_el = card.select_one("span.MT_Time")
        time_str = time_el.get_text(strip=True) if time_el else "00:00 AM"

        tour_el = card.select_one("div.TourName")
        liga = tour_el.get_text(strip=True) if tour_el else "Lainnya"

        link_el = card.select_one("a[href]")
        player_url = link_el["href"] if link_el else ""

        if not player_url or player_url == "/":
            continue

        matches.append({
            "tim1": team1,
            "tim2": team2,
            "logo": logo,
            "dt_wib": parse_waktu_riyadh(time_str),
            "liga": liga,
            "player_url": player_url,
        })

    return matches


# ─── Intercept .php ───────────────────────────────────────
def intercept_php(php_url: str, referrer: str, seen: set, streams: list):
    """Fetch .php → ekstrak m3u8/flv/mpd di dalamnya."""
    try:
        html = fetch(php_url, referer=referrer)
        for m in STREAM_RE.finditer(html):
            url = m.group(1).strip()
            if url not in seen:
                seen.add(url)
                streams.append({"url": url, "ref": referrer})
    except Exception:
        pass


# ─── Ekstrak stream ───────────────────────────────────────
def extract_streams(player_url: str) -> list[dict]:
    """
    Alur: web player → iframe → player → stream
    Jika curl gagal / tidak dapat iframe → Playwright
    """
    streams = []
    seen = set()

    # Step 1: Fetch halaman web player
    try:
        html = fetch(player_url, referer=BASE_URL + "/")
    except Exception as e:
        print(f"    [GAGAL] {player_url}: {e}")
        return streams

    soup = BeautifulSoup(html, "html.parser")

    # Step 2: Kumpulkan URL iframe + video-serv
    iframe_urls = []
    for iframe in soup.select("iframe[src]"):
        src = iframe.get("src", "")
        if src.startswith("http"):
            iframe_urls.append(src)
    for a in soup.select(".video-serv a[href]"):
        href = a.get("href", "")
        if href.startswith("http") and href not in iframe_urls:
            iframe_urls.append(href)

    # Fallback: jika tidak ada iframe, coba Playwright
    if not iframe_urls:
        print(f"    [PW] Tidak ada iframe, coba Playwright: {player_url}")
        try:
            pw_html = fetch_playwright(player_url, referer=BASE_URL + "/")
            pw_soup = BeautifulSoup(pw_html, "html.parser")
            for iframe in pw_soup.select("iframe[src]"):
                src = iframe.get("src", "")
                if src.startswith("http"):
                    iframe_urls.append(src)
            for a in pw_soup.select(".video-serv a[href]"):
                href = a.get("href", "")
                if href.startswith("http") and href not in iframe_urls:
                    iframe_urls.append(href)
        except Exception:
            pass

    if not iframe_urls:
        return streams

    # Step 3: Fetch tiap player, ekstrak stream
    for iframe_url in iframe_urls:
        try:
            player_html = fetch(iframe_url, referer=player_url)
        except Exception:
            continue

        parsed = urlparse(iframe_url)
        referrer = f"{parsed.scheme}://{parsed.netloc}/"

        # Stream langsung (m3u8/flv/mpd)
        for m in STREAM_RE.finditer(player_html):
            url = m.group(1).strip()
            if url not in seen:
                seen.add(url)
                streams.append({"url": url, "ref": referrer})

        # Intercept .php → cari stream di dalamnya
        for m in PHP_RE.finditer(player_html):
            php_url = m.group(1).strip()
            if php_url in seen:
                continue
            seen.add(php_url)
            intercept_php(php_url, referrer, seen, streams)

        # Variasi ?serv=1..8
        base = iframe_url.split("?")[0]
        for serv in range(1, 9):
            serv_url = f"{base}?serv={serv}"
            if serv_url == iframe_url:
                continue
            try:
                serv_html = fetch(serv_url, referer=player_url)
                for m in STREAM_RE.finditer(serv_html):
                    url = m.group(1).strip()
                    if url not in seen:
                        seen.add(url)
                        streams.append({"url": url, "ref": referrer})
                for m in PHP_RE.finditer(serv_html):
                    php_url = m.group(1).strip()
                    if php_url in seen:
                        continue
                    seen.add(php_url)
                    intercept_php(php_url, referrer, seen, streams)
            except Exception:
                continue

    return streams


# ─── Proses 1 match (dipanggil dari thread) ───────────────
def proses_match(match: dict) -> list[dict]:
    """Proses 1 match → kembalikan list entry M3U."""
    nama = f"{match['tim1']} vs {match['tim2']}"
    dt = match["dt_wib"]
    label = dt.strftime("%H:%M %d/%m")
    judul = f"{nama} ({label} WIB)"

    print(f"  [{nama}] → {match['player_url']}")
    streams = extract_streams(match["player_url"])

    entries = []
    if not streams:
        # Fallback: pakai player_url sebagai stream
        entries.append({
            "dt": dt, "nama": judul,
            "logo": match["logo"], "grup": match["liga"],
            "url": match["player_url"], "ref": match["player_url"],
        })
    else:
        for i, s in enumerate(streams):
            suffix = f" [S{i+1}]" if len(streams) > 1 else ""
            entries.append({
                "dt": dt, "nama": judul + suffix,
                "logo": match["logo"], "grup": match["liga"],
                "url": s["url"], "ref": s["ref"],
            })
    return entries


# ─── Generate M3U ─────────────────────────────────────────
def generate_m3u(matches: list[dict]) -> str:
    """Proses semua match paralel, urutkan by WIB, tulis M3U."""
    all_entries = []

    # Paralel dengan ThreadPoolExecutor
    with ThreadPoolExecutor(max_workers=MAX_WORKERS) as pool:
        futures = {pool.submit(proses_match, m): m for m in matches}
        for fut in as_completed(futures):
            try:
                all_entries.extend(fut.result())
            except Exception as e:
                m = futures[fut]
                print(f"  [ERROR] {m['tim1']} vs {m['tim2']}: {e}")

    # Urutkan berdasarkan jam WIB
    all_entries.sort(key=lambda x: x["dt"])

    # Tulis M3U
    lines = ["#EXTM3U"]
    for e in all_entries:
        lines.append(
            f'#EXTINF:-1 tvg-logo="{e["logo"]}" '
            f'group-title="{e["grup"]}",{e["nama"]}'
        )
        lines.append(f'#EXTVLCOPT:http-user-agent={UA}')
        lines.append(f'#EXTVLCOPT:http-referrer={e["ref"]}')
        lines.append(e["url"])
        lines.append("")

    return "\n".join(lines)


# ─── Main ─────────────────────────────────────────────────
def main():
    print("=" * 50)
    print("  YALLA SHOOT M3U SCRAPER")
    print("  curl_cffi + Playwright + ThreadPool")
    print("=" * 50)

    print("\n🔍 Scraping match...")
    matches = scrape_matches()
    print(f"   Ditemukan: {len(matches)} match\n")

    if not matches:
        print("Tidak ada match. Keluar.")
        return

    print(f"📡 Ekstrak stream ({MAX_WORKERS} thread)...\n")
    m3u = generate_m3u(matches)

    with open(OUTPUT, "w", encoding="utf-8") as f:
        f.write(m3u)

    jumlah = m3u.count("#EXTINF")
    print(f"\n✅ Selesai! → {OUTPUT}")
    print(f"   Total entry: {jumlah}")


if __name__ == "__main__":
    main()   
