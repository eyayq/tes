#!/usr/bin/env python3
"""
M3U Generator - thuckhuyatv1.com
+ curl_cffi + SeleniumBase UC + Camoufox + Playwright
+ Residential Proxy + ThreadPool
"""

import re
import time
import json
import base64
import html as html_mod
import threading
import argparse
from datetime import datetime, timezone, timedelta
from urllib.parse import urlparse
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor, as_completed

import seleniumbase
from bs4 import BeautifulSoup
from curl_cffi import requests as cffi_requests
from seleniumbase import Driver
from playwright.sync_api import sync_playwright
from camoufox.sync_api import Camoufox

# ===================== KONFIG =====================
BASE = "https://thuckhuyatv1.com"
VIDEO_API = "https://video.footballvn.cc/videoInfo/getMatchVideoUrl"
WIB = timezone(timedelta(hours=7))
OUTPUT_FILE = "playlist.m3u"
MAX_PAGES = 20
DELAY = 0.5
MAX_WORKERS = 5
IMPERSONATE = "chrome"
DEBUG = False

# --- PROXY RESIDENTIAL ---
PROXY_HOST = "104.207.56.172"
PROXY_PORT = "3129"
PROXY_USER = "fz9k6u2ct9z0"
PROXY_PASS = "bq2e2bjsa7w657l"
PROXY_URL = f"http://{PROXY_USER}:{PROXY_PASS}@{PROXY_HOST}:{PROXY_PORT}"
PROXIES = {"http": PROXY_URL, "https": PROXY_URL}
PROXY_PW = {
    "server": f"http://{PROXY_HOST}:{PROXY_PORT}",
    "username": PROXY_USER,
    "password": PROXY_PASS,
}
seleniumbase.config.proxy_string = f"{PROXY_HOST}:{PROXY_PORT}"

EXTRA_HEADERS = {
    "accept-language": "id-ID,id;q=0.5",
}

EXTRA_HEADERS_API = {
    "accept": "application/json, text/javascript, */*; q=0.01",
    "origin": BASE,
    "accept-language": "id-ID,id;q=0.7",
}

# ===================== SESSIONS =====================
_session = cffi_requests.Session()
_sb_lock = threading.Lock()
_cm_lock = threading.Lock()
_pw_lock = threading.Lock()
_cf_cookies = {}


# ===================== SELENIUMBASE WARMUP =====================

def sb_warmup(url=None):
    global _cf_cookies
    url = url or f"{BASE}/today"
    with _sb_lock:
        print("[*] SeleniumBase UC warmup (proxy)...")
        driver = Driver(uc=True)
        try:
            driver.uc_open_with_reconnect(url, 4)
            for _ in range(15):
                cookies = driver.get_cookies()
                if any(c["name"] == "cf_clearance" for c in cookies):
                    break
                time.sleep(1)
            cookies = driver.get_cookies()
            for c in cookies:
                _cf_cookies[c["name"]] = c["value"]
            if "cf_clearance" in _cf_cookies:
                print("[i] cf_clearance acquired (SB)")
            else:
                print("[!] cf_clearance NOT found (SB)")
        except Exception as e:
            print(f"[!] SeleniumBase: {e}")
        finally:
            driver.quit()
    return _cf_cookies


# ===================== CAMOUFOX WARMUP =====================

def cm_warmup(url=None):
    global _cf_cookies
    url = url or f"{BASE}/today"
    with _cm_lock:
        print("[*] Camoufox warmup (proxy)...")
        try:
            with Camoufox(
                headless=True,
                proxy=PROXY_PW,
                geoip=True,
                canvas_noise=False,
                i_know_what_im_doing=True,
            ) as browser:
                context = browser.new_context()
                page = context.new_page()
                page.goto(url, wait_until="domcontentloaded", timeout=60000)

                for _ in range(20):
                    cookies = context.cookies()
                    if any(c["name"] == "cf_clearance" for c in cookies):
                        break
                    time.sleep(1)

                cookies = context.cookies()
                for c in cookies:
                    _cf_cookies[c["name"]] = c["value"]
                if "cf_clearance" in _cf_cookies:
                    print("[i] cf_clearance acquired (Camoufox)")
                else:
                    print("[!] cf_clearance NOT found (Camoufox)")
        except Exception as e:
            print(f"[!] Camoufox: {e}")
    return _cf_cookies


