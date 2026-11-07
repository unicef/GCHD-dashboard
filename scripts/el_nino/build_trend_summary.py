#!/usr/bin/env python
"""
build_trend_summary.py — one workbook tracking exposure across forecast issues.

Reads every *_regions.xlsx written by export_reliability_table.py under the
output folder (one subfolder per season) and rebuilds the trend workbook from
scratch, so re-running it after each monthly export keeps it current. No Earth
Engine: it only reads the regional workbooks.

Sheets:
  Global      one row per issue/period: all children, then per signal the
              children under it and the ENSO-area subset, with shares
  By region   the same figures for every region row, long format for filtering
  Notes       how to read the trend, and what is not comparable

Usage (from the repo root):
    .venv/Scripts/python scripts/el_nino/build_trend_summary.py
    .venv/Scripts/python scripts/el_nino/build_trend_summary.py --root <dir> --out <file>.xlsx
"""
import argparse
import datetime as dt
import re
import sys
from pathlib import Path

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

HERE = Path(__file__).resolve().parent
DEFAULT_ROOT = HERE / "data" / "output"
DEFAULT_OUT = DEFAULT_ROOT / "elnino_trend_summary.xlsx"

NAME_RE = re.compile(r"_(\d{6})_(window_L\d_L\d|L\d_[A-Za-z]{3})_(\d+)pct_regions\.xlsx$")
GLOBAL = "Global"
TOTAL_ROWS = ("All UNICEF regions", "Outside UNICEF regions", GLOBAL)


def read_regions(path):
    """{period, issue, rows: {region: {...}}, signals: [label]} from one file."""
    wb = load_workbook(path, read_only=True)
    notes = {r[0]: r[1] for r in wb["Notes"].iter_rows(values_only=True)
             if r and r[0]}
    data = list(wb["Regions"].iter_rows(values_only=True))
    top, sub = data[2], data[3]

    blocks, current = [], None
    for c, label in enumerate(top):
        if c < 5:
            continue
        if label:
            current = {"label": label, "cols": {}}
            blocks.append(current)
        if current is not None and sub[c]:
            current["cols"][sub[c]] = c

    rows = {}
    for d in data[4:]:
        if not d or not d[0]:
            continue
        row = {"countries": d[1], "total": d[2] or 0, "signals": {}}
        for b in blocks:
            col = b["cols"]
            row["signals"][b["label"]] = {
                "children": d[col["Children"]] or 0,
                "enso": d[col["Children (ENSO area)"]] or 0,
                "threshold": d[col["Threshold %"]],
            }
        rows[d[0]] = row
    return {"period": notes.get("Period", ""),
            "issue": (notes.get("Forecast", "").split("initialised ")[-1]
                      if "initialised" in notes.get("Forecast", "") else ""),
            "rows": rows, "signals": [b["label"] for b in blocks]}


def collect(root):
    found = []
    for path in sorted(root.glob("*/*_regions.xlsx")):
        if path.name.startswith("~$"):      # Excel lock file of an open workbook
            continue
        m = NAME_RE.search(path.name)
        if not m:
            print(f"  skipped (name not recognised): {path}")
            continue
        init, period, thr = m.groups()
        rec = read_regions(path)
        rec.update(init=init, period_code=period, threshold=int(thr),
                   folder=path.parent.name, file=path.name)
        found.append(rec)
    found.sort(key=lambda r: (r["init"], r["period_code"] != "window_L2_L4",
                              r["period_code"], r["threshold"]))
    keys = [(r["init"], r["period_code"], r["threshold"]) for r in found]
    dupes = {k for k in keys if keys.count(k) > 1}
    if dupes:
        sys.exit(f"ERROR: the same issue/period/threshold appears in more "
                 f"than one folder: {sorted(dupes)}")
    return found


def pct(part, whole):
    return round(100 * part / whole, 1) if whole else None


