#!/usr/bin/env python3
"""
M3U Playlist Generator - thuckhuyatv1.com
+ curl_cffi + ThreadPool
+ getMatchVideoUrl API (decode base64 chain)
"""

import re
import time
import json
import base64
import html as html_mod
from datetime import datetime, timezone, timedelta
from urllib.parse import urlparse, urljoin
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor, as_completed
from bs4 import BeautifulSoup
from curl_cffi import requests as cffi_requests

# ===================== KONFIG =====================
BASE = "https://thuckhuyatv1.com"
VIDEO_API = "https://video.footballvn.cc/videoInfo/getMatchVideoUrl"
WIB = timezone(timedelta(hours=7))
OUTPUT_FILE = "playlist.m3u"
MAX_PAGES = 20
DELAY = 0.5
MAX_WORKERS = 5
IMPERSONATE = "chrome120"

HEADERS = {
    "user-agent": (
        "Mozilla/5.0 (Linux; Android 10; K) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/158.0.0.0 Mobile Safari/537.36"
    ),
    "accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "accept-language": "id-ID,id;q=0.5",
    "cache-control": "max-age=0",
    "upgrade-insecure-requests": "1",
    "sec-ch-ua": '"Chromium";v="158", "Not.A/Brand";v="24", "Brave";v="158"',
    "sec-ch-ua-mobile": "?1",
    "sec-ch-ua-platform": '"Android"',
    "sec-fetch-dest": "document",
    "sec-fetch-mode": "navigate",
    "sec-fetch-site": "same-origin",
    "sec-fetch-user": "?1",
}

HEADERS_API = {
    "user-agent": HEADERS["user-agent"],
    "accept": "application/json, text/javascript, */*; q=0.01",
    "sec-ch-ua": HEADERS["sec-ch-ua"],
    "sec-ch-ua-mobile": "?1",
    "sec-gpc": "1",
    "origin": BASE,
    "sec-fetch-site": "cross-site",
    "sec-fetch-mode": "cors",
    "sec-fetch-dest": "empty",
    "accept-language": "id-ID,id;q=0.7",
}

_session = cffi_requests.Session()


# ===================== UTILS =====================

def clean(t: str) -> str:
    t = html_mod.unescape(t)
    t = t.replace(",", " ").replace('"', "'").strip()
    return re.sub(r"\s+", " ", t)


def get_stream_domain_referrer(url: str) -> str:
    p = urlparse(url)
    return f"{p.scheme}://{p.netloc}/"


def get_user_agent() -> str:
    return HEADERS["user-agent"]


def b64_decode(s: str) -> str:
    """Base64 decode dengan padding fix."""
    s = s.strip()
    pad = 4 - len(s) % 4
    if pad != 4:
        s += "=" * pad
    return base64.b64decode(s).decode("utf-8", errors="ignore")


def b64_encode(s: str) -> str:
    return base64.b64encode(s.encode()).decode()


def parse_match_time_vn(time_str: str) -> str:
    now = datetime.now(tz=WIB)
    m = re.match(
        r"(Hôm nay|Ngày mai|Hôm qua)\s+(\d{2}:\d{2})", time_str
    )
    if not m:
        return time_str
    day_word, hm = m.group(1), m.group(2)
    h, mi = map(int, hm.split(":"))
    if day_word == "Hôm nay":
        dt = now.replace(hour=h, minute=mi, second=0, microsecond=0)
    elif day_word == "Ngày mai":
        dt = (now + timedelta(days=1)).replace(
            hour=h, minute=mi, second=0, microsecond=0
        )
    else:
        dt = now.replace(hour=h, minute=mi, second=0, microsecond=0)
    return dt.strftime("%Y-%m-%d %H:%M")


def sort_key(s: dict):
    ts = s.get("time_sort", 0)
    return (1 if ts == 0 else 0, ts)


# ===================== FETCH =====================

