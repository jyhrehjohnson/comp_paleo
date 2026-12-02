"""
homchar_analysis.py — reusable queries and checks for the Hominin Character
State database. Imported by final_report.qmd, which also uses it to write
the CSV reports, so the report and the reports always come from the same code.

Every function takes a SQLAlchemy engine and returns a pandas DataFrame.
"""

import itertools
import re
import sys
from difflib import SequenceMatcher
from pathlib import Path

import pandas as pd
from sqlalchemy import create_engine

ROOT = Path(__file__).resolve().parents[1]


def get_engine():
    """Build an engine from config.DSN (credentials never appear in the report).

    SQLAlchemy 2.1 defaults 'postgresql://' to the psycopg 3 driver; the course
    uses psycopg2, so the driver is named explicitly.
    """
    sys.path.insert(0, str(ROOT))
    from config import DSN  # noqa: E402

    if DSN.startswith("postgresql://"):
        DSN = DSN.replace("postgresql://", "postgresql+psycopg2://", 1)
    return create_engine(DSN)


# ── Core tables ─────────────────────────────────────────────────────────────
def character_summary(engine):
    """One row per character (from the v_character_summary view)."""
    return pd.read_sql("SELECT * FROM v_character_summary ORDER BY character_id", engine)


# ── 1. Counts by anatomical region and skeletal element ─────────────────────
def counts_by_region(engine):
    return pd.read_sql(
        """
        SELECT anatomical_region,
               COUNT(*)                                   AS n_characters,
               COUNT(*) FILTER (WHERE character_type = 'discrete')   AS discrete,
               COUNT(*) FILTER (WHERE character_type = 'multistate') AS multistate,
               COUNT(*) FILTER (WHERE character_type = 'continuous') AS continuous,
               COUNT(*) FILTER (WHERE character_type = 'Not recorded') AS type_not_recorded,
               COUNT(*) FILTER (WHERE n_states = 0)       AS without_states
        FROM v_character_summary
        GROUP BY anatomical_region
        ORDER BY n_characters DESC
        """,
        engine,
    )


def counts_by_element(engine):
    return pd.read_sql(
        """
        SELECT anatomical_region,
               skeletal_element,
               COUNT(*)                                   AS n_characters,
               COUNT(*) FILTER (WHERE n_states = 0)       AS without_states
        FROM v_character_summary
        GROUP BY anatomical_region, skeletal_element
        ORDER BY anatomical_region, n_characters DESC, skeletal_element
        """,
        engine,
    )


# ── 2. Which characters are used, and by whom ───────────────────────────────
def usage_by_source(engine):
    """How many characters each publication defines, describes or uses."""
    return pd.read_sql(
        """
        SELECT p.publication_id, p.citation, p.pub_year,
               COUNT(*) FILTER (WHERE x.role = 'CHAR') AS defines,
               COUNT(*) FILTER (WHERE x.role = 'DESC') AS describes,
               COUNT(*) FILTER (WHERE x.role = 'USE')  AS uses,
               COUNT(DISTINCT x.character_id)          AS n_characters
        FROM publications p
        LEFT JOIN character_publications x ON x.publication_id = p.publication_id
        GROUP BY p.publication_id, p.citation, p.pub_year
        ORDER BY n_characters DESC, p.publication_id
        """,
        engine,
    )


