import asyncio
import json
import os
import random
import re
import time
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
]
SEARCH_KEYWORDS = ["kohinoor", "tareeq"]
STATE_FILE = Path("kohinoor_state.json")
MAX_CONCURRENCY = 1
STORE_CONCURRENCY = 4
PER_PAGE_STAGGER_SECONDS = 6.5  # Stay under ~10 req/min Nginx limit on hmtwatches.in
DISCOVERY_TTL_SECONDS = 1800    # Refresh URL list every 30 minutes
ERROR_ALERT_THRESHOLD = 10
RATE_LIMIT_COOLDOWN = 300
MAX_HISTORY_PER_ITEM = 50

_DISCOVERY_CACHE: dict[str, tuple[float, list[dict]]] = {}
_SITEMAP_CACHE: tuple[float, str] = (0.0, "")
_HMT_IN_BACKOFF_UNTIL = 0.0
_LIVE_STATS: dict = {
    "started_at": time.time(),
    "last_scan_ist": "Starting up...",
    "in_pages": 0,
    "store_pages": 0,
    "in_stock": 0,
    "tracked_names": [],
}


def load_state() -> dict:
    if not STATE_FILE.exists():
        return {"_baseline_done": False, "items": {}}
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
            json={"chat_id": chat_id, "text": text},
            timeout=15.0,
        )
    except httpx.HTTPError as exc:
        print(f"Notice send failed: {exc}")


async def fetch_sitemap_cached(client: httpx.AsyncClient) -> str:
    """Fetches hmtwatches.in sitemap.xml once per DISCOVERY_TTL_SECONDS across all keywords."""
    global _SITEMAP_CACHE
    now = time.time()
    if _SITEMAP_CACHE[1] and (now - _SITEMAP_CACHE[0]) < DISCOVERY_TTL_SECONDS:
        return _SITEMAP_CACHE[1]
    try:
        resp = await client.get(f"{BASE_URL}sitemap.xml", headers=monitor.HEADERS, timeout=20.0)
        if resp.status_code == 200 and resp.text:
            _SITEMAP_CACHE = (now, resp.text)
            return resp.text
    except httpx.HTTPError:
        pass
    return _SITEMAP_CACHE[1]


async def discover_urls(client: httpx.AsyncClient, keyword: str) -> list[dict]:
    seen: set[str] = set()
    watches: list[dict] = []

    def add_watch(full_url: str, fallback_name: str = "") -> None:
        clean_url = full_url.split("?")[0].strip()
        if (
            not clean_url
            or clean_url in seen
            or keyword.lower() not in clean_url.lower()
            or "automatic" in clean_url.lower()
        ):
            return
        seen.add(clean_url)
        slug_match = re.search(r"(product-(\d+)-[a-z0-9-]+)", clean_url, re.I)
        watch_id = slug_match.group(1).lower() if slug_match else clean_url
        numeric_id = slug_match.group(2) if slug_match else None
        pretty_name = fallback_name or re.sub(r"^product-\d+-", "", watch_id).replace("-", " ").title()
        watches.append({
            "id": watch_id,
            "numeric_id": numeric_id,
            "name": pretty_name,
            "url": clean_url,
            "purchase_root_selector": "div._product-detail-content",
            "price_selector": ".price, .product-price, ._p-price-box",
        })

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

    try:
        search_url = f"{BASE_URL}search_products?keys={keyword}&_t={int(time.time())}"
        resp = await client.get(search_url, headers=monitor.HEADERS, timeout=20.0)
        if resp.status_code == 200:
            extract_from_text(resp.text)
    except httpx.HTTPError:
        pass
    await asyncio.sleep(1.5)

    return watches


async def get_cached_urls(client: httpx.AsyncClient, keyword: str) -> list[dict]:
    cached = _DISCOVERY_CACHE.get(keyword)
    now = time.time()
    if cached and (now - cached[0]) < DISCOVERY_TTL_SECONDS:
        return cached[1]
    watches = await discover_urls(client, keyword)
    if cached and len(watches) < len(cached[1]):
        return cached[1]
    if watches:
        _DISCOVERY_CACHE[keyword] = (now, watches)
    return watches


