# Downloads monthly CPI (CPIAUCSL) from FRED. No API key needed.
import requests
from common import ROOT

URL = "https://fred.stlouisfed.org/graph/fredgraph.csv?id=CPIAUCSL"
out = ROOT / "data/raw/fred/CPIAUCSL.csv"
out.parent.mkdir(parents=True, exist_ok=True)
headers = {"User-Agent": "Mozilla/5.0 (film-roi project)"}   # FRED blocks the default python-requests agent
r = requests.get(URL, headers=headers, timeout=30)
r.raise_for_status()
assert "CPIAUCSL" in r.text.splitlines()[0], "FRED sent an error page, not the CSV"
out.write_bytes(r.content)
print("saved", out)