#!/usr/bin/env python3
"""
Yalla Shoot M3U Scraper
Scrape matches → intercept streams (m3u8/flv/mpd only) → playlist.m3u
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
DELAY = 1.5

# Riyadh = UTC+3, WIB = UTC+7
RIYADH_TZ = timezone(timedelta(hours=3))
WIB_TZ = timezone(timedelta(hours=7))

# ─── Session ──────────────────────────────────────────────
session = requests.Session(impersonate="chrome")
session.headers.update({
    "User-Agent": UA,
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "id-ID,id;q=0.8",
})

# ─── Regex ────────────────────────────────────────────────
STREAM_RE = re.compile(
    r'(https?://[^\s"\'<>\\]+\.(?:m3u8|flv|mpd)(?:\?[^\s"\'<>\\]*)?)',
    re.IGNORECASE
)
PHP_RE = re.compile(
    r'(https?://[^\s"\'<>\\]+\.php(?:\?[^\s"\'<>\\]*)?)',
    re.IGNORECASE
)


def fetch(url: str, referer: str = None) -> str:
    headers = {}
    if referer:
        headers["Referer"] = referer
    r = session.get(url, headers=headers, timeout=20)
    r.raise_for_status()
    time.sleep(DELAY)
    return r.text


def parse_time_riyadh(time_str: str) -> datetime:
    dt = datetime.strptime(time_str.strip(), "%I:%M %p")
    now_riyadh = datetime.now(RIYADH_TZ)
    dt = dt.replace(year=now_riyadh.year, month=now_riyadh.month,
                    day=now_riyadh.day, tzinfo=RIYADH_TZ)
    return dt.astimezone(WIB_TZ)


def scrape_matches() -> list[dict]:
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
        logo1 = logos[0].get("data-src", "") if len(logos) > 0 else ""

        time_el = card.select_one("span.MT_Time")
        time_str = time_el.get_text(strip=True) if time_el else "00:00 AM"

        tour_el = card.select_one("div.TourName")
        tournament = tour_el.get_text(strip=True) if tour_el else "Lainnya"

        link_el = card.select_one("a[href]")
        player_url = link_el["href"] if link_el else ""

        if not player_url or player_url == "/":
            continue

        matches.append({
            "team1": team1,
            "team2": team2,
            "logo": logo1,
            "time_str": time_str,
            "dt_wib": parse_time_riyadh(time_str),
            "tournament": tournament,
            "player_url": player_url,
        })

    return matches


def intercept_php(php_url: str, referrer: str, seen: set, streams: list):
    """Fetch .php page, extract m3u8/flv/mpd inside."""
    try:
        php_html = fetch(php_url, referer=referrer)
        for m in STREAM_RE.finditer(php_html):
            url = m.group(1).strip()
            if url not in seen:
                seen.add(url)
                streams.append({"url": url, "referrer": referrer})
    except Exception:
        pass


def extract_streams(player_url: str) -> list[dict]:
    streams = []
    seen = set()

    # Step 1: Fetch web player page
    try:
        html = fetch(player_url, referer=BASE_URL + "/")
    except Exception as e:
        print(f"  [WARN] {player_url}: {e}")
        return streams

    soup = BeautifulSoup(html, "html.parser")

    # Step 2: Collect iframe + video-serv URLs
    iframe_urls = []
    for iframe in soup.select("iframe[src]"):
        src = iframe.get("src", "")
        if src.startswith("http"):
            iframe_urls.append(src)
    for a in soup.select(".video-serv a[href]"):
        href = a.get("href", "")
        if href.startswith("http") and href not in iframe_urls:
            iframe_urls.append(href)

    if not iframe_urls:
        return streams

    # Step 3: Fetch each player page
    for iframe_url in iframe_urls:
        try:
            player_html = fetch(iframe_url, referer=player_url)
        except Exception:
            continue

        parsed = urlparse(iframe_url)
        referrer = f"{parsed.scheme}://{parsed.netloc}/"

        # Direct streams
        for m in STREAM_RE.finditer(player_html):
            url = m.group(1).strip()
            if url not in seen:
                seen.add(url)
                streams.append({"url": url, "referrer": referrer})

        # Intercept .php
        for m in PHP_RE.finditer(player_html):
            php_url = m.group(1).strip()
            if php_url in seen:
                continue
            seen.add(php_url)
            intercept_php(php_url, referrer, seen, streams)

        # ?serv=N variants
        base_player = iframe_url.split("?")[0]
        for serv in range(1, 9):
            serv_url = f"{base_player}?serv={serv}"
            if serv_url == iframe_url:
                continue
            try:
                serv_html = fetch(serv_url, referer=player_url)
                for m in STREAM_RE.finditer(serv_html):
                    url = m.group(1).strip()
                    if url not in seen:
                        seen.add(url)
                        streams.append({"url": url, "referrer": referrer})
                for m in PHP_RE.finditer(serv_html):
                    php_url = m.group(1).strip()
                    if php_url in seen:
                        continue
                    seen.add(php_url)
                    intercept_php(php_url, referrer, seen, streams)
            except Exception:
                continue

    return streams


def generate_m3u(matches: list[dict]) -> str:
    lines = ["#EXTM3U"]
    entries = []

    for i, match in enumerate(matches, 1):
        name = f"{match['team1']} vs {match['team2']}"
        dt_wib = match["dt_wib"]
        time_label = dt_wib.strftime("%H:%M %d/%m")
        title = f"{name} ({time_label} WIB)"

        print(f"[{i}/{len(matches)}] {name}")
        streams = extract_streams(match["player_url"])

        if not streams:
            entries.append({
                "dt": dt_wib, "name": title,
                "logo": match["logo"], "group": match["tournament"],
                "url": match["player_url"], "ref": match["player_url"],
            })
            continue

        for j, s in enumerate(streams):
            suffix = f" [S{j+1}]" if len(streams) > 1 else ""
            entries.append({
                "dt": dt_wib, "name": f"{title}{suffix}",
                "logo": match["logo"], "group": match["tournament"],
                "url": s["url"], "ref": s["referrer"],
            })

    entries.sort(key=lambda x: x["dt"])

    for e in entries:
        lines.append(
            f'#EXTINF:-1 tvg-logo="{e["logo"]}" '
            f'group-title="{e["group"]}",{e["name"]}'
        )
        lines.append(f'#EXTVLCOPT:http-user-agent={UA}')
        lines.append(f'#EXTVLCOPT:http-referrer={e["ref"]}')
        lines.append(e["url"])
        lines.append("")

    return "\n".join(lines)


def main():
    print("🔍 Scraping matches...")
    matches = scrape_matches()
    print(f"   Found {len(matches)} matches\n")

    if not matches:
        print("No matches found.")
        return

    print("📡 Extracting streams...\n")
    m3u = generate_m3u(matches)

    with open(OUTPUT, "w", encoding="utf-8") as f:
        f.write(m3u)

    count = m3u.count("#EXTINF")
    print(f"\n✅ Saved → {OUTPUT} ({count} entries)")


if __name__ == "__main__":
    main()   