# ===================== PLAYWRIGHT WARMUP =====================

def pw_warmup(url=None):
    global _cf_cookies
    url = url or f"{BASE}/today"
    with _pw_lock:
        print("[*] Playwright warmup (proxy)...")
        try:
            with sync_playwright() as p:
                browser = p.chromium.launch(
                    headless=True,
                    args=[
                        "--disable-blink-features=AutomationControlled",
                        "--no-sandbox",
                    ],
                    proxy=PROXY_PW,
                )
                ctx = browser.new_context(
                    locale="id-ID",
                    viewport={"width": 1920, "height": 1080},
                )
                ctx.add_init_script("""
                    Object.defineProperty(navigator, 'webdriver',
                        {get: () => undefined});
                    window.chrome = { runtime: {} };
                """)
                page = ctx.new_page()
                page.goto(url, wait_until="domcontentloaded", timeout=60000)

                for _ in range(20):
                    cookies = ctx.cookies()
                    if any(c["name"] == "cf_clearance" for c in cookies):
                        break
                    time.sleep(1)

                cookies = ctx.cookies()
                for c in cookies:
                    _cf_cookies[c["name"]] = c["value"]
                if "cf_clearance" in _cf_cookies:
                    print("[i] cf_clearance acquired (PW)")
                else:
                    print("[!] cf_clearance NOT found (PW)")
                browser.close()
        except Exception as e:
            print(f"[!] Playwright: {e}")
    return _cf_cookies


def get_cookies_header():
    if not _cf_cookies:
        return ""
    return "; ".join(f"{k}={v}" for k, v in _cf_cookies.items())


def inject_cookies(headers):
    cookie_str = get_cookies_header()
    if cookie_str:
        h = dict(headers)
        h["cookie"] = cookie_str
        return h
    return headers


def refresh_cookies(url=None):
    url = url or f"{BASE}/today"
    sb_warmup(url)
    if "cf_clearance" not in _cf_cookies:
        cm_warmup(url)
    if "cf_clearance" not in _cf_cookies:
        pw_warmup(url)


# ===================== UTILS =====================

def clean(t):
    t = html_mod.unescape(t)
    t = t.replace(",", " ").replace('"', "'").strip()
    return re.sub(r"\s+", " ", t)


def get_stream_domain_referrer(url):
    p = urlparse(url)
    return f"{p.scheme}://{p.netloc}/"


def b64_decode(s):
    s = s.strip()
    pad = 4 - len(s) % 4
    if pad != 4:
        s += "=" * pad
    return base64.b64decode(s).decode("utf-8", errors="ignore")


def b64_encode(s):
    return base64.b64encode(s.encode()).decode()


def parse_match_time_vn(time_str):
    now = datetime.now(tz=WIB)
    m = re.match(
        r"(Hôm nay|Ngày mai)\s+(\d{2}:\d{2})", time_str
    )
    if not m:
        return time_str
    day_word, hm = m.group(1), m.group(2)
    h, mi = map(int, hm.split(":"))
    if day_word == "Hôm nay":
        dt = now.replace(hour=h, minute=mi, second=0)
    else:
        dt = (now + timedelta(days=1)).replace(
            hour=h, minute=mi, second=0
        )
    return dt.strftime("%Y-%m-%d %H:%M")


def sort_key(s):
    ts = s.get("time_sort", 0)
    return (1 if ts == 0 else 0, ts)


# ===================== FETCH =====================

def fetch_page(url, retries=3):
    h = inject_cookies(EXTRA_HEADERS)
    for attempt in range(retries):
        try:
            r = _session.get(
                url, headers=h,
                impersonate=IMPERSONATE,
                proxies=PROXIES,
                timeout=30
            )
            if r.status_code == 200:
                return r.text
            elif r.status_code == 429:
                time.sleep((attempt + 1) * 3)
                continue
            elif r.status_code == 403:
                print(f"    [!] 403, refresh cookie")
                refresh_cookies(url)
                h = inject_cookies(EXTRA_HEADERS)
                continue
            else:
                return ""
        except Exception:
            if attempt < retries - 1:
                time.sleep(2 * (attempt + 1))
            else:
                return ""
    return ""


# ===================== VIDEO API =====================

