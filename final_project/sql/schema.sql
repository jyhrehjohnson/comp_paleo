-- ============================================================================
-- schema.sql — Hominin Character State Database (final project version)
--
-- Project database built from an export of my working hominincharacters
-- database. IDs from the source database are kept, so every row can be
-- traced back to the original.
--
--   publications            one row per publication
--   skeletal_elements       controlled vocabulary of skeletal elements
--   characters              one row per morphological character
--   character_states        the states of each character
--   character_publications  which publication defines, describes or uses
--                           which character (many-to-many, with a role)
--   characters.synonym_of   self-reference: junior synonym → senior character
--
-- Run with:  psql "$DSN" -f sql/schema.sql   (scripts/build_db.sh does this)
-- ============================================================================

DROP VIEW  IF EXISTS v_character_summary;
DROP TABLE IF EXISTS character_publications;
DROP TABLE IF EXISTS character_states;
DROP TABLE IF EXISTS characters;
DROP TABLE IF EXISTS skeletal_elements;
DROP TABLE IF EXISTS publications;

-- ── publications ────────────────────────────────────────────────────────────
CREATE TABLE publications (
    publication_id  INTEGER PRIMARY KEY,            -- id from the source database
    citation        TEXT    NOT NULL,               -- e.g. 'Strait et al. 1997'
    pub_year        INTEGER CHECK (pub_year BETWEEN 1800 AND 2100)
);

-- ── skeletal_elements ───────────────────────────────────────────────────────
CREATE TABLE skeletal_elements (
    element_id         INTEGER PRIMARY KEY,
    element_name       TEXT    NOT NULL UNIQUE,
    anatomical_region  TEXT
                       CHECK (anatomical_region IN ('Cranial','Craniofacial','Dental','Postcranial')),
    uberon_id          TEXT    CHECK (uberon_id ~ '^UBERON:[0-9]{7}$')
);

-- ── characters ──────────────────────────────────────────────────────────────
CREATE TABLE characters (
    character_id       INTEGER PRIMARY KEY,
    character_name     TEXT    NOT NULL,
    definition         TEXT,

    character_type     TEXT    -- NULL = not yet recorded
                       CHECK (character_type IN ('discrete', 'multistate', 'continuous')),
    is_ordered         INTEGER CHECK (is_ordered IN (0, 1)),       -- 1 = ordered (OM)
    anatomical_region  TEXT
                       CHECK (anatomical_region IN ('Cranial','Craniofacial','Dental','Postcranial')),
    element_id         INTEGER REFERENCES skeletal_elements(element_id)
                       ON DELETE SET NULL ON UPDATE CASCADE,
    uberon_id          TEXT    CHECK (uberon_id ~ '^UBERON:[0-9]{7}$'),

    designation        TEXT    CHECK (designation IN ('PHY', 'TAX', 'BOTH')),
    is_diagnostic      BOOLEAN,                     -- D = TRUE, ND = FALSE, NULL = not assessed
    declared_n_states  INTEGER CHECK (declared_n_states BETWEEN 1 AND 10),
    notes              TEXT,

    synonym_of         INTEGER REFERENCES characters(character_id)
                       ON DELETE SET NULL ON UPDATE CASCADE,

    CHECK (synonym_of IS NULL OR synonym_of <> character_id),
    CHECK (character_type = 'multistate' OR is_ordered IS NULL)
);

-- ── character_states ────────────────────────────────────────────────────────
CREATE TABLE character_states (
    state_id           INTEGER PRIMARY KEY,
    character_id       INTEGER NOT NULL REFERENCES characters(character_id)
                       ON DELETE CASCADE ON UPDATE CASCADE,
    state_code         TEXT    NOT NULL,            -- usually 0-9; text keeps codes as entered
    state_name         TEXT    NOT NULL,            -- e.g. 'Absent'
    state_description  TEXT,                        -- e.g. a threshold such as '<0.62'
    UNIQUE (character_id, state_code)
);

-- ── character_publications ──────────────────────────────────────────────────
-- role: CHAR = character defined/scored in the publication's matrix
--       DESC = publication supplies the character's description
--       USE  = publication uses the character (e.g. in a diagnosis)
CREATE TABLE character_publications (
    character_id    INTEGER NOT NULL REFERENCES characters(character_id)
                    ON DELETE CASCADE ON UPDATE CASCADE,
    publication_id  INTEGER NOT NULL REFERENCES publications(publication_id)
                    ON DELETE RESTRICT ON UPDATE CASCADE,
    role            TEXT    NOT NULL CHECK (role IN ('CHAR', 'DESC', 'USE')),
    PRIMARY KEY (character_id, publication_id, role)
);

CREATE INDEX idx_characters_element ON characters(element_id);
CREATE INDEX idx_charpub_pub        ON character_publications(publication_id);

-- ── v_character_summary ─────────────────────────────────────────────────────
-- One row per character with its element, number of states and how many
-- publications define, describe or use it.
CREATE VIEW v_character_summary AS
SELECT c.character_id,
       c.character_name,
       COALESCE(c.character_type, 'Not recorded')            AS character_type,
       c.is_ordered,
       COALESCE(c.anatomical_region, e.anatomical_region, 'Unassigned') AS anatomical_region,
       COALESCE(e.element_name, 'Unassigned')                AS skeletal_element,
       c.designation,
       c.is_diagnostic,
       c.declared_n_states,
       c.synonym_of,
       (SELECT COUNT(*) FROM character_states cs
         WHERE cs.character_id = c.character_id)             AS n_states,
       (SELECT COUNT(DISTINCT x.publication_id) FROM character_publications x
         WHERE x.character_id = c.character_id)              AS n_publications,
       (SELECT COUNT(*) FROM character_publications x
         WHERE x.character_id = c.character_id AND x.role IN ('CHAR', 'USE')) AS n_uses
FROM characters c
LEFT JOIN skeletal_elements e ON e.element_id = c.element_id;
