#!/usr/bin/env python3
"""
Scrape matches from yalla-shoot.direct → generate playlist.m3u
Flow: matches-today → player page (w9.mkooraa.com) → iframe player (9.tvkoraa.com) → stream URLs
"""

import re
import time
from datetime import datetime, timedelta, timezone
from bs4 import BeautifulSoup
from curl_cffi import requests
from urllib.parse import urlparse

# ─── Config ───────────────────────────────────────────────
UA = ("Mozilla/5.0 (Linux; Android 10; K) "
      "AppleWebKit/537.36 (KHTML, like Gecko) "
      "Chrome/158.0.0.0 Mobile Safari/537.36")
BASE_URL = "https://yalla-shoot.direct"
MATCHES_URL = f"{BASE_URL}/matches-today/"
OUTPUT = "playlist.m3u"
DELAY = 1.5  # delay between requests (seconds)

# Riyadh = UTC+3, WIB = UTC+7 → offset +4h
RIYADH_TZ = timezone(timedelta(hours=3))
WIB_TZ = timezone(timedelta(hours=7))

# ─── Session ──────────────────────────────────────────────
session = requests.Session(impersonate="chrome")
session.headers.update({
    "User-Agent": UA,
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "id-ID,id;q=0.8",
})


def fetch(url: str, referer: str = None) -> str:
    """Fetch page with proper referer."""
    headers = {}
    if referer:
        headers["Referer"] = referer
    r = session.get(url, headers=headers, timeout=20)
    r.raise_for_status()
    time.sleep(DELAY)
    return r.text


def parse_time_riyadh(time_str: str) -> datetime:
    """Convert '11:00 PM' (Riyadh) → datetime in WIB."""
    dt = datetime.strptime(time_str.strip(), "%I:%M %p")
    # Assume today in Riyadh
    now_riyadh = datetime.now(RIYADH_TZ)
    dt = dt.replace(year=now_riyadh.year,
                    month=now_riyadh.month,
                    day=now_riyadh.day,
                    tzinfo=RIYADH_TZ)
    # Convert to WIB
    dt_wib = dt.astimezone(WIB_TZ)
    return dt_wib


def scrape_matches() -> list[dict]:
    """Scrape all matches from the main page."""
    html = fetch(MATCHES_URL, referer=BASE_URL + "/")
    soup = BeautifulSoup(html, "html.parser")
    matches = []

    for card in soup.select("div.AY_Match"):
        teams = card.select("div.TM_Name")
        if len(teams) < 2:
            continue

        team1 = teams[0].get_text(strip=True)
        team2 = teams[1].get_text(strip=True)

        # Logos
        logos = card.select("div.TM_Logo img")
        logo1 = logos[0].get("data-src", "") if len(logos) > 0 else ""
        logo2 = logos[1].get("data-src", "") if len(logos) > 1 else ""

        # Time
        time_el = card.select_one("span.MT_Time")
        time_str = time_el.get_text(strip=True) if time_el else "00:00 AM"

        # Tournament
        tour_el = card.select_one("div.TourName")
        tournament = tour_el.get_text(strip=True) if tour_el else "Lainnya"

        # Player link
        link_el = card.select_one("a[href]")
        player_url = link_el["href"] if link_el else ""

        if not player_url or player_url == "/":
            continue

        dt_wib = parse_time_riyadh(time_str)

        matches.append({
            "team1": team1,
            "team2": team2,
            "logo1": logo1,
            "logo2": logo2,
            "time_str": time_str,
            "dt_wib": dt_wib,
            "tournament": tournament,
            "player_url": player_url,
        })

    return matches


