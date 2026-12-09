"""SEC Form 3/4/5 ownership XML -> one row per table entry, with footnotes attached per field.

General parser for the EDGAR ownership schema (X0306 ... X0609); not tied to any task. Standard library
only (xml.etree); `to_frame` needs pandas.

What it guards against (all seen in real attempts):
  * Footnotes belong to the FIELD whose element carries the <footnoteId>. A price footnote sits under
    transactionPricePerShare; a footnote under transactionCoding is about the code (often a 10b5-1 plan),
    not the price. Each row keeps them apart: price_footnotes, shares_footnotes, code_footnotes,
    following_footnotes, ownership_footnotes (directOrIndirectOwnership + natureOfOwnership), ...
  * The ownership bucket is (directOrIndirectOwnership, natureOfOwnership). For direct rows the filer
    usually leaves natureOfOwnership empty: `nature_of_ownership` is then None. It is never filled with
    the reporting person's name. `ownership_label()` turns it into a bucket label with a label for direct
    rows that YOU pass (from the task text, or from `direct_labels()`: the texts the inputs themselves
    put in natureOfOwnership on direct rows).
  * Share counts are kept exact: int when integral, float otherwise (fractional shares exist). Prices and
    dollar values are always float.
  * Non-derivative and derivative tables, transactions and holdings are separate (`table`, `kind`).
    `seq` is the position in the XML within (table, kind), starting at 1.
  * A field can hold only a footnote and no value (e.g. a price given in a footnote): value None,
    footnotes kept.

Usage
-----
    from qfref.form4 import parse_form4, to_frame, price_range, check_form4, CODES
    doc = parse_form4("/app/data/x.xml")      # path, bytes or XML text; also a full .txt submission
    doc["issuer"], doc["owners"], doc["period_of_report"], doc["aff10b5One"], doc["footnotes"]  # {"F1": text}
    rows = doc["rows"]                        # list of dicts, one per table entry
    df = to_frame(doc)                        # pandas, same columns
    sales = df[(df.table == "non_derivative") & (df.kind == "transaction") & (df.code == "S")]
    lo, hi = price_range(doc["footnotes"].get("F2", ""))   # weighted-average price band, or (None, None)
    print(check_form4(doc))                   # holdings-chain and code/direction warnings

Run this file to execute the self-test (synthetic XML only).
"""
from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from decimal import Decimal, InvalidOperation

# SEC Form 4 General Instructions, item 8 (transaction codes).
CODES = {
    "P": "open market or private purchase", "S": "open market or private sale",
    "V": "transaction voluntarily reported earlier than required",
    "A": "grant, award or other acquisition from the issuer (Rule 16b-3(d))",
    "D": "disposition to the issuer (Rule 16b-3(e))",
    "F": "payment of exercise price or tax liability by delivering or withholding securities",
    "I": "discretionary transaction (Rule 16b-3(f))",
    "M": "exercise or conversion of derivative security exempted under Rule 16b-3",
    "C": "conversion of derivative security", "E": "expiration of short derivative position",
    "H": "expiration (or cancellation) of long derivative position with value received",
    "O": "exercise of out-of-the-money derivative security", "X": "exercise of in-the-money or at-the-money derivative security",
    "G": "bona fide gift", "L": "small acquisition under Rule 16a-6", "W": "acquisition or disposition by will or laws of descent",
    "Z": "deposit into or withdrawal from voting trust", "J": "other acquisition or disposition (described in footnote)",
    "K": "transaction in equity swap or similar instrument", "U": "disposition pursuant to a tender of shares in a change of control",
}

_TABLES = {
    "nonDerivativeTransaction": ("non_derivative", "transaction"),
    "nonDerivativeHolding": ("non_derivative", "holding"),
    "derivativeTransaction": ("derivative", "transaction"),
    "derivativeHolding": ("derivative", "holding"),
}

