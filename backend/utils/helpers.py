"""Small shared helpers (time, masking, formatting, references)."""
import secrets
from datetime import datetime, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP

PKT = timezone(timedelta(hours=5))  # Pakistan Standard Time (no DST)


def utcnow():
    """Naive UTC timestamp (what we store in the database)."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


def to_pkt(dt):
    if dt is None:
        return None
    return dt.replace(tzinfo=timezone.utc).astimezone(PKT)


def fmt_dt(dt, fmt="%d %b %Y, %I:%M %p"):
    return to_pkt(dt).strftime(fmt) if dt else "-"


def money(value, symbol="PKR "):
    try:
        v = Decimal(value).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    except Exception:
        return f"{symbol}0.00"
    return f"{symbol}{v:,.2f}"


def D(value):
    """Safe Decimal conversion rounded to 2 places."""
    return Decimal(str(value)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def mask_account(number):
    if not number:
        return ""
    return f"{number[:4]} •••• •••• {number[-4:]}"


def mask_email(email):
    if not email or "@" not in email:
        return email or ""
    name, domain = email.split("@", 1)
    return f"{name[:2]}{'•' * max(len(name) - 2, 2)}@{domain}"


def mask_ip(ip):
    if not ip:
        return "unknown"
    if ":" in ip:  # IPv6
        return ":".join(ip.split(":")[:3]) + ":•••"
    parts = ip.split(".")
    return ".".join(parts[:3]) + ".•••" if len(parts) == 4 else ip


def new_reference(prefix="SB"):
    return f"{prefix}{utcnow():%y%m%d}{secrets.token_hex(4).upper()}"


def device_label(user_agent):
    """Very small user-agent summariser (we deliberately do not store full UAs)."""
    ua = (user_agent or "").lower()
    browser = ("Edge" if "edg/" in ua else "Chrome" if "chrome" in ua else
               "Firefox" if "firefox" in ua else "Safari" if "safari" in ua else "Browser")
    os_ = ("Windows" if "windows" in ua else "Android" if "android" in ua else
           "iOS" if ("iphone" in ua or "ipad" in ua) else "macOS" if "mac os" in ua else
           "Linux" if "linux" in ua else "Unknown OS")
    return f"{browser} on {os_}"
