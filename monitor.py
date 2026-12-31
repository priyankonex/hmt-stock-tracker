import json
import os
import random
import re
import time
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Literal

import httpx
from bs4 import BeautifulSoup

Status = Literal["in_stock", "out_of_stock", "removed", "unknown"]

PRODUCTS_FILE = Path("products.json")
STATE_FILE = Path("state.json")
COOLDOWN_SECONDS = 900  # 15 minutes between repeat alerts per watch
IST = timezone(timedelta(hours=5, minutes=30))

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "en-IN,en;q=0.9",
}

CHALLENGE_WORDS = ("captcha", "verify you are human", "access denied", "cloudflare")
NEGATIVE_PHRASES = ("out of stock", "sold out", "currently unavailable", "coming soon", "notify me")

SERIES_MAP = (
    ("kohinoor", "Kohinoor"),
    ("tareeq", "Tareeq"),
    ("himalaya", "Himalaya"),
    ("janata", "Janata"),
    ("pilot", "Pilot"),
    ("vijay", "Vijay"),
    ("stellar", "Stellar"),
    ("sangam", "Sangam"),
    ("kedar", "Kedar"),
    ("gandaberunda", "Gandaberunda"),
    ("kannadiga", "Kannadiga"),
    ("roman", "Roman"),
)


@dataclass
class CheckResult:
    product_id: str
    name: str
    url: str
    status: Status
    price: str = "N/A"
    stock_qty: int | None = None
    image_url: str | None = None


def load_env_file() -> None:
    env_path = Path(".env")
    if not env_path.exists():
        return
    for line in env_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, val = line.split("=", 1)
        os.environ.setdefault(key.strip(), val.strip().strip('"').strip("'"))


def load_state() -> dict:
    if not STATE_FILE.exists():
        return {}
    try:
        return json.loads(STATE_FILE.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise RuntimeError("state.json is corrupted. Fix or delete it before running.") from exc


def save_state(state: dict) -> None:
    tmp = STATE_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(state, indent=2), encoding="utf-8")
    tmp.replace(STATE_FILE)


def extract_jsonld_availability(soup: BeautifulSoup) -> set[str]:
    found: set[str] = set()

    def walk(node) -> None:
        if isinstance(node, dict):
            avail = node.get("availability")
            if isinstance(avail, str):
                found.add(avail.lower())
            for val in node.values():
                walk(val)
        elif isinstance(node, list):
            for item in node:
                walk(item)

    for tag in soup.select('script[type="application/ld+json"]'):
        raw = tag.string or tag.get_text()
        try:
            walk(json.loads(raw))
        except (json.JSONDecodeError, TypeError):
            continue
    return found


def parse_html(html_text: str, product: dict) -> CheckResult:
    soup = BeautifulSoup(html_text, "lxml")
    full_text = soup.get_text(" ", strip=True).lower()

    if any(word in full_text for word in CHALLENGE_WORDS):
        return CheckResult(product["id"], product["name"], product["url"], "unknown")

    price_el = soup.select_one(product.get("price_selector", ".price, .product-price"))
    price = price_el.get_text(" ", strip=True) if price_el else "N/A"

    availability = extract_jsonld_availability(soup)
    positive_json = any(v.endswith(("/instock", "#instock")) for v in availability)
    negative_json = any(v.endswith(("/outofstock", "#outofstock")) for v in availability)

    root = soup.select_one(product.get("purchase_root_selector", "main"))
    if root is None:
        if positive_json and not negative_json:
            return CheckResult(product["id"], product["name"], product["url"], "in_stock", price)
        if negative_json and not positive_json:
            return CheckResult(product["id"], product["name"], product["url"], "out_of_stock", price)
        return CheckResult(product["id"], product["name"], product["url"], "unknown", price)

    root_text = root.get_text(" ", strip=True).lower()
    negative_text = any(phrase in root_text for phrase in NEGATIVE_PHRASES)
    has_notify_btn = root.select_one("#notifyMe") is not None

    positive_button = False
    for btn in root.select("button, a, input[type=submit]"):
        label = f"{btn.get_text(' ', strip=True)} {btn.get('value', '')}".lower()
        is_disabled = (
            btn.has_attr("disabled")
            or btn.get("aria-disabled") == "true"
            or "disabled" in (btn.get("class") or [])
        )
        if re.search(r"add\s+to\s+cart|buy\s+now", label) and not is_disabled:
            positive_button = True
            break

    positive = positive_json or positive_button
    negative = negative_json or negative_text or has_notify_btn

    if positive and negative:
        status: Status = "unknown"
    elif positive:
        status = "in_stock"
    elif negative:
        status = "out_of_stock"
    else:
        status = "unknown"

    return CheckResult(product["id"], product["name"], product["url"], status, price)