async def fetch_html_meta(client: httpx.AsyncClient, url: str) -> tuple[int | None, str | None]:
    """Reads exact unit count (prodQty) and product photo (og:image) in one request."""
    try:
        sep = "&" if "?" in url else "?"
        resp = await client.get(f"{url}{sep}_t={int(time.time())}", headers=monitor.HEADERS, timeout=5.0)
        if resp.status_code == 200:
            qty = None
            m = re.search(r'prodQty\s*=\s*parseInt\(\s*["\'](\d+)["\']\s*\)', resp.text)
            if m:
                qty = int(m.group(1))
            img = None
            soup = BeautifulSoup(resp.text, "lxml")
            og = soup.select_one('meta[property="og:image"]')
            if og and og.get("content"):
                img = urljoin(BASE_URL, og["content"].strip())
            return qty, img
    except httpx.HTTPError:
        pass
    return None, None


async def fetch_html_qty(client: httpx.AsyncClient, url: str) -> int | None:
    """Reads exact unit count from var prodQty = parseInt("...") on the live product page."""
    try:
        sep = "&" if "?" in url else "?"
        resp = await client.get(f"{url}{sep}_t={int(time.time())}", headers=monitor.HEADERS, timeout=5.0)
        if resp.status_code == 200:
            m = re.search(r'prodQty\s*=\s*parseInt\(\s*["\'](\d+)["\']\s*\)', resp.text)
            if m:
                return int(m.group(1))
    except httpx.HTTPError:
        pass
    return None


async def check_one_async(
    client: httpx.AsyncClient, sem: asyncio.Semaphore, product: dict
) -> monitor.CheckResult:
    """Fast JSON check via /product_view?id=<num> with 1 auto-retry and HTML qty confirmation."""
    global _HMT_IN_BACKOFF_UNTIL
    num_id = product.get("numeric_id")
    if not num_id:
        m = re.search(r"product-(\d+)-", product["url"])
        num_id = m.group(1) if m else None

    async with sem:
        for attempt in range(2):
            try:
                if num_id:
                    api_url = f"{BASE_URL}product_view?id={num_id}&_t={int(time.time())}"
                    resp = await client.get(api_url, headers=monitor.HEADERS, timeout=12.0)
                else:
                    sep = "&" if "?" in product["url"] else "?"
                    resp = await client.get(f"{product['url']}{sep}_t={int(time.time())}", headers=monitor.HEADERS, timeout=15.0)

                if resp.status_code == 429:
                    retry_after = int(resp.headers.get("Retry-After", RATE_LIMIT_COOLDOWN))
                    wait_s = max(retry_after, RATE_LIMIT_COOLDOWN)
                    _HMT_IN_BACKOFF_UNTIL = time.time() + wait_s
                    client.cookies.clear()
                    print(f"  [hmtwatches.in] HTTP 429 — pausing hmtwatches.in for {wait_s}s")
                    return monitor.CheckResult(product["id"], product["name"], product["url"], "unknown")
                if resp.status_code == 404:
                    return monitor.CheckResult(product["id"], product["name"], product["url"], "removed")
                if resp.status_code != 200:
                    return monitor.CheckResult(product["id"], product["name"], product["url"], "unknown")

                if num_id:
                    details = (resp.json() or {}).get("product_details") or {}
                    in_stock_val = str(details.get("in_stock", "")).strip().lower()
                    title = details.get("product_title") or product["name"]
                    price_val = details.get("product_price")
                    price = f"₹{price_val}" if price_val else "N/A"

                    if in_stock_val == "yes":
                        await asyncio.sleep(0.5)
                        qty, img_url = await fetch_html_meta(client, product["url"])
                        if qty == 0:
                            return monitor.CheckResult(product["id"], title, product["url"], "out_of_stock", price, 0)
                        return monitor.CheckResult(product["id"], title, product["url"], "in_stock", price, qty, img_url)
                    elif in_stock_val == "no":
                        return monitor.CheckResult(product["id"], title, product["url"], "out_of_stock", price, 0)
                    return monitor.CheckResult(product["id"], title, product["url"], "unknown", price)

                return monitor.parse_html(resp.text, product)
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
    """Checks Kohinoor & Tareeq Quartz pages on hmtwatches.store concurrently (4x)."""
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
    print(f"[hmtwatches.store] Checked {len(results)} Quartz pages ({in_stock_count} in stock)")
    return results


