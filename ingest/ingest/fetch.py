from __future__ import annotations

import hashlib
import os
import sys
import time
from pathlib import Path

import httpx

CACHE_DIR = Path(__file__).resolve().parents[1] / ".cache" / "http"
NO_CACHE = os.environ.get("FALTAS_NO_CACHE") == "1"
DATA_URL = (
    "https://app.parlamento.pt/webutils/docs/doc.txt?"
    "path=8d11ff6b-a4b2-46f0-8ae6-858bbc9aa9e1&fich=OrgaoComposicaoXVII_json.txt&Inline=true"
)
HEADERS = {
    "User-Agent": "faltas-parlamentares-ingest (+https://github.com/SF97/faltas-parlamentares)",
    "Accept": "application/json,text/plain,*/*;q=0.5",
    "Accept-Language": "pt-PT,pt;q=0.9,en;q=0.8",
}

_client: httpx.Client | None = None


def client() -> httpx.Client:
    global _client
    if _client is None:
        _client = httpx.Client(headers=HEADERS, timeout=60.0, follow_redirects=True)
    return _client


def fetch(url: str, *, cache: bool = True) -> str:
    use_cache = cache and not NO_CACHE
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    key = hashlib.sha256(url.encode()).hexdigest()[:20]
    cached = CACHE_DIR / f"{key}.json"
    if use_cache and cached.exists():
        return cached.read_text(encoding="utf-8")

    attempts = 6
    for attempt in range(attempts):
        try:
            r = client().get(url)
            r.raise_for_status()
            text = r.content.decode("utf-8-sig")
            cached.write_text(text, encoding="utf-8")
            return text
        except httpx.HTTPError as error:
            delay = min(30, 2**attempt)
            if isinstance(error, httpx.HTTPStatusError):
                response = error.response
                if response.status_code == 403:
                    print(
                        f"Acesso recusado pelo Parlamento (403): {url}. "
                        "Verifique o acesso a partir do ambiente de execução.",
                        file=sys.stderr,
                    )
                if response.status_code not in {408, 429, 500, 502, 503, 504}:
                    raise
                retry_after = response.headers.get("Retry-After")
                if retry_after:
                    if not retry_after.isdecimal() or int(retry_after) > 120:
                        raise
                    delay = max(delay, int(retry_after))
            if attempt == attempts - 1:
                raise
            print(f"{url}: {error}. Nova tentativa em {delay} s.", file=sys.stderr)
            time.sleep(delay)
    raise RuntimeError("unreachable")
