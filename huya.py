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
UA = "Mozilla/5.0 (Linux; Android 10; K) AppleWebKit/537.36"
HEADERS = {
    "User-Agent": UA,
    "Accept": "application/json, text/plain, */*",
    "Accept-Language": "id-ID,id;q=0.5",
}
MAX_WORKERS = 5

def get_soup(url):
    r = requests.get(url, headers=HEADERS, timeout=30)
    r.raise_for_status()
    return BeautifulSoup(r.text, "html.parser")

def get_json(url):
    r = requests.get(url, headers=HEADERS, timeout=30)
    r.raise_for_status()
    return r.json()

# ─── Scrape list match dari /sports ───

def scrape_matches():
    soup = get_soup(f"{BASE}/sports")
    matches = []
    section = soup.select_one("section")
    if not section:
        return matches

    for li in section.select("li a"):
        href = li.get("href", "")
        if not href or "/sports/" not in href:
            continue

        parsed = urlparse(href)
        qs = parse_qs(parsed.query)
        sport_code = qs.get("sport", ["0"])[0]
        date_ms = qs.get("date", [None])[0]

        text = li.get_text(strip=True)
        parts = text.split(" — ")
        title = parts[0].strip()
        status = parts[1].strip() if len(parts) > 1 else ""
        is_live = "live now" in status.lower()

        league = ""
        if "·" in status:
            league = status.split("·")[-1].strip()

        if date_ms:
            dt_wib = datetime.fromtimestamp(int(date_ms) / 1000, tz=WIB)
        else:
            dt_wib = datetime.now(WIB)

        full_url = urljoin(BASE, href)
        matches.append({
            "title": title,
            "league": league,
            "is_live": is_live,
            "dt_wib": dt_wib,
            "url": full_url,
            "sport_code": sport_code,
        })
    return matches

# ─── Parse JSON-LD dari halaman match ───

def parse_match_page(url):
    """Ambil metadata dari JSON-LD + coba ambil stream."""
    soup = get_soup(url)
    meta = {
        "name": "", "sport": "", "league": "",
        "start": None, "end": None, "streams": [],
        "player_domain": None,
    }

    # 1) JSON-LD → SportsEvent
    for script in soup.find_all("script", type="application/ld+json"):
        try:
            data = json.loads(script.string or "")
        except:
            continue
        if data.get("@type") == "SportsEvent":
            meta["name"] = data.get("name", "")
            meta["sport"] = data.get("sport", "")
            meta["start"] = data.get("startDate", "")
            meta["end"] = data.get("endDate", "")
            se = data.get("superEvent", {})
            meta["league"] = se.get("name", "") if isinstance(se, dict) else ""

    # 2) H1 fallback
    if not meta["name"]:
        h1 = soup.find("h1")
        if h1:
            meta["name"] = h1.get_text(strip=True).replace(" live stream", "")

    # 3) Coba ambil stream dari API
    match_id = urlparse(url).path.split("/")[-1]
    meta["streams"], meta["player_domain"] = try_get_streams(match_id, url)

    return meta

def try_get_streams(match_id, page_url):
    """Coba beberapa endpoint API untuk stream data."""
    api_patterns = [
        f"{BASE}/api/match/{match_id}",
        f"{BASE}/api/matches/{match_id}",
        f"{BASE}/api/sports/{match_id}",
        f"{BASE}/api/stream/{match_id}",
        f"{BASE}/api/v1/match/{match_id}",
        f"{BASE}/api/v1/matches/{match_id}",
        f"{BASE}/api/live/{match_id}",
        f"{BASE}/api/channels/{match_id}",
    ]
    for api_url in api_patterns:
        try:
            r = requests.get(api_url, headers=HEADERS, timeout=10)
            if r.status_code == 200:
                data = r.json()
                streams = []
                # Coba berbagai format response
                for key in ("sources", "streams", "channels", "data"):
                    arr = data.get(key, [])
                    if isinstance(arr, list):
                        for s in arr:
                            if isinstance(s, dict):
                                u = s.get("source") or s.get("url") or s.get("stream") or ""
                            else:
                                u = str(s)
                            if u.startswith("http"):
                                streams.append(u)
                    elif isinstance(arr, str) and arr.startswith("http"):
                        streams.append(arr)
                if streams:
                    pd = urlparse(streams[0]).netloc
                    print(f"    [API OK] {api_url}")
                    return streams, pd
        except:
            continue

    # Fallback: scrape iframe/script di halaman
    soup = get_soup(page_url)
    streams = []
    pd = None
    for iframe in soup.find_all("iframe"):
        src = iframe.get("src", "")
        if src.startswith("http"):
            streams.append(src)
            d = urlparse(src).netloc
            if d != urlparse(BASE).netloc:
                pd = d
    for script in soup.find_all("script"):
        txt = script.string or script.get_text() or ""
        for m in re.findall(
            r'["\']((?:https?://)[^"\']+\.(?:m3u8|flv|mpd)[^"\']*)["\']', txt
        ):
            if m not in streams:
                streams.append(m)
                d = urlparse(m).netloc
                if d != urlparse(BASE).netloc:
                    pd = d
    return streams, pd