def fetch_page(client: httpx.Client, url: str) -> httpx.Response:
    if "hmtwatches.in" in url:
        return client.get(url, headers=HEADERS, timeout=15.0)
    sep = "&" if "?" in url else "?"
    return client.get(f"{url}{sep}_t={int(time.time())}", headers=HEADERS, timeout=15.0)


def check_stock(client: httpx.Client, product: dict) -> CheckResult:
    try:
        resp = fetch_page(client, product["url"])
        if resp.status_code == 404:
            return CheckResult(product["id"], product["name"], product["url"], "removed")
        if resp.status_code in (403, 429) or resp.status_code != 200:
            print(f"[{product['id']}] HTTP {resp.status_code} — skipping")
            return CheckResult(product["id"], product["name"], product["url"], "unknown")

        first = parse_html(resp.text, product)

        if first.status == "in_stock":
            time.sleep(2.0 + random.uniform(0.2, 0.7))
            resp2 = fetch_page(client, product["url"])
            if resp2.status_code == 200:
                second = parse_html(resp2.text, product)
                if second.status != "in_stock":
                    return second
        return first
    except httpx.HTTPError as exc:
        print(f"[{product['id']}] Network error: {exc}")
        return CheckResult(product["id"], product["name"], product["url"], "unknown")


def detect_series_and_movement(name: str, url: str = "") -> tuple[str, str | None, str]:
    """Returns (series, movement, clean_dial) for Telegram cards and lists."""
    clean_name = re.sub(r"\s*\[hmtwatches\.store\]", "", name, flags=re.I).strip()
    low = f"{clean_name} {url}".lower()

    series = "HMT"
    for key, label in SERIES_MAP:
        if key in low:
            series = label
            break

    movement: str | None = None
    if re.search(r"\bautomatic\b|\bauto\b|\bdass\b|\bdasl\b|\bnass\b", low) or series in ("Stellar", "Kedar"):
        movement = "Automatic"
    elif re.search(r"\bquartz\b|\bqtz\b|\bmgss\b|\bb1\b", low) or series in ("Sangam", "Gandaberunda", "Kannadiga"):
        movement = "Quartz"

    series_pattern = "|".join(re.escape(k) for k, _ in SERIES_MAP)
    dial = re.sub(
        rf"^hmt\s+(?:men'?s\s+|women'?s\s+|gents\s+|ladies\s+)?(?:{series_pattern})\s*"
        r"(?:(?:quartz|automatic)\b\s*)?(?:(?:b1|b)\b\s*)?",
        "",
        clean_name,
        flags=re.I,
    ).strip()
    if not dial:
        dial = movement or series
    return series, movement, clean_hmt_casing(dial)


_HMT_ACRONYMS = {
    "hmt": "HMT", "ips": "IPS", "ls": "LS", "gp": "GP", "ss": "SS",
    "lbs": "LBS", "hq": "HQ", "b1": "B1", "mgss": "MGSS", "jgss": "JGSS",
    "jlss": "JLSS", "jggl": "JGGL", "jgsl": "JGSL", "jlgl": "JLGL",
    "jlsl": "JLSL", "dass": "DASS", "dasl": "DASL", "nass": "NASS",
    "np": "NP",
}


