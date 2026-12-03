from curl_cffi import requests as cr
from urllib.parse import urlparse
from datetime import datetime, timedelta, timezone
from concurrent.futures import ThreadPoolExecutor, as_completed
import time, json, sys

BASE = "https://rakettv.win"
API = f"{BASE}/api/sports-stream"
WIB = timezone(timedelta(hours=7))
UA = "Mozilla/5.0 (Linux; Android 10; K) AppleWebKit/537.36"
MAX_WORKERS = 5

SPORTS = [
    ("0", "Football"),
    ("1", "Football"),
    ("2", "Basketball"),
    ("so-tennis", "Tennis"),
    ("so-motogp", "MotoGP"),
    ("so-f1", "Formula 1"),
    ("so-ufc", "UFC/MMA"),
    ("so-volleyball", "Volleyball"),
    ("so-baseball", "Baseball"),
    ("so-golf", "Golf"),
    ("so-cricket", "Cricket"),
    ("so-boxing", "Boxing"),
    ("so-hockey", "Hockey"),
    ("so-rugby", "Rugby"),
    ("so-other", "Other"),
]

def api_post(action, **kwargs):
    body = {"action": action, **kwargs}
    r = cr.post(API, json=body, impersonate="chrome", timeout=15,
                headers={"Origin": BASE, "Referer": BASE,
                         "Content-Type": "application/json"})
    if r.status_code != 200:
        return None
    try:
        return r.json()
    except:
        return None

def get_live_list():
    """Coba semua kemungkinan action untuk dapat list live."""
    all_matches = []
    seen_ids = set()

    # 1) Coba action umum
    test_actions = [
        {"action": "live"},
        {"action": "live", "sportType": "0"},
        {"action": "lives"},
        {"action": "fixtures", "sportType": "0"},
        {"action": "fixtures", "sportType": "0", "date": 0},
        {"action": "today", "sportType": "0"},
        {"action": "list", "sportType": "0"},
        {"action": "socolive", "home": "", "away": "", "date": 0},
        {"action": "socolive", "home": "live", "away": "", "date": 0},
        {"action": "schedule", "sportType": "0"},
        {"action": "events", "sportType": "0"},
    ]

    for body in test_actions:
        data = api_post(**body)
        if not data:
            continue
        preview = json.dumps(data)[:150]
        print(f"  [API] {body.get('action')} -> {preview}")

        # Extract matches dari response
        for key in ("matches", "streams", "data", "list", "events",
                    "fixtures", "results", "items"):
            arr = data.get(key, [])
            if isinstance(arr, list):
                for item in arr:
                    if not isinstance(item, dict):
                        continue
                    mid = (item.get("id") or item.get("matchId")
                           or item.get("streamId") or "")
                    if not mid or mid in seen_ids:
                        continue
                    seen_ids.add(mid)
                    sport = str(item.get("sportType",
                               item.get("sport", "0")))
                    all_matches.append({
                        "match_id": mid,
                        "title": (item.get("title") or
                                  f"{item.get('home','')} vs "
                                  f"{item.get('away','')}"),
                        "sport": sport,
                        "date_ms": item.get("date", 0),
                    })

    # 2) Coba per sport type
    for sport_code, _ in SPORTS:
        data = api_post("socolive", home="", away="",
                        sportType=sport_code, date=0)
        if data and isinstance(data, list):
            for item in data:
                if isinstance(item, dict):
                    mid = item.get("id", "")
                    if mid and mid not in seen_ids:
                        seen_ids.add(mid)
                        all_matches.append({
                            "match_id": mid,
                            "title": item.get("title", mid),
                            "sport": sport_code,
                            "date_ms": item.get("date", 0),
                        })
        elif data and "streams" in data:
            for item in data["streams"]:
                if isinstance(item, dict):
                    mid = item.get("id", "")
                    if mid and mid not in seen_ids:
                        seen_ids.add(mid)
                        all_matches.append({
                            "match_id": mid,
                            "title": item.get("label", mid),
                            "sport": sport_code,
                            "date_ms": 0,
                        })

    return all_matches