# ─── Process per match (thread-safe) ───

def process_match(m):
    try:
        meta = parse_match_page(m["url"])
        return m, meta
    except Exception as e:
        print(f"  [WARN] {m['title']}: {e}")
        return m, None

# ─── Build M3U ───

def build_m3u(all_matches, out="playlist.m3u"):
    all_matches.sort(key=lambda m: m["dt_wib"])
    lines = ["#EXTM3U"]
    total = 0

    results = []
    with ThreadPoolExecutor(max_workers=MAX_WORKERS) as pool:
        futures = {pool.submit(process_match, m): m for m in all_matches}
        for fut in as_completed(futures):
            m, meta = fut.result()
            results.append((m, meta))

    results.sort(key=lambda x: x[0]["dt_wib"])

    for m, meta in results:
        if not meta:
            continue

        name = meta["name"] or m["title"]
        league = meta["league"] or m["league"]
        sport = meta["sport"] or m["sport_code"]

        # Date: dari JSON-LD startDate (ISO) atau dari list
        if meta["start"]:
            try:
                dt_wib = datetime.fromisoformat(
                    meta["start"].replace("Z", "+00:00")
                ).astimezone(WIB)
            except:
                dt_wib = m["dt_wib"]
        else:
            dt_wib = m["dt_wib"]
        t_str = dt_wib.strftime("%d-%m %H:%M")

        prefix = "🔴 LIVE - " if m["is_live"] else ""
        base_title = f"{prefix}{name} [{league}] ({t_str} WIB)"
        group = f"{sport} - {league}" if league else sport
        logo = f"{BASE}/logo.png"
        referrer = (
            f"https://{meta['player_domain']}/"
            if meta["player_domain"] else m["url"]
        )

        if meta["streams"]:
            for i, su in enumerate(meta["streams"]):
                label = f" [CH{i+1}]" if len(meta["streams"]) > 1 else ""
                lines.append(
                    f'#EXTINF:-1 tvg-id="" tvg-name="{name}" '
                    f'tvg-logo="{logo}" group-title="{group}",{base_title}{label}'
                )
                lines.append(f'#EXTVLCOPT:http-user-agent={UA}')
                lines.append(f'#EXTVLCOPT:http-referrer={referrer}')
                lines.append(su)
                total += 1
            print(f"  [OK] {name} -> {len(meta['streams'])} stream")
        else:
            lines.append(
                f'#EXTINF:-1 tvg-id="" tvg-name="{name}" '
                f'tvg-logo="{logo}" group-title="{group}",{base_title}'
            )
            lines.append(f'#EXTVLCOPT:http-user-agent={UA}')
            lines.append(f'#EXTVLCOPT:http-referrer={m["url"]}')
            lines.append(m["url"])
            total += 1
            print(f"  [SCHEDULE] {name}")

    with open(out, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    print(f"\nSelesai: {total} entry -> {out}")

def main():
    print("Scrape rakettv.win/sports ...")
    all_matches = scrape_matches()
    print(f"Total: {len(all_matches)} match\n")
    build_m3u(all_matches)

if __name__ == "__main__":
    main()   
