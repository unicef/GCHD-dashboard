#!/usr/bin/env python
"""
export_enso_anomaly_layer.py — one global layer of the season's rainfall
anomaly, kept only where the forecast signal agrees with El Nino's history.

A cell carries the seasonal rainfall anomaly (mm, forecast ensemble mean minus
the model's 1993-2016 climatology) when EITHER
    the dry signal holds at the threshold AND El Nino historically dries it, or
    the wet signal holds at the threshold AND El Nino historically wets it.
Everything else is nodata. Dry and wet never overlap, so the sign of the value
is the direction: negative = drier, positive = wetter. Rainfall only; no
temperature.

Same signal rule as core.elnino._signal_mask (p >= threshold, p > opposite
tercile, dry_mask). Written on the ENSO mask's 0.5 degree grid: each 1 degree
forecast value is repeated into its four cells, never interpolated.

Local files only, no Earth Engine. Writes a Cloud-Optimized GeoTIFF and a
README into the season's output folder.

    scripts/el_nino/.venv/Scripts/python scripts/el_nino/export_enso_anomaly_layer.py \
        --init 202611
"""
import argparse
import os
import sys
from pathlib import Path

for _stale in ("PROJ_LIB", "PROJ_DATA", "GDAL_DATA"):
    if os.environ.get(_stale) and ".venv" not in os.environ[_stale]:
        os.environ.pop(_stale)

import numpy as np
import rasterio

HERE = Path(__file__).resolve().parent
APP = HERE.parent.parent / "app"
sys.path.insert(0, str(APP))

from config.elnino import (            # noqa: E402
    parse_issue, window_suffix, season_code, lead_month, LEADS, HINDCAST,
    TERCILE_BANDS, SIGNAL_MAP, ENSO_MASK_DIR, PROB_DEFAULT, to_fraction,
)

DATA = HERE / "data"
NODATA = -9999.0


def season_folder(tag):
    y0, y1 = lead_month(tag, LEADS[0])[0], lead_month(tag, LEADS[-1])[0]
    years = str(y1) if y0 == y1 else f"{y0}-{str(y1)[2:]}"
    return f"{season_code(tag)}_{years}"


def build(terciles_path, mask_path, threshold):
    with rasterio.open(terciles_path) as t, rasterio.open(mask_path) as m:
        if t.bounds != m.bounds:
            sys.exit(f"ERROR: grids differ: {t.bounds} vs {m.bounds}")
        k = t.res[0] / m.res[0]
        if k != int(k) or t.res[0] / m.res[1] != k:
            sys.exit(f"ERROR: mask res {m.res} does not nest in {t.res}")
        k = int(k)
        bands = dict(zip(TERCILE_BANDS, t.read()))
        enso = m.read(1)
        profile = m.profile

    up = lambda a: np.repeat(np.repeat(a, k, 0), k, 1)
    usable = bands["dry_mask"] == 1
    keep = {}
    for name in ("dry", "wet"):
        cfg = SIGNAL_MAP[name]
        p, other = bands[cfg["band"]], bands[cfg["other"]]
        sig = up((p >= to_fraction(threshold)) & (p > other) & usable)
        keep[name] = sig & (enso == ENSO_MASK_DIR[name])
    out = np.where(keep["dry"] | keep["wet"], up(bands["anom_mm"]), NODATA)
    return out.astype("float32"), keep, profile


def write_cog(path, data, profile, tags):
    prof = {"driver": "COG", "dtype": "float32", "count": 1,
            "width": data.shape[1], "height": data.shape[0],
            "crs": rasterio.crs.CRS.from_epsg(4326),
            "transform": profile["transform"], "nodata": NODATA,
            "compress": "DEFLATE", "overview_resampling": "nearest"}
    with rasterio.open(path, "w", **prof) as dst:
        dst.write(data, 1)
        dst.set_band_description(1, "rainfall_anomaly_mm")
        dst.update_tags(**tags)


