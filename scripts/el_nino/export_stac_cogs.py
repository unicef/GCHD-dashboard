#!/usr/bin/env python
"""
export_stac_cogs.py — one issue's season layers as single-band COGs plus a STAC
Item, ready to copy to Azure Blob Storage as one folder.

Reads the local GeoTIFFs the monthly runbook already produced (the same files
that were uploaded to GEE), so no Earth Engine compute is used:
    data/seas5_<init>/terciles_<init>_window_L2_L4.tif        rain_*
    data/seas5_<init>/terciles_t2m_<init>_window_L2_L4.tif    temp_*
    data/seas5_<init>/compound_<init>_window_L2_L4.tif        compound_*
    data/enso_mask/enso_mask_<SEASON>_sig90_p50.tif            enso_mask
    data/output/<SEASON>_*/elnino_enso_rain_anomaly_<init>_<SEASON>_70pct.tif
    data/stac_skill_<init>/skill[_t2m]_<init>_window_L2_L4.tif  (--fetch-skill)

Writes data/output/stac/<init>_<SEASON>/{item.json, <asset>.tif}. Asset hrefs
are relative, so the folder works wherever it is uploaded.

Usage:
    .venv/Scripts/python export_stac_cogs.py --init 202611 --fetch-skill
"""
import argparse
import datetime as dt
import glob
import json
import os
import sys
from pathlib import Path

for _stale in ("PROJ_LIB", "PROJ_DATA", "GDAL_DATA"):
    if os.environ.get(_stale) and ".venv" not in os.environ[_stale]:
        os.environ.pop(_stale)

import numpy as np
import rasterio
from rasterio.crs import CRS

HERE = Path(__file__).resolve().parent
DATA = HERE / "data"
sys.path.insert(0, str(HERE.parent.parent / "app"))
from config.elnino import LEADS, lead_month, season_code  # noqa: E402
from stac_display import renders as display_renders  # noqa: E402

NODATA = -9999.0
PROB = dict(unit="fraction", range=[0, 1])

