"""SEC 8-K text: item numbers, date of report, money amounts with units, debt principal vs. option amounts.

General helpers, not tied to any task. Standard library only.

What it guards against (all seen in real attempts):
  * Item numbers: an 8-K item is 'Item N.NN' (1.01 ... 9.01, Form 8-K General Instructions). References to
    other rules are not items: 'Item 404(a) of Regulation S-K', 'Item 601 of Regulation S-K', 'Item 7 of
    Form 10-K'. items() keeps only N.NN numbers from the official 8-K list that start a line (the item
    headings); mentions inside sentences ('the information in Item 2.02 of this report') are returned
    separately and not counted.
  * Units: '$1.5 billion' = 1.5e9 dollars = 1,500 in millions; '$1,725,000,000' = 1,725 in millions;
    '$(4.3) billion' and '($3.2) million' are negative; '$13.3 billion to $14.3 billion' and '$13.3-14.3 billion'
    are ranges. Every amount carries `usd` (dollars) and `musd` (millions) so a value is converted ONCE.
  * Over-allotment / greenshoe: an 'option to purchase up to an additional $X' is not the base issue, and an
    issued total that 'includes' the exercised option is base + option. debt_principal() labels each
    principal amount (stated / option / threshold) and says whether a stated total includes the option.

Usage
-----
    from qfref.eightk import html_to_text, items, date_of_report, amounts, parse_amount, debt_principal, guidance_range
    text = html_to_text(open(path, encoding="utf-8", errors="replace").read())
    items(text)["items"]            # ['1.01', '2.03', '9.01'] - headings only, sorted
    date_of_report(text)            # '2023-10-05'
    for a in amounts(text)[:5]: print(a["raw"], a["musd"], a["flags"])
    dp = debt_principal(text); dp["base_musd"], dp["reason"]; dp["amounts"]   # check the reason
    guidance_range("Revenue is expected to be $28.0 billion, plus or minus 2%.")  # mid/low/high in musd

Run this file to execute the self-test (synthetic text only).
"""
from __future__ import annotations

import html as _html
import re
from datetime import date

# Form 8-K item numbers (General Instructions B; Items 1.01-9.01).
ITEMS_8K = {
    "1.01", "1.02", "1.03", "1.04", "1.05", "2.01", "2.02", "2.03", "2.04", "2.05", "2.06", "3.01", "3.02", "3.03",
    "4.01", "4.02", "5.01", "5.02", "5.03", "5.04", "5.05", "5.06", "5.07", "5.08", "6.01", "6.02", "6.03", "6.04",
    "6.05", "6.06", "6.10", "7.01", "8.01", "9.01",
}

# ----------------------------------------------------------------------------- text
_BLOCK = re.compile(r"(?i)<\s*(?:br|/?p|/?div|/?tr|/?li|/?h[1-6]|/?table)\b[^>]*>")


def html_to_text(src: str) -> str:
    """Visible text of an HTML filing: block tags become line breaks, table cells are separated by tabs,
    entities decoded, non-breaking spaces and runs of spaces collapsed. Hidden inline-XBRL headers dropped."""
    s = re.sub(r"(?is)<(script|style|head|ix:header)\b.*?</\1\s*>", " ", src)
    s = re.sub(r"(?is)<div[^>]*display:\s*none[^>]*>.*?</div>", " ", s)
    s = re.sub(r"(?i)<\s*/?\s*td\b[^>]*>", "\t", s)
    s = _BLOCK.sub("\n", s)
    s = re.sub(r"(?s)<[^>]+>", "", s)
    s = _html.unescape(s).replace(" ", " ").replace("​", "")
    s = re.sub(r"[ \t\f\v]+", " ", s)
    s = re.sub(r" *\n *", "\n", s)
    return re.sub(r"\n{3,}", "\n\n", s).strip()


# ----------------------------------------------------------------------------- items and date
_ITEM_ANY = re.compile(r"\bItems?\s*(\d{1,2})\s*\.\s*(\d{2})\b(?!\s*\()", re.I)
_ITEM_HEAD = re.compile(r"(?m)^[\s\t•·*]*Item\s*(\d{1,2})\s*\.\s*(\d{2})\b\.?(.{0,80})", re.I)
_REF_AFTER = re.compile(r"^\s*(?:\([a-z0-9]+\)\s*)*(?:of\s+(?:this|the|Regulation|Form)|above|below|hereof|is\s+incorporated|"
                        r"and\s+\d|,\s*\d)", re.I)


