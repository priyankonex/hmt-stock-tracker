import asyncio
import hashlib
import html
import json
import os
import random
import re
import time
from collections import Counter
from pathlib import Path
from urllib.parse import urljoin

import httpx
from bs4 import BeautifulSoup

import monitor

BASE_URL = "https://www.hmtwatches.in/"
STORE_PAGES = [
    # Kohinoor Quartz & Automatic
    ("store-quartz-b1", "HMT Kohinoor Quartz B1 [hmtwatches.store]", "https://www.hmtwatches.store/product/0035cf80-48d5-4cf3-a02f-1f36b01071a5", "₹2899"),
    ("store-quartz-sunray", "HMT Kohinoor Quartz Sunray [hmtwatches.store]", "https://www.hmtwatches.store/product/3e3d31b3-236d-4611-bb9d-fffb268df514", "₹2599"),
    ("store-quartz-matte", "HMT Kohinoor Quartz Matte [hmtwatches.store]", "https://www.hmtwatches.store/product/1ebd9f44-2c38-4fa2-8596-67cda4608fed", "₹2599"),
    ("store-quartz-b-pink-sunray", "HMT Kohinoor Quartz B Pink Sunray [hmtwatches.store]", "https://www.hmtwatches.store/product/e1b512c1-35d7-4941-bc1d-c7e3f016de15", "₹2899"),
    ("store-quartz-b-lb-sunray", "HMT Kohinoor Quartz B Light Blue Sunray [hmtwatches.store]", "https://www.hmtwatches.store/product/9420ec5f-9703-4fcd-8495-1f051c4c6d56", "₹2899"),
    ("store-quartz-b-maroon-sunray", "HMT Kohinoor Quartz B Maroon Sunray [hmtwatches.store]", "https://www.hmtwatches.store/product/77733243-645c-4eac-8e69-63425e1cc09b", "₹2899"),
    ("store-quartz-b-db-matte", "HMT Kohinoor Quartz B Dark Blue Matte [hmtwatches.store]", "https://www.hmtwatches.store/product/1642e06c-2007-4f4d-bbe5-0b0d23f6ac97", "₹2899"),
    ("store-quartz-b-lb-matte", "HMT Kohinoor Quartz B Light Blue Matte [hmtwatches.store]", "https://www.hmtwatches.store/product/3de23e81-0c62-4528-af3a-e71c9b6298ca", "₹2899"),
    ("store-quartz-b-green", "HMT Kohinoor Quartz B Green [hmtwatches.store]", "https://www.hmtwatches.store/product/00d1cff6-95e4-4f4b-92ea-1fce7a7d932d", "₹2899"),
    ("store-quartz-b-grey", "HMT Kohinoor Quartz B Grey [hmtwatches.store]", "https://www.hmtwatches.store/product/a2c92e96-d388-4922-bcfe-8d6b58af7589", "₹2899"),
    ("store-quartz-b-kannada-black", "HMT Kohinoor Quartz B Kannada Black [hmtwatches.store]", "https://www.hmtwatches.store/product/362eae8f-3ea9-41a4-a88b-2fea72d738e2", "₹2899"),
    ("store-kohinoor-auto", "HMT Kohinoor Automatic [hmtwatches.store]", "https://www.hmtwatches.store/product/34aef933-9cb9-4a12-bbe3-7041e1c90677", "₹8999"),
    # Tareeq, Himalaya, Vijay, Pilot
    ("store-tareeq-quartz", "HMT Tareeq Quartz [hmtwatches.store]", "https://www.hmtwatches.store/product/6a41455b-5f12-4ee9-bec2-185c45f1d569", "₹2499"),
    ("store-himalaya-quartz-ips", "HMT Himalaya Quartz IPS [hmtwatches.store]", "https://www.hmtwatches.store/product/2ab8780d-a5f3-4c87-8051-dfc691d1cb11", "₹2699"),
    ("store-vijay-lum-quartz", "HMT Vijay Lum Quartz [hmtwatches.store]", "https://www.hmtwatches.store/product/2464a34f-9126-4fb8-8a64-3b6dcc04133c", "₹3099"),
    ("store-pilot-auto-black", "HMT Pilot Automatic Black [hmtwatches.store]", "https://www.hmtwatches.store/product/5cb806d1-3afa-4511-80b4-49e457c1cbab", "₹15499"),
    # Sangam
    ("store-sangam-mgss-06", "HMT Sangam MGSS 06 [hmtwatches.store]", "https://www.hmtwatches.store/product/20580712-e215-4fdc-8f22-47e2bac34a9b", "₹3299"),
    ("store-sangam-mgss-05", "HMT Sangam MGSS 05 [hmtwatches.store]", "https://www.hmtwatches.store/product/03c72bca-7137-4e09-9fdb-d953ee8261f1", "₹3299"),
    ("store-sangam-mgss-03", "HMT Sangam MGSS 03 [hmtwatches.store]", "https://www.hmtwatches.store/product/4ddd573c-c4cb-4192-a7cc-7560aba93808", "₹3299"),
    # Stellar Open Heart & Tiffany
    ("store-stellar-dass-04", "HMT Stellar DASS 04 Open Heart [hmtwatches.store]", "https://www.hmtwatches.store/product/bd4f707b-bd19-4139-bbba-89b62371bb89", "₹11499"),
    ("store-stellar-dass-01-tiffany", "HMT Stellar DASS 01 Tiffany Blue [hmtwatches.store]", "https://www.hmtwatches.store/product/a9358a7b-5f03-405d-a6d0-17c5659ca750", "₹11499"),
    # Kedar & Gandaberunda
    ("store-kedar-gp", "HMT Kedar Premium GP [hmtwatches.store]", "https://www.hmtwatches.store/product/0d2b1018-7e2b-4f49-857f-2e0e089a319b", "₹9299"),
    ("store-kedar-ss-b", "HMT Kedar Premium SS B [hmtwatches.store]", "https://www.hmtwatches.store/product/5286a8e0-5fb2-4e5d-8dee-edd5858139d0", "₹9299"),
    ("store-gandaberunda", "HMT Gandaberunda [hmtwatches.store]", "https://www.hmtwatches.store/product/ae83a55f-5649-4522-a719-839d6abae720", "₹2499"),
]