def decode_video_response(resp_json):
    urls = []
    url_field = resp_json.get("url", "")
    if not url_field:
        return urls
    try:
        inner_str = b64_decode(url_field)
        inner = json.loads(inner_str)
        for key in ("vul", "mvu"):
            val = inner.get(key, "")
            if val:
                try:
                    decoded = b64_decode(val)
                    if decoded.startswith("http"):
                        urls.append(decoded)
                except Exception:
                    if val.startswith("http"):
                        urls.append(val)
    except Exception as e:
        print(f"        [!] Decode: {e}")
    return urls


def fetch_stream_via_api(match_id, detail_html):
    m = re.search(
        r'getMatchVideoUrl\?data=([A-Za-z0-9+/=]+)',
        detail_html
    )
    if m:
        data_b64 = m.group(1)
        print("        [i] Data param found in HTML")
    else:
        now_ms = int(time.time() * 1000)
        data_obj = {
            "time": now_ms,
            "sign": "",
            "tc": "",
            "ac": "",
            "host": b64_encode("thuckhuyatv1.com"),
            "matchId": match_id,
            "lang": "vi",
            "md5key": "superkey-123456",
            "platform": "pc",
            "sportType": 0,
        }
        for key, pat in [
            ("sign", r'["\']sign["\']\s*[:=]\s*["\']([^"\']+)["\']'),
            ("tc", r'["\']tc["\']\s*[:=]\s*["\']([^"\']+)["\']'),
            ("ac", r'["\']ac["\']\s*[:=]\s*["\']([^"\']+)["\']'),
        ]:
            mm = re.search(pat, detail_html)
            if mm:
                data_obj[key] = mm.group(1)
        data_b64 = b64_encode(
            json.dumps(data_obj, separators=(",", ":"))
        )
        print("        [i] Data param built manually")

    url = f"{VIDEO_API}?data={data_b64}"
    h = inject_cookies(EXTRA_HEADERS_API)
    try:
        r = _session.get(
            url, headers=h,
            impersonate=IMPERSONATE,
            proxies=PROXIES,
            timeout=30
        )
        if r.status_code == 200:
            resp = r.json()
            urls = decode_video_response(resp)
            if urls:
                print(f"        [i] API OK: {len(urls)} URL")
            return urls
        elif r.status_code == 403:
            print(f"        [!] API 403, refresh cookie")
            refresh_cookies(url)
            h = inject_cookies(EXTRA_HEADERS_API)
            r = _session.get(
                url, headers=h,
                impersonate=IMPERSONATE,
                proxies=PROXIES,
                timeout=30
            )
            if r.status_code == 200:
                resp = r.json()
                urls = decode_video_response(resp)
                if urls:
                    print(f"        [i] API OK (retry): {len(urls)} URL")
                return urls
            else:
                print(f"        [!] API retry HTTP {r.status_code}")
    except Exception as e:
        print(f"        [!] API: {e}")
    return []


# ===================== SCRAPE DETAIL =====================

def extract_match_id(detail_html):
    m = re.search(r'"id"\s*:\s*(\d+)', detail_html)
    if m:
        return int(m.group(1))
    return 0


def fetch_stream_urls(detail_url):
    if not detail_url:
        return []

    detail_html = fetch_page(detail_url)
    if not detail_html:
        return []

    if DEBUG:
        mid = extract_match_id(detail_html)
        dbg = Path(f"/tmp/debug_{mid}.html")
        dbg.write_text(detail_html, encoding="utf-8")
        print(f"        [DEBUG] {dbg}")

    urls = []
    for pat in [
        r'(https?://[^"\'\s\\]+\.m3u8[^"\'\s\\]*)',
        r'(https?://[^"\'\s\\]+\.flv[^"\'\s\\]*)',
    ]:
        for u in re.findall(pat, detail_html):
            u = html_mod.unescape(u).strip()
            if u.startswith("http") and u not in urls:
                urls.append(u)

    match_id = extract_match_id(detail_html)
    if match_id:
        api_urls = fetch_stream_via_api(match_id, detail_html)
        for u in api_urls:
            if u not in urls:
                urls.append(u)

    return urls


# ===================== LISTING =====================

