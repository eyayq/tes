import re
import json
import base64
import threading
import time
import queue
from urllib.parse import unquote, urlparse
from datetime import datetime, timedelta, timezone
from concurrent.futures import ThreadPoolExecutor, as_completed

from curl_cffi import requests as cffi_requests
from playwright.sync_api import sync_playwright

BASE_URL = "https://fawanewss.co.uk"
SITE_DOMAIN = "https://fawanewss.co.uk"
HEADERS = {
    "User-Agent": "Mozilla/5.0 (Linux; Android 10; K) "
                  "AppleWebKit/537.36 (KHTML, like Gecko) "
                  "Chrome/158.0.0.0 Mobile Safari/537.36",
    "Accept": "*/*",
    "Referer": "https://fawanewss.co.uk/",
}
WIB = timezone(timedelta(hours=7))
UTC = timezone.utc

PROXY_URL = "http://svr000000:bhns0000@198.23.243.226:6361"

CATEGORY_LOGOS = {
    "NBA": "https://commons.wikimedia.org/wiki/Special:FilePath/Basketball_logo.png?width=200",
    "NFL": "https://commons.wikimedia.org/wiki/Special:FilePath/NFL_50th_anniversary_logo.png?width=200",
    "NHL": "https://commons.wikimedia.org/wiki/Special:FilePath/Logo_LNH_2025.png?width=200",
    "MLB": "https://commons.wikimedia.org/wiki/Special:FilePath/Major_League_Baseball_logo.svg?width=200",
    "F1": "https://commons.wikimedia.org/wiki/Special:FilePath/New_era_F1_logo.png?width=200",
    "MotoGP": "https://commons.wikimedia.org/wiki/Special:FilePath/Motogp_logo.svg?width=200",
    "Cricket": "https://commons.wikimedia.org/wiki/Special:FilePath/Cricket_ball.svg?width=200",
    "ODI": "https://commons.wikimedia.org/wiki/Special:FilePath/Cricket_ball.svg?width=200",
    "Tennis": "https://commons.wikimedia.org/wiki/Special:FilePath/Tennis_ball.svg?width=200",
    "Snooker": "https://commons.wikimedia.org/wiki/Special:FilePath/Pool-8-ball.svg?width=200",
    "Horse": "https://commons.wikimedia.org/wiki/Special:FilePath/Horse_head.svg?width=200",
    "UFC": "https://commons.wikimedia.org/wiki/Special:FilePath/UFC_Logo.png?width=200",
    "Boxing": "https://commons.wikimedia.org/wiki/Special:FilePath/Boxing_gloves.svg?width=200",
    "Champions": "https://commons.wikimedia.org/wiki/Special:FilePath/Soccer_ball.svg?width=200",
    "Cup": "https://commons.wikimedia.org/wiki/Special:FilePath/Soccer_ball.svg?width=200",
    "World Cup": "https://commons.wikimedia.org/wiki/Special:FilePath/Soccer_ball.svg?width=200",
    "Volleyball": "https://commons.wikimedia.org/wiki/Special:FilePath/Volleyball.svg?width=200",
    "Handball": "https://commons.wikimedia.org/wiki/Special:FilePath/Handball.svg?width=200",
    "Hockey": "https://commons.wikimedia.org/wiki/Special:FilePath/Field_hockey.svg?width=200",
    "football": "https://commons.wikimedia.org/wiki/Special:FilePath/Soccer_ball.svg?width=200",
    "ice-hockey": "https://commons.wikimedia.org/wiki/Special:FilePath/Logo_LNH_2025.png?width=200",
    "basketball": "https://commons.wikimedia.org/wiki/Special:FilePath/Basketball_logo.png?width=200",
}

# ─── Playwright singleton ───
_pw_instance = None
_browser = None
_pw_lock = threading.Lock()


def get_browser():
    global _pw_instance, _browser
    with _pw_lock:
        if _browser is None:
            _pw_instance = sync_playwright().start()
            _browser = _pw_instance.chromium.launch(
                headless=True,
                args=[
                    "--no-sandbox",
                    "--disable-dev-shm-usage",
                    "--disable-gpu",
                    "--disable-extensions",
                    "--disable-background-networking",
                    "--disable-sync",
                    "--disable-translate",
                    "--metrics-recording-only",
                    "--mute-audio",
                ]
            )
        return _browser


def close_browser():
    global _pw_instance, _browser
    with _pw_lock:
        if _browser:
            try:
                _browser.close()
            except Exception:
                pass
            try:
                _pw_instance.stop()
            except Exception:
                pass
            _browser = None
            _pw_instance = None


