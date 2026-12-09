"""XBRL filings (inline-XBRL .htm, a classic instance .xml, or an EDGAR -xbrl.zip bundle) -> small long tables.

General reader, not tied to any task. Standard library only for parsing (html.parser, xml.etree, zipfile,
decimal); results are pandas DataFrames.

Two tables come out of one document:
  facts(path)  one row per tagged fact:
      concept, value, vtype, unit, period_start, period_end, period_type, days, dims, decimals, scale, raw,
      context, fact_id, hidden
      * value = sign * lexical number * 10**scale, computed in Decimal; vtype 'int' when that is integral,
        else 'float' (e.g. a 31.8% tagged with scale -2 is the float 0.318). `decimals` is accuracy only and
        is never applied. Text facts have vtype 'text' (value cut to 300 characters; text_of() gives all),
        'bool' (check boxes, fixed-true/false) or 'date' (ISO yyyy-mm-dd).
      * dims is '' for the entity-wide fact, else 'Axis=Member; ...' (local names, sorted). A dimensional
        fact is a segment / class / member value, not the consolidated total.
      * period_end is the instant for instant facts; days = duration length (365ish = fiscal year).
  cells(path)  one row per number in an HTML table (inline-XBRL documents only):
      table, row, section, label, column, text, value, pct, concept, tagged_value, unit_note
      * spacer columns, '$' cells and ')' / '%' fragments are merged; header rows (years, 'Total',
        'Square Feet') become `column`, never a value; '(1,234)' is -1234; '—' is value 0 with text '—'.
      * label = the row's first text cell; section = the last label-only row above it (e.g. 'Walmart U.S.').
      * value is the DISPLAYED number: no table multiplier applied. unit_note = '(Amounts in millions ...)'
        style text found just above or in the table; notes_after(path, table) gives the text right after it
        (footnotes such as '(2) Square feet in thousands'). Apply a multiplier yourself, once.
      * concept / tagged_value: when the cell holds a tagged fact, its concept and fully scaled value.

Keep the context small: never print a whole frame. Filter first, then print a few columns:
    from qfref.xbrl_facts import facts, pick, search, cells, find_tables, show_table, notes_after, text_of
    f = facts("/app/data/x-xbrl.zip")                 # cached per path
    search(f, "PublicFloat")                          # concepts matching a word, with counts
    pick(f, "dei:EntityPublicFloat")                  # rows of one concept (all contexts), compact
    pick(f, "us-gaap:Revenues", dims="", days=(350, 380))   # entity-wide, annual only
    c = cells("/app/data/x-xbrl.zip")
    find_tables(c, "Supercenters", "Square Feet")     # table ids whose text contains every word
    print(show_table(c, 41))                          # label x column grid of one table, compact
    c[(c.table == 41) & c.label.str.contains("Supercenters")][["section", "label", "column", "value"]]

Run this file to execute the self-test (synthetic documents only).
"""
from __future__ import annotations

import html
import io
import re
import xml.etree.ElementTree as ET
import zipfile
from datetime import date
from decimal import Decimal, InvalidOperation
from html.parser import HTMLParser

_CACHE: dict = {}
_TEXT_CAP = 300

# ----------------------------------------------------------------------------- loading
_LINKBASE = re.compile(r"_(cal|def|lab|pre|ref)\.xml$", re.I)


def _read_main(path, member=None):
    """(kind, name, text) of the main document: kind 'ixbrl' or 'instance'."""
    p = str(path)
    if p.lower().endswith(".zip"):
        with zipfile.ZipFile(p) as z:
            names = z.namelist()
            if member:
                names = [member]
            cands = []
            for n in names:
                low = n.lower()
                if low.endswith((".htm", ".html", ".xhtml")):
                    raw = z.read(n)
                    if b"inlineXBRL" in raw[:20000] or b"<ix:header" in raw:
                        cands.append((len(raw), "ixbrl", n, raw))
                elif low.endswith(".xml") and not _LINKBASE.search(low):
                    raw = z.read(n)
                    if b"xbrl" in raw[:5000] and b"contextRef" in raw:
                        cands.append((len(raw), "instance", n, raw))
            if not cands:
                raise ValueError(f"no inline-XBRL document or XBRL instance in {p}")
            cands.sort(key=lambda c: (c[1] != "ixbrl", -c[0]))  # inline first, then the largest
            _, kind, n, raw = cands[0]
            return kind, n, raw.decode("utf-8", "replace")
    with open(p, "rb") as f:
        raw = f.read()
    text = raw.decode("utf-8", "replace")
    kind = "instance" if p.lower().endswith(".xml") and "<ix:header" not in text else "ixbrl"
    return kind, p, text


def labels(path) -> dict:
    """{concept: standard label} from the bundle's _lab.xml (empty dict when there is none)."""
    p = str(path)
    if not p.lower().endswith(".zip"):
        return {}
    out = {}
    with zipfile.ZipFile(p) as z:
        for n in z.namelist():
            if not n.lower().endswith("_lab.xml"):
                continue
            root = ET.fromstring(z.read(n))
            loc, lab, arc = {}, {}, []
            for el in root.iter():
                tag = el.tag.split("}")[-1]
                lbl = el.get("{http://www.w3.org/1999/xlink}label")
                if tag == "loc":
                    href = el.get("{http://www.w3.org/1999/xlink}href", "")
                    loc[lbl] = href.split("#")[-1].replace("_", ":", 1)
                elif tag == "label" and el.get("{http://www.w3.org/1999/xlink}role", "").endswith("/label"):
                    lab[lbl] = (el.text or "").strip()
                elif tag == "labelArc":
                    arc.append((el.get("{http://www.w3.org/1999/xlink}from"), el.get("{http://www.w3.org/1999/xlink}to")))
            for a, b in arc:
                if a in loc and b in lab:
                    out.setdefault(loc[a], lab[b])
    return out