# field name -> path below the row element (value is read from <value> when present)
_FIELDS = {
    "security_title": "securityTitle",
    "conversion_or_exercise_price": "conversionOrExercisePrice",
    "transaction_date": "transactionDate",
    "deemed_execution_date": "deemedExecutionDate",
    "form_type": "transactionCoding/transactionFormType",
    "code": "transactionCoding/transactionCode",
    "equity_swap": "transactionCoding/equitySwapInvolved",
    "timeliness": "transactionTimeliness",
    "shares": "transactionAmounts/transactionShares",
    "total_value": "transactionAmounts/transactionTotalValue",
    "price": "transactionAmounts/transactionPricePerShare",
    "acquired_disposed": "transactionAmounts/transactionAcquiredDisposedCode",
    "exercise_date": "exerciseDate",
    "expiration_date": "expirationDate",
    "underlying_title": "underlyingSecurity/underlyingSecurityTitle",
    "underlying_shares": "underlyingSecurity/underlyingSecurityShares",
    "underlying_value": "underlyingSecurity/underlyingSecurityValue",
    "shares_following": "postTransactionAmounts/sharesOwnedFollowingTransaction",
    "value_following": "postTransactionAmounts/valueOwnedFollowingTransaction",
    "ownership_form": "ownershipNature/directOrIndirectOwnership",
    "nature_of_ownership": "ownershipNature/natureOfOwnership",
}
_NUMERIC = {"conversion_or_exercise_price", "shares", "total_value", "price", "underlying_shares",
            "underlying_value", "shares_following", "value_following"}
_GROUP_PARENTS = {"transactionCoding": "code_footnotes", "postTransactionAmounts": "following_footnotes",
                  "ownershipNature": "ownership_footnotes", "underlyingSecurity": "underlying_footnotes"}
_MONEY = {"conversion_or_exercise_price", "total_value", "price", "underlying_value", "value_following"}
_FOOTNOTE_GROUPS = {  # output column -> fields whose footnoteIds it collects
    "price_footnotes": ["price"], "shares_footnotes": ["shares"], "code_footnotes": ["code", "form_type", "equity_swap"],
    "date_footnotes": ["transaction_date", "deemed_execution_date"], "following_footnotes": ["shares_following", "value_following"],
    "ownership_footnotes": ["ownership_form", "nature_of_ownership"], "title_footnotes": ["security_title"],
    "underlying_footnotes": ["underlying_title", "underlying_shares", "underlying_value"],
    "exercise_footnotes": ["conversion_or_exercise_price", "exercise_date", "expiration_date"],
}


def _number(text):
    """int when integral, float otherwise, None when empty or not a number."""
    if text is None:
        return None
    t = text.strip().replace(",", "").replace("$", "")
    if not t:
        return None
    try:
        d = Decimal(t)
    except InvalidOperation:
        return None
    return int(d) if d == d.to_integral_value() else float(d)


def _fid_sort(fid):
    m = re.search(r"\d+", fid)
    return (int(m.group()) if m else 10**9, fid)


def _strip_ns(root):
    for el in root.iter():
        if isinstance(el.tag, str) and "}" in el.tag:
            el.tag = el.tag.split("}", 1)[1]
    return root


def _load(src):
    if isinstance(src, bytes):
        text = src.decode("utf-8", "replace")
    elif isinstance(src, str) and src.lstrip().startswith("<"):
        text = src
    else:
        with open(src, "rb") as f:
            text = f.read().decode("utf-8", "replace")
    m = re.search(r"<ownershipDocument.*?</ownershipDocument>", text, re.S)
    if not m:
        raise ValueError("no <ownershipDocument> element found")
    return _strip_ns(ET.fromstring(m.group(0)))


def _text(el):
    return " ".join("".join(el.itertext()).split()) if el is not None else None


def _field(row, path):
    """(value text or None, [footnote ids]) for one field."""
    el = row.find(path)
    if el is None:
        return None, []
    fids = [f.get("id") for f in el.iter("footnoteId") if f.get("id")]
    v = el.find("value")
    if v is not None:
        val = _text(v)
    elif len(el) == 0:  # plain element (e.g. transactionCode)
        val = _text(el)
    else:
        val = None
    return (val if val else None), fids


