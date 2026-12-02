import requests
from bs4 import BeautifulSoup
from urllib.parse import urljoin, urlparse, parse_qs
from datetime import datetime, timedelta, timezone
from concurrent.futures import ThreadPoolExecutor, as_completed
import re
import time
import base64

BASE = "https://bolasiar.yachts"
WIB = timezone(timedelta(hours=7))
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
HEADERS = {"User-Agent": UA, "Accept-Language": "id-ID,id;q=0.9"}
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

def b64_decode(s):
    try:
        return base64.b64decode(s).decode("utf-8", "ignore")
    except Exception:
        return ""

def decode_mirror_option(val):
    html = b64_decode(val)
    if not html:
        return None, None
    m = re.search(r'src="([^"]+)"', html)
    if not m:
        return None, None
    iframe_src = m.group(1)
    player_domain = urlparse(iframe_src).netloc
    parsed = urlparse(iframe_src)
    qs = parse_qs(parsed.query)
    src_param = qs.get("src", [None])[0]
    if src_param:
        stream_url = b64_decode(src_param)
        if stream_url.startswith("http"):
            return stream_url, player_domain
    if iframe_src.startswith("http"):
        return iframe_src, player_domain
    return None, None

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

def is_valid_stream(url):
    path = urlparse(url).path.lower()
    if any(path.endswith(e) for e in
           (".m3u8", ".flv", ".mpd", ".ts", ".php")):
        return True
    qs = url.lower()
    return any(k in qs for k in ("m3u8", "flv", "mpd", "hls", "dash"))

def extract_streams(page_url):
    soup = get_soup(page_url)
    streams = []
    seen = set()

    for opt in soup.select("option.mirroroption"):
        val = opt.get("value", "")
        if not val:
            continue
        stream_url, pd = decode_mirror_option(val)
        if stream_url and stream_url not in seen:
            if is_valid_stream(stream_url):
                seen.add(stream_url)
                streams.append((stream_url, pd))

    for iframe in soup.find_all("iframe"):
        src = iframe.get("src", "")
        if src and src not in seen and is_valid_stream(src):
            seen.add(src)
            d = urlparse(src).netloc
            streams.append((src, d))

    for script in soup.find_all("script"):
        txt = script.string or script.get_text() or ""
        for pat in [
            r'["\']?(?:url|src|file|source|stream|video|hls|dash|flv)["\']?\s*[:=]\s*["\']([^"\']+\.(?:m3u8|flv|mpd|ts|php)[^"\']*)["\']',
            r'["\']((?:https?://)[^"\']+\.(?:m3u8|flv|mpd|ts|php)[^"\']*)["\']',
        ]:
            for m in re.findall(pat, txt, re.I):
                full = urljoin(page_url, m.strip())
                if full not in seen and is_valid_stream(full):
                    seen.add(full)
                    d = urlparse(full).netloc
                    streams.append((full, d))

    return streams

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
            home_img = detail.select_one(".home_team img")
            away_img = detail.select_one(".visit_team img")
            type_ps = detail.select(".type p")

            if not home_p or not away_p:
                continue

            home = home_p.get_text(strip=True)
            away = away_p.get_text(strip=True)
            home_logo = (home_img.get("data-src") or home_img.get("src", "")) if home_img else ""
            away_logo = (away_img.get("data-src") or away_img.get("src", "")) if away_img else ""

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
                "home_logo": home_logo,
                "away_logo": away_logo,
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
    """Thread-safe: scrape 1 match, return (match, streams)."""
    try:
        streams = extract_streams(m["url"])
        return m, streams
    except Exception as e:
        print(f"  [WARN] {m['home']} vs {m['away']}: {e}")
        return m, []

def build_m3u(all_matches, out="playlist.m3u"):
    all_matches.sort(key=lambda m: m["dt_wib"])
    lines = ["#EXTM3U"]
    total_streams = 0

    # ThreadPool: proses semua match paralel
    results = []
    with ThreadPoolExecutor(max_workers=MAX_WORKERS) as pool:
        futures = {pool.submit(process_match, m): m for m in all_matches}
        for fut in as_completed(futures):
            m, streams = fut.result()
            results.append((m, streams))

    # Urutkan ulang hasil sesuai dt_wib
    results.sort(key=lambda x: x[0]["dt_wib"])

    for m, streams in results:
        if not streams:
            continue

        now = datetime.now(WIB)
        t_str = m["dt_wib"].strftime("%d-%m %H:%M")

        # "LIVE" di awal title jika sedang live
        prefix = " LIVE - " if m["is_live"] else ""
        base_title = f"{prefix}{m['home']} vs {m['away']} [{m['league']}] ({t_str} WIB)"
        logo = m["home_logo"] or m["away_logo"]
        group = f"{m['category']} - {m['league']}"
        name = f"{m['home']} vs {m['away']}"

        for i, (stream_url, player_domain) in enumerate(streams):
            label = f" [CH{i+1}]" if len(streams) > 1 else ""
            title = f"{base_title}{label}"
            referrer = f"https://{player_domain}/" if player_domain else m["url"]

            lines.append(
                f'#EXTINF:-1 tvg-id="" tvg-name="{name}" '
                f'tvg-logo="{logo}" group-title="{group}",{title}'
            )
            lines.append(f'#EXTVLCOPT:http-user-agent={UA}')
            lines.append(f'#EXTVLCOPT:http-referrer={referrer}')
            lines.append(stream_url)
            total_streams += 1

        print(f"  [OK] {m['home']} vs {m['away']} -> {len(streams)} stream")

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