# ----------------------------------------------------------------------------- value transforms
_WORDS = {w: i for i, w in enumerate("zero one two three four five six seven eight nine ten eleven twelve thirteen "
                                     "fourteen fifteen sixteen seventeen eighteen nineteen".split())}
_WORDS.update({w: 10 * (i + 2) for i, w in enumerate("twenty thirty forty fifty sixty seventy eighty ninety".split())})
_WORDS.update({"no": 0, "none": 0})
_MULT = {"hundred": 100, "thousand": 1000, "million": 10**6, "billion": 10**9}
_MONTHS = {m: i + 1 for i, m in enumerate("jan feb mar apr may jun jul aug sep oct nov dec".split())}


def _words_to_int(t):
    total = cur = 0
    seen = False
    for w in re.findall(r"[a-z]+", t.lower()):
        if w in _WORDS:
            cur += _WORDS[w]
            seen = True
        elif w in _MULT:
            cur = max(cur, 1) * _MULT[w]
            if _MULT[w] >= 1000:
                total, cur = total + cur, 0
            seen = True
        elif w != "and":
            return None
    return total + cur if seen else None


def _fmt(fmt):
    return (fmt or "").split(":")[-1].replace("-", "").lower()


def _num_lexical(text, fmt):
    """Decimal of the displayed magnitude under the ixt format, or None."""
    f = _fmt(fmt)
    t = (text or "").strip().replace(" ", " ")
    if f in ("zerodash", "fixedzero", "numdash") or (f == "" and t in ("-", "—", "–")):
        return Decimal(0)
    if f == "numwordsen":
        v = _words_to_int(t)
        return None if v is None else Decimal(v)
    if f in ("numcommadecimal", "numcommadot"):
        t = t.replace(".", "").replace(" ", "").replace(",", ".")
    else:  # numdotdecimal and no format
        t = t.replace(",", "").replace(" ", "")
    t = t.strip("()$€£")
    try:
        return Decimal(t)
    except InvalidOperation:
        return None


def _date(text, fmt):
    f, t = _fmt(fmt), " ".join((text or "").replace(" ", " ").split())
    try:
        if "monthname" in f:
            m = re.search(r"([A-Za-z]{3,9})\.?\s*(\d{1,2})?(?:st|nd|rd|th)?,?\s*(\d{4})", t)
            if f.startswith("datedaymonthname"):
                m2 = re.search(r"(\d{1,2})\s*([A-Za-z]{3,9})\.?,?\s*(\d{4})", t)
                if m2:
                    return date(int(m2.group(3)), _MONTHS[m2.group(2)[:3].lower()], int(m2.group(1))).isoformat()
            if m and m.group(2):
                return date(int(m.group(3)), _MONTHS[m.group(1)[:3].lower()], int(m.group(2))).isoformat()
        nums = [int(x) for x in re.findall(r"\d+", t)]
        if len(nums) == 3:
            if f.startswith("dateyearmonthday"):
                y, mo, d = nums
            elif f.startswith("datedaymonthyear"):
                d, mo, y = nums
            else:
                mo, d, y = nums
            return date(y if y > 99 else 2000 + y, mo, d).isoformat()
    except (KeyError, ValueError):
        return None
    return None


def _typed(dec):
    return int(dec) if dec == dec.to_integral_value() else float(dec)


# ----------------------------------------------------------------------------- inline-XBRL parser
_BLOCK = {"p", "div", "br", "tr", "li", "h1", "h2", "h3", "h4", "h5", "h6", "table"}