def write(found, out):
    signals = found[0]["signals"]
    for r in found[1:]:
        if r["signals"] != signals:
            sys.exit(f"ERROR: {r['file']} has different signals: "
                     f"{r['signals']}")

    wb = Workbook()
    bold = Font(bold=True)
    per_sig = ["Children", "% of children", "Children (ENSO area)",
               "% attributable", "Threshold %"]

    def header(ws, lead):
        top = list(lead) + [""] * (len(signals) * len(per_sig))
        sub = [""] * len(lead)
        for i, s in enumerate(signals):
            top[len(lead) + i * len(per_sig)] = s
            sub += per_sig
        ws.append(top)
        ws.append(sub)
        for c in range(1, len(top) + 1):
            ws.cell(1, c).font = bold
            ws.cell(2, c).font = bold
            ws.cell(2, c).alignment = Alignment(
                horizontal="center", wrap_text=True, vertical="bottom")
        for i in range(len(signals)):
            c = len(lead) + 1 + i * len(per_sig)
            ws.merge_cells(start_row=1, start_column=c,
                           end_row=1, end_column=c + len(per_sig) - 1)
            ws.cell(1, c).alignment = Alignment(horizontal="center")
        ws.row_dimensions[2].height = 30
        return len(top)

    def values(row):
        out = []
        for s in signals:
            v = row["signals"][s]
            out += [v["children"], pct(v["children"], row["total"]),
                    v["enso"], pct(v["enso"], v["children"]), v["threshold"]]
        return out

    def formats(ws, ncols, first_row):
        for c in range(1, ncols + 1):
            head = ws.cell(2, c).value or ws.cell(1, c).value or ""
            for cell in ws[get_column_letter(c)][first_row - 1:]:
                if head.startswith("%"):
                    cell.number_format = '0.0"%"'
                elif head.startswith("Threshold"):
                    cell.number_format = '0"%"'
                elif head.startswith("Children") or head in (
                        "All children", "Countries"):
                    cell.number_format = "#,##0"

    ws = wb.active
    ws.title = "Global"
    lead = ["Season", "Forecast issued", "Period", "Folder", "All children"]
    n = header(ws, lead)
    for r in found:
        g = r["rows"][GLOBAL]
        ws.append([r["period"], r["issue"], r["period_code"], r["folder"],
                   g["total"]] + values(g))
    formats(ws, n, 3)
    for letter, w in (("A", 30), ("B", 16), ("C", 14), ("D", 14), ("E", 15)):
        ws.column_dimensions[letter].width = w
    for c in range(len(lead) + 1, n + 1):
        ws.column_dimensions[get_column_letter(c)].width = 13
    ws.freeze_panes = ws.cell(3, len(lead) + 1).coordinate

    ws = wb.create_sheet("By region")
    lead = ["Season", "Forecast issued", "Period", "UNICEF region",
            "Countries", "All children"]
    n = header(ws, lead)
    shade = PatternFill("solid", fgColor="EDEDED")
    for r in found:
        for region, row in r["rows"].items():
            ws.append([r["period"], r["issue"], r["period_code"], region,
                       row["countries"], row["total"]] + values(row))
            if region in TOTAL_ROWS:
                for c in range(1, n + 1):
                    ws.cell(ws.max_row, c).font = bold
                    ws.cell(ws.max_row, c).fill = shade
    formats(ws, n, 3)
    for letter, w in (("A", 30), ("B", 16), ("C", 14), ("D", 34), ("E", 10),
                      ("F", 15)):
        ws.column_dimensions[letter].width = w
    for c in range(len(lead) + 1, n + 1):
        ws.column_dimensions[get_column_letter(c)].width = 13
    ws.freeze_panes = ws.cell(3, len(lead) + 1).coordinate
    ws.auto_filter.ref = f"A2:{get_column_letter(n)}{ws.max_row}"

    notes = wb.create_sheet("Notes")
    for line in [
        ["El Niño seasonal outlook — exposure trend across forecast issues"],
        [],
        ["Source", "The *_regions.xlsx workbooks written by "
                   "export_reliability_table.py, one folder per season:"],
        *[["", f"{r['folder']}/{r['file']}"] for r in found],
        [],
        ["Children", "Children under 18 where the signal holds at the "
                     "threshold shown, arid cells excluded."],
        ["Children (ENSO area)", "The subset where El Niño historically "
                                 "shifts rainfall in the same direction."],
        ["% attributable", "Children (ENSO area) as a share of Children."],
        [],
        ["READING THE TREND"],
        ["", "Each row is a different forecast issue for a DIFFERENT season "
             "(Sep issue -> OND, Oct -> NDJ, Nov -> DJF)."],
        ["", "A change between rows mixes a change in the forecast with a "
             "change in the season itself, so"],
        ["", "it is not a revision of one forecast. Compare like with like: "
             "same threshold, and rainfall"],
        ["", "signals against rainfall signals — combined signals use a "
             "lower threshold (1/9 baseline vs 1/3)."],
        ["", "Population is the same WorldPop 2025 grid in every row, so "
             "'All children' does not change."],
        [],
        ["Generated", dt.datetime.utcnow().isoformat(timespec="seconds")
         + "Z"],
    ]:
        notes.append(line)
    notes.column_dimensions["A"].width = 22
    notes.column_dimensions["B"].width = 100
    notes["A1"].font = Font(bold=True, size=13)
    for row in notes.iter_rows(min_row=2):
        if isinstance(row[0].value, str) and row[0].value.isupper():
            row[0].font = bold
    wb.save(out)


def main():
    ap = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--root", default=str(DEFAULT_ROOT),
                    help="folder holding one subfolder per season")
    ap.add_argument("--out", default=None,
                    help="output .xlsx (default <root>/elnino_trend_summary.xlsx)")
    args = ap.parse_args()
    root = Path(args.root)
    out = Path(args.out) if args.out else root / DEFAULT_OUT.name

    found = collect(root)
    if not found:
        sys.exit(f"ERROR: no *_regions.xlsx found under {root}/*/")
    write(found, out)
    for r in found:
        print(f"  {r['init']}  {r['period']:32s} {r['folder']}")
    print(f"Wrote {out}  ({len(found)} season(s))")


if __name__ == "__main__":
    main()
