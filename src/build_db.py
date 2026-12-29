"""Rebuild data/film.db from data/raw/ only. Safe to re-run any time."""
import json
import numpy as np
import pandas as pd
from common import ROOT, CFG, db

RAW = ROOT / "data/raw"

def us_theatrical_date(m):
    """Earliest US theatrical (type 3) or limited (type 2) date. Later ones are re-releases."""
    for country in m.get("release_dates", {}).get("results", []):
        if country["iso_3166_1"] == "US":
            dates = [d["release_date"][:10] for d in country["release_dates"] if d["type"] in (2, 3)]
            return min(dates) if dates else None
    return None

films, film_genres, film_companies, credits = [], [], [], []
genres, companies, people = {}, {}, {}

for path in sorted((RAW / "tmdb/movies").glob("*.json")):
    m = json.loads(path.read_text())
    fid = m["id"]
    films.append({
        "tmdb_id": fid,
        "imdb_id": m.get("imdb_id") or None,
        "title": m.get("title"),
        "us_release_date": us_theatrical_date(m),
        "runtime": m.get("runtime") or None,
        "budget_nominal": m.get("budget") or None,      # TMDB uses 0 for "unknown"
        "revenue_nominal": m.get("revenue") or None,
        "collection_id": (m.get("belongs_to_collection") or {}).get("id"),
        "original_language": m.get("original_language"),
    })
    for g in m.get("genres", []):
        genres[g["id"]] = g["name"]
        film_genres.append({"tmdb_id": fid, "genre_id": g["id"]})
    for order, c in enumerate(m.get("production_companies", [])):
        companies[c["id"]] = c["name"]
        film_companies.append({"tmdb_id": fid, "company_id": c["id"], "billing_order": order})
    for c in m.get("credits", {}).get("cast", []):
        if c.get("order", 99) < 10:                       # top 10 billed is plenty
            people[c["id"]] = c["name"]
            credits.append({"tmdb_id": fid, "person_id": c["id"], "role": "cast", "cast_order": c["order"]})
    for c in m.get("credits", {}).get("crew", []):
        if c.get("job") == "Director":
            people[c["id"]] = c["name"]
            credits.append({"tmdb_id": fid, "person_id": c["id"], "role": "director", "cast_order": None})

films = pd.DataFrame(films)

# Manual fixes for data-entry errors you find in Phase 5 (this file is optional)
overrides = ROOT / "data/manual_overrides.csv"
if overrides.exists():
    for r in pd.read_csv(overrides).itertuples():
        films.loc[films.tmdb_id == r.tmdb_id, r.field] = r.value

# Inflation: convert to 2019 dollars using the release month's CPI
cpi = pd.read_csv(RAW / "fred/CPIAUCSL.csv")
cpi.columns = ["month", "cpi"]
cpi["month"] = pd.to_datetime(cpi["month"]).dt.strftime("%Y-%m")
base = cpi.loc[cpi["month"].str.startswith(str(CFG["cpi_base_year"])), "cpi"].mean()
films["month"] = films["us_release_date"].str[:7]
films = films.merge(cpi, on="month", how="left")
films["budget_real"] = films["budget_nominal"] * base / films["cpi"]
films["revenue_real"] = films["revenue_nominal"] * base / films["cpi"]
films["y"] = np.log(films["revenue_nominal"] / films["budget_nominal"])   # the target
films = films.drop(columns=["month", "cpi"])

kaggle = pd.read_csv(RAW / "kaggle/movies.csv").reset_index(names="kaggle_row_id")

tables = {
    "films": films,
    "genres": pd.DataFrame(list(genres.items()), columns=["genre_id", "name"]),
    "film_genres": pd.DataFrame(film_genres),
    "companies": pd.DataFrame(list(companies.items()), columns=["company_id", "name"]),
    "film_companies": pd.DataFrame(film_companies),
    "people": pd.DataFrame(list(people.items()), columns=["person_id", "name"]),
    "credits": pd.DataFrame(credits).drop_duplicates(),
    "kaggle_movies": kaggle,
    "cpi": cpi,
}
with db() as con:
    for name, df in tables.items():
        df.to_sql(name, con, if_exists="replace", index=False)
        print(f"{name}: {len(df):,} rows")