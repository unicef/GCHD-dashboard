#!/usr/bin/env python
"""
export_schools_parquet.py — merge every country's schools for one source into a
single GeoParquet for Azure Blob / STAC.

Reads   app/data/infra/{iso3}/out/{iso3}_{source}_schools.csv
Writes  app/data/infra/_export/{source}_schools_global.parquet
        app/data/infra/_export/{source}_schools_global.stac-item.json

Rows are sorted by iso3 so per-country row-group stats let readers fetch one
country without downloading the whole file:

    gpd.read_parquet(url, filters=[("iso3", "==", "KEN")])
    duckdb: SELECT * FROM 'url' WHERE iso3 = 'KEN'

Usage:
    python scripts/export_schools_parquet.py                   # giga
    python scripts/export_schools_parquet.py --source mwater
    python scripts/export_schools_parquet.py --source co       # UNICEF-only

Datasets in _common.RESTRICTED_STEMS never enter a public export. The "co"
export is itself restricted: it keeps every column prep_infra.py wrote (see
--keep-all-columns) and its STAC item is marked gchd:access = restricted.
"""
import argparse
import datetime as dt
import glob
import json
import os

import geopandas as gpd
import pandas as pd
import pyarrow.parquet as pq

from _common import DATA_ROOT, adm0_countries, is_restricted

EXPORT_DIR = os.path.join(DATA_ROOT, "_export")

SOURCES = {
    "giga": {
        "title": "Giga school locations (global)",
        "provider": "Giga (UNICEF/ITU)",
        "extra": {"education_level": "Education level, free text as reported by Giga (not harmonised)"},
    },
    "mwater": {
        "title": "mWater school locations (global)",
        "provider": "mWater (public sites, v3 REST API)",
        "extra": {"subtype": "Site subtype as reported by mWater (free text)"},
    },
    "co": {
        "title": "Country-office school locations (UNICEF restricted)",
        "provider": "UNICEF country offices",
        "extra": {"subtype": "School type as reported by the country office",
                  "education_level": "Education levels as reported by the country office"},
        "restricted": True,
    },
}

BASE_COLUMNS = {
    "facility_id": "Source school identifier",
    "name": "School name as reported by the source",
}
TAIL_COLUMNS = {
    "iso3": "ISO 3166-1 alpha-3 country code",
    "country_name": "Country name",
    "longitude": "Longitude, WGS84",
    "latitude": "Latitude, WGS84",
    "geometry": "Point geometry, EPSG:4326 (WKB)",
}


