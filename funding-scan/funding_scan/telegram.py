"""Optional Telegram digest. Sends only when --telegram is passed and both env vars are set.
The bot token is never printed or logged."""
from __future__ import annotations

import os
import urllib.parse
import urllib.request


def telegram_configured() -> bool:
    return bool(os.environ.get("TELEGRAM_BOT_TOKEN")) and bool(os.environ.get("TELEGRAM_CHAT_ID"))


def send_telegram(text: str, timeout: float = 20) -> bool:
    token = os.environ.get("TELEGRAM_BOT_TOKEN")
    chat = os.environ.get("TELEGRAM_CHAT_ID")
    if not token or not chat:
        return False
    # Telegram messages are capped at 4096 chars
    chunks = [text[i:i + 3900] for i in range(0, len(text), 3900)] or [""]
    ok = True
    for ch in chunks:
        data = urllib.parse.urlencode({"chat_id": chat, "text": f"```\n{ch}\n```", "parse_mode": "Markdown"}).encode()
        req = urllib.request.Request(f"https://api.telegram.org/bot{token}/sendMessage", data=data)
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                ok = ok and (200 <= r.status < 300)
        except Exception:
            ok = False
    return ok