def parse_form4(src) -> dict:
    """Parse one ownership document. Returns header fields, footnotes {id: text} and `rows`."""
    root = _load(src)
    g = lambda p: (_text(root.find(p)) or None)
    owners = []
    for ro in root.findall("reportingOwner"):
        rel = ro.find("reportingOwnerRelationship")
        flags = {}
        if rel is not None:
            for k in ("isDirector", "isOfficer", "isTenPercentOwner", "isOther"):
                flags[k] = (_text(rel.find(k)) or "0").strip().lower() in ("1", "true")
            flags["officerTitle"] = _text(rel.find("officerTitle")) or None
        owners.append({"cik": _text(ro.find("reportingOwnerId/rptOwnerCik")),
                       "name": _text(ro.find("reportingOwnerId/rptOwnerName")), **flags})
    footnotes = {f.get("id"): _text(f) for f in root.findall("footnotes/footnote")}
    aff = g("aff10b5One")
    doc = {
        "document_type": g("documentType"), "schema_version": g("schemaVersion"),
        "period_of_report": g("periodOfReport"), "date_of_original_submission": g("dateOfOriginalSubmission"),
        "issuer": {"cik": g("issuer/issuerCik"), "name": g("issuer/issuerName"), "ticker": g("issuer/issuerTradingSymbol")},
        "owners": owners,
        "aff10b5One": None if aff is None else aff.strip().lower() in ("1", "true"),
        "remarks": g("remarks"), "footnotes": footnotes, "rows": [],
    }
    for parent in ("nonDerivativeTable", "derivativeTable"):
        counters = {}
        tbl = root.find(parent)
        if tbl is None:
            continue
        for row in tbl:
            if row.tag not in _TABLES:
                continue
            table, kind = _TABLES[row.tag]
            counters[kind] = counters.get(kind, 0) + 1
            rec = {"table": table, "kind": kind, "seq": counters[kind]}
            fids_by_field = {}
            for name, path in _FIELDS.items():
                val, fids = _field(row, path)
                rec[name] = _number(val) if name in _NUMERIC else val
                if name in _MONEY and rec[name] is not None:
                    rec[name] = float(rec[name])  # prices and values always float; share counts int when integral
                fids_by_field[name] = fids
            for col, names in _FOOTNOTE_GROUPS.items():
                ids = {f for n in names for f in fids_by_field[n]}
                # a footnoteId placed directly on a grouping element (e.g. <transactionCoding>) belongs to that group
                ids |= {f.get("id") for p, c in _GROUP_PARENTS.items() if c == col and row.find(p) is not None
                        for f in row.find(p).findall("footnoteId") if f.get("id")}
                rec[col] = sorted(ids, key=_fid_sort)
            rec["amounts_footnotes"] = sorted({f.get("id") for f in row.findall("transactionAmounts/footnoteId") if f.get("id")}, key=_fid_sort)
            rec["all_footnotes"] = sorted({f for x in fids_by_field.values() for f in x}
                                          | {f.get("id") for f in row.iter("footnoteId") if f.get("id")}, key=_fid_sort)
            sh, px = rec["shares"], rec["price"]
            rec["gross_value"] = sh * px if isinstance(sh, (int, float)) and isinstance(px, (int, float)) else None
            doc["rows"].append(rec)
    return doc


def to_frame(doc):
    """The rows as a pandas DataFrame, with issuer / owner / filing columns repeated on every row."""
    import pandas as pd
    df = pd.DataFrame(doc["rows"])
    if df.empty:
        return df
    owner = doc["owners"][0]["name"] if doc["owners"] else None
    df.insert(0, "ticker", doc["issuer"]["ticker"])
    df.insert(0, "issuer_name", doc["issuer"]["name"])
    df.insert(2, "reporting_owner_name", owner)
    for c in ("shares", "shares_following", "underlying_shares"):  # keep ints as ints where every value is integral
        if c in df and df[c].notna().all() and all(isinstance(v, int) for v in df[c]):
            df[c] = df[c].astype("int64")
    return df


_RANGE = re.compile(
    r"(?:rang\w*\s+from|from|between)\s+(?:a\s+low\s+of\s+)?\$?\s*(\d[\d,]*(?:\.\d+)?)\s*"
    r"(?:to|and|through|-|–)\s*(?:a\s+high\s+of\s+)?\$?\s*(\d[\d,]*(?:\.\d+)?)", re.I)


def price_range(footnote_text: str):
    """(low, high) of a weighted-average price band stated in a footnote, or (None, None).

    Matches 'ranging from $175.240 to $176.170', 'prices between $10.00 and $10.50', 'from $3.17 to $3.30'.
    Only a range whose low <= high is returned."""
    for m in _RANGE.finditer(footnote_text or ""):
        lo, hi = float(m.group(1).replace(",", "")), float(m.group(2).replace(",", ""))
        if lo <= hi:
            return lo, hi
    return None, None


