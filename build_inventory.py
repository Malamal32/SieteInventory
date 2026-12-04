#!/usr/bin/env python3
"""Siete Parts Locator: build inventory-data.js from the Excel parts list (saved as CSV).

    python3 build_inventory.py "PART_LIST.csv" inventory-data.js

Columns are found by their HEADER NAME, never by position, so the sheet's columns can
be in any order. Header matching ignores case, spaces and punctuation ("SAP #",
"sap#" and "SAP Number" all match). Columns the app doesn't use are ignored. If a
column the app needs is missing, the build stops and names it.

The sheet itself is never changed. Values are copied as typed, trimmed of spaces.
"""
import csv, io, json, re, sys

# field in the app  ->  header names that mean it (normalized: lowercase, letters and digits only)
COLUMNS = {
    "id":  ["item", "itemno", "itemnumber", "item#"],
    "sap": ["sap", "sapno", "sapnumber", "sap#"],
    "p":   ["plant"],
    "ln":  ["line", "lines"],
    "m":   ["machine"],
    "d":   ["description", "desc"],
    "c":   ["characteristics", "characteristic", "specs"],
    "t":   ["type", "category"],
    "loc": ["location", "loc", "bin", "bincode"],
    "q":   ["availablestock", "stock", "onhand", "qty", "quantity"],
    "s":   ["supplier", "vendor"],
    "pn":  ["supplierpartnumber", "supplierpartno", "partnumber", "vendorpartnumber"],
}
REQUIRED = ["id", "d", "loc", "q"]
NO_VALUE = {"NO SAP#", "NO SAP", "N/A SAP"}   # placeholders in the SAP column that mean "none"


def norm(h):
    return re.sub(r"[^a-z0-9#]", "", (h or "").lower()).replace("#", "") or "#"


def jtrim(x):
    return (x or "").strip(" \t\n\r\x0b\x0c\xa0﻿  　")


def jsint(q):
    m = re.match(r"\s*([+-]?\d+)", q or "")
    return int(m[1]) if m else 0


def parse_lines(v):
    if not v:
        return []
    u = v.upper()
    if u.strip() == "ALL" or "GENERAL" in u:
        return ["ALL"]
    out = []
    def push(x):
        if x not in out:
            out.append(x)
    for r in re.findall(r"L\s*\d\s*[-–]\s*L?\s*\d", u):
        mm = re.match(r"L\s*(\d)\s*[-–]\s*L?\s*(\d)", r)
        for i in range(int(mm[1]), int(mm[2]) + 1):
            push("L%d" % i)
    for mm in re.findall(r"L\s*\d", u):
        push(re.sub(r"\s", "", mm))
    for mm in re.findall(r"TC\s*\d", u):
        push(re.sub(r"\s", "", mm))
    if re.search(r"\bVP\b", u):
        push("VP")
    return out


def read_rows(path):
    raw = open(path, "rb").read()
    for enc in ("utf-8-sig", "cp1252", "latin-1"):
        try:
            text = raw.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    return list(csv.reader(io.StringIO(text, newline="")))


def map_headers(header):
    found, used = {}, set()
    normed = [norm(h) for h in header]
    for field, names in COLUMNS.items():
        for i, h in enumerate(normed):
            if i not in used and h in [norm(n) for n in names]:
                found[field] = i
                used.add(i)
                break
    missing = [f for f in REQUIRED if f not in found]
    if missing:
        sys.exit("STOP: the sheet has no column for: " + ", ".join(missing)
                 + "\nHeaders found: " + " | ".join(header))
    ignored = [header[i] for i in range(len(header)) if i not in used and header[i].strip()]
    return found, ignored


def build(path):
    rows = read_rows(path)
    header = rows[0]
    col, ignored = map_headers(header)
    get = lambda r, f: jtrim(r[col[f]]) if f in col and col[f] < len(r) else ""

    out, seen, notes = [], set(), []
    for n, r in enumerate(rows[1:], start=2):
        if not any(c.strip() for c in r):
            continue
        iid = get(r, "id")
        if not iid or iid == "#N/A" or iid in seen:
            notes.append("row %d: Item number %r is blank/#N/A/repeated, given id row-%d" % (n, iid, n))
            iid = "row-%d" % n
        seen.add(iid)
        d, c = get(r, "d"), get(r, "c")
        sap = get(r, "sap")
        if sap.upper() in NO_VALUE:
            sap = ""
        loc = get(r, "loc").upper()
        mm = re.match(r"^(\d[A-Z])(\d{1,2})([A-Z])(\d{1,2})([A-Z]?)$", re.sub(r"\s", "", loc))
        seg = [mm[1], mm[2], mm[3], mm[4] + mm[5]] if mm else None
        rec = {"id": iid, "d": d or "(no description)", "c": "" if c == d else c, "sap": sap,
               "t": get(r, "t"), "m": get(r, "m"), "p": get(r, "p"), "s": get(r, "s"),
               "pn": get(r, "pn"), "loc": loc, "seg": seg, "bay": seg[0] + seg[1] if seg else "",
               "q": jsint(get(r, "q")), "ln": parse_lines(get(r, "ln")) or ["ALL"], "lnRaw": get(r, "ln")}
        blob = " ".join(x for x in [rec["d"], c, sap, rec["pn"], rec["m"], rec["s"], rec["t"],
                                    loc, rec["p"], rec["lnRaw"]] if x).lower()
        words = []
        for w in re.split(r"[^a-z0-9/]+", blob):
            if len(w) > 1 and w not in words:
                words.append(w)
        rec["_b"] = blob
        rec["_pn"] = re.sub(r"[^a-z0-9]", "", rec["pn"].lower())
        rec["_sap"] = re.sub(r"[^a-z0-9]", "", sap.lower())
        rec["_w"] = words
        out.append(rec)

    srt = lambda vals: sorted(vals, key=lambda x: (x.lower(), x))
    meta = {"types": srt({o["t"] for o in out if o["t"]}), "machines": srt({o["m"] for o in out if o["m"]}),
            "plants": srt({o["p"] for o in out if o["p"]}), "suppliers": srt({o["s"] for o in out if o["s"]}),
            "lines": sorted({l for o in out for l in o["ln"]}), "bays": sorted({o["bay"] for o in out if o["bay"]}),
            "total": len(out), "inStock": sum(o["q"] > 0 for o in out), "zero": sum(not o["q"] for o in out),
            "located": sum(bool(o["loc"]) for o in out), "withSap": sum(bool(o["sap"]) for o in out)}
    js = ("window.INVENTORY=" + json.dumps(out, ensure_ascii=False, separators=(",", ":")) + ";\n"
          "window.INVENTORY_META=" + json.dumps(meta, ensure_ascii=False, separators=(",", ":")) + ";\n")
    report = {"columns": {f: header[i].strip() for f, i in col.items()}, "ignored": ignored,
              "not_found": [f for f in COLUMNS if f not in col], "notes": notes, "meta": meta}
    return js, report


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    js, rep = build(sys.argv[1])
    open(sys.argv[2], "w", encoding="utf-8").write(js)
    m = rep["meta"]
    print("Columns used:", ", ".join("%s <- %r" % kv for kv in rep["columns"].items()))
    if rep["not_found"]:
        print("Optional columns not in this sheet (left blank):", ", ".join(rep["not_found"]))
    if rep["ignored"]:
        print("Columns ignored:", ", ".join(rep["ignored"]))
    print("Parts: %d  in stock: %d  zero: %d  with location: %d  with SAP no.: %d"
          % (m["total"], m["inStock"], m["zero"], m["located"], m["withSap"]))
    for n in rep["notes"]:
        print("  note:", n)
