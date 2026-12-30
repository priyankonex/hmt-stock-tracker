import asyncio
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
    ("store-tareeq-quartz", "HMT Tareeq Quartz [hmtwatches.store]", "https://www.hmtwatches.store/product/6a41455b-5f12-4ee9-bec2-185c45f1d569", "₹2499"),
    ("store-gandaberunda", "HMT Gandaberunda [hmtwatches.store]", "https://www.hmtwatches.store/product/ae83a55f-5649-4522-a719-839d6abae720", "₹2499"),
]

# v3.0 Fast Lane vs. Round-Robin Slow Lane configuration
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
# Filtered lines split cleanly between Fast Lane (hype variants) and Slow Lane (secondary variants)
STELLAR_FAST_TOKENS = ("dass-04", "dasl-04", "open-heart", "turquoise", "tiffany")
STELLAR_SLOW_TOKENS = ("maroon", "red")
SANGAM_FAST_TOKENS = ("white", "turquoise", "tiffany", "blue", "black")
# Only run backup /search_products for core flagship lines (sitemap.xml already covers all models)
SEARCH_BACKUP_KEYWORDS = ("kohinoor", "tareeq")

SCHEMA_VERSION = 3
STATE_FILE = Path("kohinoor_state.json")
MAX_CONCURRENCY = 1
STORE_CONCURRENCY = 4
PER_PAGE_STAGGER_SECONDS = float(os.getenv("PER_PAGE_STAGGER_SECONDS", "0.5"))
SLOW_LANE_BATCH_SIZE = int(os.getenv("SLOW_LANE_BATCH_SIZE", "8"))
DISCOVERY_TTL_SECONDS = 1800  # Refresh sitemap & URL list every 30 minutes
ERROR_ALERT_THRESHOLD = 10
RATE_LIMIT_COOLDOWN = 300
MAX_HISTORY_PER_ITEM = 100

_DISCOVERY_CACHE: tuple[float, list[dict], list[dict]] = (0.0, [], [])
_SITEMAP_CACHE: tuple[float, str] = (0.0, "")
_HMT_IN_BACKOFF_UNTIL = 0.0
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
    global _HMT_IN_BACKOFF_UNTIL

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
                    print(f"  [hmtwatches.in] HTTP 429 — pausing hmtwatches.in for {wait_s}s")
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
        return dial
    if series == "Kohinoor" and movement == "Automatic":
        return f"Kohinoor Auto {dial}"
    if dial.lower() == series.lower():
        return series
    return f"{series} {dial}"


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


def build_stock_message() -> str:
    state = load_state()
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

    total_live = len(in_live) + len(store_live)
    if total_live == 0:
        last_scan = html.escape(_compact_ist(_LIVE_STATS["last_scan_ist"]))
        return (
            "<b>📦 In Stock Right Now (0 watches)</b>\n\n"
            "Nothing is currently in stock across <code>hmtwatches.in</code> or <code>hmtwatches.store</code>.\n\n"
            f"<i>Last scan: {last_scan} IST</i>"
        )

    in_live.sort(key=lambda x: x[1]["checked"], reverse=True)
    store_live.sort(key=lambda x: x[1]["checked"], reverse=True)
    known_qtys = [r["qty"] for _, r in (in_live + store_live) if isinstance(r["qty"], int)]
    unit_summary = f" • {sum(known_qtys)} units" if known_qtys else ""
    watch_word = "watch" if total_live == 1 else "watches"

    def fmt_row(pid: str, r: dict) -> str:
        short = html.escape(_short_watch_name(pid, r["name"]))
        emoji = _dial_emoji(r["name"])
        qty = r["qty"]
        if isinstance(qty, int):
            q_str = f"<b>{qty} {'unit' if qty == 1 else 'units'}</b>"
        else:
            q_str = "<i>in stock</i>"
        price_str = f" • {html.escape(r['price'])}" if r["price"] and r["price"] != "N/A" else ""
        link_str = f' • <a href="{html.escape(r["url"], quote=True)}">Buy</a>' if r["url"] else ""
        return f"{emoji} <b>{short}</b> — {q_str}{price_str}{link_str}"

    lines = [f"<b>🔥 In Stock Right Now ({total_live} {watch_word}{unit_summary})</b>"]
    if in_live:
        lines.append(f"\n<b><code>hmtwatches.in</code> ({len(in_live)})</b>")
        for pid, r in in_live[:35]:
            lines.append(fmt_row(pid, r))
    if store_live:
        lines.append(f"\n<b><code>hmtwatches.store</code> ({len(store_live)})</b>")
        for pid, r in store_live[:20]:
            lines.append(fmt_row(pid, r))
    last_scan = html.escape(_compact_ist(_LIVE_STATS["last_scan_ist"]))
    lines.append(f"\n<i>Last scan: {last_scan} IST</i>")
    return "\n".join(lines)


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
    in_ok = "OK" if time.time() >= _HMT_IN_BACKOFF_UNTIL else f"429 cooldown ({int(_HMT_IN_BACKOFF_UNTIL - time.time())}s)"
    in_fast = _LIVE_STATS.get("in_fast_total", 0)
    in_slow = _LIVE_STATS.get("in_slow_total", 0)
    in_checked = _LIVE_STATS.get("in_checked_cycle", _LIVE_STATS.get("in_pages", 0))
    store_cnt = _LIVE_STATS.get("store_pages", 0)
    total_unique = in_fast + in_slow + store_cnt

    sleeping = _is_sleep_now()
    peak = _is_peak_now()
    if sleeping:
        header = "<b>😴 HMT Tracker v3.0 • Sleeping</b>"
        mode_label = "🌙 Sleep Mode (resumes 8:00 AM IST)"
    else:
        header = "<b>🟢 HMT Tracker v3.0 • Running</b>"
        mode_label = (
            f"⚡ Peak ({os.getenv('PEAK_POLL_SECONDS', '10')}s rest)"
            if peak
            else f"🌤️ Off-Peak ({os.getenv('POLL_SECONDS', '30')}s rest)"
        )
    scan_secs = _LIVE_STATS.get("last_scan_secs", 0.0)
    scan_dur = f" ({scan_secs:.1f}s)" if scan_secs > 0 else ""
    last_scan = html.escape(_compact_ist(_LIVE_STATS["last_scan_ist"]))
    in_stock = _LIVE_STATS["in_stock"]
    stock_badge = f"<b>🔥 {in_stock} LIVE</b>" if in_stock > 0 else "0"

    return (
        f"{header}\n\n"
        f"<b>Uptime:</b> {hours}h {mins}m\n"
        f"<b>Mode:</b> {mode_label}\n"
        f"<b>Last Scan:</b> {last_scan} IST{scan_dur}\n\n"
        f"<b>Tracked ({total_unique} watches)</b>\n"
        f"• <code>hmtwatches.in</code> — {in_fast} Fast + {in_slow} Slow ({in_checked}/cycle, {in_ok})\n"
        f"• <code>hmtwatches.store</code> — {store_cnt} Watches (OK)\n"
        f"• <b>In Stock Now:</b> {stock_badge}\n\n"
        f"<i>Commands:</i> /stock • /list • /list &lt;model&gt; • /history"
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
                        reply = build_stock_message()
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
            f"HMT Tracker v3.0 alive — watching {watch_count} HMT watches across hmtwatches.in & hmtwatches.store."
        )
        state["_last_heartbeat_date"] = today