def character_usage(engine):
    """
    One row per character with a usage status:
      * 'Synonym'             — marked as a junior synonym of another character
      * 'Not operationalized' — no character states, so it cannot be scored as written
      * 'Shared'              — has states and is defined (CHAR) or used (USE)
                                by two or more publications
      * 'Single source'       — has states, defined or used by one publication
      * 'Described only'      — has states, but publications only describe it (DESC)
      * 'No publication'      — not linked to any publication
    """
    df = pd.read_sql(
        """
        SELECT v.character_id, v.character_name, v.anatomical_region,
               v.skeletal_element, v.character_type, v.designation,
               v.is_diagnostic, v.n_states, v.n_publications, v.n_uses,
               s.character_name AS synonym_of_name,
               STRING_AGG(DISTINCT p.citation || ' (' || x.role || ')', '; ') AS publications
        FROM v_character_summary v
        LEFT JOIN characters s              ON s.character_id = v.synonym_of
        LEFT JOIN character_publications x  ON x.character_id = v.character_id
        LEFT JOIN publications p            ON p.publication_id = x.publication_id
        GROUP BY v.character_id, v.character_name, v.anatomical_region,
                 v.skeletal_element, v.character_type, v.designation,
                 v.is_diagnostic, v.n_states, v.n_publications, v.n_uses, s.character_name
        ORDER BY v.character_id
        """,
        engine,
    )

    def status(r):
        if pd.notna(r.synonym_of_name):
            return "Synonym"
        if r.n_states == 0:
            return "Not operationalized"
        if r.n_uses >= 2:
            return "Shared"
        if r.n_uses == 1:
            return "Single source"
        if r.n_publications > 0:
            return "Described only"
        return "No publication"

    df["usage_status"] = df.apply(status, axis=1)
    return df


# ── 3. Synonyms: confirmed and candidate ────────────────────────────────────
def confirmed_synonyms(engine):
    return pd.read_sql(
        """
        SELECT j.character_id AS junior_id, j.character_name AS junior_name,
               s.character_id AS senior_id, s.character_name AS senior_name
        FROM characters j JOIN characters s ON s.character_id = j.synonym_of
        ORDER BY s.character_name
        """,
        engine,
    )


_STOP = set(
    "a an and are as at be by for from in is it of on or relative the to "
    "with above below behind along between".split()
)


def _tokens(text):
    """Content words, cut to 6 letters so 'calvaria' and 'calvarial' match."""
    if not isinstance(text, str):  # NULL definitions arrive as NaN
        return set()
    words = re.findall(r"[a-z0-9]+", text.lower())
    return {w[:6] for w in words if w not in _STOP}


# Words that name WHICH tooth, vertebra or side a character is on. Two
# characters that differ in these (P3 vs P4, C6 vs C7, maxillary vs
# mandibular) are serial or positional variants, not synonyms.
_POSITION_WORDS = {
    "anterior", "posterior", "superior", "inferior", "superius", "inferius",
    "medial", "lateral", "mesial", "distal", "buccal", "lingual", "labial",
    "maxillary", "mandibular", "cranial", "caudal", "left", "right",
    "upper", "lower", "vertical", "horizontal", "proximal",
}
# ...and words for WHAT is measured. "Digastric fossa depth" and "Digastric
# fossa width" are different characters of the same structure.
_MEASURE_WORDS = {
    "depth", "width", "length", "height", "breadth", "size", "shape", "angle",
    "orientation", "position", "number", "thickness", "area", "projection",
    "relief", "development", "contour", "curvature", "morphology",
}
_SYNONYM_WORDS = {"upper": "maxillary", "lower": "mandibular"}
_SERIAL = re.compile(r"^(d?[icpm]\d|[ctl]\d{1,2}|\d+(st|nd|rd|th)?)$")


def _position(text):
    """The set of position words / tooth and vertebra codes in a name."""
    words = re.findall(r"[a-z0-9]+", (text or "").lower())
    words = [_SYNONYM_WORDS.get(w, w) for w in words]
    return {w for w in words if w in _POSITION_WORDS or _SERIAL.match(w)}


def _measure(text):
    """The set of measurement words in a name ('depth', 'width' ...)."""
    words = {w[:-1] if w.endswith("s") and w[:-1] in _MEASURE_WORDS else w
             for w in re.findall(r"[a-z]+", (text or "").lower())}
    return words & _MEASURE_WORDS


def _jaccard(a, b):
    return len(a & b) / len(a | b) if (a or b) else 0.0


