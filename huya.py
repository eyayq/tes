from curl_cffi import requests as cr
from bs4 import BeautifulSoup
from urllib.parse import urljoin, urlparse, parse_qs
from datetime import datetime, timedelta, timezone
from concurrent.futures import ThreadPoolExecutor, as_completed
import re
import time
import json

BASE = "https://rakettv.win"
API = f"{BASE}/api/sports-stream"
WIB = timezone(timedelta(hours=7))
UA = "Mozilla/5.0 (Linux; Android 10; K) AppleWebKit/537.36"
IMPERSONATE = "chrome"
MAX_WORKERS = 5

def get_soup(url):
    r = cr.get(url, impersonate=IMPERSONATE, timeout=30)
    r.raise_for_status()
    return BeautifulSoup(r.text, "html.parser")

def api_post(action, **kwargs):
    """POST ke /api/sports-stream"""
    body = {"action": action, **kwargs}
    r = cr.post(
        API,
        json=body,
        impersonate=IMPERSONATE,
        timeout=15,
        headers={
            "Origin": BASE,
            "Referer": BASE,
            "Content-Type": "application/json",
        },
    )
    if r.status_code != 200:
        return None
    try:
        return r.json()
    except:
        return None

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
        date_ms = qs.get("date", [0])[0]

        # matchId = slug terakhir di path
        match_id = parsed.path.split("/")[-1]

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
            "match_id": match_id,
            "sport_code": sport_code,
            "date_ms": int(date_ms) if date_ms else 0,
        })
    return matches

# ─── Fetch stream via API ───

def fetch_match_streams(m):
    """POST detail → socolive/stream → return (meta, streams)."""
    match_id = m["match_id"]
    sport = m["sport_code"]
    date_ms = m["date_ms"]

    # 1) action=detail → metadata
    detail = api_post("detail", matchId=match_id, sportType=sport, date=date_ms)
    meta = {
        "name": m["title"],
        "home": "", "away": "",
        "home_logo": "", "away_logo": "",
        "league": m["league"],
        "status": "",
        "streams": [],
        "player_domain": None,
    }

    if detail and "match" in detail:
        mt = detail["match"]
        meta["home"] = mt.get("homeName", "")
        meta["away"] = mt.get("awayName", "")
        meta["home_logo"] = mt.get("homeBadge", "")
        meta["away_logo"] = mt.get("awayBadge", "")
        meta["status"] = mt.get("status", "")
        title = mt.get("title", "")
        if title:
            meta["name"] = title.replace("Tường thuật: ", "").replace(" - ", " vs ")

    # 2) action=socolive (football) atau action=stream (generic)
    streams = []

    if sport in ("0", "1"):
        # Football: coba socolive dulu
        if meta["home"] and meta["away"]:
            soco = api_post(
                "socolive",
                home=meta["home"],
                away=meta["away"],
                date=date_ms,
            )
            if soco and "streams" in soco:
                for s in soco["streams"]:
                    u = s.get("url", "")
                    if u.startswith("http"):
                        streams.append(u)

    # Fallback / non-football: action=stream
    if not streams:
        st = api_post(
            "stream",
            streamUrl="",
            matchId=match_id,
            sportType=sport,
            streamId=match_id,
        )
        if st:
            u = st.get("proxiedUrl", "") or st.get("originalUrl", "")
            if u.startswith("http"):
                streams.append(u)

    if streams:
        meta["player_domain"] = urlparse(streams[0]).netloc

    meta["streams"] = streams
    return meta

# ─── Process per match (thread-safe) ───

def process_match(m):
    try:
        meta = fetch_match_streams(m)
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

        name = meta["name"]
        league = meta["league"]
        logo = meta["home_logo"] or meta["away_logo"] or f"{BASE}/logo.png"
        t_str = m["dt_wib"].strftime("%d-%m %H:%M")

        base_title = f"🔴 LIVE - {name} [{league}] ({t_str} WIB)"
        group = f"{m['sport_code']} - {league}" if league else str(m["sport_code"])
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