def load_all(source, columns, restricted):
    """Concatenate every country's prepped schools CSV for one source.

    A restricted export keeps every column found (union across countries) and
    returns their descriptions from each {stem}.columns.json; a public one
    keeps only `columns` and skips restricted stems.
    """
    countries = adm0_countries()
    frames, labels = [], {}
    for path in sorted(glob.glob(os.path.join(DATA_ROOT, "*", "out", f"*_{source}_schools.csv"))):
        stem = os.path.splitext(os.path.basename(path))[0]
        if is_restricted(stem) and not restricted:
            print(f"skipping restricted {stem}")
            continue
        iso3 = os.path.basename(os.path.dirname(os.path.dirname(path))).upper()
        df = pd.read_csv(path, dtype=str)
        df["iso3"] = iso3
        df["country_name"] = countries[iso3]
        labels_path = os.path.splitext(path)[0] + ".columns.json"
        if restricted and os.path.exists(labels_path):
            with open(labels_path, encoding="utf-8") as fh:
                labels.update(json.load(fh))
        frames.append(df if restricted else
                      df.reindex(columns=[c for c in columns if c != "geometry"]))
    df = pd.concat(frames, ignore_index=True)
    if restricted:
        head = [c for c in columns if c not in TAIL_COLUMNS]
        tail = [c for c in TAIL_COLUMNS if c != "geometry"]
        rest = [c for c in df.columns if c not in head and c not in tail]
        df = df.reindex(columns=head + rest + tail)
        for c in rest:
            num = pd.to_numeric(df[c], errors="coerce")
            if num.notna().sum() == df[c].notna().sum():
                df[c] = num
    return df, len(frames), labels


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--source", choices=SOURCES, default="giga")
    ap.add_argument("--row-group-size", type=int, default=50_000)
    args = ap.parse_args()

    cfg = SOURCES[args.source]
    stem = f"{args.source}_schools_global"
    columns = {**BASE_COLUMNS, **cfg["extra"], **TAIL_COLUMNS}

    restricted = cfg.get("restricted", False)
    df, n_files, labels = load_all(args.source, columns, restricted)
    if restricted:
        extra_cols = {c: labels.get(c, c) for c in df.columns
                      if c not in columns}
        columns = {**BASE_COLUMNS, **cfg["extra"], **extra_cols, **TAIL_COLUMNS}
    n_in = len(df)
    df["longitude"] = pd.to_numeric(df["longitude"], errors="coerce")
    df["latitude"] = pd.to_numeric(df["latitude"], errors="coerce")
    df = df.dropna(subset=["longitude", "latitude"])
    df = df.drop_duplicates(subset="facility_id", keep="first")
    print(f"{n_files} countries, {n_in:,} rows read, {n_in - len(df):,} dropped "
          f"(missing coords or duplicate facility_id), {len(df):,} kept")

    df = df.sort_values(["iso3", "latitude", "longitude"], ignore_index=True)
    gdf = gpd.GeoDataFrame(df, geometry=gpd.points_from_xy(df.longitude, df.latitude),
                           crs="EPSG:4326")

    os.makedirs(EXPORT_DIR, exist_ok=True)
    out = os.path.join(EXPORT_DIR, f"{stem}.parquet")
    gdf.to_parquet(out, compression="zstd", schema_version="1.1.0",
                   write_covering_bbox=True, row_group_size=args.row_group_size)
    size_mb = os.path.getsize(out) / 1e6
    print(f"wrote {out} ({size_mb:.1f} MB, {pq.ParquetFile(out).num_row_groups} row groups)")

    bbox = [round(float(v), 6) for v in gdf.total_bounds]
    item = {
        "type": "Feature",
        "stac_version": "1.1.0",
        "stac_extensions": ["https://stac-extensions.github.io/table/v1.2.0/schema.json"],
        "id": stem,
        "bbox": bbox,
        "geometry": {"type": "Polygon", "coordinates": [[
            [bbox[0], bbox[1]], [bbox[2], bbox[1]], [bbox[2], bbox[3]],
            [bbox[0], bbox[3]], [bbox[0], bbox[1]]]]},
        "properties": {
            "title": cfg["title"],
            "description": f"School point locations from {cfg['provider']} for "
                           f"{gdf.iso3.nunique()} countries. Filter by the iso3 column."
                           + (" UNICEF internal use only: not for public "
                              "distribution." if restricted else ""),
            "datetime": dt.datetime.fromtimestamp(os.path.getmtime(out), dt.timezone.utc)
                          .replace(microsecond=0).isoformat().replace("+00:00", "Z"),
            "table:row_count": int(len(gdf)),
            "table:primary_geometry": "geometry",
            "table:columns": [{"name": k, "description": v} for k, v in columns.items()],
            **({"gchd:access": "restricted"} if restricted else {}),
        },
        "links": [],
        "assets": {"data": {
            "href": (f"<RESTRICTED_BLOB_URL>/{stem}.parquet" if restricted
                     else f"<AZURE_BLOB_URL>/{stem}.parquet"),
            "type": "application/vnd.apache.parquet",
            "title": "GeoParquet 1.1",
            "roles": ["data"],
        }},
    }
    with open(os.path.join(EXPORT_DIR, f"{stem}.stac-item.json"), "w", encoding="utf-8") as fh:
        json.dump(item, fh, indent=2)
    print(f"wrote {stem}.stac-item.json")


if __name__ == "__main__":
    main()