def extract_streams(player_url: str) -> list[dict]:
    """
    Follow: player page → iframe → extract stream URLs.
    Returns list of {url, referrer, user_agent}
    """
    streams = []

    # Step 1: Fetch the web player page (e.g., w9.mkooraa.com/sport-hd1/)
    try:
        html = fetch(player_url, referer=BASE_URL + "/")
    except Exception as e:
        print(f"  [WARN] Cannot fetch {player_url}: {e}")
        return streams

    soup = BeautifulSoup(html, "html.parser")

    # Step 2: Find iframe src (the actual player, e.g., 9.tvkoraa.com/...)
    iframes = soup.select("iframe[src]")
    iframe_urls = []
    for iframe in iframes:
        src = iframe.get("src", "")
        if src and src.startswith("http"):
            iframe_urls.append(src)

    # Also check .video-serv links
    for a in soup.select(".video-serv a[href]"):
        href = a.get("href", "")
        if href.startswith("http") and href not in iframe_urls:
            iframe_urls.append(href)

    if not iframe_urls:
        print(f"  [WARN] No iframe found in {player_url}")
        return streams

    # Step 3: Fetch each player page and extract streams
    seen = set()
    for iframe_url in iframe_urls:
        try:
            player_html = fetch(iframe_url, referer=player_url)
        except Exception as e:
            print(f"  [WARN] Cannot fetch {iframe_url}: {e}")
            continue

        # Determine referrer = domain of the player (e.g., https://9.tvkoraa.com/)
        parsed = urlparse(iframe_url)
        referrer = f"{parsed.scheme}://{parsed.netloc}/"

        # Extract stream URLs from the player HTML
        # Pattern 1: source:"URL" or source:'URL'
        src_pattern = re.compile(
            r'source\s*[:=]\s*["\']([^"\']+\.(?:m3u8|flv|mpd|ts|php))["\']',
            re.IGNORECASE
        )
        for m in src_pattern.finditer(player_html):
            stream_url = m.group(1).strip()
            if stream_url not in seen:
                seen.add(stream_url)
                streams.append({
                    "url": stream_url,
                    "referrer": referrer,
                    "user_agent": UA,
                })

        # Pattern 2: direct URL in src attributes
        src_attr_pattern = re.compile(
            r'src\s*=\s*["\']([^"\']+\.(?:m3u8|flv|mpd|ts|php))["\']',
            re.IGNORECASE
        )
        for m in src_attr_pattern.finditer(player_html):
            stream_url = m.group(1).strip()
            if stream_url not in seen:
                seen.add(stream_url)
                streams.append({
                    "url": stream_url,
                    "referrer": referrer,
                    "user_agent": UA,
                })

        # Pattern 3: any http URL ending in stream extensions
        url_pattern = re.compile(
            r'(https?://[^\s"\'<>]+\.(?:m3u8|flv|mpd|ts|php))',
            re.IGNORECASE
        )
        for m in url_pattern.finditer(player_html):
            stream_url = m.group(1).strip().rstrip('"\'\\')
            if stream_url not in seen:
                seen.add(stream_url)
                streams.append({
                    "url": stream_url,
                    "referrer": referrer,
                    "user_agent": UA,
                })

        # Step 4: Check ?serv=N variants for additional streams
        base_player = iframe_url.split("?")[0]
        for serv in range(1, 9):
            serv_url = f"{base_player}?serv={serv}"
            if serv_url == iframe_url:
                continue
            try:
                serv_html = fetch(serv_url, referer=player_url)
                for m in src_pattern.finditer(serv_html):
                    stream_url = m.group(1).strip()
                    if stream_url not in seen:
                        seen.add(stream_url)
                        streams.append({
                            "url": stream_url,
                            "referrer": referrer,
                            "user_agent": UA,
                        })
                for m in url_pattern.finditer(serv_html):
                    stream_url = m.group(1).strip().rstrip('"\'\\')
                    if stream_url not in seen:
                        seen.add(stream_url)
                        streams.append({
                            "url": stream_url,
                            "referrer": referrer,
                            "user_agent": UA,
                        })
            except Exception:
                continue

    return streams


def generate_m3u(matches: list[dict]) -> str:
    """Generate M3U content sorted by WIB time."""
    lines = ["#EXTM3U"]
    all_entries = []

    for i, match in enumerate(matches, 1):
        name = f"{match['team1']} vs {match['team2']}"
        logo = match['logo1']  # use team1 logo as channel logo
        group = match['tournament']
        dt_wib = match['dt_wib']

        # Format: "HH:MM DD/MM"
        time_label = dt_wib.strftime("%H:%M %d/%m")
        title = f"{name} ({time_label} WIB)"

        print(f"[{i}/{len(matches)}] {name} → {match['player_url']}")

        streams = extract_streams(match['player_url'])

        if not streams:
            # No stream found, still add entry with player URL as fallback
            all_entries.append({
                "dt_wib": dt_wib,
                "name": title,
                "logo": logo,
                "group": group,
                "url": match['player_url'],
                "referrer": match['player_url'],
                "user_agent": UA,
            })
            continue

        for j, stream in enumerate(streams):
            suffix = f" [Server {j+1}]" if len(streams) > 1 else ""
            all_entries.append({
                "dt_wib": dt_wib,
                "name": f"{title}{suffix}",
                "logo": logo,
                "group": group,
                "url": stream['url'],
                "referrer": stream['referrer'],
                "user_agent": stream['user_agent'],
            })

    # Sort by WIB time
    all_entries.sort(key=lambda x: x["dt_wib"])

    # Write M3U
    for e in all_entries:
        extinf = (
            f'#EXTINF:-1 tvg-logo="{e["logo"]}" '
            f'group-title="{e["group"]}",{e["name"]}'
        )
        lines.append(extinf)
        lines.append(f'#EXTVLCOPT:http-user-agent={e["user_agent"]}')
        lines.append(f'#EXTVLCOPT:http-referrer={e["referrer"]}')
        lines.append(e["url"])
        lines.append("")  # blank line between entries

    return "\n".join(lines)


def main():
    print("🔍 Scraping matches...")
    matches = scrape_matches()
    print(f"   Found {len(matches)} matches\n")

    if not matches:
        print("No matches found. Exiting.")
        return

    print("📡 Extracting streams & generating M3U...\n")
    m3u_content = generate_m3u(matches)

    with open(OUTPUT, "w", encoding="utf-8") as f:
        f.write(m3u_content)

    print(f"\n✅ Done! Saved → {OUTPUT}")
    print(f"   Total entries: {m3u_content.count('#EXTINF')}")


if __name__ == "__main__":
    main()   