def items(text: str) -> dict:
    """8-K item numbers.

    Returns {"items": sorted headings, "mentions": sorted numbers seen anywhere as 'Item N.NN',
             "not_8k": rejected 'Item ...' references with the reason}.
    A heading is a line that starts with 'Item N.NN' (optionally followed by its title) and is not a
    cross-reference ('Item 2.02 of this Current Report ...'). Numbers outside the official list are rejected."""
    heads, mentions, rejected = set(), set(), []
    for m in _ITEM_HEAD.finditer(text):
        num = f"{int(m.group(1))}.{m.group(2)}"
        tail = m.group(3)
        if _REF_AFTER.match(tail):
            continue
        if num in ITEMS_8K:
            heads.add(num)
        else:
            rejected.append((m.group(0).strip()[:60], "not a Form 8-K item number"))
    for m in _ITEM_ANY.finditer(text):
        num = f"{int(m.group(1))}.{m.group(2)}"
        if num in ITEMS_8K:
            mentions.add(num)
    for m in re.finditer(r"\bItem\s+(\d{3,4}(?:\([a-z0-9]+\))*)\s+of\s+(Regulation\s+S-[KX]|Form\s+[\w-]+)", text, re.I):
        rejected.append((m.group(0)[:60], f"rule reference ({m.group(2)}), not an 8-K item"))
    return {"items": sorted(heads, key=lambda x: tuple(map(int, x.split(".")))),
            "mentions": sorted(mentions, key=lambda x: tuple(map(int, x.split(".")))), "not_8k": rejected}


_MONTHS = {m: i + 1 for i, m in enumerate("jan feb mar apr may jun jul aug sep oct nov dec".split())}
_DATE_RX = [
    (re.compile(r"\b([A-Z][a-z]{2,8})\.?\s+(\d{1,2}),?\s+(\d{4})\b"), "Mdy"),
    (re.compile(r"\b(\d{1,2})\s+([A-Z][a-z]{2,8})\.?,?\s+(\d{4})\b"), "dMy"),
    (re.compile(r"\b(\d{4})-(\d{2})-(\d{2})\b"), "ymd"),
    (re.compile(r"\b(\d{1,2})/(\d{1,2})/(\d{4})\b"), "mdy"),
]


def _dates(s):
    out = []
    for rx, kind in _DATE_RX:
        for m in rx.finditer(s):
            try:
                g = m.groups()
                if kind == "Mdy":
                    d = date(int(g[2]), _MONTHS[g[0][:3].lower()], int(g[1]))
                elif kind == "dMy":
                    d = date(int(g[2]), _MONTHS[g[1][:3].lower()], int(g[0]))
                elif kind == "ymd":
                    d = date(int(g[0]), int(g[1]), int(g[2]))
                else:
                    d = date(int(g[2]), int(g[0]), int(g[1]))
            except (KeyError, ValueError):
                continue
            out.append((m.start(), d.isoformat()))
    return sorted(out)


def date_of_report(text: str):
    """ISO date of the cover page's 'Date of Report (Date of earliest event reported)'. The date may follow the
    label or sit on the line above it (cover tables put it above the caption). None when not found."""
    m = re.search(r"Date\s+of\s+Report", text, re.I)
    if not m:
        return None
    after = _dates(text[m.end():m.end() + 160])
    if after:
        return after[0][1]
    before = _dates(text[max(0, m.start() - 160):m.start()])
    return before[-1][1] if before else None


# ----------------------------------------------------------------------------- amounts
_SCALE = {"thousand": 1e3, "k": 1e3, "million": 1e6, "mm": 1e6, "m": 1e6, "mn": 1e6, "billion": 1e9, "bn": 1e9,
          "b": 1e9, "trillion": 1e12, "tn": 1e12}
_NUM = r"\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?"
_UNIT = r"(?:thousand|million|billion|trillion|bn|mn|mm|tn|[kmb])\b"
_MONEY = re.compile(
    rf"(?P<open>\()?\s*(?:US\s*)?\$\s*(?P<neg>\()?\s*(?P<n1>{_NUM})\s*\)?\s*(?P<u1>{_UNIT})?"
    rf"(?:\s*(?:-|–|—|to)\s*\$?\s*(?P<n2>{_NUM})\s*(?P<u2>{_UNIT})?)?(?P<close>\))?", re.I)
