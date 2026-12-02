import requests
from bs4 import BeautifulSoup
from urllib.parse import urljoin, urlparse
from datetime import datetime, timedelta, timezone
import re
import time
import os

BASE = "https://bolasiar.yachts"
WIB = timezone(timedelta(hours=7))
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
HEADERS = {"User-Agent": UA, "Accept-Language": "id-ID,id;q=0.9"}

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

def parse_date_wib(date_str):
    """'03 Dec 2026' -> datetime WIB"""
    try:
        dt = datetime.strptime(date_str.strip(), "%d %b %Y")
        return dt.replace(tzinfo=WIB)
    except:
        return datetime.now(WIB)

def parse_time_wib(time_str, date_dt):
    """'07:30' + date -> datetime WIB"""
    try:
        h, m = time_str.strip().split(":")
        return date_dt.replace(hour=int(h), minute=int(m), second=0)
    except:
        return date_dt

def extract_streams(page_url):
    """Kunjungi halaman match, cari semua URL streaming + domain player."""
    soup = get_soup(page_url)
    streams = []
    player_domain = None

    # Cari dari iframe
    for iframe in soup.find_all("iframe"):
        src = iframe.get("src", "")
        if src:
            streams.append(src)
            d = urlparse(src).netloc
            if d and d != urlparse(BASE).netloc:
                player_domain = d

    # Cari dari script (var, function call, JSON)
    for script in soup.find_all("script"):
        txt = script.string or script.get_text() or ""
        # pola umum: "url":"...", source:"...", file:"..."
        for pat in [
            r'["\']?(?:url|src|file|source|stream|video|hls|dash|flv)["\']?\s*[:=]\s*["\']([^"\']+\.(?:m3u8|flv|mpd|ts|php)[^"\']*)["\']',
            r'["\']((?:https?://)[^"\']+\.(?:m3u8|flv|mpd|ts|php)[^"\']*)["\']',
        ]:
            for m in re.findall(pat, txt, re.I):
                full = urljoin(page_url, m.strip())
                if full not in streams:
                    streams.append(full)
                d = urlparse(full).netloc
                if d and d != urlparse(BASE).netloc:
                    player_domain = d

    return streams, player_domain

def scrape_kategori(cat_slug):
    """Scrape satu kategori, kembalikan list match."""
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
            for p in type_ps:
                t = p.get_text(strip=True)
                if not t:
                    continue
                if re.match(r'^\d{1,2}:\d{2}$', t):
                    match_time = t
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
            })

    return matches

def build_m3u(all_matches, out="playlist.m3u"):
    """Generate file m3u, urutkan per tanggal+jam."""
    all_matches.sort(key=lambda m: m["dt_wib"])

    lines = ["#EXTM3U"]
    for m in all_matches:
        # Dapatkan stream
        try:
            streams, player_domain = extract_streams(m["url"])
            time.sleep(1)  # jeda antar request
        except Exception as e:
            print(f"  [WARN] {m['home']} vs {m['away']}: {e}")
            streams, player_domain = [], None

        if not streams:
            continue

        # Format waktu di akhir title
        t_str = m["dt_wib"].strftime("%d-%m %H:%M")
        title = f"{m['home']} vs {m['away']} [{m['league']}] ({t_str} WIB)"

        # tvg-logo: pakai logo home team
        logo = m["home_logo"] or m["away_logo"]
        group = f"{m['category']} - {m['league']}"
        name = f"{m['home']} vs {m['away']}"

        # EXVLCOPT: user-agent + referrer dari domain player
        referrer = f"https://{player_domain}/" if player_domain else m["url"]
        lines.append(
            f'#EXTINF:-1 tvg-id="" tvg-name="{name}" '
            f'tvg-logo="{logo}" group-title="{group}",{title}'
        )
        lines.append(f'#EXTVLCOPT:http-user-agent={UA}')
        lines.append(f'#EXTVLCOPT:http-referrer={referrer}')

        for s in streams:
            lines.append(s)

        print(f"  [OK] {title} -> {len(streams)} stream")

    with open(out, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    print(f"\nSelesai: {len(all_matches)} match -> {out}")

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

    print(f"\nTotal: {len(all_matches)} match. Generate M3U...")
    build_m3u(all_matches)

if __name__ == "__main__":
    main()   
