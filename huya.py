#!/usr/bin/env python3
"""
Scraper M3U Yalla Shoot — yalla5.space
Scrape SEMUA match (termasuk finished)
curl_cffi + Playwright (1 thread) + ThreadPool
"""

import re
import sys
import time
import threading
import queue
from datetime import datetime, timedelta, timezone
from concurrent.futures import ThreadPoolExecutor, as_completed
from bs4 import BeautifulSoup
from curl_cffi import requests
from urllib.parse import urlparse

# ─── Konfigurasi ──────────────────────────────────────────
UA = ("Mozilla/5.0 (Linux; Android 10; K) "
      "AppleWebKit/537.36 (KHTML, like Gecko) "
      "Chrome/158.0.0.0 Mobile Safari/537.36")
BASE_URL = "https://yalla5.space"
MATCHES_URLS = [
    f"{BASE_URL}/matches-today/",
    f"{BASE_URL}/matches-tomorrow/",
]
OUTPUT = "playlist.m3u"
DELAY = 1.0
MAX_WORKERS = 4
LOOP_SECONDS = 0

CAIRO_TZ = timezone(timedelta(hours=2))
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

# ═══════════════════════════════════════════════════════════
# PLAYWRIGHT — 1 THREAD VIA QUEUE
# ═══════════════════════════════════════════════════════════
_pw_queue = queue.Queue()
_pw_ready = threading.Event()


def _pw_worker():
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        browser = p.chromium.launch(
            headless=True,
            args=["--disable-blink-features=AutomationControlled"]
        )
        _pw_ready.set()
        while True:
            item = _pw_queue.get()
            if item is None:
                break
            url, referer, result_q = item
            try:
                ctx = browser.new_context(
                    user_agent=UA,
                    extra_http_headers={"Referer": referer} if referer else {}
                )
                page = ctx.new_page()
                page.goto(url, wait_until="networkidle", timeout=30000)
                html = page.content()
                page.close()
                ctx.close()
                result_q.put(("ok", html))
            except Exception as e:
                result_q.put(("error", str(e)))
        browser.close()


_pw_thread = threading.Thread(target=_pw_worker, daemon=True)
_pw_thread.start()
_pw_ready.wait(timeout=30)


def fetch_playwright(url: str, referer: str = None) -> str:
    result_q = queue.Queue()
    _pw_queue.put((url, referer, result_q))
    status, data = result_q.get(timeout=45)
    if status == "error":
        raise RuntimeError(f"Playwright gagal: {data}")
    return data


# ─── Fetch utama ──────────────────────────────────────────
def fetch(url: str, referer: str = None) -> str:
    try:
        headers = {"Referer": referer} if referer else {}
        r = session.get(url, headers=headers, timeout=15)
        r.raise_for_status()
        text = r.text
        if "cf-challenge" in text or "Just a moment" in text:
            print(f"      [CF] → Playwright")
            return fetch_playwright(url, referer)
        time.sleep(DELAY)
        return text
    except Exception as e:
        print(f"      [curl gagal] → Playwright: {e}")
        return fetch_playwright(url, referer)


# ─── Parse waktu ──────────────────────────────────────────
def parse_waktu(time_str: str) -> datetime:
    time_str = time_str.strip()
    try:
        dt = datetime.strptime(time_str, "%H:%M")
    except ValueError:
        dt = datetime.strptime(time_str, "%I:%M %p")
    now = datetime.now(CAIRO_TZ)
    dt = dt.replace(year=now.year, month=now.month,
                    day=now.day, tzinfo=CAIRO_TZ)
    return dt.astimezone(WIB_TZ)