# ─── Playwright Worker (single-thread, thread-safe) ───
_pw_queue = queue.Queue()
_pw_worker_thread = None
_pw_worker_started = False
_pw_worker_lock = threading.Lock()


def _pw_worker():
    """Dedicated thread that owns the Playwright browser."""
    browser = get_browser()
    while True:
        item = _pw_queue.get()
        if item is None:
            break
        url, result_queue = item
        try:
            context = browser.new_context(
                user_agent=HEADERS["User-Agent"],
                ignore_https_errors=True,
            )
            page = context.new_page()
            captured = []
            done = threading.Event()

            def on_request(request):
                if done.is_set():
                    return
                if re.search(r'\.(m3u8|flv|mpd)', request.url):
                    captured.append(request.url)
                    done.set()

            page.on("request", on_request)
            try:
                page.goto(url, wait_until="commit", timeout=6000)
                done.wait(timeout=4)
            except Exception:
                pass
            finally:
                try:
                    page.close()
                except Exception:
                    pass
                try:
                    context.close()
                except Exception:
                    pass
            result_queue.put(captured[0] if captured else None)
        except Exception:
            result_queue.put(None)


def _start_pw_worker():
    global _pw_worker_thread, _pw_worker_started
    with _pw_worker_lock:
        if not _pw_worker_started:
            _pw_worker_thread = threading.Thread(
                target=_pw_worker, daemon=True
            )
            _pw_worker_thread.start()
            _pw_worker_started = True


def _stop_pw_worker():
    global _pw_worker_started
    _pw_queue.put(None)
    if _pw_worker_thread:
        _pw_worker_thread.join(timeout=5)
    _pw_worker_started = False


def resolve_stream(url):
    """Thread-safe: submit to worker, wait for result."""
    _start_pw_worker()
    result_queue = queue.Queue()
    _pw_queue.put((url, result_queue))
    return result_queue.get(timeout=15)


# ─── Parse __next_f.push ───
def _parse_next_f(html):
    pattern = r'self\.__next_f\.push\(\[1,"(.*?)"\]\)'
    chunks = re.findall(pattern, html, re.DOTALL)
    full_text = ""
    for chunk in chunks:
        full_text += chunk.replace('\\"', '"').replace("\\\\", "\\")

    matches = []
    for m in re.finditer(
        r'"home_en"\s*:\s*"([^"]+)"[^}]*?'
        r'"away_en"\s*:\s*"([^"]+)"[^}]*?'
        r'"league_en"\s*:\s*"([^"]*)"[^}]*?'
        r'"match_time"\s*:\s*"([^"]*)"[^}]*?'
        r'"stream_url"\s*:\s*"([^"]*)"[^}]*?'
        r'"startTime"\s*:\s*(\d+)',
        full_text
    ):
        home, away, league, mtime, surl, st = m.groups()
        if not home or not away or not surl:
            continue
        matches.append({
            "name": f"{home} vs {away}",
            "category": league,
            "stream_url": surl,
            "startTime": int(st),
            "home_logo": "",
        })

    seen = set()
    unique = []
    for m in matches:
        key = (m["name"], m["startTime"])
        if key not in seen:
            seen.add(key)
            unique.append(m)
    return unique


# ─── Fetch data (proxy → playwright fallback) ───
def fetch_api():
    try:
        r = cffi_requests.get(
            BASE_URL + "/live-matches/",
            headers={
                "User-Agent": HEADERS["User-Agent"],
                "Accept": "text/html,application/xhtml+xml",
                "Referer": BASE_URL + "/",
            },
            timeout=20,
            impersonate="chrome124",
            proxies={"http": PROXY_URL, "https": PROXY_URL},
        )
        if r.status_code == 200 and "__next_f" in r.text:
            print(f"   ✓ curl_cffi + proxy OK ({len(r.text)} chars)")
            return _parse_next_f(r.text)
        else:
            print(f"   ⚠ curl_cffi: status={r.status_code}, "
                  f"has_next_f={'__next_f' in r.text}")
    except Exception as ex:
        print(f"   ⚠ curl_cffi: {ex}")

    try:
        browser = get_browser()
        context = browser.new_context(
            user_agent=HEADERS["User-Agent"],
            ignore_https_errors=True,
        )
        page = context.new_page()
        page.goto(BASE_URL + "/live-matches/",
                  wait_until="commit", timeout=30000)
        page.wait_for_timeout(8000)
        html = page.content()
        context.close()
        if "__next_f" in html:
            print(f"   ✓ Playwright OK ({len(html)} chars)")
            return _parse_next_f(html)
        else:
            print(f"   ⚠ Playwright: no __next_f ({len(html)} chars)")
            with open("debug_page.html", "w") as f:
                f.write(html[:5000])
    except Exception as ex:
        print(f"   ⚠ Playwright: {ex}")

    return []