def _short_watch_name(pid: str, name: str = "") -> str:
    label = name or re.sub(r"^product-\d+-", "", pid).replace("-", " ").title()
    label = re.sub(r"^HMT\s+Kohinoor\s+Quartz\s+B1\s+", "Kohinoor ", label, flags=re.I)
    label = re.sub(r"^HMT\s+Tareeq\s+Quartz\s+", "Tareeq ", label, flags=re.I)
    return label.strip()


def _format_qty(ev: dict) -> str:
    qty = ev.get("qty")
    note = ev.get("note")
    if qty is not None:
        return f"{qty}u"
    if note:
        return note
    return "n/a"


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
        return "No restock history recorded yet."

    q = query.strip().lower()
    if q:
        tokens = [t for t in q.split() if t]
        matches = [
            (pid, name, hist)
            for pid, name, hist in records
            if all(t in name.lower() or t in pid.lower() for t in tokens)
        ]
        if not matches:
            return f"No restock history matched '{query.strip()}'. Send /history to see all dials."

        blocks = []
        for pid, name, hist in matches:
            short = _short_watch_name(pid, name)
            ordered = sorted(hist, key=lambda e: e.get("ts", 0), reverse=True)
            lines = [f"{short} ({len(ordered)} drops):"]
            for ev in ordered[:15]:
                lines.append(f"  • {ev.get('ist', 'Unknown')} — {_format_qty(ev)}")
            blocks.append("\n".join(lines))
        return "\n\n".join(blocks)

    # Summary view sorted by most recent drop timestamp
    records.sort(key=lambda r: max((e.get("ts", 0) for e in r[2]), default=0), reverse=True)
    total_drops = sum(len(r[2]) for r in records)
    lines = [f"HMT Restock History ({total_drops} drops across {len(records)} dials):\n"]
    for pid, name, hist in records:
        short = _short_watch_name(pid, name)
        latest = max(hist, key=lambda e: e.get("ts", 0))
        lines.append(
            f"• {short} — {len(hist)}x\n"
            f"  Last: {latest.get('ist', 'Unknown')} ({_format_qty(latest)})"
        )
    lines.append("\nTip: Send /history dark blue (or pink, grey, yellow...) for full timestamps.")
    return "\n".join(lines)


