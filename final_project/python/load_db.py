"""
load_db.py — load the CSV export of my hominincharacters database into the
project database (homchar_final).

Built from the week09 loader (loadhomchar.py). The export has one CSV per
source table; this script translates the source vocabulary (CR, POST, UM, D …)
into the project schema, keeps the source IDs, and reports anything it had to
skip or fix.

Usage:  python python/load_db.py [export_dir] [synonyms.csv]
Credentials are read from config.py (DSN), which is never committed.
"""

import csv
import re
import sys
from collections import Counter
from pathlib import Path

import psycopg2
import psycopg2.extras

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from config import DSN  # noqa: E402  (credentials stay in config.py)

EXPORT_DIR = ROOT / "data" / "export"
SYNONYM_FILE = ROOT / "data" / "synonyms.csv"

# Export file names (= source table names)
FILES = {
    "characters": "characters_homchars.csv",
    "states": "states_homchars.csv",
    "elements": "skeletal_elements_homchars.csv",
    "links": "charpubs_homchars.csv",
    "publications": "publications_homchars.csv",   # optional
}

# ── Source vocabulary → project schema ──────────────────────────────────────
REGION = {"CR": "Cranial", "CF": "Craniofacial", "DEN": "Dental", "POST": "Postcranial",
          "PC": "Postcranial"}
ORDERED = {"OM": 1, "ORDERED": 1, "UM": 0, "UNORDERED": 0}
DIAGNOSTIC = {"D": True, "ND": False}
DESIGNATION = {"PHY", "TAX", "BOTH"}
ELEMENT_ALIASES = {"Metatarsals": "Metatarsal"}     # spelling variants seen in the export
UBERON = re.compile(r"^UBERON:\d{7}$")


def clean(row, col):
    value = (row.get(col) or "").strip()
    return value or None


def read_csv(name, required=True):
    path = Path(EXPORT_DIR) / name
    if not path.exists():
        if required:
            sys.exit(f"ERROR: missing export file {path}")
        return []
    with open(path, newline="", encoding="utf-8-sig") as fh:
        return list(csv.DictReader(fh))


def to_int(value):
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return None


def character_type(csv_type, n_states):
    """Source uses C / D. Discrete characters with more than 2 states are 'multistate'."""
    if csv_type == "C":
        return "continuous"
    if csv_type == "D":
        return "multistate" if n_states > 2 else "discrete"
    return None


def publication_label(row):
    """Build a citation from whatever columns the publications export has."""
    for col in ("citation", "short_citation", "short_name", "reference", "title", "name"):
        if clean(row, col):
            return clean(row, col)
    author = clean(row, "authors") or clean(row, "author") or clean(row, "first_author")
    year = clean(row, "year") or clean(row, "pub_year")
    if author:
        return f"{author} {year or ''}".strip()
    return None