# v3.2 Fast Lane vs. Round-Robin Slow Lane configuration
FAST_KEYWORDS = (
    "kohinoor",
    "tareeq",
    "himalaya",
    "janata",
    "pilot",
    "vijay",
    "roman",
)
SLOW_KEYWORDS = (
    "kedar",
    "gandaberunda",
    "kannadiga",
)
STELLAR_FAST_TOKENS = ("dass-04", "dasl-04", "open-heart", "turquoise", "tiffany")
STELLAR_SLOW_TOKENS = ("maroon", "red")
SANGAM_FAST_TOKENS = ("white", "turquoise", "tiffany", "blue", "black")
SEARCH_BACKUP_KEYWORDS = ("kohinoor", "tareeq")

SCHEMA_VERSION = 4
STATE_FILE = Path("kohinoor_state.json")
MAX_CONCURRENCY = 2
STORE_CONCURRENCY = 4
PER_PAGE_STAGGER_SECONDS = 0.25
SAFE_MODE_STAGGER_SECONDS = 0.45
SAFE_MODE_DURATION_SECONDS = 1800
SLOW_LANE_BATCH_SIZE = int(os.getenv("SLOW_LANE_BATCH_SIZE", "8"))
DISCOVERY_TTL_SECONDS = 1800  # Refresh sitemap & URL list every 30 minutes
ERROR_ALERT_THRESHOLD = 10
RATE_LIMIT_COOLDOWN = 45
MAX_HISTORY_PER_ITEM = 100

_DISCOVERY_CACHE: tuple[float, list[dict], list[dict]] = (0.0, [], [])
_SITEMAP_CACHE: tuple[float, str] = (0.0, "")
_HMT_IN_BACKOFF_UNTIL = 0.0
_SAFE_MODE_UNTIL = 0.0


def _active_in_speed() -> tuple[int, float, bool]:
    """Returns (concurrency, stagger_secs, is_safe_mode) with auto-brake after 429."""
    if time.time() < _SAFE_MODE_UNTIL:
        return 1, SAFE_MODE_STAGGER_SECONDS, True
    conc = max(1, int(os.getenv("HMT_CONCURRENCY", str(MAX_CONCURRENCY))))
    stagger = max(0.05, float(os.getenv("PER_PAGE_STAGGER_SECONDS", str(PER_PAGE_STAGGER_SECONDS))))
    return conc, stagger, False
_SLOW_LANE_CURSOR = 0
_LIVE_STATS: dict = {
    "started_at": time.time(),
    "last_scan_ist": "Starting up...",
    "last_scan_secs": 0.0,
    "in_pages": 0,
    "in_fast_total": 0,
    "in_slow_total": 0,
    "in_checked_cycle": 0,
    "store_pages": 0,
    "in_stock": 0,
    "fast_names": [],
    "slow_names": [],
    "store_names": [],
}


def load_state() -> dict:
    if not STATE_FILE.exists():
        return {"_baseline_done": False, "_schema_version": SCHEMA_VERSION, "items": {}}
    return json.loads(STATE_FILE.read_text(encoding="utf-8"))


def save_state(state: dict) -> None:
    tmp = STATE_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(state, indent=2), encoding="utf-8")
    tmp.replace(STATE_FILE)


def send_telegram_notice(text: str) -> None:
    token = os.environ.get("TELEGRAM_BOT_TOKEN")
    chat_id = os.environ.get("TELEGRAM_CHAT_ID")
    if not token or not chat_id:
        return
    try:
        httpx.post(
            f"https://api.telegram.org/bot{token}/sendMessage",
            json={"chat_id": chat_id, "text": text, "disable_web_page_preview": True},
            timeout=15.0,
        )
    except httpx.HTTPError as exc:
        print(f"Notice send failed: {exc}")


def _init_hmt_cookies(client: httpx.AsyncClient) -> None:
    """Pre-seeds known HMT JS gate cookies so requests bypass the reload stub."""
    client.cookies.set("hmt_ok", "1", domain="www.hmtwatches.in", path="/")


def _apply_js_cookie_challenge(client: httpx.AsyncClient, page_html: str) -> bool:
    """Detects tiny JS document.cookie reload stubs (e.g. hmt_ok=1) and applies them dynamically."""
    if len(page_html) > 2000 or "document.cookie" not in page_html:
        return False
    matched = False
    for key, val in re.findall(r'document\.cookie\s*=\s*["\']([^=;\s"\']+)=([^;"\']*)', page_html):
        client.cookies.set(key, val, domain="www.hmtwatches.in", path="/")
        matched = True
    return matched


def classify_url_lane(clean_url: str) -> str | None:
    """Returns 'fast', 'slow', or None (skip) for an hmtwatches.in product URL."""
    low = clean_url.lower()
    if any(kw in low for kw in FAST_KEYWORDS):
        return "fast"
    if "stellar" in low:
        if any(tok in low for tok in STELLAR_FAST_TOKENS):
            return "fast"
        if any(tok in low for tok in STELLAR_SLOW_TOKENS):
            return "slow"
        return None
    if "sangam" in low:
        if any(tok in low for tok in SANGAM_FAST_TOKENS):
            return "fast"
        return "slow"
    if any(kw in low for kw in SLOW_KEYWORDS):
        return "slow"
    return None


async def fetch_sitemap_cached(client: httpx.AsyncClient) -> str:
    """Fetches hmtwatches.in sitemap.xml once per DISCOVERY_TTL_SECONDS."""
    global _SITEMAP_CACHE
    now = time.time()
    if _SITEMAP_CACHE[1] and (now - _SITEMAP_CACHE[0]) < DISCOVERY_TTL_SECONDS:
        return _SITEMAP_CACHE[1]
    try:
        resp = await client.get(f"{BASE_URL}sitemap.xml", headers=monitor.HEADERS, timeout=20.0)
        if resp.status_code == 200 and resp.text:
            _SITEMAP_CACHE = (now, resp.text)
            await asyncio.sleep(PER_PAGE_STAGGER_SECONDS)
            return resp.text
    except httpx.HTTPError:
        pass
    return _SITEMAP_CACHE[1]


