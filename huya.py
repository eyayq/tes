import requests
from bs4 import BeautifulSoup
from urllib.parse import urljoin, urlparse, parse_qs
from datetime import datetime, timedelta, timezone
from concurrent.futures import ThreadPoolExecutor, as_completed
import re
import time
import json

BASE = "https://bolasiar.yachts"
API_BASE = "https://streamdata.apk150.pro/streamdata"
WIB = timezone(timedelta(hours=7))
UA = "Mozilla/5.0 (Linux; Android 10; K) AppleWebKit/537.36"
HEADERS = {
    "User-Agent": UA,
    "Accept": "application/json, text/plain, */*",
    "Accept-Language": "id-ID,id;q=0.5",
}
MAX_WORKERS = 5

KATEGORI = {
    "football": "Sepak Bola",
    "basketball": "Basket",
    "tennis": "Tennis",
    "ice_hockey": "Hockey",
    "volleyball": "Bola Voli",
    "badminton": "Badminton",
    "ufc": "UFC",
    "boxing": "Boxing",
    "rugby": "Rugby",
    "cricket": "Cricket",
    "table_tennis": "Pingpong",
}

def get_soup(url):
    r = requests.get(url, headers=HEADERS, timeout=30)
    r.raise_for_status()
    return BeautifulSoup(r.text, "html.parser")

def get_json(url):
    r = requests.get(url, headers=HEADERS, timeout=30)
    r.raise_for_status()
    return r.json()

def parse_date_wib(date_str):
    try:
        dt = datetime.strptime(date_str.strip(), "%d %b %Y")
        return dt.replace(tzinfo=WIB)
    except:
        return datetime.now(WIB)

def parse_time_wib(time_str, date_dt):
    try:
        h, m = time_str.strip().split(":")
        return date_dt.replace(hour=int(h), minute=int(m), second=0)
    except:
        return date_dt

def extract_param_from_page(page_url):
    """Ambil param dari iframe src di halaman match."""
    soup = get_soup(page_url)
    for iframe in soup.find_all("iframe"):
        src = iframe.get("src", "")
        if "param=" in src:
            qs = parse_qs(urlparse(src).query)
            param = qs.get("param", [None])[0]
            if param:
                player_domain = urlparse(src).netloc
                return param, player_domain
    return None, None

def fetch_stream_data(param, player_domain):
    """Fetch JSON API, return list stream + metadata."""
    api_url = f"{API_BASE}/{param}.json"
    data = get_json(api_url)

    streams = []
    for s in data.get("sources", []):
        url = s.get("source", "")
        if url.startswith("http"):
            streams.append(url)

    home = data.get("homedata", {})
    away = data.get("awaydata", {})
    return {
        "streams": streams,
        "home": home.get("name", ""),
        "away": away.get("name", ""),
        "home_logo": home.get("logo", ""),
        "away_logo": away.get("logo", ""),
        "liga": data.get("liga", ""),
        "kickoff": data.get("kickoff", 0),
        "sport": data.get("sport", ""),
        "player_domain": player_domain,
    }

def scrape_kategori(cat_slug):
    url = f"{BASE}/{cat_slug}"
    soup = get_soup(url)
    matches = []
    current_date = datetime.now(WIB)
    current_date_str = ""

    for el in soup.select(".todayTitle, .date-p, a[href*='/live/']"):
        if el.name == "p" and el.get("class"):
            txt = el.get_text(strip=True)
            if "LIVE NOW" in txt.upper():
                current_date = datetime.now(WIB)
                current_date_str = "LIVE"
            elif el.get("class") and "todayTitle" in el.get("class", []):
                current_date = parse_date_wib(txt)
                current_date_str = txt
            continue

        if el.name == "a" and "/live/" in el.get("href", ""):
            detail = el.select_one(".detail")
            if not detail:
                continue

            home_p = detail.select_one(".home_team p")
            away_p = detail.select_one(".visit_team p")
            type_ps = detail.select(".type p")

            if not home_p or not away_p:
                continue

            home = home_p.get_text(strip=True)
            away = away_p.get_text(strip=True)

            league = ""
            match_time = ""
            is_live = False
            for p in type_ps:
                t = p.get_text(strip=True)
                if not t:
                    continue
                if re.match(r'^\d{1,2}:\d{2}$', t):
                    match_time = t
                elif t.upper() == "LIVE" or "LIVE NOW" in t.upper():
                    is_live = True
                elif "live" not in t.lower() and not t.startswith("http"):
                    league = t

            match_url = urljoin(BASE, el["href"])
            dt_wib = parse_time_wib(match_time, current_date) if match_time else current_date

            matches.append({
                "home": home,
                "away": away,
                "league": league,
                "time": match_time,
                "date_str": current_date_str,
                "dt_wib": dt_wib,
                "url": match_url,
                "category": KATEGORI.get(cat_slug, cat_slug),
                "is_live": is_live or current_date_str == "LIVE",
            })

    return matches

