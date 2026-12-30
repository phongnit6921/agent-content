"""Extract source links without truncating balanced parentheses in real URLs."""
from __future__ import annotations

import html
import re


def extract_http_urls(text: str) -> list[str]:
    urls: list[str] = []
    for raw in re.findall(r"https?://[^\s<>\]\x22\x27]+", text):
        url = html.unescape(raw).rstrip('.,;:')
        while url.endswith(')') and url.count(')') > url.count('('):
            url = url[:-1]
        if url not in urls:
            urls.append(url)
    return urls