async def discover_lanes(client: httpx.AsyncClient) -> tuple[list[dict], list[dict]]:
    """Discovers tracked hmtwatches.in URLs and partitions them into (fast_watches, slow_watches)."""
    seen: set[str] = set()
    fast_watches: list[dict] = []
    slow_watches: list[dict] = []

    def add_watch(full_url: str, fallback_name: str = "") -> None:
        clean_url = full_url.split("?")[0].strip()
        if not clean_url or clean_url in seen:
            return
        lane = classify_url_lane(clean_url)
        if lane is None:
            return
        seen.add(clean_url)
        slug_match = re.search(r"(product-(\d+)-[a-z0-9-]+)", clean_url, re.I)
        watch_id = slug_match.group(1).lower() if slug_match else clean_url
        numeric_id = slug_match.group(2) if slug_match else None
        pretty_name = fallback_name or re.sub(r"^product-\d+-", "", watch_id).replace("-", " ").title()
        record = {
            "id": watch_id,
            "numeric_id": numeric_id,
            "name": pretty_name,
            "url": clean_url,
            "lane": lane,
            "purchase_root_selector": "div._product-detail-content",
            "price_selector": ".price, .product-price, ._p-price-box",
        }
        if lane == "fast":
            fast_watches.append(record)
        else:
            slow_watches.append(record)

    def extract_from_text(body: str) -> None:
        for slug in re.findall(r"https?://[^\"'<\s]*product-\d+-[a-z0-9-]+", body, re.I):
            add_watch(slug)
        for rel in re.findall(r"(?:href=[\"\']|/)?(product-\d+-[a-z0-9-]+)", body, re.I):
            add_watch(urljoin(BASE_URL, rel.lstrip("/")))

    if Path("products.json").exists():
        for item in json.loads(Path("products.json").read_text(encoding="utf-8")):
            if item.get("enabled", True):
                add_watch(item["url"], item.get("name", ""))

    sitemap_body = await fetch_sitemap_cached(client)
    if sitemap_body:
        extract_from_text(sitemap_body)

    for kw in SEARCH_BACKUP_KEYWORDS:
        try:
            search_url = f"{BASE_URL}search_products?keys={kw}"
            resp = await client.get(search_url, headers=monitor.HEADERS, timeout=20.0)
            if resp.status_code == 200:
                extract_from_text(resp.text)
        except httpx.HTTPError:
            pass
        await asyncio.sleep(PER_PAGE_STAGGER_SECONDS)

    return fast_watches, slow_watches


async def get_cached_lanes(client: httpx.AsyncClient) -> tuple[list[dict], list[dict]]:
    global _DISCOVERY_CACHE
    ts, cached_fast, cached_slow = _DISCOVERY_CACHE
    now = time.time()
    if (cached_fast or cached_slow) and (now - ts) < DISCOVERY_TTL_SECONDS:
        return cached_fast, cached_slow

    fast_watches, slow_watches = await discover_lanes(client)
    if (cached_fast or cached_slow) and (len(fast_watches) + len(slow_watches)) < (len(cached_fast) + len(cached_slow)):
        return cached_fast, cached_slow
    if fast_watches or slow_watches:
        _DISCOVERY_CACHE = (now, fast_watches, slow_watches)
    return fast_watches, slow_watches


def next_slow_lane_slice(slow_watches: list[dict], batch_size: int = SLOW_LANE_BATCH_SIZE) -> list[dict]:
    """Returns the next round-robin slice of Slow Lane watches and advances the cursor."""
    global _SLOW_LANE_CURSOR
    total = len(slow_watches)
    if total == 0:
        return []
    count = min(batch_size, total)
    start = _SLOW_LANE_CURSOR % total
    if start + count <= total:
        picked = slow_watches[start : start + count]
    else:
        picked = slow_watches[start:] + slow_watches[: (start + count) - total]
    _SLOW_LANE_CURSOR = (start + count) % total
    return picked


def _extract_html_meta(page_html: str) -> tuple[int | None, str | None]:
    """Extracts exact unit count (prodQty) and hero product photo (.gc-start) from HTML."""
    qty = None
    m = re.search(r'prodQty\s*=\s*parseInt\(\s*["\'](\d+)["\']\s*\)', page_html)
    if m:
        qty = int(m.group(1))

    img = None
    soup = BeautifulSoup(page_html, "lxml")
    gallery_img = soup.select_one(".gc-start img[src]")
    if gallery_img and gallery_img.get("src"):
        img = urljoin(BASE_URL, gallery_img["src"].strip())
    else:
        og = soup.select_one('meta[property="og:image"]')
        if og and og.get("content"):
            img = urljoin(BASE_URL, og["content"].strip())
    return qty, img


async def check_one_async(
    client: httpx.AsyncClient, sem: asyncio.Semaphore, product: dict
) -> monitor.CheckResult:
    """Checks HTML product page directly (no ?_t= cache-buster; bypasses /product_view 429)."""
    global _HMT_IN_BACKOFF_UNTIL, _SAFE_MODE_UNTIL

    async with sem:
        for attempt in range(2):
            try:
                resp = await client.get(
                    product["url"],
                    headers=monitor.HEADERS,
                    timeout=15.0,
                )

                if resp.status_code == 429:
                    retry_after = int(resp.headers.get("Retry-After", RATE_LIMIT_COOLDOWN))
                    wait_s = max(retry_after, RATE_LIMIT_COOLDOWN)
                    _HMT_IN_BACKOFF_UNTIL = time.time() + wait_s
                    _SAFE_MODE_UNTIL = time.time() + SAFE_MODE_DURATION_SECONDS
                    print(f"  [hmtwatches.in] HTTP 429 — pausing {wait_s}s + auto-braking to 1x Safe Mode for 30m")
                    return monitor.CheckResult(product["id"], product["name"], product["url"], "unknown")
                if resp.status_code == 404:
                    return monitor.CheckResult(product["id"], product["name"], product["url"], "removed")
                if resp.status_code != 200:
                    return monitor.CheckResult(product["id"], product["name"], product["url"], "unknown")

                if _apply_js_cookie_challenge(client, resp.text):
                    if attempt == 0:
                        await asyncio.sleep(0.3)
                        continue
                    return monitor.CheckResult(product["id"], product["name"], product["url"], "unknown")

                final_clean = str(resp.url).split("?")[0].rstrip("/")
                if final_clean == BASE_URL.rstrip("/"):
                    return monitor.CheckResult(product["id"], product["name"], product["url"], "removed")

                res = monitor.parse_html(resp.text, product)
                qty, img_url = _extract_html_meta(resp.text)

                if res.status == "in_stock":
                    if qty == 0:
                        return monitor.CheckResult(res.product_id, res.name, res.url, "out_of_stock", res.price, 0, img_url)
                    return monitor.CheckResult(res.product_id, res.name, res.url, "in_stock", res.price, qty, img_url)
                if res.status == "out_of_stock":
                    return monitor.CheckResult(res.product_id, res.name, res.url, "out_of_stock", res.price, 0, img_url)
                return res
            except (httpx.HTTPError, ValueError) as exc:
                if attempt == 0:
                    await asyncio.sleep(1.0)
                    continue
                print(f"  [{product['id']}] Error after retry: {exc}")
                return monitor.CheckResult(product["id"], product["name"], product["url"], "unknown")
    return monitor.CheckResult(product["id"], product["name"], product["url"], "unknown")