def synonym_candidates(engine, min_score=0.50):
    """
    Score every pair of characters for possible synonymy and return pairs at or
    above `min_score`. Pairs whose names differ only in which tooth, vertebra
    or side they refer to (P3 / P4, C6 / C7, maxillary / mandibular) are
    skipped as serial or positional variants, and pairs that measure different
    things on the same structure (depth vs width) are skipped too. The score (0–1) is a weighted sum of:
      0.35 × word overlap of the names   (Jaccard)
      0.20 × character-level name similarity (difflib ratio)
      0.20 × word overlap of the definitions
      0.15 × same skeletal element
      0.10 × identical set of state labels
    These are CANDIDATES for expert review, not decisions. Confirmed synonyms
    are recorded in HominIndex and loaded into characters.synonym_of.
    """
    chars = pd.read_sql(
        """
        SELECT c.character_id, c.character_name, c.definition,
               COALESCE(e.element_name, 'Unassigned') AS skeletal_element,
               STRING_AGG(LOWER(cs.state_name), '|' ORDER BY cs.state_code) AS states
        FROM characters c
        LEFT JOIN skeletal_elements e ON e.element_id = c.element_id
        LEFT JOIN character_states cs ON cs.character_id = c.character_id
        WHERE c.synonym_of IS NULL
        GROUP BY c.character_id, c.character_name, c.definition, e.element_name
        """,
        engine,
    )
    rows = []
    recs = [(r, _tokens(r.character_name), _tokens(r.definition),
             _position(r.character_name), _measure(r.character_name))
            for r in chars.itertuples(index=False)]
    for (a, ta, da, pa, ma), (b, tb, db, pb, mb) in itertools.combinations(recs, 2):
        if pa and pb and pa != pb:
            continue                      # serial / positional variants (P3 vs P4)
        if ma and mb and ma != mb:
            continue                      # same structure, different measurement
        name_j = _jaccard(ta, tb)
        if name_j == 0 and a.skeletal_element != b.skeletal_element:
            continue                      # cannot reach the threshold
        if 0.35 * name_j + 0.20 + 0.20 + 0.15 * (a.skeletal_element == b.skeletal_element) + 0.10 < min_score:
            continue
        name_r = SequenceMatcher(None, a.character_name.lower(), b.character_name.lower()).ratio()
        def_j = _jaccard(da, db)
        same_el = a.skeletal_element == b.skeletal_element and a.skeletal_element != "Unassigned"
        same_states = bool(a.states) and a.states == b.states
        score = 0.35 * name_j + 0.20 * name_r + 0.20 * def_j + 0.15 * same_el + 0.10 * same_states
        if score >= min_score:
            rows.append(dict(
                score=round(score, 2),
                character_a=a.character_name, character_b=b.character_name,
                skeletal_element=a.skeletal_element if same_el else
                f"{a.skeletal_element} / {b.skeletal_element}",
                same_states=same_states,
                id_a=a.character_id, id_b=b.character_id,
            ))
    cols = ["score", "character_a", "character_b", "skeletal_element", "same_states", "id_a", "id_b"]
    return pd.DataFrame(rows, columns=cols).sort_values("score", ascending=False, ignore_index=True)


# ── 4. Duplicates ───────────────────────────────────────────────────────────
def duplicate_characters(engine):
    """Characters whose names (or definitions) are identical after normalizing
    case, punctuation and spacing."""
    return pd.read_sql(
        r"""
        WITH norm AS (
            SELECT character_id, character_name, definition,
                   REGEXP_REPLACE(LOWER(character_name), '[^a-z0-9]+', ' ', 'g') AS name_key,
                   REGEXP_REPLACE(LOWER(definition),     '[^a-z0-9]+', ' ', 'g') AS def_key
            FROM characters
        )
        SELECT 'same name' AS match_on, TRIM(name_key) AS key,
               COUNT(*) AS n, STRING_AGG(character_id::text, ', ') AS character_ids
        FROM norm GROUP BY TRIM(name_key) HAVING COUNT(*) > 1
        UNION ALL
        SELECT 'same definition', TRIM(def_key),
               COUNT(*), STRING_AGG(character_id::text, ', ')
        FROM norm WHERE def_key IS NOT NULL GROUP BY TRIM(def_key) HAVING COUNT(*) > 1
        ORDER BY n DESC
        """,
        engine,
    )


