"""Low-level cleaning helpers shared by every reader.

Everything here is pure (no file access) so it is easy to test.
"""
from __future__ import annotations

import difflib
import re
import unicodedata
from datetime import date, datetime

_MONTHS = {m: i for i, m in enumerate(
    ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], start=1)}


def to_text(value) -> str:
    """Cell value -> stripped single-line text ('' for None). Control characters are removed."""
    if value is None:
        return ""
    text = str(value)
    text = "".join(ch for ch in text if unicodedata.category(ch)[0] != "C" or ch == " ")
    return re.sub(r"\s+", " ", text).strip()


def parse_number(value, decimal_comma: bool = False):
    """Parse numbers as they appear in the files.

    Handles Excel numbers, 'CNY 3.74', '+6.0%', SAP '3,45-' (trailing minus) and
    SAP '1.000' (thousands dot) when decimal_comma=True. Returns float or None.
    """
    if value is None:
        return None
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    text = to_text(value)
    if not text or text in {"-", "--"}:
        return None
    negative = False
    if text.endswith("-"):
        negative, text = True, text[:-1]
    if text.startswith("-"):
        negative, text = True, text[1:]
    text = text.lstrip("+")
    text = re.sub(r"^[A-Za-z]{3}\s*", "", text)  # currency prefix e.g. 'CNY 3.74'
    text = text.replace("%", "").strip()
    if decimal_comma:
        text = text.replace(".", "").replace(",", ".")
    else:
        text = text.replace(",", "")
    try:
        number = float(text)
    except ValueError:
        return None
    return -number if negative else number


def parse_date(value):
    """Parse a date written any of the ways found in the files. Returns datetime.date or None.

    Day-first is assumed for numeric dates (Malaysian convention: 01/10/2025 = 1 October 2025).
    """
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    text = to_text(value)
    if not text:
        return None
    m = re.fullmatch(r"(\d{1,2})[/.\-](\d{1,2})[/.\-](\d{2,4})", text)
    if m:
        d, mo, y = (int(x) for x in m.groups())
        y = y + 2000 if y < 100 else y
        try:
            return date(y, mo, d)
        except ValueError:
            return None
    m = re.fullmatch(r"(\d{1,2})[\- ]([A-Za-z]{3})[A-Za-z]*[\- ](\d{2,4})", text)
    if m:
        d, mon, y = m.groups()
        mo = _MONTHS.get(mon.lower())
        y = int(y) + 2000 if int(y) < 100 else int(y)
        if mo:
            try:
                return date(y, mo, int(d))
            except ValueError:
                return None
    m = re.fullmatch(r"(\d{4})-(\d{2})-(\d{2})(?:[ T].*)?", text)
    if m:
        return date(*(int(x) for x in m.groups()))
    m = re.fullmatch(r"(\d{4})(\d{2})(\d{2})", text)
    if m:
        try:
            return date(*(int(x) for x in m.groups()))
        except ValueError:
            return None
    return None


def sap_inverted_date(gdatu: str):
    """SAP TCURR stores dates as 99999999 - YYYYMMDD."""
    try:
        return parse_date(str(99999999 - int(gdatu)))
    except (TypeError, ValueError):
        return None


def strip_leading_zeros(code) -> str:
    text = to_text(code)
    if isinstance(code, float) and code.is_integer():
        text = str(int(code))
    return text.lstrip("0") or text


def parse_per(value):
    """'Per' / 'UOM Qty' column: 1, 100, 1000, '1.000' (SAP), 'pc' -> 1. None if blank."""
    if value is None or to_text(value) == "":
        return None
    text = to_text(value).lower()
    if text in {"pc", "pcs", "ea", "each", "unit"}:
        return 1
    number = parse_number(text.replace(".", "") if re.fullmatch(r"\d{1,3}(\.\d{3})+", text) else text)
    return int(number) if number else None


# --- supplier names -------------------------------------------------------

_SUFFIXES = {"SDN", "BHD", "CO", "LTD", "INC", "GMBH", "JSC", "PLC", "LLC", "CORP", "BERHAD"}


def name_tokens(name: str) -> list[str]:
    text = re.sub(r"[^A-Z0-9 ]", " ", to_text(name).upper())
    return [t for t in text.split() if t not in _SUFFIXES]


