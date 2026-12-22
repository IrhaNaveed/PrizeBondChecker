"""Parse the plain-text draw result files published on savings.gov.pk.

The files are hand-made and their layout changes from draw to draw, so the
parser works line by line:

* a line that mentions "First Prize" / "Second Prize" starts that prize tier;
* a line like "(2394 Prizes of Rs.1250/- each)" or "Third Prize" starts the
  third tier; so does "PART - II" (premium bond files have no 3rd-prize
  heading at all);
* bond numbers are collected into whatever tier is currently open.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date

# Last-resort prize amounts, used only when neither the draw file nor a nearby
# draw of the same denomination states the amount.
STANDARD_PRIZES: dict[int, dict[int, int]] = {
    100: {1: 700_000, 2: 200_000, 3: 1_000},
    200: {1: 750_000, 2: 250_000, 3: 1_250},
    750: {1: 1_500_000, 2: 500_000, 3: 9_300},
    1500: {1: 3_000_000, 2: 1_000_000, 3: 18_500},
    25000: {1: 30_000_000, 2: 10_000_000, 3: 300_000},
    40000: {1: 80_000_000, 2: 30_000_000, 3: 500_000},
}

TIER_NAMES = {1: "1st Prize", 2: "2nd Prize", 3: "3rd Prize"}

_NUMBER_ONLY_LINE = re.compile(r"^[\s\d,;.xX]*$")
_AMOUNT = re.compile(
    r"pri[cz]e(?:\(s\)|s)?(?: bond)?\s*[:\-]?\s*(?:of\s*)*(?:rs\.?\s*)*([\d,]{3,})", re.IGNORECASE
)
_DATE_IN_TEXT = re.compile(r"\b(\d{1,2})[-/.](\d{1,2})[-/.](\d{4})\b")
_DRAW_NO = re.compile(r"\b(\d{1,3})\s*(?:st|nd|rd|th)\b\s*(?:draw)?", re.IGNORECASE)


@dataclass
class DrawResult:
    denomination: int
    winners: dict[str, int] = field(default_factory=dict)  # bond -> tier
    amounts: dict[int, int] = field(default_factory=dict)  # tier -> Rs
    amount_from_file: dict[int, bool] = field(default_factory=dict)
    # Where an amount came from when the file itself does not state it.
    amount_source: dict[int, str] = field(default_factory=dict)
    draw_number: str | None = None
    draw_date: date | None = None

    def prize_for(self, bond: str) -> tuple[int, int] | None:
        tier = self.winners.get(bond)
        if tier is None:
            return None
        return tier, self.amounts.get(tier, 0)

    def count(self, tier: int) -> int:
        return sum(1 for t in self.winners.values() if t == tier)


def normalize_bond(value: object) -> str | None:
    """Turn a cell value / token into a 6-digit bond string, or None."""
    if value is None:
        return None
    if isinstance(value, float):
        if not value.is_integer():
            return None
        value = int(value)
    text = re.sub(r"[\s\-]", "", str(value))
    if text.endswith(".0"):
        text = text[:-2]
    if not text.isdigit() or not 1 <= len(text) <= 6:
        return None
    return text.zfill(6)


def _amount_in(lower: str) -> int | None:
    if m := _AMOUNT.search(lower):
        amount = int(m[1].replace(",", ""))
        return amount or None
    return None


def _tier_of_heading(lower: str, denomination: int) -> int | None:
    if re.search(r"\b(first|1st) pri[cz]e", lower):
        return 1
    if re.search(r"\b(second|2nd) pri[cz]e", lower):
        return 2
    if re.search(r"\b(third|3rd) pri[cz]e", lower):
        return 3
    if re.search(r"pri[cz]e(?:\(s\)|s)? of", lower):  # "(2394 Prizes of Rs.1250/-)"
        # Prose reports say "165 Prizes of Rs.750,000/- each" for the 1st prize.
        amount = _amount_in(lower)
        standard = STANDARD_PRIZES.get(denomination, {})
        for t in (1, 2):
            if amount is not None and amount == standard.get(t):
                return t
        return 3
    return None


def _numbers_in_text(line: str) -> list[str]:
    """Bond numbers printed on a line that also has words, e.g.
    'First Prize of Rs. 700,000/-      466105' or '05 Prizes 381066 425087'."""
    cleaned = re.sub(r"(?:rs\.?\s*)+[\d,]+\s*/?-?", " ", line, flags=re.IGNORECASE)
    cleaned = re.sub(r"\([^)]*\)", " ", cleaned)
    cleaned = _DATE_IN_TEXT.sub(" ", cleaned)
    return re.findall(r"(?<![\d,])\d{6}(?!\d|,\d)", cleaned)


def _numbers_in_number_line(line: str, tier: int) -> list[str]:
    tokens = re.findall(r"\d+", line)
    # OCR'd files sometimes space the digits out: "9 9 8 0 2 9"
    if len(tokens) == 6 and all(len(t) == 1 for t in tokens):
        return ["".join(tokens)]
    out = []
    for token in tokens:
        bond = normalize_bond(token)
        # 3rd-prize blocks are always full 6-digit numbers (short tokens there
        # are page numbers).  In the 1st/2nd block leading zeros are sometimes
        # dropped: "7447" means 007447.
        if bond and (tier < 3 or len(token) == 6):
            out.append(bond)
    return out


def parse_draw(text: str, denomination: int) -> DrawResult:
    result = DrawResult(denomination=denomination)
    tier: int | None = None

    def add(bonds: list[str], t: int) -> None:
        for bond in bonds:
            result.winners.setdefault(bond, t)

    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            continue
        lower = re.sub(r"\s+", " ", line.lower())

        if result.draw_date is None and (m := _DATE_IN_TEXT.search(line)):
            try:
                result.draw_date = date(int(m[3]), int(m[2]), int(m[1]))
            except ValueError:
                pass
        if result.draw_number is None and "draw" in lower and (m := _DRAW_NO.search(line)):
            result.draw_number = m[1]

        if _NUMBER_ONLY_LINE.match(line):
            if tier is not None:
                add(_numbers_in_number_line(line, tier), tier)
            continue

        heading = _tier_of_heading(lower, denomination)
        if heading is None and re.search(r"\bpart\s*[-–]?\s*(ii|2)\b", lower):
            heading = 3
        if heading is None:
            # e.g. "01 Prize: 516806" or "05 Prizes 381066 425087 ..."
            if tier is not None and tier < 3 and "prize" in lower:
                add(_numbers_in_text(line), tier)
            continue

        inline = _numbers_in_text(line)
        # Page headers repeat the 3rd-prize heading, so a heading normally
        # never moves back a tier.  A heading with its numbers on the same
        # line ("871778 First price 1,500,000") listed after the 3rd-prize
        # heading only labels those numbers; it does not open a new block.
        if tier is None or heading >= tier or not inline:
            tier = heading
        amount = _amount_in(lower)
        if amount and heading not in result.amounts:
            result.amounts[heading] = amount
            result.amount_from_file[heading] = True
        add(inline, heading)

    for t, amount in STANDARD_PRIZES.get(denomination, {}).items():
        if t not in result.amounts:
            result.amounts[t] = amount
            result.amount_from_file[t] = False
    return result