def fetch_page(url: str, headers=None, retries: int = 3) -> str:
    h = headers or HEADERS
    for attempt in range(retries):
        try:
            r = _session.get(
                url, headers=h, impersonate=IMPERSONATE, timeout=30
            )
            if r.status_code == 200:
                return r.text
            elif r.status_code == 429:
                time.sleep((attempt + 1) * 3)
                continue
            else:
                return ""
        except Exception:
            if attempt < retries - 1:
                time.sleep(2 * (attempt + 1))
            else:
                return ""
    return ""


# ===================== DECODE STREAM URL =====================

def decode_video_response(resp_json: dict) -> list:
    """
    Decode response getMatchVideoUrl.
    url field → base64 → JSON → .vul → base64 → URL stream
    """
    urls = []
    url_field = resp_json.get("url", "")
    if not url_field:
        return urls

    try:
        # Layer 1: base64 decode
        inner_json_str = b64_decode(url_field)
        inner = json.loads(inner_json_str)

        # Layer 2: vul field (video URL) - juga base64
        vul = inner.get("vul", "")
        if vul:
            try:
                decoded_url = b64_decode(vul)
                if decoded_url.startswith("http"):
                    urls.append(decoded_url)
            except Exception:
                # Mungkin sudah plain URL
                if vul.startswith("http"):
                    urls.append(vul)

        # Layer 2b: mvu field (mobile video URL)
        mvu = inner.get("mvu", "")
        if mvu:
            try:
                decoded_mvu = b64_decode(mvu)
                if decoded_mvu.startswith("http") and decoded_mvu not in urls:
                    urls.append(decoded_mvu)
            except Exception:
                if mvu.startswith("http") and mvu not in urls:
                    urls.append(mvu)

    except Exception as e:
        print(f"        [!] Decode error: {e}")

    return urls


def fetch_stream_via_api(match_id: int, detail_html: str) -> list:
    """
    Call getMatchVideoUrl API untuk match tertentu.
    """
    # Build data parameter
    now_ms = int(time.time() * 1000)
    host_b64 = b64_encode("thuckhuyatv1.com")

    data_obj = {
        "time": now_ms,
        "sign": "",
        "tc": "",
        "ac": "",
        "host": host_b64,
        "matchId": match_id,
        "lang": "vi",
        "md5key": "superkey-123456",
        "platform": "pc",
        "sportType": 0,
    }

    # Coba extract sign/tc/ac dari JavaScript di detail page
    # (mungkin ada di variable atau function)
    sign_match = re.search(
        r'sign\s*[:=]\s*["\']([^"\']+)["\']', detail_html
    )
    tc_match = re.search(
        r'\btc\s*[:=]\s*["\']([^"\']+)["\']', detail_html
    )
    ac_match = re.search(
        r'\bac\s*[:=]\s*["\']([^"\']+)["\']', detail_html
    )
    if sign_match:
        data_obj["sign"] = sign_match.group(1)
    if tc_match:
        data_obj["tc"] = tc_match.group(1)
    if ac_match:
        data_obj["ac"] = ac_match.group(1)

    data_b64 = b64_encode(json.dumps(data_obj, separators=(",", ":")))
    url = f"{VIDEO_API}?data={data_b64}"

    try:
        r = _session.get(
            url, headers=HEADERS_API,
            impersonate=IMPERSONATE, timeout=30
        )
        if r.status_code == 200:
            resp = r.json()
            return decode_video_response(resp)
    except Exception as e:
        print(f"        [!] API error: {e}")

    return []


# ===================== SCRAPE DETAIL =====================

