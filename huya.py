from curl_cffi import requests as cr
from urllib.parse import urlparse
from datetime import datetime, timedelta, timezone
from concurrent.futures import ThreadPoolExecutor, as_completed
import time, json

BASE = "https://rakettv.win"
API = f"{BASE}/api/sports-stream"
WIB = timezone(timedelta(hours=7))
UA = "Mozilla/5.0 (Linux; Android 10; K) AppleWebKit/537.36"
IMP = "chrome"
MAX_WORKERS = 5

def api_post(action, **kwargs):
    body = {"action": action, **kwargs}
    r = cr.post(API, json=body, impersonate=IMP, timeout=15,
                headers={"Origin": BASE, "Referer": BASE,
                         "Content-Type": "application/json"})
    if r.status_code != 200:
        return None
    try:
        return r.json()
    except:
        return None

def get_live_matches():
    """Coba beberapa action untuk dapat list live."""
    matches = []

    # Coba action yang mungkin return list
    actions_to_try = [
        {"action": "live"},
        {"action": "lives", "sportType": "0"},
        {"action": "fixtures", "sportType": "0"},
        {"action": "list", "sportType": "0"},
        {"action": "today", "sportType": "0"},
        {"action": "socolive", "home": "", "away": "", "date": 0},
        {"action": "socolive", "home": "live", "away": "live", "date": 0},
    ]

    for body in actions_to_try:
        data = api_post(**body)
        if data:
            print(f"  [DEBUG] action={body.get('action')} -> {json.dumps(data)[:200]}")
            # Coba extract matches
            for key in ("matches", "streams", "data", "list", "events"):
                arr = data.get(key, [])
                if isinstance(arr, list) and len(arr) > 0:
                    for item in arr:
                        if isinstance(item, dict):
                            mid = item.get("id") or item.get("matchId") or ""
                            if mid:
                                matches.append({
                                    "match_id": mid,
                                    "title": item.get("title", "") or
                                           f"{item.get('home','')} vs {item.get('away','')}",
                                    "sport": str(item.get("sportType", "0")),
                                    "date_ms": item.get("date", 0),
                                })
    return matches

def fetch_match_streams(m):
    match_id = m["match_id"]
    sport = m["sport"]
    date_ms = m.get("date_ms", 0)

    meta = {"name": m["title"], "home": "", "away": "",
            "home_logo": "", "away_logo": "", "league": "",
            "streams": [], "player_domain": None}

    detail = api_post("detail", matchId=match_id, sportType=sport, date=date_ms)
    if detail and "match" in detail:
        mt = detail["match"]
        meta["home"] = mt.get("homeName", "")
        meta["away"] = mt.get("awayName", "")
        meta["home_logo"] = mt.get("homeBadge", "")
        meta["away_logo"] = mt.get("awayBadge", "")
        meta["league"] = mt.get("category", "")
        t = mt.get("title", "")
        if t:
            meta["name"] = t.replace("Tường thuật: ", "").replace(" - ", " vs ")

    streams = []
    if sport in ("0", "1") and meta["home"] and meta["away"]:
        soco = api_post("socolive", home=meta["home"], away=meta["away"], date=date_ms)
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
        logo = meta["home_logo"] or meta["away_logo"] or f"{BASE}/logo.png"
        t_str = now.strftime("%d-%m %H:%M")
        base_title = f"🔴 LIVE - {name} [{league}] ({t_str} WIB)"
        group = f"Live - {league}" if league else "Live"
        referrer = f"https://{meta['player_domain']}/" if meta["player_domain"] else BASE

        if meta["streams"]:
            for i, su in enumerate(meta["streams"]):
                label = f" [CH{i+1}]" if len(meta["streams"]) > 1 else ""
                lines.append(
                    f'#EXTINF:-1 tvg-id="" tvg-name="{name}" '
                    f'tvg-logo="{logo}" group-title="{group}",{base_title}{label}')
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
    print("Cari live match via API ...")
    all_matches = get_live_matches()
    print(f"Match live: {len(all_matches)}\n")
    if not all_matches:
        print("Gagal ambil list. Coba manual dengan match_id.")
        return
    build_m3u(all_matches)

if __name__ == "__main__":
    main()   