# (source key, band index 1-based, asset key, kind, title, description, extra)
# kind: "float" keeps float32 + NODATA; "class" writes uint8/int8 with no nodata.
LAYERS = [
    ("rain", 1, "rain_p_below", "float", "Rainfall: probability of dry season",
     "Fraction of the 51 members with season rainfall in the model's driest third (1993-2016 hindcast).", PROB),
    ("rain", 2, "rain_p_normal", "float", "Rainfall: probability of normal season",
     "Fraction of members in the middle third.", PROB),
    ("rain", 3, "rain_p_above", "float", "Rainfall: probability of wet season",
     "Fraction of members in the wettest third.", PROB),
    ("rain", 4, "rain_cat", "class", "Rainfall: dominant tercile at 50%",
     "Convenience class at a fixed 50% threshold, dry_mask not applied. For counts, threshold p_below/p_above instead.",
     dict(classes={0: "no clear signal", 1: "dry", 3: "wet"})),
    ("rain", 5, "rain_fc_mean_mm", "float", "Rainfall: forecast ensemble mean",
     "Season rainfall total, ensemble mean.", dict(unit="mm")),
    ("rain", 6, "rain_clim_mean_mm", "float", "Rainfall: model climatology",
     "Season rainfall total, 1993-2016 hindcast mean.", dict(unit="mm")),
    ("rain", 7, "rain_anom_mm", "float", "Rainfall: forecast anomaly",
     "Ensemble mean minus model climatology (season total). Negative = drier.", dict(unit="mm")),
    ("rain", 8, "rain_dry_mask", "class", "Rainfall: usable-tercile mask",
     "1 = usable; 0 = climatology under 50 mm per season, where terciles are noise. Applies to rain_* and compound_*.",
     dict(classes={0: "too dry to interpret", 1: "usable"})),
    ("temp", 1, "temp_p_below", "float", "Temperature: probability of cool season",
     "Fraction of members with season mean 2 m temperature in the model's coolest third.", PROB),
    ("temp", 2, "temp_p_normal", "float", "Temperature: probability of normal season",
     "Fraction of members in the middle third.", PROB),
    ("temp", 3, "temp_p_above", "float", "Temperature: probability of hot season",
     "Fraction of members in the hottest third. Near-certain over much of the tropics.", PROB),
    ("temp", 4, "temp_cat", "class", "Temperature: dominant tercile at 50%",
     "Convenience class at a fixed 50% threshold.",
     dict(classes={0: "no clear signal", 1: "cool", 3: "hot"})),
    ("temp", 5, "temp_fc_mean_c", "float", "Temperature: forecast ensemble mean",
     "Season mean 2 m temperature, ensemble mean.", dict(unit="degC")),
    ("temp", 6, "temp_clim_mean_c", "float", "Temperature: model climatology",
     "Season mean 2 m temperature, 1993-2016 hindcast mean.", dict(unit="degC")),
    ("temp", 7, "temp_anom_c", "float", "Temperature: forecast anomaly",
     "Ensemble mean minus model climatology.", dict(unit="degC")),
    ("compound", 1, "compound_p_hotdry", "float", "Compound: probability hot and dry",
     "Fraction of members that are both in the hottest and driest third (member-wise, not p_dry x p_hot). Chance level 1/9.", PROB),
    ("compound", 2, "compound_p_coolwet", "float", "Compound: probability cool and wet",
     "As compound_p_hotdry, coolest and wettest third.", PROB),
    ("compound", 3, "compound_p_hotwet", "float", "Compound: probability hot and wet",
     "As compound_p_hotdry, hottest and wettest third.", PROB),
    ("compound", 4, "compound_p_cooldry", "float", "Compound: probability cool and dry",
     "As compound_p_hotdry, coolest and driest third.", PROB),
    ("compound", 5, "compound_cat", "class", "Compound: dominant class at 25%",
     "Convenience class: the single most likely compound class if it reaches 25%; ties = 0.",
     dict(classes={0: "no clear signal", 1: "hot-dry", 2: "cool-wet", 3: "hot-wet", 4: "cool-dry"})),
    ("compound", 6, "compound_p_dry_marginal", "float", "Compound: probability dry (marginal)",
     "Fraction of members in the driest third, from the member-aligned set used for the compound bands.", PROB),
    ("compound", 7, "compound_p_hot_marginal", "float", "Compound: probability hot (marginal)",
     "Fraction of members in the hottest third, member-aligned.", PROB),
    ("compound", 8, "compound_dependence_ratio", "float", "Compound: dependence ratio",
     "p_hotdry / (p_dry x p_hot). Above 1 = hot and dry co-occur more than independence predicts. Nodata where p_dry x p_hot = 0.",
     dict(unit="ratio")),
    ("enso", 1, "enso_mask", "class", "El Nino teleconnection mask",
     "Where El Nino has historically shifted this season's rainfall (Lenssen et al. 2020 via IRI; significant at 90%, probability >= 50%). Reported alongside the forecast, never applied to it.",
     dict(classes={-1: "historically drier", 0: "no significant signal", 1: "historically wetter"})),
    ("anomaly", 1, "enso_rain_anomaly_70pct", "float", "El Nino-consistent rainfall anomaly",
     "rain_anom_mm where >= 70% of members agree on dry or wet, dry_mask = 1, and enso_mask agrees in sign; nodata elsewhere.",
     dict(unit="mm")),
    ("skill", 1, "rain_skill_r", "float", "Rainfall skill: correlation",
     "Pearson r between hindcast ensemble-mean season rainfall and CHIRPS, 1993-2016. Land 50N-50S. Usable at r >= 0.4.",
     dict(unit="r", range=[-1, 1])),
    ("skill", 2, "rain_skill_p", "float", "Rainfall skill: p-value",
     "p-value of rain_skill_r.", dict(unit="p", range=[0, 1])),
    ("skill_t2m", 1, "temp_skill_r", "float", "Temperature skill: correlation",
     "Pearson r vs ERA5-Land, 1993-2016, land only. Optimistically biased: ERA5-Land shares model lineage with SEAS5.",
     dict(unit="r", range=[-1, 1])),
    ("skill_t2m", 2, "temp_skill_p", "float", "Temperature skill: p-value",
     "p-value of temp_skill_r.", dict(unit="p", range=[0, 1])),
]