def duplicate_sources(engine):
    """Publications entered more than once (same citation after normalizing)."""
    return pd.read_sql(
        r"""
        SELECT TRIM(REGEXP_REPLACE(LOWER(citation), '[^a-z0-9]+', ' ', 'g')) AS key,
               COUNT(*) AS n_entries,
               STRING_AGG(publication_id::text || ': ' || citation, ' | ') AS publications
        FROM publications
        WHERE citation NOT LIKE 'Publication %%'
        GROUP BY 1 HAVING COUNT(*) > 1
        """,
        engine,
    )


def duplicate_state_sets(engine):
    """Characters on the same skeletal element with exactly the same state
    labels. Often legitimate (many are 'Absent / Present'), but worth a look."""
    return pd.read_sql(
        """
        WITH s AS (
            SELECT c.character_id, c.character_name,
                   COALESCE(e.element_name, 'Unassigned') AS skeletal_element,
                   STRING_AGG(LOWER(cs.state_name), ' / ' ORDER BY cs.state_code) AS states
            FROM characters c
            JOIN character_states cs ON cs.character_id = c.character_id
            LEFT JOIN skeletal_elements e ON e.element_id = c.element_id
            GROUP BY c.character_id, c.character_name, e.element_name
        )
        SELECT skeletal_element, states, COUNT(*) AS n,
               STRING_AGG(character_name, ' | ' ORDER BY character_name) AS characters
        FROM s
        GROUP BY skeletal_element, states
        HAVING COUNT(*) > 1
        ORDER BY n DESC, skeletal_element
        """,
        engine,
    )


# ── 5. Data-quality checks ──────────────────────────────────────────────────
def data_quality(engine):
    """Rows that need checking against the original publications."""
    return pd.read_sql(
        r"""
        SELECT character_id, character_name, 'declared vs listed state count' AS issue,
               declared_n_states || ' declared, ' || n_states || ' listed' AS detail
        FROM v_character_summary
        WHERE declared_n_states IS NOT NULL AND n_states > 0
          AND declared_n_states <> n_states
        UNION ALL
        SELECT character_id, character_name, 'no character states', ''
        FROM v_character_summary WHERE n_states = 0
        UNION ALL
        SELECT character_id, character_name, 'character type not recorded', anatomical_region
        FROM v_character_summary WHERE character_type = 'Not recorded'
        UNION ALL
        SELECT character_id, character_name, 'no skeletal element', anatomical_region
        FROM v_character_summary WHERE skeletal_element = 'Unassigned'
        UNION ALL
        SELECT character_id, character_name, 'text lost in export (????)', ''
        FROM characters WHERE character_name LIKE '%%??%%' OR definition LIKE '%%??%%'
        UNION ALL
        SELECT cs.character_id, c.character_name, 'non-numeric state code', cs.state_code
        FROM character_states cs JOIN characters c ON c.character_id = cs.character_id
        WHERE cs.state_code !~ '^[0-9]$'
        UNION ALL
        SELECT NULL, e.element_name, 'element used in several regions',
               STRING_AGG(DISTINCT c.anatomical_region, ', ')
        FROM characters c JOIN skeletal_elements e ON e.element_id = c.element_id
        GROUP BY e.element_name HAVING COUNT(DISTINCT c.anatomical_region) > 1
        ORDER BY issue, character_id
        """,
        engine,
    )


# ── Write every report to CSV ───────────────────────────────────────────────
REPORTS = {
    "counts_by_region": counts_by_region,
    "counts_by_element": counts_by_element,
    "usage_by_source": usage_by_source,
    "character_usage": character_usage,
    "confirmed_synonyms": confirmed_synonyms,
    "synonym_candidates": synonym_candidates,
    "duplicate_characters": duplicate_characters,
    "duplicate_sources": duplicate_sources,
    "duplicate_state_sets": duplicate_state_sets,
    "data_quality": data_quality,
}


def write_reports(engine, out_dir=ROOT / "reports"):
    out_dir = Path(out_dir)
    out_dir.mkdir(exist_ok=True)
    written = {}
    for name, func in REPORTS.items():
        df = func(engine)
        path = out_dir / f"{name}.csv"
        df.to_csv(path, index=False)
        written[name] = (path, len(df))
    return written