def clean_hmt_casing(text: str) -> str:
    """Fixes title-cased HMT codes (Mgss->MGSS, Gp->GP, Ips->IPS, Yellow2->Yellow 2)."""
    fixed = re.sub(r"([A-Za-z])(\d+)\b", lambda m: f"{m.group(1)} {m.group(2)}" if m.group(1).lower() != "b" else m.group(0), text)
    tokens = []
    for tok in fixed.split():
        low = tok.lower()
        tokens.append(_HMT_ACRONYMS.get(low, tok))
    return " ".join(tokens)


def format_price_inr(raw: str) -> str:
    if not raw or raw == "N/A":
        return "N/A"
    m = re.search(r"(\d[\d,]*)", raw)
    if not m:
        return raw.strip()
    return f"₹{int(m.group(1).replace(',', '')):,}"


def build_alert_title(name: str, url: str = "") -> str:
    """Builds clean title like 'Himalaya Green IPS Quartz' without redundant words."""
    series, movement, dial = detect_series_and_movement(name, url)
    parts = [series]
    if dial and dial.lower() not in (series.lower(), (movement or "").lower()):
        parts.append(dial)
    title = " ".join(parts)
    if movement and movement.lower() not in title.lower():
        title = f"{title} {movement}"
    return clean_hmt_casing(title)


def dial_emoji(text: str) -> str:
    low = text.lower()
    if "pink" in low:
        return "🩷"
    if "light blue" in low or "turquoise" in low or "tiffany" in low:
        return "🩵"
    if "blue" in low:
        return "🔵"
    if "maroon" in low or "red" in low:
        return "❤️"
    if "black" in low:
        return "⚫"
    if "grey" in low or "gray" in low:
        return "🩶"
    if "green" in low:
        return "🟢"
    if "yellow" in low or "gold" in low:
        return "🟡"
    if "saffron" in low or "orange" in low:
        return "🟠"
    if "brown" in low:
        return "🟤"
    if "silver" in low or "white" in low:
        return "⚪"
    return "⌚"