_HELD_BY = re.compile(
    r"\b(?:held|owned)\s+(?:directly\s+|of\s+record\s+|indirectly\s+)?(?:by|through)\s+(?:the\s+)?"
    r"(.+?)(?=,|;|\.(?:\s|$)|\s+\(|\s+of\s+which|\s+for\s+which|\s+over\s+which|\s+in\s+which|\s+whose|$)", re.I)


_TRUSTEE_OF = re.compile(r"\btrustees?\s+of\s+(?:the\s+)?(.+?)(?=\s+u/a/d\b|\s+dated\b|,|;|\.(?:\s|$)|\s+\(|$)", re.I)
_ENTITY_SUFFIX = re.compile(r"^,?\s*(?:LLC|L\.L\.C\.|Inc\.?|L\.?P\.?|Ltd\.?)(?![A-Za-z])", re.I)


def entity_from_footnotes(nature, footnote_texts):
    """A candidate holder name when natureOfOwnership is missing or only points to a footnote.

    Returns `nature` unchanged unless it is None or mentions 'footnote'; then, from the first footnote with a
    'held by X' / 'owned by X' phrase: the trust Y when X reads 'A, Trustee of Y', else X (up to the next comma,
    period or relative clause, keeping a ', LLC' / ', Inc.' suffix; a trailing 'u/a/d ...' date is dropped).
    An indefinite holder ('a trust of which ...') or the reporting person ('held directly by the reporting
    person in GRATs') gives None. This is a text heuristic: print the footnote
    next to the result and check it; the task may want its own label."""
    if nature and "footnote" not in nature.lower():
        return nature
    for t in footnote_texts:
        m = _HELD_BY.search(t or "")
        if not m:
            continue
        rest = t[m.start(1):]
        tr = _TRUSTEE_OF.search(rest[:300])
        name = m.group(1)
        suffix = _ENTITY_SUFFIX.match(t[m.end(1):])
        if suffix:
            name += suffix.group(0)
        if tr and tr.start() <= len(name) + 3:
            name = tr.group(1)
        name = re.sub(r"\s+u/a/d\b.*$", "", name.strip(), flags=re.I).strip()
        if re.match(r"(?:a|an)\s", name, re.I) or re.search(r"\breporting\s+person\b", name, re.I):
            return None  # not a name: an indefinite holder, or the reporting person him/herself
        return name
    return None


def direct_labels(docs):
    """natureOfOwnership texts that the given documents put on DIRECT (D) rows, with counts.

    Most filers leave the nature empty for direct holdings; some write a label. If the task does not name
    the label for direct rows, these are the inputs' own words for it."""
    out = {}
    for d in docs:
        for r in d["rows"]:
            if r["ownership_form"] == "D" and r["nature_of_ownership"]:
                out[r["nature_of_ownership"]] = out.get(r["nature_of_ownership"], 0) + 1
    return out


def ownership_label(row, direct_label):
    """Bucket label: natureOfOwnership when given, else `direct_label` for D rows (required, you choose it),
    else None (an indirect row without a nature: resolve it from its ownership_footnotes)."""
    if row["nature_of_ownership"]:
        return row["nature_of_ownership"]
    if row["ownership_form"] == "D":
        return direct_label
    return None


def check_form4(doc) -> list[str]:
    """Consistency warnings (not errors; read each one):
    * within one bucket (table, security, ownership form, nature, ownership footnotes) consecutive transactions should satisfy
      following_prev + signed shares == following_cur (A adds, D subtracts);
    * code S/F/D normally pairs with D (disposed), code P/A/M/C/X with A (acquired)."""
    warns = []
    last = {}
    for r in doc["rows"]:
        if r["kind"] != "transaction":
            continue
        key = (r["table"], r["security_title"], r["ownership_form"], r["nature_of_ownership"], tuple(r["ownership_footnotes"]))
        sh, fol, ad = r["shares"], r["shares_following"], r["acquired_disposed"]
        if key in last and all(isinstance(x, (int, float)) for x in (sh, fol, last[key])) and ad in ("A", "D"):
            expect = last[key] + (sh if ad == "A" else -sh)
            if abs(expect - fol) > 1e-6 * max(1.0, abs(fol)):
                warns.append(f"{r['table']} #{r['seq']} {key[1]!r} {key[2]}/{key[3]}: previous following "
                             f"{last[key]} {'+' if ad == 'A' else '-'} {sh} = {expect}, reported {fol}")
        if isinstance(fol, (int, float)):
            last[key] = fol
        code = r["code"]
        if code in ("S", "F", "D") and ad == "A" or code in ("P", "A", "M", "C", "X") and ad == "D" and r["table"] == "non_derivative":
            warns.append(f"{r['table']} #{r['seq']}: code {code} with acquired/disposed {ad}")
    return warns


