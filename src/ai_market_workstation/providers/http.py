"""Small stdlib HTTP helpers for optional provider integrations."""

from __future__ import annotations

import json
from typing import Any
from urllib.request import Request
from urllib.request import urlopen


def fetch_json(url: str, timeout_seconds: float) -> Any:
    request = Request(
        url,
        headers={
            "User-Agent": "ai-market-workstation/0.1 (+local advisory workstation)",
            "Accept": "application/json",
        },
    )
    with urlopen(request, timeout=timeout_seconds) as response:
        return json.loads(response.read().decode("utf-8"))