def format_duration(seconds: int) -> str:
    secs = max(1, int(seconds))
    if secs < 60:
        return f"{secs}s"
    mins = round(secs / 60)
    if mins < 60:
        return f"{mins}m"
    hours, rem_m = divmod(secs // 60, 60)
    return f"{hours}h {rem_m}m" if rem_m else f"{hours}h"


def _send_telegram_card(
    token: str,
    target_chat_id: str,
    caption: str,
    reply_markup: dict,
    image_url: str | None = None,
) -> dict | None:
    if image_url:
        try:
            resp = httpx.post(
                f"https://api.telegram.org/bot{token}/sendPhoto",
                json={
                    "chat_id": target_chat_id,
                    "photo": image_url,
                    "caption": caption,
                    "parse_mode": "HTML",
                    "reply_markup": reply_markup,
                },
                timeout=15.0,
            )
            data = resp.json()
            if resp.status_code == 200 and data.get("ok"):
                msg_id = (data.get("result") or {}).get("message_id")
                return {"chat_id": str(target_chat_id), "message_id": msg_id, "is_photo": True}
        except Exception:
            pass

    resp = httpx.post(
        f"https://api.telegram.org/bot{token}/sendMessage",
        json={
            "chat_id": target_chat_id,
            "text": caption,
            "parse_mode": "HTML",
            "disable_web_page_preview": True,
            "reply_markup": reply_markup,
        },
        timeout=15.0,
    )
    resp.raise_for_status()
    data = resp.json()
    if not data.get("ok"):
        raise RuntimeError(f"Telegram API rejected message: {resp.text}")
    msg_id = (data.get("result") or {}).get("message_id")
    return {"chat_id": str(target_chat_id), "message_id": msg_id, "is_photo": False}


def format_telegram_caption(result: CheckResult, now_ist: str | None = None) -> str:
    import html as _html

    now_str = now_ist or datetime.now(IST).strftime("%d %b %Y, %I:%M %p IST")
    clean_name = clean_hmt_casing(re.sub(r"\s*\[hmtwatches\.store\]", "", result.name, flags=re.I).strip())
    _, movement, _ = detect_series_and_movement(result.name, result.url)
    title = build_alert_title(result.name, result.url)
    emoji = dial_emoji(f"{title} {clean_name}")

    price_str = format_price_inr(result.price)
    if result.stock_qty is not None:
        unit_word = "unit" if result.stock_qty == 1 else "units"
        stock_val = f"{result.stock_qty} {unit_word}"
    else:
        stock_val = "Available"

    lines = [
        f"{emoji} <b>{_html.escape(title)}</b>",
        "",
        f"📦 <b>Product:</b> {_html.escape(clean_name)}",
        f"💰 <b>Price:</b> {_html.escape(price_str)}",
        f"📊 <b>Total Stock:</b> {stock_val}",
    ]
    if movement:
        lines.append(f"⚙️ <b>Movement:</b> {movement}")
    lines.extend([
        f"🕒 <b>Detected:</b> {now_str}",
        "✅ <b>In stock:</b> Available",
    ])
    return "\n".join(lines)


def build_sold_out_caption(original_caption: str, duration_str: str) -> str:
    sold_line = f"❌ <b>Sold out</b> <i>(lasted {duration_str})</i>"
    if "✅ <b>In stock:</b> Available" in original_caption:
        return original_caption.replace("✅ <b>In stock:</b> Available", sold_line, 1)
    if "<b>Status:</b> Available" in original_caption:
        return original_caption.replace("<b>Status:</b> Available", sold_line, 1)
    return f"{original_caption}\n{sold_line}"


def mark_alert_sold_out(active_alert: dict, elapsed_seconds: int) -> int:
    """Edits previously sent restock cards in-place to show 'Sold out (lasted Xm)'."""
    token = os.environ.get("TELEGRAM_BOT_TOKEN")
    messages = active_alert.get("messages") or []
    if not token or not messages:
        return 0

    duration_str = format_duration(elapsed_seconds)
    updated_caption = build_sold_out_caption(active_alert.get("caption", ""), duration_str)
    url = active_alert.get("url")
    reply_markup = (
        {"inline_keyboard": [[{"text": f"Sold Out ({duration_str})", "url": url}]]}
        if url
        else None
    )

    edited = 0
    for m in messages:
        cid = m.get("chat_id")
        mid = m.get("message_id")
        if not cid or not mid:
            continue
        is_photo = bool(m.get("is_photo"))
        endpoint = "editMessageCaption" if is_photo else "editMessageText"
        payload: dict = {
            "chat_id": cid,
            "message_id": mid,
            "parse_mode": "HTML",
        }
        if is_photo:
            payload["caption"] = updated_caption
        else:
            payload["text"] = updated_caption
            payload["disable_web_page_preview"] = True
        if reply_markup:
            payload["reply_markup"] = reply_markup

        try:
            resp = httpx.post(
                f"https://api.telegram.org/bot{token}/{endpoint}",
                json=payload,
                timeout=15.0,
            )
            if resp.status_code == 200 and resp.json().get("ok"):
                edited += 1
        except Exception as exc:
            print(f"  [sold-out-edit] Failed for {cid}/{mid}: {exc}")
    return edited


def send_new_listing_telegram(result: CheckResult) -> None:
    """Broadcasts a clean New HMT Listing alert when a brand-new SKU appears in sitemap.xml."""
    import html as _html

    token = os.environ["TELEGRAM_BOT_TOKEN"]
    chat_id = os.environ["TELEGRAM_CHAT_ID"]
    now_str = datetime.now(IST).strftime("%d %b, %I:%M %p IST")
    title = build_alert_title(result.name, result.url)
    price_str = format_price_inr(result.price)
    store = "hmtwatches.store" if "hmtwatches.store" in result.url else "hmtwatches.in"
    status_label = "In Stock" if result.status == "in_stock" else "Listed (Out of Stock / Coming Soon)"

    caption = "\n".join([
        f"🆕 <b>New Listing · {_html.escape(title)}</b>",
        "",
        f"<b>Price:</b> {_html.escape(price_str)}",
        f"<b>Status:</b> {status_label}",
        f"<b>Spotted:</b> {now_str}",
        f"<b>Store:</b> {store}",
    ])
    reply_markup = {
        "inline_keyboard": [[{"text": "View Listing", "url": result.url}]]
    }

    _send_telegram_card(token, chat_id, caption, reply_markup, result.image_url)
    raw_channels = os.getenv("TELEGRAM_CHANNEL_ID", "").strip()
    if raw_channels:
        for ch in [c.strip() for c in raw_channels.split(",") if c.strip()]:
            if ch == str(chat_id).strip():
                continue
            try:
                _send_telegram_card(token, ch, caption, reply_markup, result.image_url)
            except Exception as exc:
                print(f"  [new-listing] Broadcast failed for {ch}: {exc}")


def send_telegram(result: CheckResult) -> tuple[str, list[dict]]:
    token = os.environ["TELEGRAM_BOT_TOKEN"]
    chat_id = os.environ["TELEGRAM_CHAT_ID"]
    caption = format_telegram_caption(result)

    reply_markup = {
        "inline_keyboard": [
            [{"text": "🛒 Buy Now", "url": result.url}]
        ]
    }

    sent_messages: list[dict] = []

    # 1. Always deliver to your private admin DM first (raises on error so retry works)
    dm_meta = _send_telegram_card(token, chat_id, caption, reply_markup, result.image_url)
    if dm_meta and dm_meta.get("message_id"):
        sent_messages.append(dm_meta)

    # 2. Optionally broadcast to public/private Telegram channel(s) in TELEGRAM_CHANNEL_ID
    raw_channels = os.getenv("TELEGRAM_CHANNEL_ID", "").strip()
    if raw_channels:
        for ch in [c.strip() for c in raw_channels.split(",") if c.strip()]:
            if ch == str(chat_id).strip():
                continue
            try:
                ch_meta = _send_telegram_card(token, ch, caption, reply_markup, result.image_url)
                if ch_meta and ch_meta.get("message_id"):
                    sent_messages.append(ch_meta)
            except Exception as exc:
                print(f"  [telegram-channel] Broadcast failed for {ch}: {exc}")

    return caption, sent_messages


def run_once() -> None:
    products = json.loads(PRODUCTS_FILE.read_text(encoding="utf-8"))
    state = load_state()
    now = time.time()

    with httpx.Client(http2=True, follow_redirects=True) as client:
        for product in products:
            if not product.get("enabled", True):
                continue

            result = check_stock(client, product)
            entry = state.get(result.product_id, {"status": "unknown", "last_alerted_at": 0})
            prev_status = entry["status"]
            cooldown_ok = (now - entry.get("last_alerted_at", 0)) >= COOLDOWN_SECONDS

            print(f"{result.name} | {prev_status} -> {result.status} | {result.price}")

            if result.status == "unknown":
                time.sleep(random.uniform(1.5, 3.0))
                continue

            if prev_status == "out_of_stock" and result.status == "in_stock" and cooldown_ok:
                send_telegram(result)
                entry["last_alerted_at"] = now
                print(f"RESTOCK ALERT SENT: {result.product_id}")

            entry["status"] = result.status
            entry["last_checked_at"] = now
            state[result.product_id] = entry

            save_state(state)
            time.sleep(random.uniform(1.5, 3.0))


if __name__ == "__main__":
    load_env_file()
    while True:
        run_once()
        if os.getenv("LOOP") != "1":
            break
        base = int(os.getenv("POLL_SECONDS", "35"))
        jitter = random.uniform(-0.2 * base, 0.2 * base)
        time.sleep(max(20.0, base + jitter))