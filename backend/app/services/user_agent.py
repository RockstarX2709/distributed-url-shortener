"""Lightweight pure-Python User-Agent classifier for device, browser, and OS categories."""

from typing import Tuple


def parse_user_agent(ua: str | None) -> Tuple[str, str, str]:
    """Return (device_category, browser_category, os_category)."""
    if not ua:
        return "Other", "Other", "Other"

    low = ua.lower()

    # Bot detection
    if any(tok in low for tok in ("bot", "crawler", "spider", "slurp", "headless", "curl", "wget", "httpx", "python-requests", "postman")):
        device = "Bot"
    elif any(tok in low for tok in ("ipad", "tablet", "kindle", "silk", "playbook")):
        device = "Tablet"
    elif any(tok in low for tok in ("mobile", "iphone", "ipod", "android")):
        device = "Mobile"
    else:
        device = "Desktop"

    # OS detection
    if "iphone" in low or "ipad" in low or "ipod" in low or "ios" in low:
        os_cat = "iOS"
    elif "android" in low:
        os_cat = "Android"
    elif "windows" in low:
        os_cat = "Windows"
    elif "mac os x" in low or "macintosh" in low:
        os_cat = "macOS"
    elif "linux" in low or "x11" in low:
        os_cat = "Linux"
    else:
        os_cat = "Other"

    # Browser detection (order matters because Edge/Chrome share tokens)
    if "curl/" in low or "python-requests" in low or "httpx" in low or "wget" in low:
        browser = "CLI / Script"
    elif "edg/" in low or "edge/" in low:
        browser = "Edge"
    elif "opr/" in low or "opera" in low:
        browser = "Opera"
    elif "chrome/" in low or "crios/" in low:
        browser = "Chrome"
    elif "firefox/" in low or "fxios/" in low:
        browser = "Firefox"
    elif "safari/" in low:
        browser = "Safari"
    else:
        browser = "Other"

    return device, browser, os_cat
