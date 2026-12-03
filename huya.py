from curl_cffi import requests as cr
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
IMPERSONATE = "chrome"  # TLS fingerprint Chrome
MAX_WORKERS = 5

def get_soup(url):
    r = cr.get(url, impersonate=IMPERSONATE, timeout=30)
    r.raise_for_status()
    return BeautifulSoup(r.text, "html.parser")

def get_json(url):
    r = cr.get(url, impersonate=IMPERSONATE, timeout=15)
    if r.status_code != 200:
        return None
    try:
        return r.json()
    except:
        return None

def get_raw(url):
    r = cr.get(url, impersonate=IMPERSONATE, timeout=15)
    return r

# ─── Scrape list match (HANYA LIVE) ───

def scrape_matches():
    soup = get_soup(f"{BASE}/sports")
    matches = []
    section = soup.select_one("section")
    if not section:
        return matches

    for li in section.select("li"):
        a = li.select_one("a")
        if not a:
            continue
        href = a.get("href", "")
        if not href or "/sports/" not in href:
            continue

        li_text = li.get_text(" ", strip=True)
        if "live now" not in li_text.lower():
            continue

        parsed = urlparse(href)
        qs = parse_qs(parsed.query)
        sport_code = qs.get("sport", ["0"])[0]
        date_ms = qs.get("date", [None])[0]

        title = a.get_text(strip=True)
        league = ""
        if "·" in li_text:
            league = li_text.split("·")[-1].strip()
            if "live now" in league.lower():
                league = ""

        if date_ms:
            dt_wib = datetime.fromtimestamp(int(date_ms) / 1000, tz=WIB)
        else:
            dt_wib = datetime.now(WIB)

        full_url = urljoin(BASE, href)
        matches.append({
            "title": title,
            "league": league,
            "is_live": True,
            "dt_wib": dt_wib,
            "url": full_url,
            "sport_code": sport_code,
        })
    return matches

# ─── Parse halaman match ───

def parse_match_page(url):
    soup = get_soup(url)
    meta = {
        "name": "", "sport": "", "league": "",
        "start": None, "end": None,
        "streams": [], "player_domain": None,
    }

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

    if not meta["name"]:
        h1 = soup.find("h1")
        if h1:
            meta["name"] = h1.get_text(strip=True).replace(" live stream", "")

    match_id = urlparse(url).path.split("/")[-1]
    meta["streams"], meta["player_domain"] = try_get_streams(match_id, url)
    return meta

def try_get_streams(match_id, page_url):
    # Banyak pola API yang dicoba
    api_patterns = [
        f"{BASE}/api/match/{match_id}",
        f"{BASE}/api/matches/{match_id}",
        f"{BASE}/api/sports/{match_id}",
        f"{BASE}/api/stream/{match_id}",
        f"{BASE}/api/v1/match/{match_id}",
        f"{BASE}/api/v1/matches/{match_id}",
        f"{BASE}/api/live/{match_id}",
        f"{BASE}/api/channels/{match_id}",
        f"{BASE}/api/streams/{match_id}",
        f"{BASE}/api/player/{match_id}",
        f"{BASE}/api/source/{match_id}",
        f"{BASE}/api/sources/{match_id}",
        f"{BASE}/api/match/{match_id}/streams",
        f"{BASE}/api/match/{match_id}/channels",
        f"{BASE}/api/match/{match_id}/sources",
    ]

    for api_url in api_patterns:
        data = get_json(api_url)
        if not data:
            continue
        streams = extract_streams_from_json(data)
        if streams:
            pd = urlparse(streams[0]).netloc
            print(f"    [API OK] {api_url}")
            return streams, pd

    # Fallback: scrape HTML (iframe/script)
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

def extract_streams_from_json(data):
    """Cari URL stream dari berbagai format JSON."""
    streams = []
    if not isinstance(data, dict):
        return streams

    # Langsung di root
    for key in ("sources", "streams", "channels", "data", "result"):
        arr = data.get(key)
        if isinstance(arr, list):
            for s in arr:
                u = ""
                if isinstance(s, dict):
                    u = (s.get("source") or s.get("url") or
                         s.get("stream") or s.get("file") or "")
                elif isinstance(s, str):
                    u = s
                if u.startswith("http"):
                    streams.append(u)
        elif isinstance(arr, str) and arr.startswith("http"):
            streams.append(arr)

    # Nested: data.sources, data.data.sources, dll
    for v in data.values():
        if isinstance(v, dict):
            sub = extract_streams_from_json(v)
            streams.extend(sub)

    return streams

# ─── Process per match ───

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

    if not all_matches:
        print("Tidak ada match live.")
        with open(out, "w", encoding="utf-8") as f:
            f.write("#EXTM3U\n")
        return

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

        base_title = f"🔴 LIVE - {name} [{league}] ({t_str} WIB)"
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
            print(f"  [LIVE-NO-STREAM] {name}")

    with open(out, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    print(f"\nSelesai: {total} entry -> {out}")

def main():
    print("Scrape rakettv.win/sports (LIVE only) ...")
    all_matches = scrape_matches()
    print(f"Match live: {len(all_matches)}\n")
    build_m3u(all_matches)

if __name__ == "__main__":
    main()   
