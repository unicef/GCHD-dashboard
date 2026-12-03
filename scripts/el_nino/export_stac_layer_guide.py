#!/usr/bin/env python
"""
export_stac_layer_guide.py — Excel guide to one issue's STAC layers: what each
file is and how to display it, with colour ramps and class swatches.

Reads data/output/stac/<init>_<SEASON>/item.json (built by export_stac_cogs.py)
and stac_display.py. Writes the workbook next to that folder, not inside it,
so it is not uploaded with the COGs.

Needs openpyxl, so run it with the app venv:
    .venv/Scripts/python scripts/el_nino/export_stac_layer_guide.py --init 202611
"""
import argparse
import glob
import json
import os
import sys
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from stac_display import DISPLAY, GROUPS, SKILL_CLASSES  # noqa: E402

FONT = "Arial"
THIN = Side(style="thin", color="BFBFBF")
BOX = Border(left=THIN, right=THIN, top=THIN, bottom=THIN)
WRAP = Alignment(wrap_text=True, vertical="top")
CENTER = Alignment(horizontal="center", vertical="center", wrap_text=True)
PRIORITY = {"Main": ("C6EFCE", "006100"), "Supporting": ("DDEBF7", "1F4E79"),
            "Analysis": ("EDEDED", "595959")}
HEADER_FILL = PatternFill("solid", fgColor="203864")


def fill(hex_):
    return PatternFill("solid", fgColor=hex_.lstrip("#").upper())


def tint(hex_, k=0.88):
    h = hex_.lstrip("#")
    rgb = [int(h[i:i + 2], 16) for i in (0, 2, 4)]
    return "".join(f"{round(c + (255 - c) * k):02X}" for c in rgb)


def text_on(hex_):
    h = hex_.lstrip("#")
    r, g, b = (int(h[i:i + 2], 16) for i in (0, 2, 4))
    return "000000" if 0.299 * r + 0.587 * g + 0.114 * b > 150 else "FFFFFF"


def font(**kw):
    return Font(name=FONT, **kw)


def header(ws, row, cols):
    for c, (title, width) in enumerate(cols, 1):
        cell = ws.cell(row, c, title)
        cell.font = font(bold=True, color="FFFFFF")
        cell.fill = HEADER_FILL
        cell.alignment = CENTER
        cell.border = BOX
        ws.column_dimensions[cell.column_letter].width = width
    ws.row_dimensions[row].height = 32


def swatch(cell, hex_or_none, label=""):
    cell.border = BOX
    cell.alignment = CENTER
    if hex_or_none is None:
        cell.value = label or "none"
        cell.fill = PatternFill("lightGrid", fgColor="D9D9D9", bgColor="FFFFFF")
        cell.font = font(size=8, italic=True, color="7F7F7F")
    else:
        cell.value = label
        cell.fill = fill(hex_or_none)
        cell.font = font(size=8, bold=bool(label), color=text_on(hex_or_none))


def extent(bbox):
    w, s, e, n = bbox
    lat = lambda v: f"{abs(v):g}°{'N' if v >= 0 else 'S'}"
    lon = "global" if (w, e) == (-180, 180) else f"{w:g} to {e:g}"
    return f"{lon}, {lat(n)}–{lat(s)}"