def sources(init, season):
    seas = DATA / f"seas5_{init}"
    anomaly = glob.glob(str(DATA / "output" / f"{season}_*" /
                            f"elnino_enso_rain_anomaly_{init}_{season}_70pct.tif"))
    skill = DATA / f"stac_skill_{init}"
    return {
        "rain": seas / f"terciles_{init}_window_L2_L4.tif",
        "temp": seas / f"terciles_t2m_{init}_window_L2_L4.tif",
        "compound": seas / f"compound_{init}_window_L2_L4.tif",
        "enso": DATA / "enso_mask" / f"enso_mask_{season}_sig90_p50.tif",
        "anomaly": Path(anomaly[0]) if anomaly else None,
        "skill": skill / f"skill_{init}_window_L2_L4.tif",
        "skill_t2m": skill / f"skill_t2m_{init}_window_L2_L4.tif",
    }


def fetch_skill(init, dest):
    """Download the stored 1-degree skill images with computePixels: a pixel read,
    not a batch export, so it still works when the project is in restricted mode."""
    import ee
    from rasterio.transform import from_origin
    ee.Initialize(project="unicef-ccri")
    dest.mkdir(parents=True, exist_ok=True)
    root = f"projects/unicef-ccri/assets/el_nino/{init}"
    for stem in ("skill", "skill_t2m"):
        asset = f"{root}/{stem}/{stem}_{init}_window_L2_L4"
        arr = ee.data.computePixels({
            "expression": ee.Image(asset).select(["skill_r", "skill_p"]).unmask(NODATA),
            "fileFormat": "NUMPY_NDARRAY",
            "grid": {"dimensions": {"width": 360, "height": 120},
                     "affineTransform": {"scaleX": 1, "shearX": 0, "translateX": -180,
                                         "shearY": 0, "scaleY": -1, "translateY": 60},
                     "crsCode": "EPSG:4326"}})
        out = dest / f"{stem}_{init}_window_L2_L4.tif"
        with rasterio.open(out, "w", driver="GTiff", width=360, height=120, count=2,
                           dtype="float32", crs=CRS.from_epsg(4326), nodata=NODATA,
                           transform=from_origin(-180, 60, 1, 1)) as w:
            for i, b in enumerate(("skill_r", "skill_p"), 1):
                w.write(arr[b].astype("float32"), i)
                w.set_band_description(i, b)
        print(f"  fetched {asset}")


