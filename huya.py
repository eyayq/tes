from curl_cffi import requests as cffi_requests
import base64
import time
from datetime import datetime, timezone, timedelta
from urllib.parse import urlparse

BASE = "https://www.qiuba002.vip"
WIB = timezone(timedelta(hours=7))
UA = ("Mozilla/5.0 (Linux; Android 10; K) "
      "AppleWebKit/537.36 (KHTML, like Gecko) "
      "Chrome/158.0.0.0 Mobile Safari/537.36")

session = cffi_requests.Session(impersonate="chrome124")
session.headers.update({
    "User-Agent": UA,
    "Accept": "*/*",
    "Accept-Language": "id-ID,id;q=0.7",
    "Sec-Fetch-Site": "same-origin",
    "Sec-Fetch-Mode": "cors",
    "Sec-Fetch-Dest": "empty",
    "Sec-GPC": "1",
    "sec-ch-ua": '"Chromium";v="158", "Not.A/Brand";v="24", "Brave";v="158"',
    "sec-ch-ua-mobile": "?1",
    "sec-ch-ua-platform": '"Android"',
    "Referer": BASE + "/",
    "Origin": BASE,
})
session.proxies = {
    "http":  "http://fz9k6u2ct9z0:bq2e2bjsa7w657l@104.207.56.172:3129",
    "https": "http://fz9k6u2ct9z0:bq2e2bjsa7w657l@104.207.56.172:3129",
}


def fetch(url, method="GET", **kw):
    for i in range(3):
        try:
            r = session.request(method, url, timeout=30, **kw)
            r.raise_for_status()
            return r
        except Exception as e:
            if i == 2:
                raise
            print(f"  retry {i+1}: {e}")
            time.sleep(2 * (i + 1))


def get_all_matches():
    matches, page = [], 1
    while True:
        r = fetch(
            f"{BASE}/api/matches",
            params={"view": "home", "page": page,
                    "page_size": 50, "hot_first": 0},
        )
        items = r.json().get("items", [])
        if not items:
            break
        matches.extend(items)
        if len(items) < 50:
            break
        page += 1
        time.sleep(0.5)
    return matches


def get_stream_url(source_id):
    r = fetch(
        f"{BASE}/api/play/session",
        method="POST",
        json={"source_id": source_id},
    )
    enc = r.json().get("real_url_encrypted", "")
    if enc.startswith("crawler_b64:"):
        enc = enc[len("crawler_b64:"):]
    return base64.b64decode(enc).decode()


def get_signal_source(match_id):
    r = fetch(f"{BASE}/api/matches/{match_id}/signal-recommend")
    data = r.json()
    p = data.get("primary")
    if p and p.get("enabled"):
        return p["source_id"]
    for b in data.get("backup", []):
        if b.get("enabled"):
            return b["source_id"]
    return None


def to_wib(iso):
    return datetime.fromisoformat(
        iso.replace("Z", "+00:00")
    ).astimezone(WIB)


def build_playlist(matches):
    live = sorted(
        (m for m in matches if m["status"] == "live"),
        key=lambda m: m["start_time"],
    )
    lines = ["#EXTM3U"]
    for m in live:
        mid = m["id"]
        try:
            sid = get_signal_source(mid)
            if not sid:
                continue
            url = get_stream_url(sid)
            time.sleep(0.5)

            p = urlparse(url)
            ref = f"{p.scheme}://{p.netloc}/"
            home = m["home_team"]["name"]
            away = m["away_team"]["name"]
            comp = m["competition"]["name"]
            logo = m["home_team"].get("logo") or ""
            dt = to_wib(m["start_time"])
            ts = dt.strftime("%H:%M")
            ds = dt.strftime("%d/%m")
            title = f"{home} vs {away} [{comp}] ({ts} {ds} WIB)"

            lines.append(
                f'#EXTINF:-1 tvg-logo="{logo}" '
                f'group-title="{comp}",{title}'
            )
            lines.append(f"#EXTVLCOPT:http-user-agent={UA}")
            lines.append(f"#EXTVLCOPT:http-referrer={ref}")
            lines.append(url)
        except Exception as e:
            print(f"  [skip] {mid}: {e}")

    return "\n".join(lines) + "\n"


def main():
    print("Fetching via proxy...")
    matches = get_all_matches()
    print(f"Total: {len(matches)}")
    print("Building...")
    with open("playlist.m3u", "w") as f:
        f.write(build_playlist(matches))
    print("Done → playlist.m3u")


if __name__ == "__main__":
    main()   