def process_match(m):
    """Thread-safe: ambil param → fetch JSON → return data."""
    try:
        param, player_domain = extract_param_from_page(m["url"])
        if not param:
            print(f"  [DEBUG] {m['home']} vs {m['away']} -> no param found")
            return m, None

        data = fetch_stream_data(param, player_domain)
        return m, data
    except Exception as e:
        print(f"  [WARN] {m['home']} vs {m['away']}: {e}")
        return m, None

def build_m3u(all_matches, out="playlist.m3u"):
    all_matches.sort(key=lambda m: m["dt_wib"])
    lines = ["#EXTM3U"]
    total_streams = 0

    results = []
    with ThreadPoolExecutor(max_workers=MAX_WORKERS) as pool:
        futures = {pool.submit(process_match, m): m for m in all_matches}
        for fut in as_completed(futures):
            m, data = fut.result()
            results.append((m, data))

    results.sort(key=lambda x: x[0]["dt_wib"])

    for m, data in results:
        if not data or not data["streams"]:
            continue

        # Override dari JSON (lebih akurat)
        home = data["home"] or m["home"]
        away = data["away"] or m["away"]
        logo = data["home_logo"] or data["away_logo"]
        liga = data["liga"] or m["league"]

        # Kickoff dari JSON (unix timestamp)
        if data["kickoff"]:
            dt_wib = datetime.fromtimestamp(data["kickoff"], tz=WIB)
        else:
            dt_wib = m["dt_wib"]
        t_str = dt_wib.strftime("%d-%m %H:%M")

        # LIVE di awal
        prefix = "LIVE - " if m["is_live"] else ""
        base_title = f"{prefix}{home} vs {away} [{liga}] ({t_str} WIB)"
        name = f"{home} vs {away}"
        group = f"{m['category']} - {liga}"
        referrer = f"https://{data['player_domain']}/" if data["player_domain"] else m["url"]

        for i, stream_url in enumerate(data["streams"]):
            label = f" [CH{i+1}]" if len(data["streams"]) > 1 else ""
            title = f"{base_title}{label}"

            lines.append(
                f'#EXTINF:-1 tvg-id="" tvg-name="{name}" '
                f'tvg-logo="{logo}" group-title="{group}",{title}'
            )
            lines.append(f'#EXTVLCOPT:http-user-agent={UA}')
            lines.append(f'#EXTVLCOPT:http-referrer={referrer}')
            lines.append(stream_url)
            total_streams += 1

        print(f"  [OK] {home} vs {away} -> {len(data['streams'])} stream")

    with open(out, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    print(f"\nSelesai: {total_streams} stream -> {out}")

def main():
    all_matches = []
    for slug, label in KATEGORI.items():
        print(f"Scrape: {label} ...")
        try:
            ms = scrape_kategori(slug)
            print(f"  {len(ms)} match ditemukan")
            all_matches.extend(ms)
        except Exception as e:
            print(f"  [ERROR] {e}")
        time.sleep(1)

    print(f"\nTotal: {len(all_matches)} match. Generate M3U (paralel)...")
    build_m3u(all_matches)

if __name__ == "__main__":
    main()   