class _IX(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.contexts, self.units, self.facts, self.conts = {}, {}, [], {}
        self.text = []  # visible text outside tables, as chunks
        self.tables = []  # {"rows": [[cell]], "before": str, "after_pos": int}
        self._tstack = []
        self._fstack = []  # open fact dicts (and continuation dicts)
        self._ctx = self._unit = None
        self._cap = None  # (kind, buffer) for context/unit sub-elements
        self._hidden = 0
        self._exclude = 0
        self._skip = 0
        self._stack = []  # (tag, flags) to unwind hidden/skip correctly

    # -- helpers
    def _emit(self, s):
        if self._skip:
            return
        if self._cap is not None:
            self._cap[1].append(s)
        if not self._exclude:
            for f in self._fstack:
                f["buf"].append(s)
        if self._hidden:
            return
        if self._tstack:
            t = self._tstack[-1]
            if t["rows"] and t["rows"][-1] and t["incell"]:
                t["rows"][-1][-1]["parts"].append(s)
        else:
            self.text.append(s)

    def handle_starttag(self, tag, attrs):
        a = {k: (v if v is not None else "") for k, v in attrs}
        flags = 0
        if tag in ("script", "style", "head") and not self.contexts:
            pass
        if tag in ("script", "style"):
            self._skip += 1
            flags |= 1
        style = a.get("style", "").replace(" ", "").lower()
        if tag == "ix:hidden" or "display:none" in style:
            self._hidden += 1
            flags |= 2
        if tag == "ix:exclude":
            self._exclude += 1
            flags |= 4
        if tag != "br" and tag not in ("img", "hr", "meta", "link", "input"):
            self._stack.append((tag, flags))
        if tag in _BLOCK and not self._tstack:
            self.text.append("\n")
        # contexts / units
        if tag == "xbrli:context":
            self._ctx = {"id": a.get("id"), "start": None, "end": None, "instant": None, "dims": []}
        elif tag in ("xbrli:startdate", "xbrli:enddate", "xbrli:instant") and self._ctx is not None:
            self._cap = (tag.split(":")[1], [])
        elif tag in ("xbrldi:explicitmember", "xbrldi:typedmember") and self._ctx is not None:
            self._cap = ("dim:" + a.get("dimension", ""), [])
        elif tag == "xbrli:unit":
            self._unit = {"id": a.get("id"), "num": [], "den": [], "side": "num"}
        elif tag == "xbrli:unitdenominator" and self._unit is not None:
            self._unit["side"] = "den"
        elif tag == "xbrli:measure" and self._unit is not None:
            self._cap = ("measure", [])
        # facts
        elif tag in ("ix:nonfraction", "ix:nonnumeric", "ix:fraction"):
            f = {"tag": tag, "name": a.get("name"), "context": a.get("contextref"), "unit": a.get("unitref"),
                 "decimals": a.get("decimals"), "scale": a.get("scale") or "0", "sign": a.get("sign"),
                 "format": a.get("format"), "id": a.get("id"), "continued_at": a.get("continuedat"),
                 "nil": a.get("xsi:nil", "").lower() == "true", "hidden": bool(self._hidden), "buf": []}
            self._fstack.append(f)
            self.facts.append(f)
            if self._tstack and self._tstack[-1]["rows"] and self._tstack[-1]["rows"][-1] and self._tstack[-1]["incell"]:
                self._tstack[-1]["rows"][-1][-1]["facts"].append(f)
        elif tag == "ix:continuation":
            c = {"tag": tag, "id": a.get("id"), "continued_at": a.get("continuedat"), "buf": []}
            self.conts[c["id"]] = c
            self._fstack.append(c)
        # tables
        elif tag == "table":
            self._tstack.append({"rows": [], "incell": False, "before": "".join(self.text[-60:])[-400:],
                                 "after_pos": None})
        elif tag == "tr" and self._tstack:
            self._tstack[-1]["rows"].append([])
        elif tag in ("td", "th") and self._tstack:
            t = self._tstack[-1]
            if not t["rows"]:
                t["rows"].append([])
            try:
                span = max(1, min(int(a.get("colspan", "1") or 1), 50))
            except ValueError:
                span = 1
            t["rows"][-1].append({"parts": [], "span": span, "facts": []})
            t["incell"] = True
        elif tag == "br" and self._tstack and self._tstack[-1]["incell"]:
            self._emit(" ")

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag not in ("br", "img", "hr", "meta", "link", "input"):
            self.handle_endtag(tag)

    def handle_endtag(self, tag):
        if tag == "xbrli:context" and self._ctx is not None:
            self.contexts[self._ctx["id"]] = self._ctx
            self._ctx = None
        elif tag in ("xbrli:startdate", "xbrli:enddate", "xbrli:instant") and self._cap:
            self._ctx[self._cap[0].replace("date", "")] = "".join(self._cap[1]).strip()
            self._cap = None
        elif tag in ("xbrldi:explicitmember", "xbrldi:typedmember") and self._cap:
            self._ctx["dims"].append((self._cap[0][4:], " ".join("".join(self._cap[1]).split())))
            self._cap = None
        elif tag == "xbrli:measure" and self._cap and self._unit is not None:
            self._unit[self._unit["side"]].append("".join(self._cap[1]).strip())
            self._cap = None
        elif tag == "xbrli:unit" and self._unit is not None:
            self.units[self._unit["id"]] = self._unit
            self._unit = None
        elif tag in ("ix:nonfraction", "ix:nonnumeric", "ix:fraction", "ix:continuation"):
            for i in range(len(self._fstack) - 1, -1, -1):
                if self._fstack[i]["tag"] == tag:
                    del self._fstack[i]
                    break
        elif tag in ("td", "th") and self._tstack:
            self._tstack[-1]["incell"] = False
        elif tag == "table" and self._tstack:
            t = self._tstack.pop()
            t["after_pos"] = len(self.text)
            self.tables.append(t)
        # unwind flags
        for i in range(len(self._stack) - 1, -1, -1):
            if self._stack[i][0] == tag:
                for _, fl in self._stack[i:]:
                    if fl & 1:
                        self._skip -= 1
                    if fl & 2:
                        self._hidden -= 1
                    if fl & 4:
                        self._exclude -= 1
                del self._stack[i:]
                break
        if tag in _BLOCK and not self._tstack:
            self.text.append("\n")

    def handle_data(self, data):
        self._emit(data)


def _unit_str(u):
    if not u:
        return None
    loc = lambda m: m.split(":")[-1]
    s = "*".join(loc(m) for m in u["num"])
    return s + ("/" + "*".join(loc(m) for m in u["den"]) if u["den"] else "")


def _short(q):
    return q.split(":")[-1] if q else q


def _period(ctx):
    if ctx is None:
        return None, None, None, None
    if ctx.get("instant"):
        return None, ctx["instant"], "instant", 0
    s, e = ctx.get("start"), ctx.get("end")
    try:
        days = (date.fromisoformat(e) - date.fromisoformat(s)).days + 1 if s and e else None
    except ValueError:
        days = None
    return s, e, "duration", days


def _fact_row(f, contexts, units, conts):
    text = "".join(f["buf"])
    nxt, seen = f.get("continued_at"), set()
    while nxt and nxt in conts and nxt not in seen:  # nonNumeric continuation chain
        seen.add(nxt)
        text += " " + "".join(conts[nxt]["buf"])
        nxt = conts[nxt]["continued_at"]
    text = " ".join(text.split())
    ctx = contexts.get(f["context"])
    start, end, ptype, days = _period(ctx)
    dims = "; ".join(sorted(f"{_short(d)}={_short(m)}" for d, m in (ctx["dims"] if ctx else [])))
    row = {"concept": f["name"], "unit": _unit_str(units.get(f["unit"])), "period_start": start, "period_end": end,
           "period_type": ptype, "days": days, "dims": dims, "decimals": f.get("decimals"), "scale": f.get("scale"),
           "raw": text[:80], "context": f["context"], "fact_id": f.get("id"), "hidden": f.get("hidden", False)}
    fmt = _fmt(f.get("format"))
    if f["tag"] == "ix:nonfraction":
        if f["nil"]:
            row.update(value=None, vtype="nil")
        else:
            lex = _num_lexical(text, f.get("format"))
            if lex is None:
                row.update(value=text[:_TEXT_CAP], vtype="text")
            else:
                try:
                    sc = int(f.get("scale") or 0)
                except ValueError:
                    sc = 0
                v = lex.scaleb(sc) * (-1 if f.get("sign") == "-" else 1)
                tv = _typed(v)
                row.update(value=tv, vtype="int" if isinstance(tv, int) else "float")
    else:
        if fmt in ("boolballotbox", "booleanballotbox"):
            row.update(value=("☒" in text or "☑" in text), vtype="bool")
        elif fmt in ("fixedtrue", "booleantrue"):
            row.update(value=True, vtype="bool")
        elif fmt in ("fixedfalse", "booleanfalse"):
            row.update(value=False, vtype="bool")
        elif fmt.startswith("date") and _date(text, fmt):
            row.update(value=_date(text, fmt), vtype="date")
        else:
            row.update(value=text[:_TEXT_CAP], vtype="text")
        row["_full"] = text
    return row


def _parse_ixbrl(text):
    p = _IX()
    p.feed(text)
    p.close()
    rows = [_fact_row(f, p.contexts, p.units, p.conts) for f in p.facts]
    return p, rows


def _parse_instance(text):
    root = ET.fromstring(text.encode("utf-8"))
    ns_x = "{http://www.xbrl.org/2003/instance}"
    contexts, units = {}, {}
    for c in root.iter(ns_x + "context"):
        d = {"id": c.get("id"), "start": None, "end": None, "instant": None, "dims": []}
        for el in c.iter():
            tag = el.tag.split("}")[-1]
            if tag in ("startDate", "endDate", "instant"):
                d[tag.replace("Date", "")] = (el.text or "").strip()
            elif tag in ("explicitMember", "typedMember"):
                d["dims"].append((el.get("dimension"), " ".join("".join(el.itertext()).split())))
        contexts[d["id"]] = d
    for u in root.iter(ns_x + "unit"):
        d = {"id": u.get("id"), "num": [], "den": []}
        side = "num"
        for el in u.iter():
            tag = el.tag.split("}")[-1]
            if tag == "unitDenominator":
                side = "den"
            elif tag == "measure":
                d[side].append((el.text or "").strip())
        units[d["id"]] = d
    # namespace uri -> prefix, from the root's declarations
    prefixes = {}
    for m in re.finditer(r'xmlns:([\w-]+)="([^"]+)"', text[:20000]):
        prefixes.setdefault(m.group(2), m.group(1))
    rows = []
    for el in root:
        ctx = el.get("contextRef")
        if ctx is None:
            continue
        uri, local = el.tag[1:].split("}") if el.tag.startswith("{") else ("", el.tag)
        f = {"tag": "ix:nonfraction" if el.get("unitRef") else "ix:nonnumeric", "name": f"{prefixes.get(uri, uri)}:{local}",
             "context": ctx, "unit": el.get("unitRef"), "decimals": el.get("decimals"), "scale": "0", "sign": None,
             "format": None, "id": el.get("id"), "continued_at": None,
             "nil": el.get("{http://www.w3.org/2001/XMLSchema-instance}nil") == "true",
             "buf": ["".join(el.itertext())]}
        r = _fact_row(f, contexts, units, {})
        if f["tag"] == "ix:nonfraction" and r["vtype"] == "text":  # instance numbers can carry a leading '-'
            try:
                tv = _typed(Decimal(r["raw"].strip()))
                r.update(value=tv, vtype="int" if isinstance(tv, int) else "float")
            except InvalidOperation:
                pass
        rows.append(r)
    return None, rows


def _doc(path, member=None):
    key = (str(path), member)
    if key not in _CACHE:
        kind, name, text = _read_main(path, member)
        parser, rows = _parse_ixbrl(text) if kind == "ixbrl" else _parse_instance(text)
        _CACHE[key] = {"kind": kind, "name": name, "parser": parser, "rows": rows}
    return _CACHE[key]


# ----------------------------------------------------------------------------- public: facts
_FACT_COLS = ["concept", "value", "vtype", "unit", "period_start", "period_end", "period_type", "days", "dims",
              "decimals", "scale", "raw", "context", "fact_id", "hidden"]


def facts(path, member=None, dedupe=True):
    """All tagged facts of the main document as a DataFrame (columns in the module docstring).

    dedupe drops repeats of the same (concept, context, unit, value): inline documents tag one number
    several times (cover page, statements, notes)."""
    import pandas as pd
    d = _doc(path, member)
    df = pd.DataFrame([{k: r.get(k) for k in _FACT_COLS} for r in d["rows"]], columns=_FACT_COLS)
    if dedupe and len(df):
        df = df.loc[~df.assign(_v=df["value"].astype(str)).duplicated(["concept", "context", "unit", "_v"])]
    df.attrs["document"] = d["name"]
    return df.reset_index(drop=True)


def text_of(path, fact_id, member=None):
    """Full text of one text fact (facts() cuts text values to 300 characters)."""
    for r in _doc(path, member)["rows"]:
        if r.get("fact_id") == fact_id:
            return r.get("_full", r.get("raw"))
    return None


def search(df, word, labels_map=None):
    """Concepts whose name (or standard label, when labels_map from labels() is given) contains `word`
    (case-insensitive), with fact counts and how many are entity-wide (dims == '')."""
    import pandas as pd
    w = word.lower()
    g = df.groupby("concept").agg(n=("value", "size"), entity_wide=("dims", lambda s: int((s == "").sum())))
    g = g.reset_index()
    if labels_map:
        g["label"] = g["concept"].map(labels_map).fillna("")
    mask = g["concept"].str.lower().str.contains(w, regex=False)
    if labels_map:
        mask |= g["label"].str.lower().str.contains(w, regex=False)
    return g[mask].sort_values("n", ascending=False).reset_index(drop=True) if len(g) else pd.DataFrame()


def pick(df, concept, dims=None, days=None, period_end=None, unit=None,
         cols=("concept", "value", "vtype", "unit", "period_start", "period_end", "days", "dims")):
    """Rows of one concept (exact name with prefix, or a local name), newest period first, compact columns.

    dims: None = any, '' = entity-wide only, or a substring that dims must contain ('SamsClubMember').
    days: (lo, hi) duration filter, e.g. (350, 380) for fiscal years; instants have days 0."""
    m = df["concept"].eq(concept) | df["concept"].str.split(":").str[-1].eq(concept)
    out = df[m]
    if dims is not None:
        out = out[out["dims"].eq("")] if dims == "" else out[out["dims"].str.contains(dims, regex=False)]
    if days is not None:
        out = out[out["days"].between(days[0], days[1])]
    if period_end is not None:
        out = out[out["period_end"].eq(period_end)]
    if unit is not None:
        out = out[out["unit"].eq(unit)]
    return out.sort_values(["period_end", "days"], ascending=[False, False])[list(cols)].reset_index(drop=True)


# ----------------------------------------------------------------------------- public: table cells
_NUM_CELL = re.compile(r"^\(?-?\$?\s*\(?\s*(\d[\d,]*(?:\.\d+)?|\.\d+)\s*\)?\s*%?\s*\)?$")
_DASH = {"—", "–", "-", "— ", "—%", "-%", "–%"}
_YEAR = re.compile(r"^(19|20)\d\d$")
_UNIT_NOTE = re.compile(r"\((?:[^()]*?)\b(?:amounts?\s+)?in\s+(?:thousands|millions|billions)\b[^()]*\)|"
                        r"\b(?:dollars?|amounts?|\$)\s+in\s+(?:thousands|millions|billions)\b[^.\n]*", re.I)


def _cell_text(c):
    return " ".join(html.unescape("".join(c["parts"])).replace(" ", " ").split())


def _parse_num(t):
    """(value, pct) for a displayed number; parentheses or a leading minus make it negative."""
    s = t.replace(" ", "")
    if s in _DASH:
        return 0, s.endswith("%")
    m = _NUM_CELL.match(s)
    if not m:
        return None, False
    v = _typed(Decimal(m.group(1).replace(",", "")))
    neg = s.startswith("(") or s.startswith("-") or s.startswith("$(") or s.endswith(")") and "(" in s
    return (-v if neg else v), s.endswith("%") or s.endswith("%)")


def _grid(rows):
    """Expand colspans: list of rows, each a list of (start, end, text, facts)."""
    out = []
    for r in rows:
        pos, cells = 0, []
        for c in r:
            cells.append((pos, pos + c["span"], _cell_text(c), c["facts"]))
            pos += c["span"]
        out.append(cells)
    return out


def _merge_fragments(cells):
    """Merge '$', '(', ')', '%' style fragments into the neighbouring number cell; drop empty cells."""
    cells = [list(c) for c in cells if c[2] != ""]
    out = []
    i = 0
    while i < len(cells):
        s, e, t, f = cells[i]
        if t in ("$", "€", "£", "(", "$(") and i + 1 < len(cells):
            cells[i + 1][0] = min(s, cells[i + 1][0])
            cells[i + 1][2] = (t if t.endswith("(") else "") + cells[i + 1][2]
            cells[i + 1][3] = f + cells[i + 1][3]
            i += 1
            continue
        if re.fullmatch(r"\)?\s*%?\s*\)?", t) and out and t:
            out[-1][1] = max(out[-1][1], e)
            out[-1][2] = out[-1][2] + t
            out[-1][3] = out[-1][3] + f
            i += 1
            continue
        out.append([s, e, t, f])
        i += 1
    return out


def _is_header_row(cells):
    """A row before the data: no row label in the first cell, every cell is text or a year."""
    if not cells:
        return True
    if cells[0][0] == 0 and _parse_num(cells[0][2])[0] is None and any(_parse_num(c[2])[0] is not None for c in cells[1:]
                                                                         if not _YEAR.match(c[2])):
        return False
    return all(_parse_num(c[2])[0] is None or _YEAR.match(c[2]) for c in cells)


def _table_cells(t_index, t, ix_rows_by_id):
    grid = [_merge_fragments(r) for r in _grid(t["rows"])]
    first_data = None
    for i, r in enumerate(grid):
        if r and not _is_header_row(r):
            first_data = i
            break
    if first_data is None:
        return []
    # rows above the first data row: a lone text cell in the label column is a section title, the rest are headers
    headers, section = [], None
    for r in grid[:first_data]:
        if len(r) == 1 and r[0][0] == 0 and _parse_num(r[0][2])[0] is None:
            section = r[0][2]
        elif r:
            headers.append(r)
    note = None
    for txt in [t["before"]] + [c[2] for r in grid[:first_data + 1] for c in r]:
        m = _UNIT_NOTE.search(txt or "")
        if m:
            note = m.group(0).strip()
    out = []
    for ri, r in enumerate(grid[first_data:], start=first_data):
        if not r:
            continue
        label_cells = [c for c in r if _parse_num(c[2])[0] is None]
        nums = [c for c in r if _parse_num(c[2])[0] is not None]
        label = label_cells[0][2] if label_cells and label_cells[0][0] <= (nums[0][0] if nums else 10**9) else None
        if not nums:
            section = label
            continue
        for s, e, txt, fl in nums:
            if label_cells and label_cells[0][0] == s:
                continue
            col = []
            for h in headers:
                over = [c[2] for c in h if c[0] < e and s < c[1]]
                if not over:  # nearest header cell to the left within 2 columns
                    left = [c for c in h if c[1] <= s and s - c[1] <= 2]
                    over = [left[-1][2]] if left else []
                col += over
            v, pct = _parse_num(txt)
            fact = next((ix_rows_by_id.get(id(f)) for f in fl if f["tag"] == "ix:nonfraction"), None)
            out.append({"table": t_index, "row": ri, "section": section, "label": label, "column": " | ".join(col),
                        "text": txt, "value": v, "pct": pct,
                        "concept": fact["concept"] if fact else None, "tagged_value": fact["value"] if fact else None,
                        "unit_note": note})
    return out


def cells(path, member=None):
    """Numbers of every HTML table as a long DataFrame (see the module docstring)."""
    import pandas as pd
    d = _doc(path, member)
    if d["kind"] != "ixbrl":
        raise ValueError("cells() needs an inline-XBRL (HTML) document; a classic instance has no tables")
    if "cells" not in d:
        p = d["parser"]
        by_id = {id(f): r for f, r in zip(p.facts, d["rows"])}
        recs = []
        for i, t in enumerate(p.tables):
            recs += _table_cells(i, t, by_id)
        cols = ["table", "row", "section", "label", "column", "text", "value", "pct", "concept", "tagged_value", "unit_note"]
        df = pd.DataFrame(recs, columns=cols)
        for k in ("value", "tagged_value"):  # keep Python ints exact (no float64 upcast)
            df[k] = pd.Series([r[k] for r in recs], dtype=object, index=df.index)
        d["cells"] = df
    return d["cells"].copy()


def table_text(path, table, member=None):
    """All cell texts of one table joined by ' | ' per row (also rows without numbers)."""
    p = _doc(path, member)["parser"]
    return "\n".join(" | ".join(c[2] for c in _merge_fragments(r)) for r in _grid(p.tables[table]["rows"]) if any(c[2] for c in r))


def find_tables(c, *words, path=None):
    """Table ids whose cells (labels, columns, sections, texts) contain every word (case-insensitive).
    With path=, label-only text rows are searched too."""
    if path is not None:
        p = _doc(path)["parser"]
        return [i for i in range(len(p.tables)) if all(w.lower() in table_text(path, i).lower() for w in words)]
    blob = (c["section"].fillna("") + " " + c["label"].fillna("") + " " + c["column"].fillna("") + " " + c["text"]).str.lower()
    ok = None
    for w in words:
        hit = set(c.loc[blob.str.contains(w.lower(), regex=False), "table"])
        ok = hit if ok is None else ok & hit
    return sorted(ok or [])


def show_table(c, table, width=14, max_rows=40):
    """Compact label x column text grid of one table (displayed text, so signs and % stay visible)."""
    t = c[c["table"] == table]
    if t.empty:
        return f"(table {table}: no numeric cells)"
    cols = list(dict.fromkeys(t["column"]))
    parts = [str(x).split(" | ") for x in cols]
    k = 0  # drop header levels shared by every column ('Fiscal Years Ended January 31,')
    while len(cols) > 1 and all(len(p) > k + 1 for p in parts) and len({p[k] for p in parts}) == 1:
        k += 1
    shown = [" | ".join(p[k:]) for p in parts]
    note = t["unit_note"].iloc[0]
    lines = [f"table {table}" + (f"  unit note: {note}" if isinstance(note, str) else "")
             + (f"  (all columns under: {' | '.join(parts[0][:k])})" if k else "")]
    lines.append(" | ".join(["section / label".ljust(34)] + [x[:width].ljust(width) for x in shown]))
    for (row, sec, lab), g in list(t.groupby(["row", "section", "label"], dropna=False, sort=True))[:max_rows]:
        name = (f"[{sec}] " if isinstance(sec, str) else "") + (lab if isinstance(lab, str) else "")
        vals = {cc: tx for cc, tx in zip(g["column"], g["text"])}
        lines.append(" | ".join([name[:34].ljust(34)] + [str(vals.get(cc, ""))[:width].ljust(width) for cc in cols]))
    return "\n".join(lines)


def notes_after(path, table, chars=400, member=None):
    """Visible text right after a table (footnotes, unit statements), cut to `chars`."""
    p = _doc(path, member)["parser"]
    pos = p.tables[table]["after_pos"]
    return " ".join("".join(p.text[pos:pos + 200]).split())[:chars]


# ----------------------------------------------------------------------------- self-test
_IXDOC = """<html xmlns="http://www.w3.org/1999/xhtml" xmlns:ix="http://www.xbrl.org/2013/inlineXBRL"
 xmlns:xbrli="http://www.xbrl.org/2003/instance" xmlns:xbrldi="http://xbrl.org/2006/xbrldi"><body>
<div style="display:none"><ix:header><ix:hidden>
 <ix:nonNumeric name="dei:DocumentType" contextRef="c1">10-K</ix:nonNumeric>
 <ix:nonNumeric name="dei:DocumentAnnualReport" contextRef="c1" format="ixt:fixed-true">true</ix:nonNumeric>
</ix:hidden><ix:resources>
 <xbrli:context id="c1"><xbrli:entity><xbrli:identifier scheme="x">1</xbrli:identifier></xbrli:entity>
  <xbrli:period><xbrli:startDate>2029-02-01</xbrli:startDate><xbrli:endDate>2030-01-31</xbrli:endDate></xbrli:period></xbrli:context>
 <xbrli:context id="c0"><xbrli:entity><xbrli:identifier scheme="x">1</xbrli:identifier></xbrli:entity>
  <xbrli:period><xbrli:startDate>2028-02-01</xbrli:startDate><xbrli:endDate>2029-01-31</xbrli:endDate></xbrli:period></xbrli:context>
 <xbrli:context id="c2"><xbrli:entity><xbrli:identifier scheme="x">1</xbrli:identifier>
  <xbrli:segment><xbrldi:explicitMember dimension="us-gaap:StatementBusinessSegmentsAxis">ex:WidgetsMember</xbrldi:explicitMember></xbrli:segment></xbrli:entity>
  <xbrli:period><xbrli:startDate>2029-02-01</xbrli:startDate><xbrli:endDate>2030-01-31</xbrli:endDate></xbrli:period></xbrli:context>
 <xbrli:context id="i1"><xbrli:entity><xbrli:identifier scheme="x">1</xbrli:identifier></xbrli:entity>
  <xbrli:period><xbrli:instant>2029-07-31</xbrli:instant></xbrli:period></xbrli:context>
 <xbrli:unit id="usd"><xbrli:measure>iso4217:USD</xbrli:measure></xbrli:unit>
 <xbrli:unit id="pure"><xbrli:measure>xbrli:pure</xbrli:measure></xbrli:unit>
 <xbrli:unit id="eps"><xbrli:divide><xbrli:unitNumerator><xbrli:measure>iso4217:USD</xbrli:measure></xbrli:unitNumerator>
  <xbrli:unitDenominator><xbrli:measure>xbrli:shares</xbrli:measure></xbrli:unitDenominator></xbrli:divide></xbrli:unit>
</ix:resources></ix:header></div>
<p>Aggregate market value: $<ix:nonFraction name="dei:EntityPublicFloat" contextRef="i1" unitRef="usd" decimals="-6" scale="6" format="ixt:num-dot-decimal">1,234.5</ix:nonFraction> million.</p>
<p>Fiscal year ended <ix:nonNumeric name="dei:DocumentPeriodEndDate" contextRef="c1" format="ixt:date-monthname-day-year-en">January 31, 2030</ix:nonNumeric>.
 Well-known seasoned issuer <ix:nonNumeric name="dei:EntityWellKnownSeasonedIssuer" contextRef="c1" format="ixt-sec:boolballotbox">&#9746;</ix:nonNumeric></p>
<p>(Amounts in millions, except per share data)</p>
<table>
 <tr><td></td><td colspan="3">Fiscal Years Ended January 31,</td></tr>
 <tr><td></td><td colspan="2">2030</td><td></td><td colspan="2">2029</td></tr>
 <tr><td>Consolidated</td></tr>
 <tr><td>Net sales</td><td>$</td><td><ix:nonFraction name="us-gaap:Revenues" contextRef="c1" unitRef="usd" decimals="-6" scale="6">706,413</ix:nonFraction></td><td></td><td>$</td><td><ix:nonFraction name="us-gaap:Revenues" contextRef="c0" unitRef="usd" decimals="-6" scale="6">674,538</ix:nonFraction></td></tr>
 <tr><td>Operating loss</td><td>$</td><td>(<ix:nonFraction name="us-gaap:OperatingIncomeLoss" contextRef="c1" unitRef="usd" decimals="-6" scale="6" sign="-">1,250</ix:nonFraction></td><td>)</td><td>$</td><td>—</td></tr>
 <tr><td>Gross margin</td><td></td><td><ix:nonFraction name="ex:GrossMargin" contextRef="c1" unitRef="pure" decimals="3" scale="-2">31.8</ix:nonFraction></td><td>%</td><td></td><td>31.9</td><td>%</td></tr>
 <tr><td>Widgets</td></tr>
 <tr><td>Revenue</td><td>$</td><td><ix:nonFraction name="us-gaap:Revenues" contextRef="c2" unitRef="usd" decimals="-6" scale="6">2,442</ix:nonFraction></td><td></td><td></td><td>2,404</td></tr>
 <tr><td>EPS</td><td>$</td><td><ix:nonFraction name="us-gaap:EarningsPerShareBasic" contextRef="c1" unitRef="eps" decimals="2">2.40</ix:nonFraction></td><td></td><td>$</td><td>2.00</td></tr>
</table>
<p>(1) Example footnote after the table.</p>
<p>Officers: <ix:nonNumeric name="ex:Officers" contextRef="c1" continuedAt="k1">Jane Roe, age</ix:nonNumeric> filler
<ix:continuation id="k1"> 54, Chief Officer.</ix:continuation></p>
<p>Employees: <ix:nonFraction name="ex:Count" contextRef="c1" unitRef="pure" decimals="INF" scale="0" format="ixt-sec:numwordsen">twenty-one</ix:nonFraction>
 nil <ix:nonFraction name="ex:NilFact" contextRef="c1" unitRef="usd" xsi:nil="true"></ix:nonFraction></p>
</body></html>"""

_INSTANCE = """<?xml version="1.0"?>
<xbrli:xbrl xmlns:xbrli="http://www.xbrl.org/2003/instance" xmlns:us-gaap="http://fasb.org/us-gaap/2016"
 xmlns:iso4217="http://www.xbrl.org/2003/iso4217" xmlns:xbrldi="http://xbrl.org/2006/xbrldi">
 <xbrli:context id="FY"><xbrli:entity><xbrli:identifier scheme="x">1</xbrli:identifier></xbrli:entity>
  <xbrli:period><xbrli:startDate>2015-09-27</xbrli:startDate><xbrli:endDate>2016-09-24</xbrli:endDate></xbrli:period></xbrli:context>
 <xbrli:unit id="usd"><xbrli:measure>iso4217:USD</xbrli:measure></xbrli:unit>
 <us-gaap:Revenues contextRef="FY" unitRef="usd" decimals="-6">215639000000</us-gaap:Revenues>
 <us-gaap:NetIncomeLoss contextRef="FY" unitRef="usd" decimals="-6">-45687000000</us-gaap:NetIncomeLoss>
 <us-gaap:EffectiveIncomeTaxRate contextRef="FY" unitRef="usd" decimals="3">0.257</us-gaap:EffectiveIncomeTaxRate>
</xbrli:xbrl>"""



# v20110: record calls for the graph router (see _trace.py); behaviour is unchanged.
try:
    from qfref._trace import traced as _traced
except ImportError:  # run as a plain script
    _traced = None
if _traced is not None:
    facts = _traced(facts)
    pick = _traced(pick)
    cells = _traced(cells)
    find_tables = _traced(find_tables)

def _selftest():
    import os
    import tempfile
    tmp = tempfile.mkdtemp()
    ix, inst = os.path.join(tmp, "doc.htm"), os.path.join(tmp, "inst.xml")
    with open(ix, "w") as f:
        f.write(_IXDOC)
    with open(inst, "w") as f:
        f.write(_INSTANCE)
    zp = os.path.join(tmp, "b-xbrl.zip")
    with zipfile.ZipFile(zp, "w") as z:
        z.write(ix, "doc.htm")
        z.writestr("doc_lab.xml", "<x/>")
    for src in (ix, zp):
        f = facts(src)
        get = lambda c, **k: pick(f, c, **k)["value"].tolist()
        assert get("dei:EntityPublicFloat") == [1234500000] and isinstance(get("dei:EntityPublicFloat")[0], int)
        assert get("us-gaap:Revenues", dims="") == [706413000000, 674538000000]
        assert get("Revenues", dims="WidgetsMember") == [2442000000]
        assert get("us-gaap:OperatingIncomeLoss") == [-1250000000]
        assert get("ex:GrossMargin") == [0.318] and pick(f, "ex:GrossMargin")["vtype"][0] == "float"
        assert get("us-gaap:EarningsPerShareBasic") == [2.4] and pick(f, "EarningsPerShareBasic")["unit"][0] == "USD/shares"
        assert get("dei:DocumentAnnualReport") == [True] and get("dei:EntityWellKnownSeasonedIssuer") == [True]
        assert get("dei:DocumentPeriodEndDate") == ["2030-01-31"] and get("dei:DocumentType") == ["10-K"]
        assert get("ex:Count") == [21] and pick(f, "ex:NilFact")["vtype"][0] == "nil"
        assert get("ex:Officers") == ["Jane Roe, age 54, Chief Officer."]
        assert pick(f, "dei:EntityPublicFloat")["days"][0] == 0 and pick(f, "Revenues", dims="")["days"][0] == 365
        assert f["hidden"][f["concept"] == "dei:DocumentType"].all()
    c = cells(ix)
    assert c["table"].nunique() == 1 and c["unit_note"].iloc[0] == "(Amounts in millions, except per share data)"
    row = lambda lab, col: c[(c["label"] == lab) & c["column"].str.contains(col)]
    ns = row("Net sales", "2030").iloc[0]
    assert ns["value"] == 706413 and ns["tagged_value"] == 706413000000 and ns["concept"] == "us-gaap:Revenues"
    assert "Fiscal Years Ended" in ns["column"] and ns["section"] == "Consolidated" and "Consolidated" not in ns["column"]
    assert isinstance(ns["value"], int) and isinstance(ns["tagged_value"], int)
    assert row("Net sales", "2029").iloc[0]["value"] == 674538
    assert row("Operating loss", "2030").iloc[0]["value"] == -1250 and row("Operating loss", "2029").iloc[0]["text"] == "—"
    gm = row("Gross margin", "2030").iloc[0]
    assert gm["value"] == 31.8 and bool(gm["pct"]) and gm["tagged_value"] == 0.318
    assert row("Gross margin", "2029").iloc[0]["value"] == 31.9
    w = c[c["label"] == "Revenue"]
    assert set(w["section"]) == {"Widgets"} and sorted(w["value"]) == [2404, 2442]
    assert not (c["value"] == 2030).any()  # header years never become values
    assert find_tables(c, "net sales", "widgets") == [0] and "Net sales" in show_table(c, 0)
    assert notes_after(ix, 0).startswith("(1) Example footnote")
    fi = facts(inst)
    assert pick(fi, "us-gaap:Revenues")["value"].tolist() == [215639000000]
    assert pick(fi, "NetIncomeLoss")["value"].tolist() == [-45687000000]
    assert pick(fi, "EffectiveIncomeTaxRate")["value"].tolist() == [0.257]
    assert _words_to_int("one hundred twenty-five") == 125 and _words_to_int("no") == 0
    print("xbrl_facts self-test passed")


if __name__ == "__main__":
    _selftest()