def fetch_all_matches():
    print("[*] Mengambil daftar match...")
    all_items = []
    for page in range(1, MAX_PAGES + 1):
        url = (f"{BASE}/today" if page == 1
               else f"{BASE}/today?pageNum={page}")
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
            print(f"    -> Page {page}: {len(items)}")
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
    print(f"    Total: {len(all_items)}")
    return all_items


def parse_match_item(item):
    try:
        td = item.find("div", class_="football_item_title")
        if not td:
            return None
        divs = td.find_all("div")
        league = divs[0].get_text(strip=True) if divs else ""
        time_raw = divs[1].get_text(strip=True) if len(divs) > 1 else ""

        teams = item.find_all("div", class_="team-item")
        if len(teams) < 2:
            return None

        hn, hl, an, al = "", "", "", ""
        i1, n1 = teams[0].find("img"), teams[0].find("div", class_="team-name")
        if i1: hl = i1.get("src", "")
        if n1: hn = n1.get_text(strip=True)
        i2, n2 = teams[1].find("img"), teams[1].find("div", class_="team-name")
        if i2: al = i2.get("src", "")
        if n2: an = n2.get_text(strip=True)

        a = item.find("a", class_="football_item_team_info")
        du = ""
        if a:
            h = a.get("href", "")
            if h.startswith("/"): du = f"{BASE}{h}"
            elif h.startswith("http"): du = h

        tl = parse_match_time_vn(time_raw)
        ts = 0
        try:
            dt = datetime.strptime(tl, "%Y-%m-%d %H:%M").replace(tzinfo=WIB)
            ts = int(dt.timestamp())
        except Exception:
            pass

        return {
            "league": clean(league),
            "home": clean(hn),
            "away": clean(an),
            "home_logo": hl,
            "away_logo": al,
            "time_label": tl,
            "time_sort": ts,
            "detail_url": du,
        }
    except Exception:
        return None


# ===================== WORKER =====================

total_matches = 0

def worker(idx, match):
    title = (f"{match['league']} {match['home']} "
             f"VS {match['away']} [{match['time_label']}]")
    logo = match["home_logo"] or match["away_logo"]
    entries = []
    stream_urls = fetch_stream_urls(match["detail_url"])
    if stream_urls:
        for u in stream_urls:
            entries.append({
                "title": clean(title),
                "logo": logo,
                "league": match["league"],
                "url": u,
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


# ===================== M3U =====================

def generate_m3u(entries):
    entries.sort(key=sort_key)
    lines = ["#EXTM3U"]
    seen = set()
    for e in entries:
        u = e["url"]
        if u in seen:
            continue
        seen.add(u)
        ref = get_stream_domain_referrer(u)
        lines.append(
            f'#EXTINF:-1 tvg-id="" '
            f'tvg-name="{e["title"]}" '
            f'tvg-logo="{e["logo"]}" '
            f'group-title="{e["league"]}",{e["title"]}'
        )
        lines.append(u)
        lines.append(f"#EXTVLCOPT:http-referrer={ref}")
    return "\n".join(lines) + "\n"


# ===================== MAIN =====================

def main():
    global total_matches, DEBUG

    parser = argparse.ArgumentParser()
    parser.add_argument("--debug", action="store_true")
    args = parser.parse_args()
    if args.debug:
        DEBUG = True

    print("=" * 45)
    print("  M3U Generator - thuckhuyatv1.com")
    print(f"  Proxy: {PROXY_HOST}:{PROXY_PORT}")
    print("  curl_cffi(chrome) + SB + Camoufox + PW")
    print("=" * 45)

    refresh_cookies()

    matches = fetch_all_matches()
    total_matches = len(matches)

    all_entries = []
    with ThreadPoolExecutor(max_workers=MAX_WORKERS) as pool:
        futs = {
            pool.submit(worker, i + 1, m): i
            for i, m in enumerate(matches)
        }
        for f in as_completed(futs):
            try:
                all_entries.extend(f.result())
            except Exception as e:
                print(f"  [!] {e}")

    print(f"\n[*] Total: {len(all_entries)}")
    m3u = generate_m3u(all_entries)
    out = Path(OUTPUT_FILE)
    out.write_text(m3u, encoding="utf-8")
    print(f"[OK] {out.resolve()}")
    print(f"     {out.stat().st_size / 1024:.1f} KB")

    if DEBUG:
        print(f"\n[DEBUG] File di /tmp/debug_*.html")


if __name__ == "__main__":
    main()   