def extract_match_info(detail_html: str) -> dict:
    """Extract matchInfo JSON dari detail page."""
    m = re.search(
        r'let\s+matchInfo\s*=\s*(\{.*?\})\s*;',
        detail_html, re.DOTALL
    )
    if not m:
        # Coba pattern alternatif
        m = re.search(
            r'matchInfo\s*=\s*(\{"id".*?\})\s*;',
            detail_html, re.DOTALL
        )
    if not m:
        return {}

    try:
        # JSON di JS mungkin ada trailing content, ambil sampai } terakhir
        raw = m.group(1)
        # Fix: JSON mungkin di-escape
        raw = raw.replace("\\/", "/")
        return json.loads(raw)
    except json.JSONDecodeError:
        # Coba parse manual - ambil field penting
        info = {}
        id_m = re.search(r'"id"\s*:\s*(\d+)', raw)
        if id_m:
            info["id"] = int(id_m.group(1))
        time_m = re.search(r'"matchTime"\s*:\s*"([^"]+)"', raw)
        if time_m:
            info["matchTime"] = time_m.group(1)
        home_m = re.search(r'"homeName"\s*:\s*"([^"]+)"', raw)
        if home_m:
            info["homeName"] = home_m.group(1)
        guest_m = re.search(r'"guestName"\s*:\s*"([^"]+)"', raw)
        if guest_m:
            info["guestName"] = guest_m.group(1)
        leg_m = re.search(r'"legName"\s*:\s*"([^"]+)"', raw)
        if leg_m:
            info["legName"] = leg_m.group(1)
        home_img = re.search(r'"hoTeamImg"\s*:\s*"([^"]+)"', raw)
        if home_img:
            info["hoTeamImg"] = home_img.group(1).replace("\\/", "/")
        guest_img = re.search(r'"guTeamImg"\s*:\s*"([^"]+)"', raw)
        if guest_img:
            info["guTeamImg"] = guest_img.group(1).replace("\\/", "/")
        return info
    return {}


def fetch_stream_urls(detail_url: str) -> list:
    """Fetch detail page → extract matchInfo → call video API."""
    if not detail_url:
        return []

    detail_html = fetch_page(detail_url)
    if not detail_html:
        return []

    # 1. Coba langsung regex m3u8/flv di HTML
    urls = []
    patterns = [
        r'(https?://[^"\'\s\\]+\.m3u8[^"\'\s\\]*)',
        r'(https?://[^"\'\s\\]+\.flv[^"\'\s\\]*)',
    ]
    for pat in patterns:
        for u in re.findall(pat, detail_html):
            u = html_mod.unescape(u).strip()
            if u.startswith("http") and u not in urls:
                urls.append(u)

    # 2. Call video API
    info = extract_match_info(detail_html)
    match_id = info.get("id", 0)
    if match_id:
        api_urls = fetch_stream_via_api(match_id, detail_html)
        for u in api_urls:
            if u not in urls:
                urls.append(u)

    return urls


# ===================== SCRAPE LISTING =====================

def fetch_all_matches() -> list:
    print("[*] Mengambil daftar match...")
    all_items = []

    for page in range(1, MAX_PAGES + 1):
        url = f"{BASE}/today" if page == 1 else f"{BASE}/today?pageNum={page}"
        try:
            html = fetch_page(url)
            if not html:
                break
            soup = BeautifulSoup(html, "html.parser")
            items = soup.find_all("bongda")
            if not items:
                break

            for item in items:
                match = parse_match_item(item)
                if match:
                    all_items.append(match)

            print(f"    -> Page {page}: {len(items)} match")

            tips = soup.find("div", id="pageTips")
            if tips:
                m = re.search(r"of\s+(\d+)\s+items", tips.get_text())
                if m and len(all_items) >= int(m.group(1)):
                    break
            if len(items) < 5:
                break
            time.sleep(DELAY)
        except Exception as e:
            print(f"    [!] Page {page}: {e}")
            break

    print(f"    Total match: {len(all_items)}")
    return all_items


