"""FastAPI app: the web page plus a small JSON API."""

from __future__ import annotations

import json
from pathlib import Path

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, Response

from .draw_parser import TIER_NAMES
from .excel_io import read_workbook, results_workbook, sample_workbook
from .scraper import DENOMINATIONS, DrawSiteError, find_draw, list_draws, load_draw

STATIC = Path(__file__).parent / "static"
MAX_UPLOAD = 10 * 1024 * 1024
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"

app = FastAPI(title="Prize Bond Checker")


@app.get("/", include_in_schema=False)
def index() -> FileResponse:
    return FileResponse(STATIC / "index.html")


@app.get("/api/denominations")
def denominations() -> list[dict]:
    return [{"value": v, "label": d["label"]} for v, d in DENOMINATIONS.items()]


@app.get("/api/draws/{denomination}")
def draws(denomination: int) -> list[dict]:
    if denomination not in DENOMINATIONS:
        raise HTTPException(404, "Unknown bond price")
    try:
        return [link.as_dict() for link in list_draws(denomination)]
    except DrawSiteError as exc:
        raise HTTPException(502, str(exc)) from exc


@app.get("/api/sample")
def sample() -> Response:
    return Response(
        sample_workbook(), media_type=XLSX,
        headers={"Content-Disposition": 'attachment; filename="prize-bonds-sample.xlsx"'},
    )


async def _read_upload(file: UploadFile) -> list:
    data = await file.read(MAX_UPLOAD + 1)
    if len(data) > MAX_UPLOAD:
        raise HTTPException(413, "File is too large (max 10 MB).")
    try:
        return read_workbook(data)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc


@app.post("/api/inspect")
async def inspect(file: UploadFile = File(...)) -> dict:
    """What is in the uploaded workbook: one entry per sheet."""
    sheets = await _read_upload(file)
    return {"sheets": [
        {
            "sheet": s.sheet,
            "denomination": s.denomination,
            "denomination_label": DENOMINATIONS[s.denomination]["label"] if s.denomination else None,
            "bond_count": len(s.bonds),
            "invalid": s.invalid[:20],
            "duplicates": s.duplicates,
        }
        for s in sheets
    ]}


def _check_sheet(sheet, draw_date: str | None) -> dict:
    out = {
        "sheet": sheet.sheet,
        "denomination": sheet.denomination,
        "bond_count": len(sheet.bonds),
        "invalid": sheet.invalid[:20],
        "winners": [],
        "total": 0,
        "error": None,
    }
    if sheet.denomination is None:
        out["error"] = ("Skipped: the sheet name does not say the bond price. "
                        "Rename the sheet to e.g. 'Rs 200'.")
        return out
    out["denomination_label"] = DENOMINATIONS[sheet.denomination]["label"]
    if not sheet.bonds:
        out["error"] = "Skipped: no bond numbers found in this sheet."
        return out
    try:
        link = find_draw(sheet.denomination, draw_date)
        draw = load_draw(link)
    except DrawSiteError as exc:
        out["error"] = str(exc)
        return out

    out.update(
        draw_date=link.draw_date.isoformat(),
        draw_date_label=link.draw_date.strftime("%d %B %Y"),
        draw_number=draw.draw_number,
        draw_url=link.url,
        prizes=[
            {"tier": t, "prize": TIER_NAMES[t], "amount": draw.amounts.get(t, 0),
             "count": draw.count(t), "note": draw.amount_source.get(t)}
            for t in (1, 2, 3)
        ],
    )
    for bond in sheet.bonds:
        if (hit := draw.prize_for(bond)) is not None:
            tier, amount = hit
            out["winners"].append({
                "bond": bond, "tier": tier, "prize": TIER_NAMES[tier], "amount": amount,
                "note": draw.amount_source.get(tier),
            })
    out["winners"].sort(key=lambda w: (w["tier"], w["bond"]))
    out["total"] = sum(w["amount"] for w in out["winners"])
    return out


@app.post("/api/check")
async def check(file: UploadFile = File(...), selections: str = Form("{}")) -> dict:
    """selections: JSON {sheet name: 'YYYY-MM-DD'}; missing = latest draw."""
    try:
        chosen = json.loads(selections or "{}")
        if not isinstance(chosen, dict):
            raise ValueError
    except ValueError as exc:
        raise HTTPException(400, "Bad draw selection") from exc
    sheets = await _read_upload(file)
    results = []
    for sheet in sheets:
        results.append(await run_in_threadpool(_check_sheet, sheet, chosen.get(sheet.sheet)))
    return {
        "sheets": results,
        "total_winners": sum(len(r["winners"]) for r in results),
        "total_amount": sum(r["total"] for r in results),
    }


@app.post("/api/export")
async def export(payload: dict) -> Response:
    return Response(
        results_workbook(payload), media_type=XLSX,
        headers={"Content-Disposition": 'attachment; filename="prize-bond-results.xlsx"'},
    )