def load(export_dir, synonym_path):
    global EXPORT_DIR
    EXPORT_DIR = export_dir

    chars = read_csv(FILES["characters"])
    states = read_csv(FILES["states"])
    elements = read_csv(FILES["elements"])
    links = read_csv(FILES["links"])
    pubs = read_csv(FILES["publications"], required=False)

    conn = psycopg2.connect(DSN)
    cur = conn.cursor()
    warnings = Counter()

    # ── publications ────────────────────────────────────────────────────────
    pub_rows = {}
    for r in pubs:
        pid = to_int(r.get("id"))
        if pid is not None:
            year = to_int(clean(r, "year") or clean(r, "pub_year"))
            pub_rows[pid] = (pid, publication_label(r) or f"Publication {pid}", year)
    for r in links:                       # any publication without a row gets a placeholder
        pid = to_int(r["publication"])
        if pid not in pub_rows:
            pub_rows[pid] = (pid, f"Publication {pid}", None)
            warnings["publication without citation"] += 1
    psycopg2.extras.execute_values(
        cur, "INSERT INTO publications (publication_id, citation, pub_year) VALUES %s",
        sorted(pub_rows.values()))

    # ── skeletal elements (UBERON IDs taken from the characters that use them) ──
    uberon_by_element = {}
    for r in chars:
        el = ELEMENT_ALIASES.get(clean(r, "skeletal_element"), clean(r, "skeletal_element"))
        ub = clean(r, "uberon_ID")
        if el and ub and UBERON.match(ub):
            uberon_by_element.setdefault(el, Counter())[ub] += 1
    element_id = {}
    for r in elements:
        name = clean(r, "name")
        eid = to_int(r["id"])
        ub = uberon_by_element.get(name)
        cur.execute(
            """INSERT INTO skeletal_elements (element_id, element_name, anatomical_region, uberon_id)
               VALUES (%s, %s, %s, %s)""",
            (eid, name, REGION.get(clean(r, "anatomical_region")),
             ub.most_common(1)[0][0] if ub else None))
        element_id[name] = eid

    # ── characters ──────────────────────────────────────────────────────────
    n_states = Counter(to_int(s["character"]) for s in states)
    for r in chars:
        cid = to_int(r["id"])
        el_name = clean(r, "skeletal_element")
        if el_name in ELEMENT_ALIASES:
            warnings[f"element spelling fixed: {el_name} → {ELEMENT_ALIASES[el_name]}"] += 1
            el_name = ELEMENT_ALIASES[el_name]
        if el_name and el_name not in element_id:
            warnings[f"unknown element: {el_name}"] += 1
        ctype = character_type(clean(r, "character_type"), n_states[cid])
        mtype = (clean(r, "multistate_type") or "").upper()
        designation = (clean(r, "character_designation") or "").upper() or None
        if designation not in DESIGNATION:
            designation = None
        uberon = clean(r, "uberon_ID")
        cur.execute(
            """INSERT INTO characters
                   (character_id, character_name, definition, character_type, is_ordered,
                    anatomical_region, element_id, uberon_id, designation, is_diagnostic,
                    declared_n_states, notes)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)""",
            (cid, clean(r, "character"), clean(r, "description"), ctype,
             ORDERED.get(mtype) if ctype == "multistate" else None,
             REGION.get(clean(r, "anatomical_region")), element_id.get(el_name),
             uberon if uberon and UBERON.match(uberon) else None,
             designation, DIAGNOSTIC.get(clean(r, "character_significance")),
             to_int(clean(r, "number_of_states")), clean(r, "notes")))

    # ── character states ────────────────────────────────────────────────────
    psycopg2.extras.execute_values(
        cur,
        """INSERT INTO character_states
               (state_id, character_id, state_code, state_name, state_description)
           VALUES %s""",
        [(to_int(s["id"]), to_int(s["character"]), clean(s, "state_code"),
          clean(s, "state_name") or "(unnamed)", clean(s, "state_description"))
         for s in states])

    # ── character–publication links ─────────────────────────────────────────
    psycopg2.extras.execute_values(
        cur,
        """INSERT INTO character_publications (character_id, publication_id, role)
           VALUES %s ON CONFLICT DO NOTHING""",
        [(to_int(r["character"]), to_int(r["publication"]), clean(r, "role")) for r in links])

    # ── curated synonyms: character_name,synonym_of_name,note ───────────────
    n_syn = 0
    if Path(synonym_path).exists():
        with open(synonym_path, newline="", encoding="utf-8-sig") as fh:
            for r in csv.DictReader(fh):
                junior, senior = clean(r, "character_name"), clean(r, "synonym_of_name")
                if not (junior and senior):
                    continue
                cur.execute(
                    """UPDATE characters j SET synonym_of = s.character_id
                       FROM characters s
                       WHERE j.character_name = %s AND s.character_name = %s
                         AND j.character_id <> s.character_id""",
                    (junior, senior))
                if cur.rowcount == 0:
                    warnings[f"synonym not applied (name not found): {junior}"] += 1
                n_syn += cur.rowcount

    conn.commit()
    cur.close()
    conn.close()

    for msg, n in warnings.items():
        print(f"  warning: {msg} ({n})", file=sys.stderr)
    print(f"Done. {len(chars)} characters, {len(states)} states, {len(elements)} skeletal "
          f"elements, {len(pub_rows)} publications, {len(links)} character–publication links, "
          f"{n_syn} synonyms.")


if __name__ == "__main__":
    load(Path(sys.argv[1]) if len(sys.argv) > 1 else EXPORT_DIR,
         sys.argv[2] if len(sys.argv) > 2 else SYNONYM_FILE)
