"""Pull US theatrical releases 1990-2019 from TMDB into data/raw/tmdb/.
Safe to re-run: anything already saved is skipped."""
import json, os, sys, time
from concurrent.futures import ThreadPoolExecutor
from datetime import date
import requests
from dateutil.relativedelta import relativedelta
from dotenv import load_dotenv
from common import ROOT

load_dotenv(ROOT / ".env")
API, KEY = "https://api.themoviedb.org/3", os.environ["TMDB_API_KEY"]
RAW = ROOT / "data/raw/tmdb"
S = requests.Session()

def get(path, **params):
    params["api_key"] = KEY
    for attempt in range(6):
        r = S.get(f"{API}{path}", params=params, timeout=30)
        if r.status_code == 404:                 # film was deleted from TMDB
            return None
        if r.status_code == 429:                 # too fast: wait as told
            time.sleep(int(r.headers.get("Retry-After", 2)))
            continue
        if r.status_code >= 500:                 # server hiccup: back off
            time.sleep(2 ** attempt)
            continue
        r.raise_for_status()
        time.sleep(0.05)                         # stay near 20 requests/second
        return r.json()
    raise RuntimeError(f"gave up on {path}")

def discover_month(start):
    out = RAW / "discover" / f"{start:%Y-%m}.json"
    if out.exists():
        return json.loads(out.read_text())
    end = start + relativedelta(months=1, days=-1)
    params = {"region": "US", "with_release_type": "2|3", "include_adult": "false",
              "release_date.gte": str(start), "release_date.lte": str(end)}
    first = get("/discover/movie", page=1, **params)
    assert first["total_pages"] <= 500, f"month too big: {start}"
    results = first["results"]
    for p in range(2, first["total_pages"] + 1):
        results += get("/discover/movie", page=p, **params)["results"]
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(results))
    return results

def fetch_movie(tmdb_id):
    out = RAW / "movies" / f"{tmdb_id}.json"
    if out.exists():
        return
    data = get(f"/movie/{tmdb_id}", append_to_response="credits,release_dates")
    if data is None:
        return
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(data))

def months(first, last):
    m = first
    while m <= last:
        yield m
        m += relativedelta(months=1)

if __name__ == "__main__":
    test = "--test" in sys.argv
    span = [date(2010, 1, 1)] if test else list(months(date(1990, 1, 1), date(2019, 12, 1)))
    ids = set()
    for m in span:
        ids |= {r["id"] for r in discover_month(m)}
        print(f"discover {m:%Y-%m}: {len(ids)} unique films so far")
    todo = sorted(ids)[:20] if test else sorted(ids)
    with ThreadPoolExecutor(max_workers=8) as pool:      # 8 downloads at once
        for i, _ in enumerate(pool.map(fetch_movie, todo), 1):
            if i % 250 == 0 or i == len(todo):
                print(f"details {i}/{len(todo)}")