def build(item, out):
    props, assets = item["properties"], item["assets"]
    order = list(DISPLAY)
    names = [n for n in order if n in assets]
    wb = Workbook()

    # ---- Read me -----------------------------------------------------------
    ws = wb.active
    ws.title = "Read me"
    ws.sheet_view.showGridLines = False
    ws.column_dimensions["A"].width = 26
    ws.column_dimensions["B"].width = 100
    ws["A1"] = props["title"]
    ws["A1"].font = font(bold=True, size=16, color="203864")
    rows = [
        ("STAC Item", item["id"]),
        ("Season", f"{props['start_datetime'][:10]} to {props['end_datetime'][:10]}"),
        ("Forecast issued", props["forecast:reference_datetime"][:10]),
        ("Source", "ECMWF SEAS5 (system 51), 51 members, via Copernicus Climate Change Service; "
                   "terciles relative to the model's own 1993-2016 hindcast."),
        ("Files", f"{len(names)} single-band Cloud-Optimized GeoTIFFs plus item.json, all in one "
                  "folder. Asset links are relative, so upload the folder as is."),
        ("Display settings", "item.json carries a STAC 'renders' entry per layer (TiTiler colormap, "
                             "value range, expression), so STAC browsers and TiTiler pick up the same "
                             "colours as the GCHD dashboard. The 'Layers' sheet shows them."),
        ("Read it as", "Risk indicators, not forecasts of drought, flooding or impacts. 'Wet' means the "
                       "season falls in the wettest third of the model's own climate. Forecast grid is "
                       "1° (~111 km)."),
        ("Chance levels", "Single-variable probabilities: 1/3 (0.33). Compound probabilities: 1/9 (0.11). "
                          "Below these there is no signal."),
        ("Prepared by", "UNICEF, Global Child Hazard Database"),
    ]
    r = 3
    for k, v in rows:
        ws.cell(r, 1, k).font = font(bold=True)
        c = ws.cell(r, 2, v)
        c.font = font()
        c.alignment = WRAP
        ws.row_dimensions[r].height = 30 if len(v) > 100 else 16
        r += 1

    r += 1
    ws.cell(r, 1, "Colour key").font = font(bold=True, size=12, color="203864")
    r += 1
    ws.cell(r, 1, "Groups").font = font(bold=True)
    for key, (label, hex_) in GROUPS.items():
        c = ws.cell(r, 2, label)
        c.fill = fill(hex_)
        c.font = font(bold=True, color="FFFFFF")
        r += 1
    ws.cell(r, 1, "Priority").font = font(bold=True)
    for p, desc in [("Main", "show by default"),
                    ("Supporting", "available in the layer list"),
                    ("Analysis", "for download and analysis, rarely displayed")]:
        bg, fg = PRIORITY[p]
        c = ws.cell(r, 2, f"{p} — {desc}")
        c.fill = fill(bg)
        c.font = font(bold=True, color=fg)
        r += 1
    ws.cell(r, 1, "Hatched cell").font = font(bold=True)
    swatch(ws.cell(r, 2), None, "transparent (no colour drawn)")
    ws.cell(r, 2).alignment = Alignment(horizontal="left")

    # ---- Layers ------------------------------------------------------------
    ws = wb.create_sheet("Layers")
    cols = [("#", 4), ("Group", 16), ("Priority", 11), ("File", 30), ("Title", 32),
            ("Description", 60), ("Units", 9), ("Data type", 9), ("Nodata", 8),
            ("Grid", 7), ("Extent", 20), ("Min", 9), ("Max", 9),
            ("TiTiler colormap", 13), ("Display range", 12)]
    ramp_start = len(cols) + 1
    cols += [("", 7)] * 5 + [("Display tip", 60)]
    header(ws, 1, cols)
    ws.merge_cells(start_row=1, start_column=ramp_start, end_row=1, end_column=ramp_start + 4)
    ws.cell(1, ramp_start, "Colours (low → high, or class values)")

    for i, name in enumerate(names, 1):
        a, d = assets[name], DISPLAY[name]
        rb = a["raster:bands"][0]
        stats = rb.get("statistics", {})
        glabel, ghex = GROUPS[d["group"]]
        row = i + 1
        vals = [i, glabel, d["priority"], f"{name}.tif", a["title"], a["description"],
                rb.get("unit", "class"), rb["data_type"], rb.get("nodata", "none"),
                f"{rb['spatial_resolution']:g}°", extent(a["proj:bbox"]),
                stats.get("minimum"), stats.get("maximum"),
                d.get("cmap", "custom classes"),
                (f"{d['rescale'][0]:g} to {d['rescale'][1]:g}" if "rescale" in d else "classes")]
        bg = tint("#" + ghex)
        for c, v in enumerate(vals, 1):
            cell = ws.cell(row, c, v)
            cell.font = font(size=9)
            cell.alignment = WRAP
            cell.border = BOX
            cell.fill = fill(bg)
        g = ws.cell(row, 2)
        g.fill, g.font = fill(ghex), font(size=9, bold=True, color="FFFFFF")
        pb, pf = PRIORITY[d["priority"]]
        p = ws.cell(row, 3)
        p.fill, p.font, p.alignment = fill(pb), font(size=9, bold=True, color=pf), CENTER
        ws.cell(row, 4).font = font(size=9, bold=True)
        for c in (12, 13):
            ws.cell(row, c).number_format = "0.###"

        if "colors" in d:
            items = list(d["colors"].items())[:5]
            for k in range(5):
                cell = ws.cell(row, ramp_start + k)
                if k < len(items):
                    swatch(cell, items[k][1], str(items[k][0]))
                else:
                    cell.fill, cell.border = fill(bg), BOX
        else:
            for k, hex_ in enumerate(d["palette"][:5]):
                swatch(ws.cell(row, ramp_start + k), hex_)
            ws.cell(row, ramp_start).value = f"{d['rescale'][0]:g}"
            ws.cell(row, ramp_start + 4).value = f"{d['rescale'][1]:g}"
            for k in (0, 4):
                c = ws.cell(row, ramp_start + k)
                c.font = font(size=8, bold=True, color=text_on(d["palette"][k]))
        tip = ws.cell(row, ramp_start + 5, d["tip"])
        tip.font, tip.alignment, tip.border, tip.fill = font(size=9), WRAP, BOX, fill(bg)
        ws.row_dimensions[row].height = 48
    ws.freeze_panes = "E2"
    ws.auto_filter.ref = f"A1:{ws.cell(len(names) + 1, len(cols)).coordinate}"

    # ---- Classes -----------------------------------------------------------
    ws = wb.create_sheet("Classes")
    header(ws, 1, [("File", 30), ("Value", 8), ("Colour", 12), ("Hex", 10),
                   ("Name", 26), ("Meaning", 50)])
    r = 2
    for name in names:
        d = DISPLAY[name]
        if "colors" in d:
            labels = {c["value"]: c for c in assets[name].get("classification:classes", [])}
            for v, hex_ in d["colors"].items():
                lab = labels.get(v, {})
                meaning = lab.get("description", "")
                if name == "rain_dry_mask":
                    meaning = {0: "too dry to interpret", 1: "usable"}[v]
                vals = [f"{name}.tif", v, None, hex_ or "transparent",
                        lab.get("name", ""), meaning]
                for c, val in enumerate(vals, 1):
                    cell = ws.cell(r, c, val)
                    cell.font, cell.border, cell.alignment = font(size=9), BOX, WRAP
                swatch(ws.cell(r, 3), hex_, "")
                r += 1
        if d.get("skill_classes"):
            for k, (lo, hi, hex_, label) in enumerate(SKILL_CLASSES):
                vals = [f"{name}.tif (classified render)", k, None, hex_,
                        label.split(" (")[0].lower(), label]
                for c, val in enumerate(vals, 1):
                    cell = ws.cell(r, c, val)
                    cell.font, cell.border, cell.alignment = font(size=9), BOX, WRAP
                swatch(ws.cell(r, 3), hex_, "")
                r += 1
    ws.freeze_panes = "A2"

    # ---- Renders -----------------------------------------------------------
    ws = wb.create_sheet("Renders (technical)")
    header(ws, 1, [("Render key", 30), ("Asset", 28), ("colormap_name", 15),
                   ("rescale", 14), ("expression", 34), ("colormap (value: RGBA)", 60),
                   ("resampling", 11)])
    for r, (key, rd) in enumerate(props["renders"].items(), 2):
        cmap = rd.get("colormap")
        vals = [key, ", ".join(rd["assets"]), rd.get("colormap_name", ""),
                json.dumps(rd["rescale"][0]) if "rescale" in rd else "",
                rd.get("expression", ""),
                "; ".join(f"{k}: {v}" for k, v in cmap.items()) if cmap else "",
                rd.get("resampling", "")]
        for c, val in enumerate(vals, 1):
            cell = ws.cell(r, c, val)
            cell.font, cell.border, cell.alignment = font(size=9), BOX, WRAP
    note_row = len(props["renders"]) + 3
    ws.cell(note_row, 1, "These are the STAC render-extension entries in item.json "
            "(properties.renders). Pass them to TiTiler as query parameters, e.g. "
            "/cog/tiles/...?url=<asset href>&colormap_name=brbg&rescale=-200,200").font = font(size=9, italic=True)
    ws.freeze_panes = "A2"

    wb.save(out)


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--init", required=True)
    args = ap.parse_args()
    stac = HERE / "data" / "output" / "stac"
    folders = glob.glob(str(stac / f"{args.init}_*"))
    folders = [f for f in folders if os.path.isdir(f)]
    if len(folders) != 1:
        sys.exit(f"expected one {args.init}_<SEASON> folder in {stac}, found {folders}")
    folder = Path(folders[0])
    with open(folder / "item.json", encoding="utf-8") as fh:
        item = json.load(fh)
    out = stac / f"elnino_stac_layer_guide_{folder.name}.xlsx"
    build(item, out)
    print(f"wrote {out}")


if __name__ == "__main__":
    main()