# ─── Scrape match ─────────────────────────────────────────
def scrape_halaman(url: str) -> list[dict]:
    html = fetch(url, referer=BASE_URL + "/")
    soup = BeautifulSoup(html, "html.parser")
    matches = []

    for card in soup.select("div.AY_Match"):
        teams = card.select("div.TM_Name")
        if len(teams) < 2:
            continue

        logos = card.select("div.TM_Logo img")
        logo = logos[0].get("data-src", "") if logos else ""

        time_el = card.select_one("span.MT_Time")
        time_str = time_el.get_text(strip=True) if time_el else "00:00"

        # Status
        status = "unknown"
        for cls in card.get("class", []):
            if cls in ("live", "finished", "comming-soon",
                       "comming", "started", "gools", "not-started"):
                status = cls
                break

        # Skor
        skor = ""
        result_el = card.select_one("span.MT_Result")
        if result_el:
            goals = result_el.select("span.RS-goals")
            if len(goals) == 2:
                skor = f"{goals[0].get_text(strip=True)}-{goals[1].get_text(strip=True)}"

        # Tournament
        liga = "Lainnya"
        info_div = card.select_one("div.MT_Info")
        if info_div:
            lis = info_div.select("li span")
            if len(lis) >= 1:
                liga = lis[-1].get_text(strip=True)
        if liga == "Lainnya":
            tour_el = card.select_one("div.TourName")
            if tour_el:
                liga = tour_el.get_text(strip=True)

        # Player link
        link_el = card.select_one("a[href]")
        player_url = link_el["href"] if link_el else ""

        matches.append({
            "tim1": teams[0].get_text(strip=True),
            "tim2": teams[1].get_text(strip=True),
            "logo": logo,
            "dt": parse_waktu(time_str),
            "liga": liga,
            "status": status,
            "skor": skor,
            "player_url": player_url,
        })
    return matches


def scrape_matches() -> list[dict]:
    all_matches = []
    seen_keys = set()

    for url in MATCHES_URLS:
        print(f"   Fetch: {url}")
        try:
            page_matches = scrape_halaman(url)
            for m in page_matches:
                key = f"{m['tim1']}_{m['tim2']}"
                if key not in seen_keys:
                    seen_keys.add(key)
                    all_matches.append(m)
        except Exception as e:
            print(f"   [ERROR] {url}: {e}")

    return all_matches


# ─── Ekstrak stream dari HTML ─────────────────────────────
def ekstrak_stream(html: str, referrer: str,
                   seen: set, streams: list):
    for m in STREAM_RE.finditer(html):
        url = m.group(1).strip()
        if url not in seen:
            seen.add(url)
            streams.append({"url": url, "ref": referrer})

    for m in PHP_RE.finditer(html):
        php_url = m.group(1).strip()
        if php_url in seen:
            continue
        seen.add(php_url)
        try:
            php_html = fetch(php_url, referer=referrer)
            for sm in STREAM_RE.finditer(php_html):
                real = sm.group(1).strip()
                if real not in seen:
                    seen.add(real)
                    streams.append({"url": real, "ref": referrer})
        except Exception:
            pass


# ─── Ekstrak stream ───────────────────────────────────────
def extract_streams(player_url: str) -> list[dict]:
    streams = []
    seen = set()

    try:
        html = fetch(player_url, referer=BASE_URL + "/")
    except Exception as e:
        print(f"    [GAGAL] {player_url}: {e}")
        return streams

    soup = BeautifulSoup(html, "html.parser")

    player_urls = []
    for iframe in soup.select("iframe[src]"):
        src = iframe.get("src", "")
        if src.startswith("http"):
            player_urls.append(src)
    for a in soup.select(".video-serv a[href]"):
        href = a.get("href", "")
        if href.startswith("http") and href not in player_urls:
            player_urls.append(href)

    if not player_urls:
        print(f"    [PW] Tidak ada iframe, coba Playwright")
        try:
            pw_html = fetch_playwright(player_url, referer=BASE_URL + "/")
            pw_soup = BeautifulSoup(pw_html, "html.parser")
            for iframe in pw_soup.select("iframe[src]"):
                src = iframe.get("src", "")
                if src.startswith("http"):
                    player_urls.append(src)
            for a in pw_soup.select(".video-serv a[href]"):
                href = a.get("href", "")
                if href.startswith("http") and href not in player_urls:
                    player_urls.append(href)
        except Exception as e:
            print(f"    [PW GAGAL] {e}")

    if not player_urls:
        return streams

    print(f"    Players: {len(player_urls)}")

    for p_url in player_urls:
        try:
            p_html = fetch(p_url, referer=player_url)
        except Exception:
            try:
                p_html = fetch_playwright(p_url, referer=player_url)
            except Exception:
                continue

        parsed = urlparse(p_url)
        referrer = f"{parsed.scheme}://{parsed.netloc}/"
        print(f"    → {p_url} ({len(p_html)} bytes)")
        ekstrak_stream(p_html, referrer, seen, streams)

        base = p_url.split("?")[0]
        for serv in range(1, 9):
            serv_url = f"{base}?serv={serv}"
            if serv_url == p_url:
                continue
            try:
                s_html = fetch(serv_url, referer=player_url)
                ekstrak_stream(s_html, referrer, seen, streams)
            except Exception:
                continue

    return streams


