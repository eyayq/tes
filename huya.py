import requests
import base64
import json
import time
from datetime import datetime, timezone, timedelta

BASE = "https://www.qiuba002.vip"
WIB = timezone(timedelta(hours=7))

headers = {
    "User-Agent": "Mozilla/5.0 (Linux; Android 10; K) "
                  "AppleWebKit/537.36 (KHTML, like Gecko) "
                  "Chrome/158.0.0.0 Mobile Safari/537.36",
    "Accept": "*/*",
    "Accept-Language": "id-ID,id;q=0.7",
}

session = requests.Session()
session.headers.update(headers)


def get_all_matches():
    """Fetch semua match (paginated)."""
    matches = []
    page = 1
    while True:
        r = session.get(
            f"{BASE}/api/matches",
            params={"view": "home", "page": page, "page_size": 50, "hot_first": 0},
            timeout=15,
        )
        r.raise_for_status()
        data = r.json()
        items = data.get("items", [])
        if not items:
            break
        matches.extend(items)
        if len(items) < 50:
            break
        page += 1
        time.sleep(0.5)
    return matches


def get_stream_url(source_id):
    """POST /api/play/session → decode base64 → m3u8 URL."""
    r = session.post(
        f"{BASE}/api/play/session",
        json={"source_id": source_id},
        headers={"Content-Type": "application/json",
                 "Origin": BASE},
        timeout=15,
    )
    r.raise_for_status()
    data = r.json()
    enc = data.get("real_url_encrypted", "")
    if enc.startswith("crawler_b64:"):
        enc = enc[len("crawler_b64:"):]
    return base64.b64decode(enc).decode("utf-8")


def get_signal_source(match_id):
    """Fetch signal-recommend → primary source_id."""
    r = session.get(
        f"{BASE}/api/matches/{match_id}/signal-recommend",
        timeout=15,
    )
    r.raise_for_status()
    data = r.json()
    primary = data.get("primary")
    if primary and primary.get("enabled"):
        return primary["source_id"]
    # fallback ke backup
    for b in data.get("backup", []):
        if b.get("enabled"):
            return b["source_id"]
    return None


def to_wib(iso_str):
    """UTC ISO → datetime WIB."""
    dt = datetime.fromisoformat(iso_str.replace("Z", "+00:00"))
    return dt.astimezone(WIB)


def build_playlist(matches):
    """Build M3U8 playlist."""
    # Filter yang punya signal
    live_matches = [m for m in matches if m["status"] == "live"]

    # Urutkan berdasarkan start_time
    live_matches.sort(key=lambda m: m["start_time"])

    lines = ["#EXTM3U"]
    count = 0

    for m in live_matches:
        mid = m["id"]
        try:
            source_id = get_signal_source(mid)
            if not source_id:
                continue

            m3u8_url = get_stream_url(source_id)
            time.sleep(0.5)

            # Domain player (dari URL m3u8)
            from urllib.parse import urlparse
            parsed = urlparse(m3u8_url)
            player_domain = f"{parsed.scheme}://{parsed.netloc}/"
            player_ua = headers["User-Agent"]

            # Data match
            home = m["home_team"]["name"]
            away = m["away_team"]["name"]
            comp = m["competition"]["name"]
            logo = m["home_team"].get("logo") or ""
            dt_wib = to_wib(m["start_time"])
            time_str = dt_wib.strftime("%H:%M")
            date_str = dt_wib.strftime("%d/%m")

            title = f"{home} vs {away} [{comp}] ({time_str} {date_str} WIB)"

            lines.append(
                f'#EXTINF:-1 tvg-logo="{logo}" group-title="{comp}",{title}'
            )
            lines.append(f"#EXTVLCOPT:http-user-agent={player_ua}")
            lines.append(f"#EXTVLCOPT:http-referrer={player_domain}")
            lines.append(m3u8_url)
            count += 1

        except Exception as e:
            print(f"  [skip] match {mid}: {e}")
            continue

    return "\n".join(lines) + "\n"


def main():
    print("Fetching matches...")
    matches = get_all_matches()
    print(f"Total: {len(matches)} matches")

    live = [m for m in matches if m["status"] == "live"]
    print(f"Live: {len(live)}")

    print("Building playlist...")
    playlist = build_playlist(matches)

    with open("playlist.m3u8", "w", encoding="utf-8") as f:
        f.write(playlist)

    print(f"Selesai! → playlist.m3u")


if __name__ == "__main__":
    main()   