def build_status_message() -> str:
    uptime_mins = int((time.time() - _LIVE_STATS["started_at"]) // 60)
    hours, mins = divmod(uptime_mins, 60)
    in_ok = "OK" if time.time() >= _HMT_IN_BACKOFF_UNTIL else f"429 cooldown ({int(_HMT_IN_BACKOFF_UNTIL - time.time())}s left)"
    total_unique = _LIVE_STATS["in_pages"] + _LIVE_STATS["store_pages"]
    return (
        f"HMT Tracker Status: RUNNING\n"
        f"Uptime: {hours}h {mins}m\n"
        f"Unique watches tracked: {total_unique}\n"
        f"  • hmtwatches.in: {_LIVE_STATS['in_pages']} Quartz ({in_ok})\n"
        f"  • hmtwatches.store: {_LIVE_STATS['store_pages']} Quartz (OK)\n"
        f"In stock right now: {_LIVE_STATS['in_stock']}\n"
        f"Last scan: {_LIVE_STATS['last_scan_ist']}\n\n"
        f"Tips: /list for tracked watches | /history for past drops."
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
                    elif text.startswith("/list"):
                        names = _LIVE_STATS["tracked_names"]
                        if names:
                            lines = [f"{i}. {n}" for i, n in enumerate(names, 1)]
                            reply = f"Tracking {len(names)} unique watches:\n\n" + "\n".join(lines)
                        else:
                            reply = "First scan is still in progress—try /list again in 30 seconds."
                    elif text.startswith("/history"):
                        parts = raw_text.split(None, 1)
                        query = parts[1] if len(parts) > 1 else ""
                        reply = build_history_message(query)
                    else:
                        continue

                    await client.post(
                        f"{api_base}/sendMessage",
                        json={"chat_id": my_chat_id, "text": reply},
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
            f"HMT Tracker alive — watching {watch_count} Kohinoor & Tareeq Quartz watches across hmtwatches.in & hmtwatches.store."
        )
        state["_last_heartbeat_date"] = today


async def run_collection_cycle_async(shared_client: httpx.AsyncClient | None = None) -> bool:
    state = load_state()
    items = state.setdefault("items", {})
    baseline_done = state.get("_baseline_done", False)
    sem = asyncio.Semaphore(MAX_CONCURRENCY)
    all_results: list[monitor.CheckResult] = []
    seen_ids: set[str] = set()
    in_valid_count = 0

    def process_result(result: monitor.CheckResult) -> None:
        if result.status == "unknown":
            return
        entry = items.get(result.product_id, {"status": "unknown", "last_alerted_at": 0})
        prev_status = entry.get("status", "unknown")
        now_ts = time.time()

        cooldown_ok = (now_ts - entry.get("last_alerted_at", 0)) >= 300
        should_alert = (
            baseline_done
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
        entry["last_checked_at"] = now_ts
        items[result.product_id] = entry
        if should_alert:
            save_state(state)

    async def scan_hmt_in(client: httpx.AsyncClient) -> tuple[list[monitor.CheckResult], int]:
        results: list[monitor.CheckResult] = []
        valid_count = 0
        if time.time() < _HMT_IN_BACKOFF_UNTIL:
            rem = int(_HMT_IN_BACKOFF_UNTIL - time.time())
            print(f"[hmtwatches.in] Cooling down from 429 ({rem}s left) — checking hmtwatches.store only")
            return results, valid_count

        for kw in SEARCH_KEYWORDS:
            watches = await get_cached_urls(client, kw)
            if not watches:
                continue
            site_results: list[monitor.CheckResult] = []
            for w in watches:
                if w["id"] in seen_ids:
                    continue
                seen_ids.add(w["id"])
                if time.time() < _HMT_IN_BACKOFF_UNTIL:
                    break
                res = await check_one_async(client, sem, w)
                process_result(res)
                site_results.append(res)
                await asyncio.sleep(PER_PAGE_STAGGER_SECONDS)
            valid_count += sum(1 for r in site_results if r.status != "unknown")
            in_stock_count = sum(1 for r in site_results if r.status == "in_stock")
            print(f"[hmtwatches.in:{kw}] Checked {len(site_results)} Quartz JSON ({in_stock_count} in stock)")
            results.extend(site_results)
        return results, valid_count

    own_client = shared_client is None
    client = shared_client or httpx.AsyncClient(http2=True, follow_redirects=True)
    try:
        (in_results, in_valid_count), store_results = await asyncio.gather(
            scan_hmt_in(client),
            check_hmt_store(client, on_result=process_result),
        )
        all_results.extend(in_results)
        all_results.extend(store_results)
    finally:
        if own_client:
            await client.aclose()

    valid_results = [r for r in all_results if r.status != "unknown"]

    _LIVE_STATS["in_pages"] = in_valid_count
    if in_valid_count == 0:
        state["_in_zero_streak"] = state.get("_in_zero_streak", 0) + 1
        if state["_in_zero_streak"] == 6:
            send_telegram_notice("HMT Tracker warning: hmtwatches.in returned 0 valid watches for 6 consecutive scans.")
    else:
        if state.get("_in_zero_streak", 0) >= 6:
            send_telegram_notice(f"HMT Tracker recovered: hmtwatches.in is back online ({in_valid_count} Quartz).")
        state["_in_zero_streak"] = 0
    _LIVE_STATS["store_pages"] = len(store_results)
    _LIVE_STATS["in_stock"] = sum(1 for r in valid_results if r.status == "in_stock")
    _LIVE_STATS["last_scan_ist"] = monitor.datetime.now(monitor.IST).strftime("%d %b %Y, %I:%M:%S %p IST")
    _LIVE_STATS["tracked_names"] = [r.name for r in valid_results]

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
        maybe_send_daily_heartbeat(state, len(valid_results))

    save_state(state)
    return len(valid_results) > 0


def run_collection_cycle() -> bool:
    return asyncio.run(run_collection_cycle_async())


def get_poll_interval() -> float:
    now_ist = monitor.datetime.now(monitor.IST)
    minutes = now_ist.hour * 60 + now_ist.minute
    in_morning_peak = (8 * 60 + 45) <= minutes <= (14 * 60 + 45)
    in_evening_peak = (17 * 60 + 45) <= minutes <= (20 * 60 + 30)

    if in_morning_peak or in_evening_peak:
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
    async with httpx.AsyncClient(http2=True, follow_redirects=True) as shared_client:
        try:
            while True:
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