async def run_collection_cycle_async(shared_client: httpx.AsyncClient | None = None) -> bool:
    cycle_t0 = time.time()
    state = load_state()
    items = state.setdefault("items", {})
    baseline_done = state.get("_baseline_done", False)
    needs_v3_baseline = state.get("_schema_version", 2) < SCHEMA_VERSION
    sem = asyncio.Semaphore(MAX_CONCURRENCY)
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

        # On first v3.0 boot, silently baseline newly added SKUs so already-in-stock models don't spam alerts
        suppress_migration_alert = needs_v3_baseline and is_new_item
        cooldown_ok = (now_ts - entry.get("last_alerted_at", 0)) >= 300
        should_alert = (
            baseline_done
            and not suppress_migration_alert
            and result.status == "in_stock"
            and prev_status != "in_stock"
            and cooldown_ok
        )

        if should_alert:
            try:
                monitor.send_telegram(result)
                entry["last_alerted_at"] = now_ts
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
        if should_alert:
            save_state(state)

    async def scan_hmt_in(client: httpx.AsyncClient) -> tuple[list[monitor.CheckResult], int, list[dict], list[dict]]:
        results: list[monitor.CheckResult] = []
        valid_count = 0
        if time.time() < _HMT_IN_BACKOFF_UNTIL:
            rem = int(_HMT_IN_BACKOFF_UNTIL - time.time())
            print(f"[hmtwatches.in] Cooling down from 429 ({rem}s left) — checking hmtwatches.store only")
            return results, valid_count, [], []

        fast_watches, slow_watches = await get_cached_lanes(client)
        # On first v3.0 migration cycle, scan all Slow Lane watches once so every new SKU is cleanly baselined
        slow_batch = slow_watches if needs_v3_baseline else next_slow_lane_slice(slow_watches)
        to_scan = fast_watches + slow_batch

        for w in to_scan:
            if w["id"] in seen_ids:
                continue
            seen_ids.add(w["id"])
            if time.time() < _HMT_IN_BACKOFF_UNTIL:
                break
            res = await check_one_async(client, sem, w)
            process_result(res)
            results.append(res)
            await asyncio.sleep(PER_PAGE_STAGGER_SECONDS)

        valid_count = sum(1 for r in results if r.status != "unknown")
        in_stock_count = sum(1 for r in results if r.status == "in_stock")
        tag = "v3-baseline" if needs_v3_baseline else f"fast={len(fast_watches)}, slow_slice={len(slow_batch)}/{len(slow_watches)}"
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

    # Live in-stock count across all known items (including slow-lane items not in this cycle's slice)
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
        if needs_v3_baseline and in_valid_count > 0:
            state["_schema_version"] = SCHEMA_VERSION
        maybe_send_daily_heartbeat(state, fast_total + slow_total + len(store_results))

    save_state(state)
    return len(valid_results) > 0


def run_collection_cycle() -> bool:
    return asyncio.run(run_collection_cycle_async())


def get_poll_interval() -> float:
    if _is_peak_now():
        base = int(os.getenv("PEAK_POLL_SECONDS", "10"))
    else:
        base = int(os.getenv("POLL_SECONDS", "30"))
    return max(8.0, base + random.uniform(-0.15 * base, 0.15 * base))


async def main_loop_async() -> None:
    max_runtime = int(os.getenv("MAX_RUNTIME_SECONDS", "0"))
    deadline = time.time() + max_runtime if max_runtime > 0 else None

    cmd_task = None
    if os.getenv("LOOP") == "1" and max_runtime == 0:
        cmd_task = asyncio.create_task(telegram_command_listener())

    # Persistent HTTP/TLS client reuses connections & cookies -> much faster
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