_OPTION = re.compile(r"over-?\s?allotment|green\s?shoe|option\s+to\s+purchase|additional\s+(?:\$|notes|principal)|"
                     r"up\s+to\s+an\s+additional", re.I)
_EXERCISE = re.compile(r"exercise[ds]?\b.{0,80}option|option.{0,80}exercised", re.I)
_INCLUDES = re.compile(r"\binclud(?:e|es|ed|ing)\b", re.I)
_THRESHOLD = re.compile(r"(?:at\s+least|less\s+than|more\s+than|not\s+less\s+than|minimum\s+of|exceeds?)\s*$", re.I)


def _f(s):
    return float(s.replace(",", ""))


def parse_amount(s: str):
    """First money amount in s as {"usd", "musd", "low_usd", "high_usd", "raw"} (range: usd = midpoint), or None.

    '$1.5 billion' -> 1.5e9; '$1,725,000,000' -> 1.725e9; '$(4.3) billion' -> -4.3e9; '($3.2) million' -> -3.2e6;
    '$13.3-14.3 billion' -> low 13.3e9, high 14.3e9 (a unit written once applies to both ends)."""
    m = _MONEY.search(s or "")
    return _amount_from_match(m) if m else None


def _amount_from_match(m):
    u1, u2 = (m.group("u1") or "").lower(), (m.group("u2") or "").lower()
    # a bare 'm'/'b'/'k' only counts as a unit right after the number ($500M), not as the next word
    if u1 in ("m", "b", "k") and m.group(0).rstrip()[-1].lower() != u1 and not m.group("n2"):
        u1 = ""
    s1 = _SCALE.get(u1 or u2, 1.0) if not (u1 and u2) else _SCALE.get(u1, 1.0)
    s2 = _SCALE.get(u2 or u1, 1.0)
    neg = bool(m.group("neg")) or (bool(m.group("open")) and ")" in m.group(0)[1:])
    lo = _f(m.group("n1")) * s1
    hi = _f(m.group("n2")) * s2 if m.group("n2") else None
    sign = -1.0 if neg else 1.0
    if hi is not None and hi < lo:  # '$5-10 million' style is fine; anything else is not a range
        hi = None
    usd = sign * (lo if hi is None else (lo + hi) / 2)
    return {"usd": usd, "musd": usd / 1e6, "low_usd": sign * lo, "high_usd": None if hi is None else sign * hi,
            "raw": m.group(0).strip()}


def _sentence_bounds(text, i):
    a = max(text.rfind(". ", 0, i), text.rfind("\n", 0, i), text.rfind("; ", 0, i))
    b_candidates = [x for x in (text.find(". ", i), text.find("\n", i)) if x != -1]
    b = min(b_candidates) if b_candidates else len(text)
    # do not stop at decimal points or abbreviations like 'U.S.' / 'Inc.'
    while b < len(text) and b > 0 and text[b] == "." and (text[b - 1].isdigit() and b + 1 < len(text) and text[b + 1].isdigit()):
        nxt = text.find(". ", b + 1)
        b = nxt if nxt != -1 else len(text)
    return a + 1, b + 1


def amounts(text: str) -> list[dict]:
    """Every money amount in the text, in order, with its sentence and flags:
    'option' (over-allotment / greenshoe / 'option to purchase ... additional' just before it), 'range',
    'negative', 'principal' (followed by 'principal amount'), 'threshold' ('at least $X ...'),
    'per_unit' ('per $1,000 principal amount')."""
    out = []
    for m in _MONEY.finditer(text):
        a = _amount_from_match(m)
        s0, s1 = _sentence_bounds(text, m.start())
        before = text[max(s0, m.start() - 140):m.start()]
        after = text[m.end():m.end() + 60]
        flags = set()
        if _OPTION.search(before):
            flags.add("option")
        if a["high_usd"] is not None:
            flags.add("range")
        if a["usd"] < 0:
            flags.add("negative")
        if re.match(r"\s*(?:in\s+)?(?:aggregate\s+)?(?:original\s+)?principal\s+amount", after, re.I):
            flags.add("principal")
        if _THRESHOLD.search(before[-30:]):
            flags.add("threshold")
        if re.search(r"\b(?:per|each)\s*$", before[-12:], re.I):
            flags.add("per_unit")
        a.update(start=m.start(), sentence=" ".join(text[s0:s1].split())[:400], flags=sorted(flags))
        out.append(a)
    return out