# ----------------------------------------------------------------------------- self-test
_SAMPLE = """<?xml version="1.0"?>
<ownershipDocument>
 <schemaVersion>X0508</schemaVersion><documentType>4</documentType><periodOfReport>2030-01-02</periodOfReport>
 <issuer><issuerCik>0000000001</issuerCik><issuerName>Example Corp</issuerName><issuerTradingSymbol>EXC</issuerTradingSymbol></issuer>
 <reportingOwner><reportingOwnerId><rptOwnerCik>0000000002</rptOwnerCik><rptOwnerName>Doe Jane</rptOwnerName></reportingOwnerId>
  <reportingOwnerRelationship><isDirector>1</isDirector><isOfficer>0</isOfficer></reportingOwnerRelationship></reportingOwner>
 <aff10b5One>1</aff10b5One>
 <nonDerivativeTable>
  <nonDerivativeTransaction><securityTitle><value>Common Stock</value></securityTitle>
   <transactionDate><value>2030-01-02</value></transactionDate>
   <transactionCoding><transactionFormType>4</transactionFormType><transactionCode>S</transactionCode>
    <equitySwapInvolved>0</equitySwapInvolved><footnoteId id="F1"/></transactionCoding>
   <transactionAmounts><transactionShares><value>100</value></transactionShares>
    <transactionPricePerShare><value>10.25</value><footnoteId id="F2"/></transactionPricePerShare>
    <transactionAcquiredDisposedCode><value>D</value></transactionAcquiredDisposedCode></transactionAmounts>
   <postTransactionAmounts><sharesOwnedFollowingTransaction><value>900</value><footnoteId id="F3"/></sharesOwnedFollowingTransaction></postTransactionAmounts>
   <ownershipNature><directOrIndirectOwnership><value>D</value></directOrIndirectOwnership></ownershipNature></nonDerivativeTransaction>
  <nonDerivativeTransaction><securityTitle><value>Common Stock</value></securityTitle>
   <transactionDate><value>2030-01-02</value></transactionDate>
   <transactionCoding><transactionFormType>4</transactionFormType><transactionCode>S</transactionCode><equitySwapInvolved>0</equitySwapInvolved></transactionCoding>
   <transactionAmounts><transactionShares><value>50.5</value></transactionShares>
    <transactionPricePerShare><footnoteId id="F4"/></transactionPricePerShare>
    <transactionAcquiredDisposedCode><value>D</value></transactionAcquiredDisposedCode></transactionAmounts>
   <postTransactionAmounts><sharesOwnedFollowingTransaction><value>800</value></sharesOwnedFollowingTransaction></postTransactionAmounts>
   <ownershipNature><directOrIndirectOwnership><value>D</value></directOrIndirectOwnership></ownershipNature></nonDerivativeTransaction>
  <nonDerivativeHolding><securityTitle><value>Common Stock</value></securityTitle>
   <postTransactionAmounts><sharesOwnedFollowingTransaction><value>5000</value></sharesOwnedFollowingTransaction></postTransactionAmounts>
   <ownershipNature><directOrIndirectOwnership><value>I</value></directOrIndirectOwnership>
    <natureOfOwnership><value>See footnote</value><footnoteId id="F5"/></natureOfOwnership></ownershipNature></nonDerivativeHolding>
 </nonDerivativeTable>
 <derivativeTable>
  <derivativeTransaction><securityTitle><value>Stock Option (right to buy)</value></securityTitle>
   <conversionOrExercisePrice><value>5</value></conversionOrExercisePrice>
   <transactionDate><value>2030-01-02</value></transactionDate>
   <transactionCoding><transactionFormType>4</transactionFormType><transactionCode>M</transactionCode><equitySwapInvolved>0</equitySwapInvolved></transactionCoding>
   <transactionAmounts><transactionShares><value>1000</value></transactionShares><transactionPricePerShare><value>0</value></transactionPricePerShare>
    <transactionAcquiredDisposedCode><value>D</value></transactionAcquiredDisposedCode></transactionAmounts>
   <expirationDate><value>2035-01-01</value></expirationDate>
   <underlyingSecurity><underlyingSecurityTitle><value>Common Stock</value></underlyingSecurityTitle><underlyingSecurityShares><value>1000</value></underlyingSecurityShares></underlyingSecurity>
   <postTransactionAmounts><sharesOwnedFollowingTransaction><value>0</value></sharesOwnedFollowingTransaction></postTransactionAmounts>
   <ownershipNature><directOrIndirectOwnership><value>D</value></directOrIndirectOwnership></ownershipNature></derivativeTransaction>
 </derivativeTable>
 <footnotes>
  <footnote id="F1">Effected pursuant to a Rule 10b5-1 trading plan.</footnote>
  <footnote id="F2">Weighted-average price; sold in multiple transactions at prices ranging from $10.00 to $10.50, inclusive.</footnote>
  <footnote id="F3">Includes 20 shares acquired under the ESPP.</footnote>
  <footnote id="F4">The price was $10.10 per share.</footnote>
  <footnote id="F5">These shares are held by the Doe Family Trust, of which the reporting person is trustee.</footnote>
 </footnotes>
</ownershipDocument>"""



