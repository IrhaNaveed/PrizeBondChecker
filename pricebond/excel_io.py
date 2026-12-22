"""Read the user's workbook and build the sample / results workbooks."""

from __future__ import annotations

import io
import re
from dataclasses import dataclass, field

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from .draw_parser import normalize_bond
from .scraper import DENOMINATIONS

HEADER_FILL = PatternFill("solid", fgColor="1F6F50")
HEADER_FONT = Font(bold=True, color="FFFFFF")


@dataclass
class SheetBonds:
    sheet: str
    denomination: int | None
    bonds: list[str] = field(default_factory=list)  # unique, in sheet order
    invalid: list[str] = field(default_factory=list)  # cells we could not read
    duplicates: int = 0


def denomination_from_name(name: str) -> int | None:
    """'200', 'Rs 200', 'Rs.1,500', 'Premium 25000' -> denomination."""
    for number in re.findall(r"\d+", name.replace(",", "")):
        value = int(number)
        if value in DENOMINATIONS:
            return value
    return None


def _bond_column(ws) -> tuple[int | None, int]:
    """(column index, first data row) of a 'Bond Number' header, if any."""
    for row in ws.iter_rows(min_row=1, max_row=5):
        for cell in row:
            if isinstance(cell.value, str) and "bond" in cell.value.lower():
                return cell.column, cell.row + 1
    return None, 1


def read_workbook(data: bytes) -> list[SheetBonds]:
    try:
        wb = load_workbook(io.BytesIO(data), read_only=False, data_only=True)
    except Exception as exc:
        raise ValueError(
            "Could not open this file. Please upload an Excel .xlsx file "
            "(in Excel: File → Save As → Excel Workbook)."
        ) from exc

    sheets = []
    for ws in wb.worksheets:
        info = SheetBonds(sheet=ws.title, denomination=denomination_from_name(ws.title))
        column, first_row = _bond_column(ws)
        seen: set[str] = set()
        if column is not None:
            cells = (row[0] for row in ws.iter_rows(min_row=first_row, min_col=column, max_col=column))
        else:
            cells = (cell for row in ws.iter_rows() for cell in row)
        for cell in cells:
            value = cell.value
            if value is None or (isinstance(value, str) and not value.strip()):
                continue
            bond = normalize_bond(value)
            if bond is None:
                if column is not None:  # only complain inside the bond column
                    info.invalid.append(str(value).strip())
                continue
            if bond in seen:
                info.duplicates += 1
                continue
            seen.add(bond)
            info.bonds.append(bond)
        sheets.append(info)
    return sheets


def _style_header(ws, headers: list[str], widths: list[int]) -> None:
    ws.append(headers)
    for i, width in enumerate(widths, start=1):
        cell = ws.cell(row=1, column=i)
        cell.fill, cell.font = HEADER_FILL, HEADER_FONT
        cell.alignment = Alignment(horizontal="center")
        ws.column_dimensions[get_column_letter(i)].width = width
    ws.freeze_panes = "A2"


def sample_workbook() -> bytes:
    wb = Workbook()
    wb.remove(wb.active)
    examples = {
        "Rs 200": ["012345", "045678", "123456", "234567", "345678"],
        "Rs 750": ["001234", "456789", "567890"],
        "Rs 1500": ["098765", "765432"],
    }
    for name, bonds in examples.items():
        ws = wb.create_sheet(name)
        _style_header(ws, ["Bond Number", "Note (optional)"], [18, 30])
        for bond in bonds:
            ws.append([bond, ""])
        for row in ws.iter_rows(min_row=2, max_row=500, max_col=1):
            row[0].number_format = "@"  # keep leading zeros when typing
            row[0].alignment = Alignment(horizontal="center")
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def results_workbook(results: dict) -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = "Winners"
    _style_header(
        ws,
        ["Sheet", "Bond Price", "Draw Date", "Draw No.", "Bond Number", "Prize", "Amount (Rs)"],
        [16, 20, 14, 10, 15, 12, 16],
    )
    for sheet in results.get("sheets", []):
        for win in sheet.get("winners", []):
            ws.append([
                sheet["sheet"], sheet.get("denomination_label", ""), sheet.get("draw_date_label", ""),
                sheet.get("draw_number") or "", win["bond"], win["prize"], win["amount"],
            ])
    for row in ws.iter_rows(min_row=2, min_col=7, max_col=7):
        row[0].number_format = "#,##0"
    if ws.max_row == 1:
        ws.append(["No winning bonds found."])

    summary = wb.create_sheet("Summary")
    _style_header(
        summary,
        ["Sheet", "Bond Price", "Draw Date", "Bonds Checked", "Winners", "Total Won (Rs)", "Note"],
        [16, 20, 14, 14, 10, 16, 50],
    )
    for sheet in results.get("sheets", []):
        summary.append([
            sheet["sheet"], sheet.get("denomination_label", ""), sheet.get("draw_date_label", ""),
            sheet.get("bond_count", 0), len(sheet.get("winners", [])), sheet.get("total", 0),
            sheet.get("error") or "",
        ])
    for row in summary.iter_rows(min_row=2, min_col=6, max_col=6):
        row[0].number_format = "#,##0"
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()