# ─── Proses 1 match ───────────────────────────────────────
def proses_match(match: dict) -> list[dict]:
    nama = f"{match['tim1']} vs {match['tim2']}"
    dt = match["dt"]
    label = dt.strftime("%H:%M %d/%m")
    skor = f" [{match['skor']}]" if match["skor"] else ""
    judul = f"{nama} ({label} WIB){skor}"

    # Jika tidak ada player URL → tetap masuk M3U dengan URL kosong
    if not match["player_url"] or match["player_url"] == "/":
        print(f"  [{nama}] → {match['status']} — tanpa player URL")
        return [{
            "dt": dt,
            "nama": judul,
            "logo": match["logo"],
            "grup": match["liga"],
            "url": "",
            "ref": BASE_URL + "/",
        }]

    print(f"\n  [{nama}] → {match['status']}")
    streams = extract_streams(match["player_url"])

    if not streams:
        print(f"    [KOSONG] Tanpa stream")
        return [{
            "dt": dt,
            "nama": judul,
            "logo": match["logo"],
            "grup": match["liga"],
            "url": match["player_url"],
            "ref": match["player_url"],
        }]

    entries = []
    for i, s in enumerate(streams):
        suffix = f" [S{i+1}]" if len(streams) > 1 else ""
        entries.append({
            "dt": dt,
            "nama": judul + suffix,
            "logo": match["logo"],
            "grup": match["liga"],
            "url": s["url"],
            "ref": s["ref"],
        })
    print(f"    → {len(entries)} stream ✅")
    return entries


# ─── Generate M3U ─────────────────────────────────────────
def generate_m3u(matches: list[dict]) -> str:
    all_entries = []

    with ThreadPoolExecutor(max_workers=MAX_WORKERS) as pool:
        futures = {pool.submit(proses_match, m): m for m in matches}
        for fut in as_completed(futures):
            try:
                all_entries.extend(fut.result())
            except Exception as e:
                m = futures[fut]
                print(f"  [ERROR] {m['tim1']} vs {m['tim2']}: {e}")

    all_entries.sort(key=lambda x: x["dt"])

    lines = ["#EXTM3U"]
    for e in all_entries:
        lines.append(
            f'#EXTINF:-1 tvg-logo="{e["logo"]}" '
            f'group-title="{e["grup"]}",{e["nama"]}'
        )
        lines.append(f'#EXTVLCOPT:http-user-agent={UA}')
        lines.append(f'#EXTVLCOPT:http-referrer={e["ref"]}')
        if e["url"]:
            lines.append(e["url"])
        lines.append("")

    return "\n".join(lines)


# ─── Main ─────────────────────────────────────────────────
def main():
    global LOOP_SECONDS
    if "--loop" in sys.argv:
        idx = sys.argv.index("--loop")
        if idx + 1 < len(sys.argv):
            LOOP_SECONDS = int(sys.argv[idx + 1])

    while True:
        print("=" * 45)
        print("  YALLA SHOOT M3U SCRAPER")
        print(f"  Domain: {BASE_URL}")
        print(f"  Waktu: {datetime.now(WIB_TZ).strftime('%H:%M WIB')}")
        print("  Mode: SEMUA match (termasuk finished)")
        print("=" * 45)

        print("\n🔍 Scraping match...")
        matches = scrape_matches()
        total = len(matches)
        with_url = sum(1 for m in matches
                       if m["player_url"] and m["player_url"] != "/")
        print(f"   Total: {total} | Dengan player: {with_url}")
        print(f"   Tanpa player: {total - with_url}\n")

        print(f"📡 Proses match ({MAX_WORKERS} thread)...\n")
        m3u = generate_m3u(matches)

        with open(OUTPUT, "w", encoding="utf-8") as f:
            f.write(m3u)

        jumlah = m3u.count("#EXTINF")
        print(f"\n✅ Selesai! → {OUTPUT}")
        print(f"   Total entry: {jumlah}")

        if LOOP_SECONDS == 0:
            break

        print(f"\n⏳ Loop: {LOOP_SECONDS} detik... (Ctrl+C stop)")
        try:
            time.sleep(LOOP_SECONDS)
        except KeyboardInterrupt:
            print("\n👋 Stop.")
            break

    _pw_queue.put(None)
    _pw_thread.join(timeout=5)


if __name__ == "__main__":
    main()   
