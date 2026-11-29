"""Small cached HTTP helper shared by all source clients."""
import hashlib
import json
import os
import time
from pathlib import Path

import requests

CACHE = Path(os.environ.get("RIE_CACHE", Path(__file__).resolve().parents[1] / "cache"))
UA = {"User-Agent": "researcher-integrity-evaluator/0.1 (research triage tool)"}
_session = requests.Session()
_last = {}


def get_json(url, params=None, host_delay=0.15, ttl_days=14, headers=None, retries=4):
    """GET a JSON document with a disk cache (ttl_days) and polite per-host pacing. 404 -> None."""
    cache_params = {k: v for k, v in (params or {}).items() if k not in ("api_key", "mailto")}
    key = hashlib.sha1((url + json.dumps(cache_params, sort_keys=True)).encode()).hexdigest()
    f = CACHE / f"{key}.json"
    if f.exists() and time.time() - f.stat().st_mtime < ttl_days * 86400:
        return json.loads(f.read_text(encoding="utf-8"))
    host = url.split("/")[2]
    status = None
    for attempt in range(retries):
        wait = host_delay - (time.time() - _last.get(host, 0))
        if wait > 0:
            time.sleep(wait)
        _last[host] = time.time()
        r = _session.get(url, params=params, headers={**UA, **(headers or {})}, timeout=60)
        status = r.status_code
        if status == 404:
            return None
        if status in (429, 500, 502, 503, 504):
            time.sleep(min(30.0, float(r.headers.get("Retry-After") or 2 ** (attempt + 1))))
            continue
        r.raise_for_status()
        data = r.json()
        CACHE.mkdir(parents=True, exist_ok=True)
        f.write_text(json.dumps(data), encoding="utf-8")
        return data
    raise RuntimeError(f"giving up on {url} after {retries} attempts (last status {status})")
