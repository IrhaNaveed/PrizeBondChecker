"""Fetch the list of draws and the draw result files from savings.gov.pk."""

from __future__ import annotations

import re
import ssl
import time
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from urllib.parse import urlparse

import certifi
import httpx
from bs4 import BeautifulSoup

from .draw_parser import DrawResult, parse_draw

BASE = "https://savings.gov.pk"

DENOMINATIONS: dict[int, dict[str, str]] = {
    100: {"label": "Rs 100", "path": "/rs-100-prize-bond-draw/"},
    200: {"label": "Rs 200", "path": "/rs-200-prize-bond-draw/"},
    750: {"label": "Rs 750", "path": "/rs-750-prize-bond-draw/"},
    1500: {"label": "Rs 1,500", "path": "/rs-1500-prize-bond-draw/"},
    25000: {"label": "Rs 25,000 (Premium)", "path": "/premium-prize-bond-rs-25000/"},
    40000: {"label": "Rs 40,000 (Premium)", "path": "/premium-prize-bond-rs-40000/"},
}

LIST_CACHE_SECONDS = 30 * 60

# savings.gov.pk serves the wrong intermediate certificate, so normal TLS
# verification fails.  Instead of disabling verification we ship the correct
# intermediate (GoGetSSL RSA DV SSL CA 2, from crt.sectigo.com) and trust it
# on top of the usual certifi roots.
_CERT = Path(__file__).parent / "certs" / "gogetssl-intermediate.pem"


def _ssl_context() -> ssl.SSLContext:
    ctx = ssl.create_default_context(cafile=certifi.where())
    if _CERT.exists():
        ctx.load_verify_locations(str(_CERT))
    return ctx


_client = httpx.Client(
    verify=_ssl_context(),
    timeout=httpx.Timeout(30.0),
    follow_redirects=True,
    headers={"User-Agent": "Mozilla/5.0 (PriceBondChecker)"},
)


class DrawSiteError(RuntimeError):
    pass


@dataclass(frozen=True)
class DrawLink:
    denomination: int
    draw_date: date
    url: str

    def as_dict(self) -> dict:
        return {
            "date": self.draw_date.isoformat(),
            "label": self.draw_date.strftime("%d %B %Y"),
            "url": self.url,
        }


_list_cache: dict[int, tuple[float, list[DrawLink]]] = {}
_draw_cache: dict[str, DrawResult] = {}
_raw_cache: dict[str, DrawResult] = {}


def _get(url: str, attempts: int = 3) -> httpx.Response:
    last: Exception | None = None
    for attempt in range(attempts):
        try:
            resp = _client.get(url)
            resp.raise_for_status()
            return resp
        except httpx.HTTPStatusError as exc:
            last = exc
            if exc.response.status_code < 500:
                break
        except httpx.HTTPError as exc:
            last = exc
        time.sleep(1.5 * (attempt + 1))
    raise DrawSiteError(f"Could not download from savings.gov.pk ({last})") from last


def _parse_link_date(text: str, href: str) -> date | None:
    """Link texts look like '15-12-2026', '15-07-2025 (text)', '100_170826_Txt'
    or '1500_161126_Text File'."""
    for source in (text, Path(urlparse(href).path).name):
        if m := re.search(r"\b(\d{1,2})[-/.](\d{1,2})[-/.](\d{4})\b", source):
            d, mth, y = int(m[1]), int(m[2]), int(m[3])
        elif m := re.search(r"_(\d{2})(\d{2})(\d{2})(?:\d{2})?(?=[_\-.\s]|$)", source):
            d, mth, y = int(m[1]), int(m[2]), 2000 + int(m[3])
        else:
            continue
        try:
            return date(y, mth, d)
        except ValueError:
            continue
    return None


def list_draws(denomination: int) -> list[DrawLink]:
    """All draws for a denomination, newest first."""
    if denomination not in DENOMINATIONS:
        raise ValueError(f"Unknown denomination {denomination}")
    cached = _list_cache.get(denomination)
    if cached and time.time() - cached[0] < LIST_CACHE_SECONDS:
        return cached[1]

    html = _get(BASE + DENOMINATIONS[denomination]["path"]).text
    soup = BeautifulSoup(html, "html.parser")
    by_date: dict[date, DrawLink] = {}
    for a in soup.find_all("a", href=True):
        href = a["href"].strip()
        if not href.lower().endswith(".txt"):
            continue
        if urlparse(href).netloc not in ("savings.gov.pk", "www.savings.gov.pk"):
            continue
        d = _parse_link_date(a.get_text(" ", strip=True), href)
        if d is None:
            continue
        # If the same date is listed twice (e.g. a revised result), keep the
        # most recently uploaded file (upload path contains /YYYY/MM/).
        existing = by_date.get(d)
        if existing is None or href > existing.url:
            by_date[d] = DrawLink(denomination, d, href)

    if not by_date:
        raise DrawSiteError(f"No draw results found on the {DENOMINATIONS[denomination]['label']} page")
    links = sorted(by_date.values(), key=lambda link: link.draw_date, reverse=True)
    _list_cache[denomination] = (time.time(), links)
    return links


def find_draw(denomination: int, draw_date: str | None) -> DrawLink:
    links = list_draws(denomination)
    if not draw_date:
        return links[0]
    for link in links:
        if link.draw_date.isoformat() == draw_date:
            return link
    raise DrawSiteError(f"No {DENOMINATIONS[denomination]['label']} draw found on {draw_date}")


def _load_raw(link: DrawLink) -> DrawResult:
    if link.url not in _raw_cache:
        raw = _get(link.url).content
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError:
            text = raw.decode("cp1252", errors="replace")
        result = parse_draw(text, link.denomination)
        result.draw_date = link.draw_date  # the date on the website is authoritative
        _raw_cache[link.url] = result
    return _raw_cache[link.url]


def load_draw(link: DrawLink) -> DrawResult:
    """Parse a draw file; fill prize amounts the file leaves out (premium bond
    files never print the 3rd-prize amount) from the nearest draws that do."""
    if link.url in _draw_cache:
        return _draw_cache[link.url]
    result = _load_raw(link)
    if not result.winners:
        raise DrawSiteError(f"Could not read any bond numbers from {link.url}")

    missing = [t for t in (1, 2, 3) if not result.amount_from_file.get(t)]
    if missing:
        others = [o for o in list_draws(link.denomination) if o.url != link.url]
        others.sort(key=lambda o: abs((o.draw_date - link.draw_date).days))
        for other in others[:6]:
            try:
                neighbour = _load_raw(other)
            except DrawSiteError:
                continue
            for t in list(missing):
                if neighbour.amount_from_file.get(t):
                    result.amounts[t] = neighbour.amounts[t]
                    result.amount_source[t] = f"from the {other.draw_date:%d-%m-%Y} draw"
                    missing.remove(t)
            if not missing:
                break
        for t in missing:
            result.amount_source[t] = "standard amount"
    _draw_cache[link.url] = result
    return result