def write_readme(out_dir, fname, season, issue_label, threshold, stats):
    lines = [
        f"El Nino-consistent rainfall anomaly — {season}, SEAS5 issued {issue_label}",
        "",
        f"FILE  {fname}",
        "      Cloud-Optimized GeoTIFF, 1 band float32, EPSG:4326, 0.5 degree,",
        f"      nodata {NODATA:g}.",
        "",
        "WHAT A CELL MEANS",
        f"  The {season} seasonal rainfall anomaly in mm (SUM over the three months:",
        "  forecast ensemble mean minus the model's own "
        f"{HINDCAST} climatology),",
        "  shown only where both hold:",
        f"    - at least {threshold:g}% of the 51 ensemble members put the season in",
        "      the driest (or wettest) third, more than the opposite third, and",
        "      normal rainfall is not too low to interpret;",
        "    - El Nino has historically pushed this season's rainfall the SAME way",
        f"      here (ENSO mask {season}, significant at 90%, probability >= 50%).",
        "  Negative = drier than normal, positive = wetter. Nodata = no signal, or",
        "  a signal that El Nino history does not support.",
        "",
        "CELLS",
        f"  drier and El Nino-consistent  {stats['dry']:>6}",
        f"  wetter and El Nino-consistent {stats['wet']:>6}",
        f"  total                         {stats['total']:>6}",
        f"  anomaly min {stats['min']:+.1f} mm, max {stats['max']:+.1f} mm",
        "",
        "LIMITATIONS",
        "  - The forecast is 1 degree (~111 km). The 0.5 degree grid is the ENSO",
        "    mask's; forecast values are repeated, not interpolated.",
        "  - A risk proxy, not a forecast of drought, flooding or impact.",
        "  - Consistent with El Nino is not caused by El Nino: the forecast is the",
        "    model's response to all initial conditions.",
        "  - Rainfall only. Temperature is not considered.",
        "",
        "Source: ECMWF SEAS5 system 51 via Copernicus CDS; ENSO mask after",
        "Lenssen et al. (2020) via IRI. Prepared by UNICEF, Global Child Hazard",
        "Database team.",
        "",
    ]
    (out_dir / "README_enso_rain_anomaly.txt").write_text(
        "\n".join(lines), encoding="utf-8")


def main():
    ap = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--init", required=True, metavar="YYYYMM")
    ap.add_argument("--threshold", type=float, default=PROB_DEFAULT,
                    help=f"signal probability, %% (default {PROB_DEFAULT})")
    ap.add_argument("--out", default=None,
                    help="output folder (default data/output/<SEASON>_<years>)")
    args = ap.parse_args()

    tag, issue_label, _ = parse_issue(args.init)
    season = season_code(tag)
    terciles = DATA / f"seas5_{tag}" / f"terciles_{tag}_{window_suffix()}.tif"
    mask = DATA / "enso_mask" / f"enso_mask_{season}_sig90_p50.tif"
    for f in (terciles, mask):
        if not f.exists():
            sys.exit(f"ERROR: missing {f}")

    data, keep, profile = build(terciles, mask, args.threshold)
    valid = data[data != NODATA]
    if not valid.size:
        sys.exit("ERROR: no El Nino-consistent signal cells; nothing written.")
    stats = {"dry": int(keep["dry"].sum()), "wet": int(keep["wet"].sum()),
             "total": int(valid.size),
             "min": float(valid.min()), "max": float(valid.max())}

    out_dir = Path(args.out) if args.out else DATA / "output" / season_folder(tag)
    out_dir.mkdir(parents=True, exist_ok=True)
    fname = f"elnino_enso_rain_anomaly_{tag}_{season}_{args.threshold:g}pct.tif"
    write_cog(out_dir / fname, data, profile, {
        "init": tag, "season": season, "threshold_pct": f"{args.threshold:g}",
        "units": "mm", "aggregation": "SUM over the season",
        "enso_mask": mask.name, "source_terciles": terciles.name,
        "sign": "negative = drier, positive = wetter"})
    write_readme(out_dir, fname, season, issue_label, args.threshold, stats)

    print(f"{season} {tag} at {args.threshold:g}% -> {out_dir / fname}")
    print(f"  dry-consistent {stats['dry']}, wet-consistent {stats['wet']}, "
          f"total {stats['total']}")
    print(f"  anomaly {stats['min']:+.1f} .. {stats['max']:+.1f} mm, "
          f"mean {float(valid.mean()):+.1f}")


if __name__ == "__main__":
    main()