def guidance_range(sentence: str):
    """{'low_musd','high_musd','mid_musd','form'} for an outlook amount, or None.

    '$28.0 billion, plus or minus 2%' -> mid 28,000, low/high +-2%; '$13.3 billion to $14.3 billion' and
    '$13.3-14.3 billion' -> mid 13,800; a single amount -> low = high = mid."""
    a = parse_amount(sentence)
    if a is None:
        return None
    pm = re.search(r"plus\s+or\s+minus\s+(\d+(?:\.\d+)?)\s*%|±\s*(\d+(?:\.\d+)?)\s*%", sentence[sentence.find(a["raw"]):], re.I)
    if a["high_usd"] is not None:
        lo, hi, form = a["low_usd"], a["high_usd"], "range"
    else:
        m2 = re.search(rf"{re.escape(a['raw'])}\s*(?:to|-|–)\s*(\$\s*(?:{_NUM})\s*(?:{_UNIT})?)", sentence, re.I)
        b = parse_amount(m2.group(1)) if m2 else None
        if b and b["usd"] >= a["usd"]:  # 'X and Y, respectively' is two values, not a range
            lo, hi, form = a["usd"], b["usd"], "range"
        elif pm:
            p = float(pm.group(1) or pm.group(2)) / 100
            lo, hi, form = a["usd"] * (1 - p), a["usd"] * (1 + p), "plus_minus"
        else:
            lo = hi = a["usd"]
            form = "point"
    return {"low_musd": lo / 1e6, "high_musd": hi / 1e6, "mid_musd": (lo + hi) / 2e6, "form": form}


# ----------------------------------------------------------------------------- debt principal
def debt_principal(text: str) -> dict:
    """Principal amounts of a debt issue, labelled, and the base (pre-option) amount when the text determines it.

    Each principal amount gets a role: 'option' (over-allotment / additional notes), 'threshold' ('at least
    $100 million ... outstanding'), or 'stated'; a stated amount whose sentence says 'including ... option',
    or that another sentence says 'include(s) $OPT ... exercise ... option', is marked includes_option.
    base_musd: the stated amount S with S + option = a stated total, else total - option, else the single
    stated amount; None when ambiguous. `reason` says which rule applied: print it and check."""
    # amounts written as '$X (aggregate) principal amount', leaving out unit prices ('per $1,000 principal amount')
    amts = [a for a in amounts(text) if "principal" in a["flags"] and "per_unit" not in a["flags"]]
    rows = []
    for a in amts:
        tail = a["sentence"][a["sentence"].find(a["raw"]):]
        # '... $150,000,000 principal amount of Notes issued pursuant to the exercise of their option ...'
        issued_by_option = bool(re.match(r".{0,140}?(?:pursuant\s+to|upon|following|from)\s+(?:the\s+)?(?:full\s+)?"
                                         r"exercise\w*\b.{0,80}?option", tail[len(a["raw"]):], re.I | re.S))
        role = ("option" if "option" in a["flags"] or issued_by_option else
                "threshold" if "threshold" in a["flags"] else "stated")
        inc = role == "stated" and bool(re.search(r"\binclud\w*\b.{0,160}option", tail, re.I))
        rows.append({"raw": a["raw"], "usd": a["usd"], "musd": a["musd"], "role": role, "includes_option": inc,
                     "sentence": a["sentence"]})
    opts = sorted({r["usd"] for r in rows if r["role"] == "option"})
    # 'The Notes issued ... include $OPT principal amount of Notes issued pursuant to the exercise of such option'
    for r in rows:
        if r["role"] == "option" and _INCLUDES.search(r["sentence"].split(r["raw"])[0][-60:]) and _EXERCISE.search(r["sentence"]):
            for s in rows:
                if s["role"] == "stated" and s["usd"] > r["usd"]:
                    s["includes_option"] = True
    stated = [r for r in rows if r["role"] == "stated"]
    totals = sorted({r["usd"] for r in stated if r["includes_option"]})
    plain = sorted({r["usd"] for r in stated if not r["includes_option"]})
    base, reason = None, "no stated principal amount found"
    for p in plain:
        for o in opts:
            if any(abs(p + o - t) < 0.5 for t in totals + plain if t != p):
                base, reason = p, f"stated {p:,.0f} + option {o:,.0f} = stated total"
                break
        if base is not None:
            break
    if base is None and totals and opts:
        base, reason = totals[0] - opts[-1], f"total {totals[0]:,.0f} includes option {opts[-1]:,.0f}: base = difference"
    if base is None and len(plain) == 1:
        base, reason = plain[0], "single stated principal amount" + (" (an option amount is listed separately)" if opts else "")
    elif base is None and len(plain) > 1:
        reason = f"several stated amounts {plain}: choose from the sentences"
    return {"base_musd": None if base is None else base / 1e6, "reason": reason, "option_musd": [o / 1e6 for o in opts],
            "amounts": rows}


