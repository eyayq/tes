import requests
from bs4 import BeautifulSoup
from urllib.parse import urljoin, urlparse, parse_qs
from datetime import datetime, timedelta, timezone
from concurrent.futures import ThreadPoolExecutor, as_completed
import re
import time
import json

BASE = "https://rakettv.win"
WIB = timezone(timedelta(hours=7))
UTC = timezone.utc
UA = "Mozilla/5.0 (Linux; Android 10; K) AppleWebKit/537.36"
HEADERS = {
    "User-Agent": UA,
    "Accept": "application/json, text/plain, */*",
    "Accept-Language": "id-ID,id;q=0.5",
}
MAX_WORKERS = 5

SPORT_MAP = {
    "0": "Sepak Bola",
    "1": "Sepak Bola",
    "2": "Basket",
    "so-volleyball": "Bola Voli",
    "so-baseball": "Baseball",
    "so-golf": "Golf",
    "so-tennis": "Tennis",
    "so-f1": "Formula 1",
    "so-motogp": "MotoGP",
    "so-ufc": "UFC",
    "so-other": "Lainnya",
}

def get_soup(url):
    r = requests.get(url, headers=HEADERS, timeout=30)
    r.raise_for_status()
    return BeautifulSoup(r.text, "html.parser")

def get_json(url):
    r = requests.get(url, headers=HEADERS, timeout=30)
    r.raise_for_status()
    return r.json()

def ts_to_wib(ms_ts):
    """Unix ms → datetime WIB"""
    try:
        return datetime.fromtimestamp(ms_ts / 1000, tz=WIB)
    except:
        return datetime.now(WIB)

def scrape_matches():
    """Scrape halaman /sports → semua match dari prerender."""
    soup = get_soup(f"{BASE}/sports")
    matches = []

    # Ambil semua <li><a> di section "Live and upcoming matches"
    section = soup.select_one("section")
    if not section:
        return matches

    for li in section.select("li a"):
        href = li.get("href", "")
        if not href or "/sports/" not in href:
            continue

        # Parse query params
        parsed = urlparse(href)
        qs = parse_qs(parsed.query)
        sport_code = qs.get("sport", ["0"])[0]
        date_ms = qs.get("date", [None])[0]

        # Title dari teks link
        text = li.get_text(strip=True)
        # Format: "Liverpool vs Sunderland" — "Tường thuật · Live now"
        parts = text.split(" — ")
        title = parts[0].strip()
        status = parts[1].strip() if len(parts) > 1 else ""

        is_live = "live now" in status.lower()

        # Date
        if date_ms:
            dt_wib = ts_to_wib(int(date_ms))
        else:
            dt_wib = datetime.now(WIB)

        # League dari teks (bagian setelah " — " jika ada)
        league = ""
        if "·" in status:
            league = status.split("·")[-1].strip()

        full_url = urljoin(BASE, href)
        category = SPORT_MAP.get(sport_code, sport_code)

        matches.append({
            "title": title,
            "league": league,
            "is_live": is_live,
            "dt_wib": dt_wib,
            "url": full_url,
            "category": category,
            "sport_code": sport_code,
        })

    return matches

def extract_match_id(url):
    """Ambil ID match dari URL untuk API call."""
    path = urlparse(url).path
    # Pattern: /sports/soco-133277, /sports/rbtvm-2293469-13,
    # /sports/cola-...-6975lsn92m5igk2
    # Ambil slug terakhir
    slug = path.split("/")[-1]
    return slug

def try_fetch_stream_api(match_id, sport_code):
    """Coba beberapa pola API untuk stream data."""
    api_patterns = [
        f"{BASE}/api/match/{match_id}",
        f"{BASE}/api/sports/{match_id}",
        f"{BASE}/api/stream/{match_id}",
        f"{BASE}/api/v1/matches/{match_id}",
        f"https://streamdata.apk150.pro/streamdata/{match_id}.json",
    ]
    for api_url in api_patterns:
        try:
            data = get_json(api_url)
            if isinstance(data, dict) and ("sources" in data or "streams" in data):
                return data
        except:
            continue
    return None