def parse_match_item(item) -> dict:
    try:
        title_div = item.find("div", class_="football_item_title")
        if not title_div:
            return None
        divs = title_div.find_all("div")
        league = divs[0].get_text(strip=True) if len(divs) > 0 else ""
        time_raw = divs[1].get_text(strip=True) if len(divs) > 1 else ""

        teams = item.find_all("div", class_="team-item")
        if len(teams) < 2:
            return None

        home_name, home_logo = "", ""
        away_name, away_logo = "", ""
        img1 = teams[0].find("img")
        name1 = teams[0].find("div", class_="team-name")
        if img1:
            home_logo = img1.get("src", "")
        if name1:
            home_name = name1.get_text(strip=True)
        img2 = teams[1].find("img")
        name2 = teams[1].find("div", class_="team-name")
        if img2:
            away_logo = img2.get("src", "")
        if name2:
            away_name = name2.get_text(strip=True)

        a_tag = item.find("a", class_="football_item_team_info")
        detail_url = ""
        if a_tag:
            href = a_tag.get("href", "")
            if href.startswith("/"):
                detail_url = f"{BASE}{href}"
            elif href.startswith("http"):
                detail_url = href

        time_label = parse_match_time_vn(time_raw)
        time_sort = 0
        try:
            dt = datetime.strptime(
                time_label, "%Y-%m-%d %H:%M"
            ).replace(tzinfo=WIB)
            time_sort = int(dt.timestamp())
        except Exception:
            pass

        return {
            "league": clean(league),
            "home": clean(home_name),
            "away": clean(away_name),
            "home_logo": home_logo,
            "away_logo": away_logo,
            "time_label": time_label,
            "time_sort": time_sort,
            "detail_url": detail_url,
        }
    except Exception:
        return None


# ===================== WORKER (THREAD) =====================

total_matches = 0


def worker(idx: int, match: dict) -> list:
    title = (
        f"{match['league']} {match['home']} "
        f"VS {match['away']} [{match['time_label']}]"
    )
    logo = match["home_logo"] or match["away_logo"]
    entries = []

    stream_urls = fetch_stream_urls(match["detail_url"])

    if stream_urls:
        for url in stream_urls:
            entries.append({
                "title": clean(title),
                "logo": logo,
                "league": match["league"],
                "url": url,
                "time_sort": match["time_sort"],
            })
    else:
        entries.append({
            "title": clean(title),
            "logo": logo,
            "league": match["league"],
            "url": match["detail_url"],
            "time_sort": match["time_sort"],
        })

    print(f"  [{idx}/{total_matches}] "
          f"{match['home']} vs {match['away']} "
          f"-> {len(entries)} stream")
    return entries


# ===================== GENERATE M3U =====================

def generate_m3u(all_entries: list) -> str:
    all_entries.sort(key=sort_key)
    lines = ["#EXTM3U"]
    seen = set()
    for e in all_entries:
        url = e["url"]
        if url in seen:
            continue
        seen.add(url)
        t = e["title"]
        logo = e["logo"]
        grp = e["league"]
        ref = get_stream_domain_referrer(url)
        ua = get_user_agent()
        lines.append(
            f'#EXTINF:-1 '
            f'tvg-id="" '
            f'tvg-name="{t}" '
            f'tvg-logo="{logo}" '
            f'group-title="{grp}",{t}'
        )
        lines.append(url)
        lines.append(f"#EXTVLCOPT:http-referrer={ref}")
        lines.append(f"#EXTVLCOPT:http-user-agent={ua}")
    return "\n".join(lines) + "\n"


# ===================== MAIN =====================

def main():
    global total_matches

    print("=" * 45)
    print("  M3U Generator - thuckhuyatv1.com")
    print("  curl_cffi + ThreadPool + Video API")
    print("=" * 45)

    matches = fetch_all_matches()
    total_matches = len(matches)

    all_entries = []
    with ThreadPoolExecutor(max_workers=MAX_WORKERS) as pool:
        futures = {
            pool.submit(worker, i + 1, m): i
            for i, m in enumerate(matches)
        }
        for fut in as_completed(futures):
            try:
                all_entries.extend(fut.result())
            except Exception as e:
                print(f"  [!] Error: {e}")

    print(f"\n[*] Total entry: {len(all_entries)}")

    m3u = generate_m3u(all_entries)
    out = Path(OUTPUT_FILE)
    out.write_text(m3u, encoding="utf-8")
    print(f"[OK] {out.resolve()}")
    print(f"     {out.stat().st_size / 1024:.1f} KB, "
          f"{len(all_entries)} entry")


if __name__ == "__main__":
    main()   