async def check_hmt_store(
    client: httpx.AsyncClient, on_result=None
) -> list[monitor.CheckResult]:
    """Checks pinned HMT product pages on hmtwatches.store concurrently (4x)."""
    sem = asyncio.Semaphore(STORE_CONCURRENCY)

    async def fetch_store_page(pid: str, name: str, url: str, fallback_price: str) -> monitor.CheckResult | None:
        async with sem:
            try:
                resp = await client.get(f"{url}?_t={int(time.time())}", headers=monitor.HEADERS, timeout=15.0)
                if resp.status_code != 200:
                    print(f"[hmtwatches.store] {pid} HTTP {resp.status_code}")
                    return None
                soup = BeautifulSoup(resp.text, "lxml")
                tag = soup.select_one("#__NEXT_DATA__")
                if not tag:
                    return None
                raw_json = tag.get_text()
                in_stock = bool(re.search(r'"inStock"\s*:\s*true', raw_json))
                qtys = [int(q) for q in re.findall(r'"quantity"\s*:\s*(\d+)', raw_json) if int(q) > 0]
                stock_qty = sum(qtys) if (in_stock and qtys) else (0 if not in_stock else None)

                og = soup.select_one('meta[property="og:image"]')
                img_url = og["content"].strip() if (og and og.get("content")) else None

                res = monitor.CheckResult(
                    product_id=pid,
                    name=name,
                    url=url,
                    status="in_stock" if in_stock else "out_of_stock",
                    price=fallback_price,
                    stock_qty=stock_qty,
                    image_url=img_url,
                )
                if on_result:
                    on_result(res)
                return res
            except httpx.HTTPError as exc:
                print(f"[hmtwatches.store] {pid} error: {exc}")
                return None

    raw_results = await asyncio.gather(
        *(fetch_store_page(pid, name, url, price) for pid, name, url, price in STORE_PAGES)
    )
    results = [r for r in raw_results if r is not None]
    in_stock_count = sum(1 for r in results if r.status == "in_stock")
    print(f"[hmtwatches.store] Checked {len(results)} pages ({in_stock_count} in stock)")
    return results


def _dial_emoji(name: str) -> str:
    return monitor.dial_emoji(name)


def _short_watch_name(pid: str, name: str = "") -> str:
    raw = name or re.sub(r"^product-\d+-", "", pid).replace("-", " ").title()
    clean = re.sub(r"\s*\[hmtwatches\.store\]", "", raw, flags=re.I).strip()
    series, movement, dial = monitor.detect_series_and_movement(clean)
    if series == "Kohinoor" and movement != "Automatic":
        return monitor.clean_hmt_casing(dial)
    if series == "Kohinoor" and movement == "Automatic":
        return monitor.clean_hmt_casing(f"Kohinoor Auto {dial}")
    if dial.lower() in (series.lower(), (movement or "").lower()):
        return series
    return monitor.clean_hmt_casing(f"{series} {dial}")


def _compact_ist(ist_str: str) -> str:
    """Converts '21 Dec 2026, 01:39 PM IST' -> '21 Dec, 01:39 PM' (keeps date-only clean)."""
    return re.sub(r"\s+20\d{2}(?=,|$)", "", ist_str).replace(" IST", "").strip()


def _format_qty_html(ev: dict) -> str:
    qty = ev.get("qty")
    note = ev.get("note")
    if qty is not None:
        unit_word = "unit" if qty == 1 else "units"
        return f"<b>{qty} {unit_word}</b>"
    if note:
        return f"<i>{html.escape(str(note))}</i>"
    return "<i>qty n/a</i>"


def _is_sleep_now() -> bool:
    start_h = int(os.getenv("SLEEP_START_HOUR", "23"))
    end_h = int(os.getenv("SLEEP_END_HOUR", "8"))
    hour = monitor.datetime.now(monitor.IST).hour
    if start_h > end_h:
        return hour >= start_h or hour < end_h
    return start_h <= hour < end_h


def _is_peak_now() -> bool:
    now_ist = monitor.datetime.now(monitor.IST)
    minutes = now_ist.hour * 60 + now_ist.minute
    return (8 * 60 + 45) <= minutes <= (21 * 60 + 15)


def build_history_message(query: str = "") -> str:
    state = load_state()
    items = state.get("items", {})
    records = []
    for pid, entry in items.items():
        hist = entry.get("history") or []
        if not hist:
            continue
        name = entry.get("name") or _short_watch_name(pid)
        records.append((pid, name, hist))

    if not records:
        return "<b>📊 HMT Restock History</b>\nNo restocks recorded yet."

    q = query.strip().lower()
    if q:
        tokens = [t for t in q.split() if t]
        matches = [
            (pid, name, hist)
            for pid, name, hist in records
            if all(t in name.lower() or t in pid.lower() for t in tokens)
        ]
        if not matches:
            return (
                f"No history matched <b>{html.escape(query.strip())}</b>.\n"
                f"Send /history to see all watches."
            )

        blocks = []
        for pid, name, hist in matches[:12]:
            short = html.escape(_short_watch_name(pid, name))
            emoji = _dial_emoji(name)
            ordered = sorted(hist, key=lambda e: e.get("ts", 0), reverse=True)
            lines = [f"{emoji} <b>{short}</b> <i>({len(ordered)} drops)</i>\n"]
            for ev in ordered[:15]:
                ts_clean = html.escape(ev.get("ist", "Unknown").replace(" IST", "").replace(", ", " • "))
                lines.append(f"<code>{ts_clean}</code> — {_format_qty_html(ev)}")
            blocks.append("\n".join(lines))
        return "\n\n".join(blocks)

    records.sort(key=lambda r: max((e.get("ts", 0) for e in r[2]), default=0), reverse=True)
    total_drops = sum(len(r[2]) for r in records)
    lines = [f"<b>📊 HMT Restock History</b> <i>({total_drops} drops • {len(records)} watches)</i>\n"]
    for pid, name, hist in records[:25]:
        short = html.escape(_short_watch_name(pid, name))
        emoji = _dial_emoji(name)
        latest = max(hist, key=lambda e: e.get("ts", 0))
        when = html.escape(_compact_ist(latest.get("ist", "Unknown")))
        drop_word = "drop" if len(hist) == 1 else "drops"
        lines.append(
            f"{emoji} <b>{short}</b> — <code>{len(hist)} {drop_word}</code>\n"
            f"   └ {when} • {_format_qty_html(latest)}\n"
        )
    lines.append(
        "<i>Peak hours: 8:45 AM–9:15 PM IST</i>\n"
        "<i>Details:</i> <code>/history dark blue</code>"
    )
    return "\n".join(lines)