def scrape_match_page(url):
    """Scrape halaman match untuk iframe/script stream."""
    soup = get_soup(url)
    streams = []
    player_domain = None

    # 1) Iframe
    for iframe in soup.find_all("iframe"):
        src = iframe.get("src", "")
        if src and src.startswith("http"):
            streams.append(src)
            d = urlparse(src).netloc
            if d and d != urlparse(BASE).netloc:
                player_domain = d

    # 2) Script - cari URL stream
    for script in soup.find_all("script"):
        txt = script.string or script.get_text() or ""
        for pat in [
            r'["\']?(?:url|src|file|source|stream|video|hls|dash|flv)["\']?\s*[:=]\s*["\']([^"\']+\.(?:m3u8|flv|mpd|ts|php)[^"\']*)["\']',
            r'["\']((?:https?://)[^"\']+\.(?:m3u8|flv|mpd|ts|php)[^"\']*)["\']',
        ]:
            for m in re.findall(pat, txt, re.I):
                full = urljoin(url, m.strip())
                if full not in streams:
                    streams.append(full)
                d = urlparse(full).netloc
                if d and d != urlparse(BASE).netloc:
                    player_domain = d

    # 3) JSON-LD atau data attribute
    for el in soup.find_all(attrs={"data-src": True}):
        src = el["data-src"]
        if src.startswith("http") and src not in streams:
            streams.append(src)

    return streams, player_domain

def process_match(m):
    """Thread-safe: fetch stream untuk 1 match."""
    try:
        match_id = extract_match_id(m["url"])

        # 1) Coba API
        data = try_fetch_stream_api(match_id, m["sport_code"])
        if data:
            streams = []
            for s in data.get("sources", data.get("streams", [])):
                url = s.get("source", s.get("url", "")) if isinstance(s, dict) else s
                if url.startswith("http"):
                    streams.append(url)
            if streams:
                pd = urlparse(streams[0]).netloc
                return m, streams, pd

        # 2) Fallback: scrape halaman match
        streams, pd = scrape_match_page(m["url"])
        return m, streams, pd
    except Exception as e:
        print(f"  [WARN] {m['title']}: {e}")
        return m, [], None

def build_m3u(all_matches, out="playlist.m3u"):
    all_matches.sort(key=lambda m: m["dt_wib"])
    lines = ["#EXTM3U"]
    total_streams = 0

    results = []
    with ThreadPoolExecutor(max_workers=MAX_WORKERS) as pool:
        futures = {pool.submit(process_match, m): m for m in all_matches}
        for fut in as_completed(futures):
            m, streams, pd = fut.result()
            results.append((m, streams, pd))

    results.sort(key=lambda x: x[0]["dt_wib"])

    for m, streams, player_domain in results:
        dt_wib = m["dt_wib"]
        t_str = dt_wib.strftime("%d-%m %H:%M")

        prefix = "🔴 LIVE - " if m["is_live"] else ""
        base_title = f"{prefix}{m['title']} [{m['league']}] ({t_str} WIB)"
        name = m["title"]
        group = f"{m['category']} - {m['league']}" if m["league"] else m["category"]
        logo = f"{BASE}/logo.png"
        referrer = f"https://{player_domain}/" if player_domain else m["url"]

        if streams:
            for i, stream_url in enumerate(streams):
                label = f" [CH{i+1}]" if len(streams) > 1 else ""
                title = f"{base_title}{label}"
                lines.append(
                    f'#EXTINF:-1 tvg-id="" tvg-name="{name}" '
                    f'tvg-logo="{logo}" group-title="{group}",{title}'
                )
                lines.append(f'#EXTVLCOPT:http-user-agent={UA}')
                lines.append(f'#EXTVLCOPT:http-referrer={referrer}')
                lines.append(stream_url)
                total_streams += 1
            print(f"  [OK] {m['title']} -> {len(streams)} stream")
        else:
            # Belum live, pakai URL halaman sebagai placeholder
            lines.append(
                f'#EXTINF:-1 tvg-id="" tvg-name="{name}" '
                f'tvg-logo="{logo}" group-title="{group}",{base_title}'
            )
            lines.append(f'#EXTVLCOPT:http-user-agent={UA}')
            lines.append(f'#EXTVLCOPT:http-referrer={m["url"]}')
            lines.append(m["url"])
            total_streams += 1
            print(f"  [SCHEDULE] {m['title']}")

    with open(out, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    print(f"\nSelesai: {total_streams} entry -> {out}")

def main():
    print("Scrape rakettv.win/sports ...")
    all_matches = scrape_matches()
    print(f"Total: {len(all_matches)} match\n")
    build_m3u(all_matches)

if __name__ == "__main__":
    main()   