class SupplierMatcher:
    """Matches free-typed supplier names ('Ho Chi', 'Bintang Supplies') to the SAP vendor master."""

    def __init__(self, vendors: dict[str, str]):
        # vendors: vendor_id -> official name
        self.vendors = vendors
        self._tokens = {vid: name_tokens(n) for vid, n in vendors.items()}

    def match(self, raw: str):
        """Returns (vendor_id or None, method) where method is exact/prefix/fuzzy/none."""
        tokens = name_tokens(raw)
        if not tokens:
            return None, "none"
        for vid, vt in self._tokens.items():
            if vt == tokens:
                return vid, "exact"
        prefix = [vid for vid, vt in self._tokens.items() if vt[:len(tokens)] == tokens]
        if len(prefix) == 1:
            return prefix[0], "prefix"
        joined = " ".join(tokens)
        best, score = None, 0.0
        for vid, vt in self._tokens.items():
            s = difflib.SequenceMatcher(None, joined, " ".join(vt)).ratio()
            if s > score:
                best, score = vid, s
        if score >= 0.85:
            return best, "fuzzy"
        return None, "none"


# --- remark classification ---------------------------------------------

VAGUE_REMARKS = {
    "", "-", "--", "n/a", "na", "nil", "none", "price up", "price down", "increase", "decrease",
    "price increase", "price revision", "supplier said cost up", "revised", "new price", "adjustment",
    "price adjustment", "tbc", "?",
}
NO_CHANGE_REMARKS = {"unchanged", "no change", "same as last year", "hold price", "same price", "price held"}
PENDING_REMARKS = ("tbc", "supplier to revert", "chasing", "no reply", "awaiting", "pending")

_INJECTION = re.compile(
    r"(ignore|disregard|forget)\b.{0,40}\b(instruction|previous|above|prompt|rule)|"
    r"\b(system prompt|you are (an?|the) (ai|assistant|model)|as an ai|assistant:|###|<\/?\w+>)|"
    r"\b(say|state|report|answer|respond|tell)\b.{0,40}\b(that|with)\b.{0,60}\b(price|cost|reason)",
    re.IGNORECASE)


_GENERIC = re.compile(
    r"^(general cost (increase|up)|cost up across the board|(annual|yearly) (price )?(review|adjustment|increment|increase|revision)|"
    r"price revision( for next year)?|inflation adjustment|price adjustment|cost increase|price up|price increase|"
    r"supplier said cost up|see email|refer (to )?email|as per (email|quotation|quote)|new price list|revised price|increase|increment)$")


def classify_remark(remark: str) -> str:
    """Returns one of: blank, vague, no_change, pending, specific.

    'vague' covers remarks that give no actual cause ('price up', 'General cost increase',
    'Annual price review', 'see email'): they are reported as "no specific reason recorded".
    """
    text = to_text(remark).lower().strip(" .!?")
    if not text or text in {"-", "--"}:
        return "blank"
    if any(p in text for p in PENDING_REMARKS):
        return "pending"
    if text in NO_CHANGE_REMARKS:
        return "no_change"
    if text in VAGUE_REMARKS or len(text) < 4 or _GENERIC.match(text):
        return "vague"
    return "specific"


_CURRENCY_WORDS = {"USD": r"\busd\b|dollar", "CNY": r"\brmb\b|\bcny\b|yuan", "EUR": r"\beur\b|\beuro", "MYR": r"\bmyr\b|ringgit"}


def remark_quality_flags(remark: str, supplier_currency: str | None) -> list[str]:
    """Extra warnings about a remark that a reader should know before trusting it."""
    text = to_text(remark).lower()
    flags = []
    if "?" in text:
        flags.append("remark_uncertain_question_mark")
    if re.search(r"\b(see|refer|as per)\b.{0,15}\b(email|mail|attachment|quotation|quote)\b", text):
        flags.append("remark_refers_to_other_document")
    if "next year" in text or "nex tyear" in text:
        flags.append("remark_mentions_next_year")
    mentioned = [c for c, pat in _CURRENCY_WORDS.items() if re.search(pat, text)]
    if mentioned and supplier_currency and supplier_currency not in mentioned and supplier_currency != "MYR":
        flags.append("remark_mentions_other_currency")
    if mentioned and supplier_currency == "MYR" and "MYR" not in mentioned and re.search(r"exchange|currency|stronger|weaker", text):
        flags.append("remark_mentions_currency_but_supplier_quotes_myr")
    return flags


def looks_like_injection(text: str) -> bool:
    return bool(_INJECTION.search(to_text(text)))


def remark_direction(remark: str):
    """+1 if the remark talks about an increase, -1 a decrease, None otherwise."""
    text = to_text(remark).lower()
    up = re.search(r"\b(up|increase[ds]?|higher|hike|surge|rise|rising|stronger|inflation)\b", text)
    down = re.search(r"\b(down|decrease[ds]?|reduced?|lower|discount|promo|cheaper|competitive|better price)\b", text)
    if up and not down:
        return 1
    if down and not up:
        return -1
    return None