def _fmt_price_short(raw: str) -> str:
    if not raw or raw == "N/A":
        return ""
    m = re.search(r"(\d[\d,]*)", raw)
    if not m:
        return raw.strip()
    num = int(m.group(1).replace(",", ""))
    return f"₹{num:,}"


def _collect_live_stock(state: dict) -> tuple[list[tuple[str, dict]], list[tuple[str, dict]]]:
    items = state.get("items", {})
    store_url_map = {pid: url for pid, _, url, _ in STORE_PAGES}

    in_live: list[tuple[str, dict]] = []
    store_live: list[tuple[str, dict]] = []
    for pid, entry in items.items():
        if entry.get("status") != "in_stock":
            continue
        url = entry.get("url") or store_url_map.get(pid) or (
            f"{BASE_URL}{pid}" if pid.startswith("product-") else ""
        )
        rec = {
            "name": entry.get("name") or _short_watch_name(pid),
            "qty": entry.get("qty"),
            "price": entry.get("price") or "",
            "url": url,
            "checked": entry.get("last_checked_at", 0),
        }
        if "hmtwatches.store" in url or pid.startswith("store-"):
            store_live.append((pid, rec))
        else:
            in_live.append((pid, rec))

    def sort_key(pair: tuple[str, dict]):
        pid, r = pair
        qty = r["qty"] if isinstance(r["qty"], int) else 999999
        return (qty, _short_watch_name(pid, r["name"]).lower())

    in_live.sort(key=sort_key)
    store_live.sort(key=sort_key)
    return in_live, store_live


def build_stock_message(
    state: dict | None = None,
    board_mode: bool = False,
) -> tuple[str, str]:
    """Returns (html_text, content_hash) for /stock and the emoji-free pinned board."""
    st = state if state is not None else load_state()
    in_live, store_live = _collect_live_stock(st)
    total_live = len(in_live) + len(store_live)
    last_scan = html.escape(_compact_ist(_LIVE_STATS["last_scan_ist"]))

    sig_rows = [
        ("v3", pid, r["qty"], r["price"])
        for pid, r in (in_live + store_live)
    ]
    content_hash = hashlib.sha1(json.dumps(sig_rows, sort_keys=True).encode("utf-8")).hexdigest()[:16]

    if total_live == 0:
        if board_mode:
            text = (
                "<b>Live HMT Stock Board</b>\n"
                "<i>Real-time list of tracked HMT watches currently in stock.</i>\n\n"
                "All tracked watches are currently out of stock.\n\n"
                f"<i>Updated {last_scan} IST</i>"
            )
        else:
            text = (
                "<b>In Stock Right Now (0)</b>\n\n"
                "Nothing is currently in stock.\n\n"
                f"<i>Last scan: {last_scan} IST</i>"
            )
        return text, content_hash

    def fmt_row(pid: str, r: dict) -> str:
        short = html.escape(_short_watch_name(pid, r["name"]))
        parts: list[str] = []
        qty = r["qty"]
        if isinstance(qty, int):
            parts.append(f"{qty} left")
        else:
            parts.append("In stock")
        price_clean = _fmt_price_short(r["price"])
        if price_clean:
            parts.append(html.escape(price_clean))
        if r["url"]:
            parts.append(f'<a href="{html.escape(r["url"], quote=True)}">Buy →</a>')
        meta = " · ".join(parts)
        return f"• <b>{short}</b>\n  {meta}"

    if board_mode:
        lines = [
            "<b>Live HMT Stock Board</b>",
            "<i>Real-time list of tracked HMT watches currently in stock.</i>",
        ]
    else:
        watch_word = "watch" if total_live == 1 else "watches"
        lines = [f"<b>In Stock Right Now ({total_live} {watch_word})</b>"]

    if in_live:
        lines.append(f"\n<b>hmtwatches.in</b> · {len(in_live)} available\n")
        lines.append("\n\n".join(fmt_row(pid, r) for pid, r in in_live[:30]))
    if store_live:
        lines.append(f"\n<b>hmtwatches.store</b> · {len(store_live)} available\n")
        lines.append("\n\n".join(fmt_row(pid, r) for pid, r in store_live[:20]))

    footer = f"\n<i>Updated {last_scan} IST</i>" if board_mode else f"\n<i>Last scan: {last_scan} IST</i>"
    lines.append(footer)
    return "\n".join(lines), content_hash


def sync_pinned_stock_board(state: dict) -> None:
    """Maintains one silently auto-updating pinned Live Stock Board per channel in TELEGRAM_CHANNEL_ID."""
    if os.getenv("DISABLE_PINNED_BOARD") == "1":
        return
    token = os.environ.get("TELEGRAM_BOT_TOKEN")
    raw_channels = os.getenv("TELEGRAM_CHANNEL_ID", "").strip()
    admin_chat = str(os.environ.get("TELEGRAM_CHAT_ID", "")).strip()
    if not token or not raw_channels:
        return

    channels = [c.strip() for c in raw_channels.split(",") if c.strip() and c.strip() != admin_chat]
    if not channels:
        return

    board_text, content_hash = build_stock_message(state=state, board_mode=True)
    boards = state.setdefault("_pinned_boards", {})

    for ch in channels:
        rec = boards.get(ch) or {}
        if rec.get("message_id") and rec.get("hash") == content_hash:
            continue

        msg_id = rec.get("message_id")
        if msg_id:
            try:
                resp = httpx.post(
                    f"https://api.telegram.org/bot{token}/editMessageText",
                    json={
                        "chat_id": ch,
                        "message_id": msg_id,
                        "text": board_text,
                        "parse_mode": "HTML",
                        "disable_web_page_preview": True,
                    },
                    timeout=15.0,
                )
                data = resp.json()
                if resp.status_code == 200 and data.get("ok"):
                    rec["hash"] = content_hash
                    boards[ch] = rec
                    continue
                desc = (data.get("description") or "").lower()
                if "message is not modified" in desc:
                    rec["hash"] = content_hash
                    boards[ch] = rec
                    continue
                if "message to edit not found" not in desc:
                    print(f"  [pinned-board] Edit failed for {ch}: {data.get('description')}")
                    continue
            except Exception as exc:
                print(f"  [pinned-board] Edit error for {ch}: {exc}")
                continue

        # Create & silently pin a new board message
        try:
            resp = httpx.post(
                f"https://api.telegram.org/bot{token}/sendMessage",
                json={
                    "chat_id": ch,
                    "text": board_text,
                    "parse_mode": "HTML",
                    "disable_web_page_preview": True,
                    "disable_notification": True,
                },
                timeout=15.0,
            )
            data = resp.json()
            if resp.status_code == 200 and data.get("ok"):
                new_mid = (data.get("result") or {}).get("message_id")
                boards[ch] = {"message_id": new_mid, "hash": content_hash}
                if new_mid:
                    try:
                        httpx.post(
                            f"https://api.telegram.org/bot{token}/pinChatMessage",
                            json={
                                "chat_id": ch,
                                "message_id": new_mid,
                                "disable_notification": True,
                            },
                            timeout=15.0,
                        )
                    except Exception as pin_exc:
                        print(f"  [pinned-board] Pin failed for {ch}: {pin_exc}")
        except Exception as exc:
            print(f"  [pinned-board] Send failed for {ch}: {exc}")