# ─── Fetch player page (curl_cffi + proxy) ───
def fetch(url, referer=None):
    h = {**HEADERS}
    if referer:
        h["Referer"] = referer
    r = cffi_requests.get(
        url, headers=h, timeout=15, impersonate="chrome124",
        proxies={"http": PROXY_URL, "https": PROXY_URL},
    )
    r.raise_for_status()
    return r.text


# ─── Decode ───
def _decode_stream(encoded):
    try:
        raw = base64.b64decode(encoded).decode('utf-8')
        return unquote(raw)
    except Exception:
        try:
            return base64.b64decode(encoded).decode('utf-8')
        except Exception:
            return None


# ─── Extract matches ───
def extract_matches(data):
    if not data:
        return []
    return data


# ─── Waktu ───
def get_wib_dt(match):
    st = match.get("startTime", 0)
    if st:
        dt_utc = datetime.fromtimestamp(st / 1000, tz=UTC)
        dt_wib = dt_utc.astimezone(WIB)
        return dt_wib.strftime("%d/%m/%Y %H:%M"), dt_wib
    return "", datetime.now(tz=WIB)


# ─── Parse player page ───
def parse_player_page(html):
    streams = []
    for encoded in re.findall(r"loadStream\('([^']+)',\s*this\)", html):
        decoded = _decode_stream(encoded)
        if decoded and decoded not in streams:
            streams.append(decoded)
    for encoded in re.findall(
        r"window\.__secure_nav\['[^']+'\]\s*=\s*\"([^\"]+)\"", html
    ):
        decoded = _decode_stream(encoded)
        if decoded and decoded not in streams:
            streams.append(decoded)
    for ace_url in re.findall(
        r"window\.__ace_urls\['[^']+'\]\s*=\s*\"([^\"]+)\"", html
    ):
        if ace_url and ace_url not in streams:
            streams.append(ace_url)
    if not streams:
        var_pattern = r'var\s+(\w+)\s*=\s*["\']([^"\']+)["\']'
        variables = {}
        for m in re.finditer(var_pattern, html):
            variables[m.group(1)] = m.group(2)
        arr_match = re.search(r'var\s+\w+\s*=\s*\[(.*?)\]', html, re.DOTALL)
        if arr_match:
            for expr in arr_match.group(1).split(','):
                expr = expr.strip()
                if not expr:
                    continue
                resolved = re.sub(
                    r'\b(\w+)\b',
                    lambda m: variables.get(m.group(1), m.group(1)),
                    expr
                )
                resolved = resolved.replace('+', '').replace(' ', '')
                if re.search(r'\.(m3u8|flv|mpd)', resolved):
                    if resolved not in streams:
                        streams.append(resolved)
    if not streams:
        for pat in [
            r'https?://[^\s"\'<>\\]+?\.(?:m3u8|flv|mpd)[^\s"\'<>\\]*',
        ]:
            for url in re.findall(pat, html):
                url = url.replace('\\/', '/').replace('\\u002F', '/')
                url = re.sub(r'\s+', '', url).rstrip('",)')
                if url and len(url) > 10 and url not in streams:
                    streams.append(url)
    return streams


# ─── Logo ───
def get_logo(category, home_logo, source=""):
    if home_logo:
        return home_logo
    for key, logo in CATEGORY_LOGOS.items():
        if key.lower() in category.lower() or key.lower() in source.lower():
            return logo
    return ""


# ─── Phase 1 ───
def fetch_player_page(match):
    if not match["stream_url"]:
        return None
    try:
        detail_html = fetch(match["stream_url"])
    except Exception as ex:
        print(f"      ⚠ {match['name']}: {ex}")
        return None
    raw_streams = parse_player_page(detail_html)
    if not raw_streams:
        return None
    return {
        "name": match["name"],
        "category": match["category"],
        "startTime": match["startTime"],
        "home_logo": match["home_logo"],
        "raw_streams": raw_streams,
    }


# ─── Resolve one stream (wrapper for threading) ───
def _resolve_one(args):
    idx, stream = args
    # Langsung pass-through, tidak perlu Playwright
    if (stream.startswith("acestream://")
            or "youtube.com" in stream
            or "youtu.be" in stream
            or re.search(r'\.(m3u8|flv|mpd)', stream)):
        return idx, stream
    # Hanya URL php/embed yang perlu intercept
    real = resolve_stream(stream)
    return idx, real