# v20110: record calls for the graph router (see _trace.py); behaviour is unchanged.
try:
    from qfref._trace import traced as _traced
except ImportError:  # run as a plain script
    _traced = None
if _traced is not None:
    parse_form4 = _traced(parse_form4)
    to_frame = _traced(to_frame)
    check_form4 = _traced(check_form4, check=True)

def _selftest():
    d = parse_form4(_SAMPLE)
    rows = d["rows"]
    assert [(r["table"], r["kind"], r["seq"]) for r in rows] == [
        ("non_derivative", "transaction", 1), ("non_derivative", "transaction", 2),
        ("non_derivative", "holding", 1), ("derivative", "transaction", 1)]
    r0, r1, h, dv = rows
    assert r0["price_footnotes"] == ["F2"] and r0["code_footnotes"] == ["F1"] and r0["following_footnotes"] == ["F3"]
    assert r0["ownership_footnotes"] == [] and r0["nature_of_ownership"] is None and r0["ownership_form"] == "D"
    assert r0["shares"] == 100 and isinstance(r0["shares"], int) and r0["price"] == 10.25 and r0["gross_value"] == 1025.0
    assert r1["shares"] == 50.5 and r1["price"] is None and r1["price_footnotes"] == ["F4"] and r1["gross_value"] is None
    assert h["nature_of_ownership"] == "See footnote" and h["ownership_footnotes"] == ["F5"] and h["shares_following"] == 5000
    assert entity_from_footnotes(h["nature_of_ownership"], [d["footnotes"]["F5"]]) == "Doe Family Trust"
    assert entity_from_footnotes("By Spouse", ["held by X"]) == "By Spouse"
    assert entity_from_footnotes(None, ["Consists of shares held by Acme Trust Company, LLC, Trustee of The Roe Trust II u/a/d 1/2/2020, over which"]) == "Roe Trust II"
    assert entity_from_footnotes(None, ["Shares held by Acme Partners, L.P. (the Fund)."]) == "Acme Partners, L.P."
    assert entity_from_footnotes(None, ["Shares held by a trust of which the reporting person is trustee."]) is None
    assert entity_from_footnotes("See Footnote", ["5 shares are held directly by the reporting person in GRATs, for which"]) is None
    assert dv["underlying_shares"] == 1000 and dv["conversion_or_exercise_price"] == 5 and dv["code"] == "M"
    assert price_range(d["footnotes"]["F2"]) == (10.0, 10.5) and price_range(d["footnotes"]["F4"]) == (None, None)
    assert d["aff10b5One"] is True and d["issuer"]["ticker"] == "EXC" and d["owners"][0]["isDirector"] is True
    assert ownership_label(r0, "Direct") == "Direct" and ownership_label(h, "Direct") == "See footnote"
    assert direct_labels([d]) == {}
    w = check_form4(d)  # 900 - 50.5 = 849.5, reported 800 -> one chain warning
    assert len(w) == 1 and "849.5" in w[0], w
    print("form4 self-test passed")


if __name__ == "__main__":
    _selftest()