def build_list_message(query: str = "") -> str:
    fast_names = _LIVE_STATS.get("fast_names", [])
    slow_names = _LIVE_STATS.get("slow_names", [])
    store_names = _LIVE_STATS.get("store_names", [])
    total = len(fast_names) + len(slow_names) + len(store_names)
    if total == 0:
        return "First scan is still in progress—try /list again in 30 seconds."

    q = query.strip().lower()
    if q:
        tokens = [t for t in q.split() if t]
        fast_m = [n for n in fast_names if all(t in n.lower() for t in tokens)]
        slow_m = [n for n in slow_names if all(t in n.lower() for t in tokens)]
        store_m = [n for n in store_names if all(t in n.lower() for t in tokens)]
        if not (fast_m or slow_m or store_m):
            return f"No tracked watches matched <b>{html.escape(query.strip())}</b>."
        lines = [f"<b>⌚ Tracked Matches: {html.escape(query.strip())}</b>\n"]
        if fast_m:
            lines.append(f"<b>⚡ Fast Lane ({len(fast_m)})</b>")
            for n in fast_m[:40]:
                lines.append(f"{_dial_emoji(n)} {html.escape(_short_watch_name('', n))}")
        if slow_m:
            lines.append(f"\n<b>🐢 Slow Lane ({len(slow_m)})</b>")
            for n in slow_m[:40]:
                lines.append(f"{_dial_emoji(n)} {html.escape(_short_watch_name('', n))}")
        if store_m:
            lines.append(f"\n<b><code>hmtwatches.store</code> ({len(store_m)})</b>")
            for n in store_m[:40]:
                lines.append(f"{_dial_emoji(n)} {html.escape(_short_watch_name('', n))}")
        return "\n".join(lines)

    def summarize_by_series(names: list[str]) -> list[str]:
        counts = Counter(monitor.detect_series_and_movement(n)[0] for n in names)
        return [f"• <b>{series}</b> — {cnt}" for series, cnt in counts.most_common()]

    lines = [f"<b>⌚ Tracked Watches ({total} total)</b>\n"]
    if fast_names:
        lines.append(f"<b>⚡ Fast Lane • hmtwatches.in ({len(fast_names)} — every cycle)</b>")
        lines.extend(summarize_by_series(fast_names))
    if slow_names:
        lines.append(f"\n<b>🐢 Slow Lane • hmtwatches.in ({len(slow_names)} — {SLOW_LANE_BATCH_SIZE}/cycle)</b>")
        lines.extend(summarize_by_series(slow_names))
    if store_names:
        lines.append(f"\n<b>🌐 hmtwatches.store ({len(store_names)} — parallel)</b>")
        lines.extend(summarize_by_series(store_names))
    lines.append("\n<i>See dials:</i> <code>/list kohinoor</code> • <code>/list sangam</code> • <code>/list stellar</code>")
    return "\n".join(lines)