def write_cog(src, band, out, kind, name):
    with rasterio.open(src) as r:
        a = r.read(band)
        profile = dict(driver="COG", width=r.width, height=r.height, count=1,
                       crs=CRS.from_epsg(4326), transform=r.transform,
                       compress="DEFLATE", blocksize=256, BIGTIFF="NO")
    if kind == "class":
        if (a == NODATA).any():
            sys.exit(f"{name}: class band has nodata cells; extend write_cog")
        dtype = "int8" if a.min() < 0 else "uint8"
        profile.update(dtype=dtype, nodata=None, overview_resampling="mode")
        a = a.astype(dtype)
    else:
        a = np.where(np.isnan(a), NODATA, a).astype("float32")
        profile.update(dtype="float32", nodata=NODATA, predictor=3,
                       overview_resampling="average")
    with rasterio.open(out, "w", **profile) as w:
        w.write(a, 1)
        w.set_band_description(1, name)
    valid = a[a != NODATA] if kind == "float" else a
    return dtype if kind == "class" else "float32", valid


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--init", required=True, help="issue, YYYYMM")
    ap.add_argument("--fetch-skill", action="store_true",
                    help="download the skill images from GEE first (pixel read, no export)")
    args = ap.parse_args()
    if args.fetch_skill:
        fetch_skill(args.init, DATA / f"stac_skill_{args.init}")

    init, season = args.init, season_code(args.init)
    (y0, m0), (y1, m1) = lead_month(init, LEADS[0]), lead_month(init, LEADS[-1])
    start = dt.datetime(y0, m0, 1, tzinfo=dt.timezone.utc)
    end_month = dt.datetime(y1 + (m1 == 12), m1 % 12 + 1, 1, tzinfo=dt.timezone.utc)
    end = end_month - dt.timedelta(seconds=1)

    src = sources(init, season)
    out_dir = DATA / "output" / "stac" / f"{init}_{season}"
    out_dir.mkdir(parents=True, exist_ok=True)

    assets, render_map, skipped = {}, {}, set()
    for key, band, name, kind, title, desc, extra in LAYERS:
        path = src[key]
        if path is None or not Path(path).exists():
            skipped.add(key)
            continue
        out = out_dir / f"{name}.tif"
        dtype, valid = write_cog(path, band, out, kind, name)
        rb = {"data_type": dtype, "spatial_resolution": None}
        with rasterio.open(out) as r:
            rb["spatial_resolution"] = abs(r.res[0])
            if r.nodata is not None:
                rb["nodata"] = r.nodata
            proj = {"proj:code": "EPSG:4326", "proj:shape": [r.height, r.width],
                    "proj:bbox": [round(v, 6) for v in r.bounds],
                    "proj:transform": list(r.transform)[:6]}
        if extra.get("unit"):
            rb["unit"] = extra["unit"]
        if valid.size:
            rb["statistics"] = {"minimum": round(float(valid.min()), 4),
                                "maximum": round(float(valid.max()), 4)}
        asset = {"href": f"./{name}.tif",
                 "type": "image/tiff; application=geotiff; profile=cloud-optimized",
                 "title": title, "description": desc, "roles": ["data"],
                 "raster:bands": [rb], **proj}
        if "classes" in extra:
            asset["classification:classes"] = [
                {"value": v, "name": d.replace(" ", "_").replace("-", "_"), "description": d}
                for v, d in extra["classes"].items()]
        assets[name] = asset
        render_map.update(display_renders(name, title))
        print(f"  {name:<28} {dtype:<8} {os.path.getsize(out) / 1e3:7.1f} kB")

    item = {
        "type": "Feature",
        "stac_version": "1.1.0",
        "stac_extensions": [
            "https://stac-extensions.github.io/raster/v1.1.0/schema.json",
            "https://stac-extensions.github.io/classification/v2.0.0/schema.json",
            "https://stac-extensions.github.io/forecast/v0.2.0/schema.json",
            "https://stac-extensions.github.io/render/v2.0.0/schema.json",
            "https://stac-extensions.github.io/projection/v2.0.0/schema.json",
        ],
        "id": f"elnino_seas5_{init}_{season}",
        "bbox": [-180, -90, 180, 90],
        "geometry": {"type": "Polygon", "coordinates": [[
            [-180, -90], [180, -90], [180, 90], [-180, 90], [-180, -90]]]},
        "properties": {
            "title": f"El Nino seasonal outlook, {season} {y0}" + (f"-{str(y1)[2:]}" if y1 != y0 else ""),
            "description": (
                f"ECMWF SEAS5 (system 51) {season} season forecast issued {init[:4]}-{init[4:]}: "
                "tercile probabilities for rainfall and 2 m temperature, member-wise compound "
                "probabilities, El Nino teleconnection mask and the El Nino-consistent rainfall "
                "anomaly. Terciles are relative to the model's own 1993-2016 hindcast. Risk "
                "proxies, not impact forecasts. Prepared by UNICEF, Global Child Hazard Database."),
            "datetime": None,
            "start_datetime": start.isoformat().replace("+00:00", "Z"),
            "end_datetime": end.isoformat().replace("+00:00", "Z"),
            "forecast:reference_datetime": f"{init[:4]}-{init[4:]}-01T00:00:00Z",
            "forecast:horizon": f"P{LEADS[-1]}M",
            "forecast:duration": f"P{len(LEADS)}M",
            "seas5:init": init,
            "seas5:season": season,
            "seas5:ensemble_members": 51,
            "seas5:hindcast": "1993-2016",
            "providers": [
                {"name": "ECMWF / Copernicus Climate Change Service", "roles": ["producer"],
                 "url": "https://cds.climate.copernicus.eu/datasets/seasonal-monthly-single-levels"},
                {"name": "UNICEF Global Child Hazard Database", "roles": ["processor", "host"]},
            ],
            "renders": render_map,
        },
        "links": [],
        "assets": assets,
    }
    with open(out_dir / "item.json", "w", encoding="utf-8") as fh:
        json.dump(item, fh, indent=2)
    print(f"{len(assets)} COGs + item.json -> {out_dir}")
    if skipped:
        print(f"skipped (no local file): {', '.join(sorted(skipped))}")


if __name__ == "__main__":
    main()