# ─── Generate M3U ───
def generate_m3u(entries, filename="playlist.m3u"):
    lines = ["#EXTM3U"]
    for e in entries:
        title = f'{e["name"]} - {e["date_wib"]}'
        inf = (
            f'#EXTINF:-1 '
            f'tvg-logo="{e["logo"]}" '
            f'group-title="{e["category"]}" '
            f'tvg-name="{e["name"]}",{title}'
        )
        lines.append(inf)
        lines.append(f'#EXTVLCOPT:http-user-agent={e["user_agent"]}')
        lines.append(f'#EXTVLCOPT:http-referrer={e["referrer"]}')
        lines.append(e["stream_url"])
        lines.append("")
    with open(filename, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
    print(f"\n✅ {filename} → {len(entries)} stream")


# ─── Main ───
def main():
    print("1. Fetch data...")
    data = fetch_api()
    if not data:
        print("   ⚠ Data kosong! Cek debug_page.html")
        close_browser()
        return

    matches = extract_matches(data)
    print(f"2. Total match: {len(matches)}")
    if not matches:
        close_browser()
        return

    # ── Filter: hanya yang LIVE ──
    now_ms = int(time.time() * 1000)
    live_matches = [m for m in matches if m["startTime"] <= now_ms]
    skipped = len(matches) - len(live_matches)
    if skipped:
        print(f"   ⏭  Skip {skipped} upcoming, "
              f"tinggal {len(live_matches)} live")
    matches = live_matches
    if not matches:
        print("   ⚠ Tidak ada match live saat ini.")
        close_browser()
        return

    ua = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
          "AppleWebKit/537.36 (KHTML, like Gecko) "
          "Chrome/120.0.0.0 Safari/537.36")

    # ── Phase 1: parallel fetch player pages ──
    print(f"\n   Phase 1: Fetch {len(matches)} player pages "
          f"(7 threads)...")
    entries = []
    with ThreadPoolExecutor(max_workers=7) as pool:
        futures = {pool.submit(fetch_player_page, m): m for m in matches}
        for future in as_completed(futures):
            try:
                result = future.result()
            except Exception as ex:
                match = futures[future]
                print(f"   ⚠ {match['name']}: {ex}")
                continue
            if not result:
                continue
            entries.append(result)

    print(f"   Got {len(entries)} matches.")

    # ── Phase 2: PARALLEL intercept streams ──
    all_streams = []
    for e in entries:
        for s in e["raw_streams"]:
            all_streams.append((e, s))

    total = len(all_streams)
    print(f"\n   Phase 2: Resolve {total} streams (4 threads)...")

    results = [None] * total
    done_count = 0
    with ThreadPoolExecutor(max_workers=4) as pool:
        futures = {
            pool.submit(_resolve_one, (idx, s)): idx
            for idx, (e, s) in enumerate(all_streams)
        }
        for future in as_completed(futures):
            idx = futures[future]
            try:
                _, resolved = future.result()
                results[idx] = resolved
            except Exception:
                results[idx] = None
            done_count += 1
            e, s = all_streams[idx]
            if results[idx]:
                print(f"   [{done_count}/{total}] ✓ {s[:50]}")
            else:
                print(f"   [{done_count}/{total}] ✗ {s[:50]} "
                      f"(no stream)")

    # Collect resolved per entry
    for e in entries:
        resolved = []
        for s in e["raw_streams"]:
            for idx, (ee, ss) in enumerate(all_streams):
                if ee is e and ss == s:
                    if results[idx]:
                        resolved.append(results[idx])
                    break
        e["resolved_streams"] = resolved

    # ── Build final entries ──
    final_entries = []
    for e in entries:
        date_wib, wib_dt = get_wib_dt(e)
        logo = get_logo(e["category"], e["home_logo"])
        for stream in e["resolved_streams"]:
            final_entries.append({
                "name": e["name"],
                "category": e["category"],
                "date_wib": date_wib,
                "logo": logo,
                "stream_url": stream,
                "user_agent": ua,
                "referrer": SITE_DOMAIN,
                "sort_key": wib_dt,
            })

    # ── Cleanup ──
    _stop_pw_worker()
    close_browser()

    final_entries.sort(key=lambda x: x["sort_key"])
    generate_m3u(final_entries)


if __name__ == "__main__":
    main()   