def fetch_match_streams(m):
    match_id = m["match_id"]
    sport = m["sport"]
    date_ms = m.get("date_ms", 0)

    meta = {"name": m["title"], "home": "", "away": "",
            "home_logo": "", "away_logo": "", "league": "",
            "streams": [], "player_domain": None}

    # detail
    detail = api_post("detail", matchId=match_id,
                      sportType=sport, date=date_ms)
    if detail and "match" in detail:
        mt = detail["match"]
        meta["home"] = mt.get("homeName", "")
        meta["away"] = mt.get("awayName", "")
        meta["home_logo"] = mt.get("homeBadge", "")
        meta["away_logo"] = mt.get("awayBadge", "")
        meta["league"] = mt.get("category", "")
        t = mt.get("title", "")
        if t:
            meta["name"] = t.replace("Tường thuật: ", "")\
                             .replace(" - ", " vs ")

    # streams
    streams = []
    if sport in ("0", "1") and meta["home"] and meta["away"]:
        soco = api_post("socolive", home=meta["home"],
                        away=meta["away"], date=date_ms)
        if soco and "streams" in soco:
            for s in soco["streams"]:
                u = s.get("url", "")
                if u.startswith("http"):
                    streams.append(u)

    if not streams:
        st = api_post("stream", streamUrl="", matchId=match_id,
                      sportType=sport, streamId=match_id)
        if st:
            u = st.get("proxiedUrl", "") or st.get("originalUrl", "")
            if u.startswith("http"):
                streams.append(u)

    if streams:
        meta["player_domain"] = urlparse(streams[0]).netloc
    meta["streams"] = streams
    return meta

def process_match(m):
    try:
        return m, fetch_match_streams(m)
    except Exception as e:
        print(f"  [WARN] {m['title']}: {e}")
        return m, None

def build_m3u(all_matches, out="playlist.m3u"):
    lines = ["#EXTM3U"]
    total = 0
    now = datetime.now(WIB)

    results = []
    with ThreadPoolExecutor(max_workers=MAX_WORKERS) as pool:
        futures = {pool.submit(process_match, m): m for m in all_matches}
        for fut in as_completed(futures):
            m, meta = fut.result()
            results.append((m, meta))

    for m, meta in results:
        if not meta:
            continue
        name = meta["name"]
        league = meta["league"]
        logo = (meta["home_logo"] or meta["away_logo"]
                or f"{BASE}/logo.png")
        t_str = now.strftime("%d-%m %H:%M")
        base_title = f"🔴 LIVE - {name} [{league}] ({t_str} WIB)"
        group = f"Live - {league}" if league else "Live"
        referrer = (f"https://{meta['player_domain']}/"
                    if meta["player_domain"] else BASE)

        if meta["streams"]:
            for i, su in enumerate(meta["streams"]):
                label = f" [CH{i+1}]" if len(meta["streams"]) > 1 else ""
                lines.append(
                    f'#EXTINF:-1 tvg-id="" tvg-name="{name}" '
                    f'tvg-logo="{logo}" group-title="{group}",'
                    f'{base_title}{label}')
                lines.append(f'#EXTVLCOPT:http-user-agent={UA}')
                lines.append(f'#EXTVLCOPT:http-referrer={referrer}')
                lines.append(su)
                total += 1
            print(f"  [OK] {name} -> {len(meta['streams'])} stream")
        else:
            print(f"  [NO-STREAM] {name}")

    with open(out, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    print(f"\nSelesai: {total} entry -> {out}")

def main():
    print("=== Raket TV Live Scraper ===\n")
    print("Step 1: Cari list live match via API...")
    all_matches = get_live_list()
    print(f"Match live: {len(all_matches)}\n")

    if not all_matches:
        print("⚠️  API list tidak ditemukan.")
        print("Coba manual: edit MATCH_IDS di bawah.")
        print()
        # Fallback: hardcode match_id yang kamu tahu
        MATCH_IDS = [
            # ("soco-179093", "0"),
            # ("soco-133277", "0"),
        ]
        for mid, sport in MATCH_IDS:
            all_matches.append({
                "match_id": mid, "title": mid,
                "sport": sport, "date_ms": 0,
            })
        if not all_matches:
            return

    print("Step 2: Fetch stream per match (paralel)...")
    build_m3u(all_matches)

if __name__ == "__main__":
    main()   
