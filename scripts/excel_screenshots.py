"""Render workbook sheets to PNG using Excel itself (Windows + Excel only).

Used to produce the README screenshots:
    python scripts/excel_screenshots.py output/WEN_valuation.xlsx docs/
"""

import sys
import time
from pathlib import Path

import win32com.client as win32

SHOTS = {  # sheet -> range to capture
    "Summary": "A1:B30",
    "Comps": "A1:N24",
    "DCF": "A1:L66",
    "Sensitivity": "A1:G27",
}


def main(xlsx: str, out_dir: str) -> None:
    out = Path(out_dir).resolve()
    out.mkdir(parents=True, exist_ok=True)
    stem = Path(xlsx).stem.split("_")[0].lower()
    xl = win32.DispatchEx("Excel.Application")
    xl.Visible = False
    xl.DisplayAlerts = False
    try:
        wb = xl.Workbooks.Open(str(Path(xlsx).resolve()))
        xl.CalculateFull()
        for sheet, rng in SHOTS.items():
            ws = wb.Worksheets(sheet)
            ws.Activate()
            r = ws.Range(rng)
            # Trim to the used area so images have no big empty margins
            r.CopyPicture(Appearance=1, Format=2)  # xlScreen, xlBitmap
            holder = ws.ChartObjects().Add(0, 0, r.Width, r.Height)
            holder.Activate()
            time.sleep(0.3)
            holder.Chart.Paste()
            holder.Chart.Export(str(out / f"{stem}_{sheet.lower()}.png"))
            holder.Delete()
        ff = wb.Worksheets("Football Field")
        ff.ChartObjects(1).Chart.Export(str(out / f"{stem}_football_field.png"))
        wb.Close(False)
    finally:
        xl.Quit()
    print(f"Saved screenshots to {out}")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else "docs")