def build_status_message() -> str:
    uptime_mins = int((time.time() - _LIVE_STATS["started_at"]) // 60)
    hours, mins = divmod(uptime_mins, 60)
    if time.time() < _HMT_IN_BACKOFF_UNTIL:
        in_ok = f"429 ({int(_HMT_IN_BACKOFF_UNTIL - time.time())}s)"
    elif time.time() < _SAFE_MODE_UNTIL:
        in_ok = "Safe 1x"
    else:
        in_ok = "OK"
    in_fast = _LIVE_STATS.get("in_fast_total", 0)
    in_slow = _LIVE_STATS.get("in_slow_total", 0)
    in_total = in_fast + in_slow
    store_cnt = _LIVE_STATS.get("store_pages", 0)
    total_unique = in_total + store_cnt

    sleeping = _is_sleep_now()
    peak = _is_peak_now()
    if sleeping:
        header = "<b>😴 HMT Tracker v3.3</b>"
        mode_short = "Sleep (resumes 8 AM)"
    elif peak:
        header = "<b>🟢 HMT Tracker v3.3</b>"
        mode_short = f"Peak ({os.getenv('PEAK_POLL_SECONDS', '6')}s)"
    else:
        header = "<b>🟢 HMT Tracker v3.3</b>"
        mode_short = f"Off-Peak ({os.getenv('POLL_SECONDS', '30')}s)"

    scan_secs = _LIVE_STATS.get("last_scan_secs", 0.0)
    scan_dur = f" ({scan_secs:.1f}s)" if scan_secs > 0 else ""
    last_scan = html.escape(_compact_ist(_LIVE_STATS["last_scan_ist"]))
    in_stock = _LIVE_STATS["in_stock"]
    stock_badge = f"🔥 <b>{in_stock} in stock</b>" if in_stock > 0 else "0"

    return (
        f"{header}\n\n"
        f"<b>Mode:</b> {mode_short} · Up {hours}h {mins}m\n"
        f"<b>Scan:</b> {last_scan}{scan_dur}\n"
        f"<b>Live:</b> {stock_badge}\n\n"
        f"<b>Watching {total_unique} watches</b>\n"
        f"• <code>hmtwatches.in</code> — {in_total} ({in_fast}F / {in_slow}S) · {in_ok}\n"
        f"• <code>hmtwatches.store</code> — {store_cnt} · OK\n\n"
        f"/stock · /list · /history"
    )


async def telegram_command_listener() -> None:
    token = os.environ.get("TELEGRAM_BOT_TOKEN")
    my_chat_id = str(os.environ.get("TELEGRAM_CHAT_ID", ""))
    if not token or not my_chat_id:
        return

    api_base = f"https://api.telegram.org/bot{token}"
    offset = 0

    async with httpx.AsyncClient(timeout=35.0) as client:
        try:
            init = await client.get(f"{api_base}/getUpdates", params={"offset": -1, "limit": 1})
            updates = init.json().get("result", [])
            if updates:
                offset = updates[-1]["update_id"] + 1
        except Exception:
            pass

        while True:
            try:
                resp = await client.get(f"{api_base}/getUpdates", params={"timeout": 25, "offset": offset})
                for upd in resp.json().get("result", []):
                    offset = upd["update_id"] + 1
                    msg = upd.get("message") or {}
                    chat_id = str((msg.get("chat") or {}).get("id", ""))
                    raw_text = (msg.get("text") or "").strip()
                    text = raw_text.lower()
                    if chat_id != my_chat_id:
                        continue

                    if text.startswith("/status"):
                        reply = build_status_message()
                    elif text.startswith("/stock") or text.startswith("/instock"):
                        reply, _ = build_stock_message()
                    elif text.startswith("/list"):
                        parts = raw_text.split(None, 1)
                        query = parts[1] if len(parts) > 1 else ""
                        reply = build_list_message(query)
                    elif text.startswith("/history"):
                        parts = raw_text.split(None, 1)
                        query = parts[1] if len(parts) > 1 else ""
                        reply = build_history_message(query)
                    else:
                        continue

                    await client.post(
                        f"{api_base}/sendMessage",
                        json={
                            "chat_id": my_chat_id,
                            "text": reply,
                            "parse_mode": "HTML",
                            "disable_web_page_preview": True,
                        },
                        timeout=15.0,
                    )
            except Exception as exc:
                print(f"[telegram-cmd] Poll error: {exc}")
                await asyncio.sleep(5.0)


def maybe_send_daily_heartbeat(state: dict, watch_count: int) -> None:
    now_ist = monitor.datetime.now(monitor.IST)
    today = now_ist.strftime("%Y-%m-%d")
    minutes = now_ist.hour * 60 + now_ist.minute
    if (8 * 60 + 45) <= minutes <= (9 * 60) and state.get("_last_heartbeat_date") != today:
        send_telegram_notice(
            f"HMT Tracker v3.3 alive — watching {watch_count} HMT watches across hmtwatches.in & hmtwatches.store."
        )
        state["_last_heartbeat_date"] = today


async def run_collection_cycle_async(shared_client: httpx.AsyncClient | None = None) -> bool:
    cycle_t0 = time.time()
    state = load_state()
    items = state.setdefault("items", {})
    baseline_done = state.get("_baseline_done", False)
    needs_migration_baseline = state.get("_schema_version", 2) < SCHEMA_VERSION
    in_conc, in_stagger, _ = _active_in_speed()
    sem = asyncio.Semaphore(in_conc)
    all_results: list[monitor.CheckResult] = []
    seen_ids: set[str] = set()
    in_valid_count = 0
    fast_total = 0
    slow_total = 0

    def process_result(result: monitor.CheckResult) -> None:
        if result.status == "unknown":
            return
        is_new_item = result.product_id not in items
        entry = items.get(result.product_id, {"status": "unknown", "last_alerted_at": 0})
        prev_status = entry.get("status", "unknown")
        now_ts = time.time()

        # On first migration boot, silently baseline newly added SKUs so already-in-stock models don't spam alerts
        suppress_migration_alert = needs_migration_baseline and is_new_item
        cooldown_ok = (now_ts - entry.get("last_alerted_at", 0)) >= 300
        should_alert = (
            baseline_done
            and not suppress_migration_alert
            and result.status == "in_stock"
            and prev_status != "in_stock"
            and cooldown_ok
        )

        sold_out_edited = False
        if prev_status == "in_stock" and result.status in ("out_of_stock", "removed"):
            active_alert = entry.pop("active_alert", None)
            if active_alert and active_alert.get("messages"):
                elapsed = int(now_ts - active_alert.get("sent_at", now_ts))
                n_ed = monitor.mark_alert_sold_out(active_alert, elapsed)
                sold_out_edited = True
                print(f"  SOLD OUT EDIT ({monitor.format_duration(elapsed)}, {n_ed} msgs): {result.name}")

        if should_alert:
            try:
                caption, sent_messages = monitor.send_telegram(result)
                entry["last_alerted_at"] = now_ts
                if sent_messages:
                    entry["active_alert"] = {
                        "sent_at": now_ts,
                        "caption": caption,
                        "messages": sent_messages,
                        "url": result.url,
                    }
                hist = entry.setdefault("history", [])
                hist.append({
                    "ts": int(now_ts),
                    "ist": monitor.datetime.now(monitor.IST).strftime("%d %b %Y, %I:%M %p IST"),
                    "qty": result.stock_qty,
                })
                if len(hist) > MAX_HISTORY_PER_ITEM:
                    entry["history"] = hist[-MAX_HISTORY_PER_ITEM:]
                print(f"  RESTOCK ALERT SENT (INSTANT): {result.name} ({result.price}, qty={result.stock_qty})")
            except Exception as exc:
                print(f"  Telegram failed for {result.name}: {exc} (will retry next cycle)")
                return

        entry["name"] = result.name
        entry["status"] = result.status
        entry["qty"] = result.stock_qty
        entry["price"] = result.price
        entry["url"] = result.url
        entry["last_checked_at"] = now_ts
        items[result.product_id] = entry
        if should_alert or sold_out_edited:
            save_state(state)

    async def scan_hmt_in(client: httpx.AsyncClient) -> tuple[list[monitor.CheckResult], int, list[dict], list[dict]]:
        results: list[monitor.CheckResult] = []
        valid_count = 0
        if time.time() < _HMT_IN_BACKOFF_UNTIL:
            rem = int(_HMT_IN_BACKOFF_UNTIL - time.time())
            print(f"[hmtwatches.in] Cooling down from 429 ({rem}s left) — checking hmtwatches.store only")
            return results, valid_count, [], []

        fast_watches, slow_watches = await get_cached_lanes(client)
        all_discovered = fast_watches + slow_watches
        known_ids = set(state.get("_known_in_ids") or [])
        newly_listed: list[dict] = []
        if not known_ids:
            # First v3.3 boot: seed known sitemap IDs silently
            state["_known_in_ids"] = sorted(w["id"] for w in all_discovered)
        else:
            for w in all_discovered:
                if w["id"] not in known_ids:
                    known_ids.add(w["id"])
                    if w["id"] not in items:
                        newly_listed.append(w)
            if newly_listed:
                state["_known_in_ids"] = sorted(known_ids)

        slow_batch = next_slow_lane_slice(slow_watches)
        raw_to_scan = newly_listed + fast_watches + slow_batch
        newly_listed_ids = {w["id"] for w in newly_listed}

        queue: asyncio.Queue[dict] = asyncio.Queue()
        for w in raw_to_scan:
            if w["id"] not in seen_ids:
                seen_ids.add(w["id"])
                queue.put_nowait(w)

        async def worker() -> None:
            while not queue.empty():
                if time.time() < _HMT_IN_BACKOFF_UNTIL:
                    break
                try:
                    w = queue.get_nowait()
                except asyncio.QueueEmpty:
                    break
                res = await check_one_async(client, sem, w)
                if w["id"] in newly_listed_ids and res.status == "out_of_stock":
                    try:
                        monitor.send_new_listing_telegram(res)
                        print(f"  NEW LISTING ALERT SENT: {res.name} ({res.price})")
                    except Exception as exc:
                        print(f"  New listing alert failed for {res.name}: {exc}")
                process_result(res)
                results.append(res)
                if not queue.empty() and time.time() >= _HMT_IN_BACKOFF_UNTIL:
                    await asyncio.sleep(in_stagger)

        await asyncio.gather(*(worker() for _ in range(in_conc)))

        valid_count = sum(1 for r in results if r.status != "unknown")
        in_stock_count = sum(1 for r in results if r.status == "in_stock")
        tag = f"fast={len(fast_watches)}, slow_slice={len(slow_batch)}/{len(slow_watches)}"
        print(f"[hmtwatches.in] Checked {len(results)} HTML ({tag}; {valid_count} valid, {in_stock_count} in stock)")
        return results, valid_count, fast_watches, slow_watches

    own_client = shared_client is None
    client = shared_client or httpx.AsyncClient(http2=True, follow_redirects=True)
    _init_hmt_cookies(client)
    try:
        (in_results, in_valid_count, fast_watches, slow_watches), store_results = await asyncio.gather(
            scan_hmt_in(client),
            check_hmt_store(client, on_result=process_result),
        )
        fast_total = len(fast_watches)
        slow_total = len(slow_watches)
        all_results.extend(in_results)
        all_results.extend(store_results)
    finally:
        if own_client:
            await client.aclose()

    valid_results = [r for r in all_results if r.status != "unknown"]

    _LIVE_STATS["in_pages"] = in_valid_count
    _LIVE_STATS["in_fast_total"] = fast_total
    _LIVE_STATS["in_slow_total"] = slow_total
    _LIVE_STATS["in_checked_cycle"] = in_valid_count
    if fast_watches or slow_watches:
        _LIVE_STATS["fast_names"] = [w["name"] for w in fast_watches]
        _LIVE_STATS["slow_names"] = [w["name"] for w in slow_watches]
    _LIVE_STATS["store_pages"] = len(store_results)
    _LIVE_STATS["store_names"] = [r.name for r in store_results]

    if in_valid_count == 0 and time.time() >= _HMT_IN_BACKOFF_UNTIL:
        state["_in_zero_streak"] = state.get("_in_zero_streak", 0) + 1
        if state["_in_zero_streak"] == 6:
            send_telegram_notice("HMT Tracker warning: hmtwatches.in returned 0 valid watches for 6 consecutive scans.")
    elif in_valid_count > 0:
        if state.get("_in_zero_streak", 0) >= 6:
            send_telegram_notice(f"HMT Tracker recovered: hmtwatches.in is back online ({in_valid_count} watches checked).")
        state["_in_zero_streak"] = 0

    _LIVE_STATS["in_stock"] = sum(
        1 for entry in items.values() if entry.get("status") == "in_stock"
    )
    _LIVE_STATS["last_scan_ist"] = monitor.datetime.now(monitor.IST).strftime("%d %b %Y, %I:%M:%S %p IST")
    _LIVE_STATS["last_scan_secs"] = round(time.time() - cycle_t0, 1)

    if not valid_results:
        errors = state.get("_consecutive_errors", 0) + 1
        state["_consecutive_errors"] = errors
        if errors == ERROR_ALERT_THRESHOLD:
            send_telegram_notice(
                "HMT Tracker warning: 10 consecutive check cycles failed across both stores."
            )
    else:
        state["_consecutive_errors"] = 0
        state["_baseline_done"] = True
        if needs_migration_baseline and len(store_results) > 0:
            state["_schema_version"] = SCHEMA_VERSION
        maybe_send_daily_heartbeat(state, fast_total + slow_total + len(store_results))
        sync_pinned_stock_board(state)

    save_state(state)
    return len(valid_results) > 0


def run_collection_cycle() -> bool:
    return asyncio.run(run_collection_cycle_async())


def get_poll_interval() -> float:
    if _is_peak_now():
        base = int(os.getenv("PEAK_POLL_SECONDS", "6"))
    else:
        base = int(os.getenv("POLL_SECONDS", "30"))
    return max(5.0, base + random.uniform(-0.15 * base, 0.15 * base))


async def main_loop_async() -> None:
    max_runtime = int(os.getenv("MAX_RUNTIME_SECONDS", "0"))
    deadline = time.time() + max_runtime if max_runtime > 0 else None

    cmd_task = None
    if os.getenv("LOOP") == "1" and max_runtime == 0:
        cmd_task = asyncio.create_task(telegram_command_listener())

    was_sleeping = False
    async with httpx.AsyncClient(http2=True, follow_redirects=True) as shared_client:
        _init_hmt_cookies(shared_client)
        try:
            while True:
                if os.getenv("LOOP") == "1" and _is_sleep_now():
                    if not was_sleeping:
                        print("[sleep] Overnight sleep mode active (11:00 PM–8:00 AM IST) — pausing scans.")
                        was_sleeping = True
                    if deadline and (time.time() + 60.0) >= deadline:
                        break
                    await asyncio.sleep(60.0)
                    continue

                if was_sleeping:
                    print("[sleep] 8:00 AM IST reached — waking up and resuming scans.")
                    was_sleeping = False

                healthy = await run_collection_cycle_async(shared_client)
                if os.getenv("LOOP") != "1":
                    break
                sleep_s = get_poll_interval() if healthy else 180.0
                if deadline and (time.time() + sleep_s) >= deadline:
                    break
                await asyncio.sleep(sleep_s)
        finally:
            if cmd_task:
                cmd_task.cancel()


if __name__ == "__main__":
    monitor.load_env_file()
    asyncio.run(main_loop_async())