# ----------------------------------------------------------------------------- self-test
_SAMPLE = """FORM 8-K
CURRENT REPORT
Date of Report (Date of earliest event reported): March 3, 2031
Item 1.01 Entry into a Material Definitive Agreement.
On March 5, 2031, Example Corp. (the "Company") issued $1,150,000,000 aggregate principal amount of its 2.0% Senior Notes due 2036. The Notes issued include $150,000,000 aggregate principal amount of Notes issued pursuant to the full exercise by the initial purchasers of their option to purchase additional Notes.
The Company may not redeem less than all of the Notes unless at least $100.0 million aggregate principal amount of Notes are outstanding.
Item 2.03 Creation of a Direct Financial Obligation.
The information in Item 1.01 of this Current Report is incorporated by reference.
Item 5.02 Departure of Directors or Certain Officers.
Ms. Roe has no interest in any transaction required to be disclosed pursuant to Item 404(a) of Regulation S-K.
Item 9.01 Financial Statements and Exhibits.
Outlook: revenue is expected to be $28.0 billion, plus or minus 2%. Fourth-quarter revenue of $13.3 billion to $14.3 billion.
Net loss was $(4.3) billion; other items ($3.2) million; range $13.3-14.3 billion.
"""



# v20110: record calls for the graph router (see _trace.py); behaviour is unchanged.
try:
    from qfref._trace import traced as _traced
except ImportError:  # run as a plain script
    _traced = None
if _traced is not None:
    items = _traced(items)
    amounts = _traced(amounts)
    date_of_report = _traced(date_of_report)
    debt_principal = _traced(debt_principal)

def _selftest():
    it = items(_SAMPLE)
    assert it["items"] == ["1.01", "2.03", "5.02", "9.01"], it
    assert any("404(a)" in r[0] for r in it["not_8k"])
    assert date_of_report(_SAMPLE) == "2031-03-03"
    assert date_of_report("March 3, 2031\n(Date of Report)\n") == "2031-03-03"
    assert parse_amount("$1.5 billion")["musd"] == 1500.0
    assert parse_amount("$1,725,000,000")["musd"] == 1725.0
    assert parse_amount("$(4.3) billion")["usd"] == -4.3e9
    assert parse_amount("($3.2) million")["usd"] == -3.2e6
    r = parse_amount("$13.3-14.3 billion")
    assert (r["low_usd"], r["high_usd"], r["musd"]) == (13.3e9, 14.3e9, 13800.0)
    assert parse_amount("$500M notes")["musd"] == 500.0
    assert parse_amount("$5 more")["usd"] == 5.0  # 'm' of 'more' is not a unit
    assert parse_amount("$75.0 million")["musd"] == 75.0
    g = guidance_range("Revenue is expected to be $28.0 billion, plus or minus 2%.")
    assert g["mid_musd"] == 28000.0 and abs(g["low_musd"] - 27440) < 1e-6 and g["form"] == "plus_minus"
    assert guidance_range("revenue of $13.3 billion to $14.3 billion")["mid_musd"] == 13800.0
    assert guidance_range("revenue of $13.3-14.3 billion")["mid_musd"] == 13800.0
    assert guidance_range("expenses of approximately $4.0 billion and $2.8 billion, respectively")["form"] == "point"
    dp = debt_principal(_SAMPLE)
    assert dp["base_musd"] == 1000.0 and dp["option_musd"] == [150.0], dp
    roles = {a["raw"]: a["role"] for a in dp["amounts"]}
    assert roles["$100.0 million"] == "threshold" and roles["$150,000,000"] == "option"
    t = html_to_text("<html><body><p>Item&nbsp;1.01 Entry</p><p>A&amp;B</p></body></html>")
    assert t.splitlines()[0] == "Item 1.01 Entry" and "A&B" in t
    print("eightk self-test passed")


if __name__ == "__main__":
    _selftest()
