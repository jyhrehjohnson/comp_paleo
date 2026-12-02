#!/usr/bin/env bash
# load_data.sh
# Load the hominindex export (data/hominindex/*.csv)
# into the project database.
# Usage: ./scripts/load_data.sh <database>
# Example: ./scripts/load_data.sh homchar_final

# ── Section 1: check the arguments
if [ $# -ne 1 ]; then
    echo "Usage: $0 <database>"
    exit 1
fi

# ── Section 2: settings
DATABASE="$1"
EXPORT_DIR="data/hominindex"
LOG_FILE="logs/load_data.log"
TABLES="hominindex_publication hominindex_skeletalelement
        hominindex_character hominindex_character_skeletal_elements
        hominindex_characterstate hominindex_characterpublication"

set -e                     # stop if any command fails
cd "$(dirname "$0")/.."    # run from the project folder
mkdir -p logs
> "$LOG_FILE"              # clear the log file

echo "Loading data into: $DATABASE"

# ── Section 3: create the empty project tables
psql -d "$DATABASE" -q -c "SET client_min_messages = warning" \
     -f sql/schema.sql

# ── Section 4: copy each CSV into a staging table
for TABLE in $TABLES; do
    FILE="$EXPORT_DIR/$TABLE.csv"
    HEADER=$(head -1 "$FILE" | tr -d '\r')
    COLUMNS=$(echo "$HEADER" | sed 's/,/ text, /g')
    TRIMS=$(echo "$HEADER" |
            sed -E 's/([^,]+)/\1 = btrim(\1)/g')

    psql -d "$DATABASE" -q -c "
        SET client_min_messages = warning;
        DROP TABLE IF EXISTS $TABLE;
        CREATE TABLE $TABLE ($COLUMNS text);"
    psql -d "$DATABASE" -q -c \
        "\copy $TABLE FROM '$FILE' CSV HEADER"
    psql -d "$DATABASE" -q -c "UPDATE $TABLE SET $TRIMS;"
    echo "  staged $TABLE"
done

# ── Section 5: log characters whose element text and
#    element link disagree (the link is the one used)
psql -d "$DATABASE" -At -F $'\t' -c "
    SELECT c.id, c.skeletal_element, e.name
    FROM hominindex_character c
    JOIN hominindex_character_skeletal_elements l
         ON l.character_id = c.id
    JOIN hominindex_skeletalelement e
         ON e.id = l.skeletalelement_id
    WHERE c.skeletal_element <> e.name" |
while IFS=$'\t' read -r ID TEXT LINKED; do
    echo "  character $ID: text '$TEXT', linked '$LINKED'" |
        tee -a "$LOG_FILE"
done

# ── Section 6: translate the codes and fill the tables
psql -d "$DATABASE" -q -v ON_ERROR_STOP=1 -c "
    INSERT INTO publications (publication_id, citation, pub_year)
    SELECT id::int,
           CASE WHEN year <> '' THEN regexp_replace(authors, ',.*$', '') || ' ' || year
                ELSE citation_key END,
           nullif(year, '')::numeric::int
    FROM hominindex_publication;

    INSERT INTO skeletal_elements
           (element_id, element_name, anatomical_region)
    SELECT id::int, name,
           CASE anatomical_region
                WHEN 'CR'   THEN 'Cranial'
                WHEN 'CF'   THEN 'Craniofacial'
                WHEN 'DEN'  THEN 'Dental'
                WHEN 'POST' THEN 'Postcranial' END
    FROM hominindex_skeletalelement;

    INSERT INTO characters
           (character_id, character_name, definition,
            character_type, is_ordered, anatomical_region,
            element_id, uberon_id, designation,
            is_diagnostic, declared_n_states, notes, synonym_of)
    SELECT c.id::int,
           c.character,
           nullif(c.description, ''),
           t.ctype,
           CASE WHEN t.ctype = 'multistate' THEN
                CASE upper(c.multistate_type)
                     WHEN 'OM'        THEN 1
                     WHEN 'ORDERED'   THEN 1
                     WHEN 'UM'        THEN 0
                     WHEN 'UNORDERED' THEN 0 END END,
           CASE c.anatomical_region
                WHEN 'CR'   THEN 'Cranial'
                WHEN 'CF'   THEN 'Craniofacial'
                WHEN 'DEN'  THEN 'Dental'
                WHEN 'POST' THEN 'Postcranial' END,
           l.element_id,
           CASE WHEN c.uberon_id ~ '^UBERON:[0-9]{7}$'
                THEN c.uberon_id END,
           CASE WHEN upper(c.character_designation)
                     IN ('PHY', 'TAX', 'BOTH')
                THEN upper(c.character_designation) END,
           CASE c.character_significance
                WHEN 'D' THEN true WHEN 'ND' THEN false END,
           nullif(c.number_of_states, '')::numeric::int,
           nullif(c.notes, ''),
           nullif(c.synonym_of_id, '')::int
    FROM hominindex_character c
    LEFT JOIN (SELECT character_id,
                      min(skeletalelement_id::int) AS element_id
               FROM hominindex_character_skeletal_elements
               GROUP BY character_id) l ON l.character_id = c.id
    CROSS JOIN LATERAL (
        SELECT CASE WHEN c.character_type = 'C'
                    THEN 'continuous'
                    WHEN c.character_type = 'D'
                         AND count(*) > 2 THEN 'multistate'
                    WHEN c.character_type = 'D'
                    THEN 'discrete' END AS ctype
        FROM hominindex_characterstate s
        WHERE s.character_id = c.id) t;

    UPDATE skeletal_elements e SET uberon_id = (
        SELECT c.uberon_id FROM characters c
        WHERE c.element_id = e.element_id
          AND c.uberon_id IS NOT NULL
        GROUP BY c.uberon_id
        ORDER BY count(*) DESC, c.uberon_id LIMIT 1);

    INSERT INTO character_states (state_id, character_id,
           state_code, state_name, state_description)
    SELECT id::int, character_id::int, state_code,
           coalesce(nullif(state_name, ''), '(unnamed)'),
           nullif(state_description, '')
    FROM hominindex_characterstate;

    INSERT INTO character_publications
           (character_id, publication_id, role)
    SELECT DISTINCT character_id::int, publication_id::int, role
    FROM hominindex_characterpublication;"

# ── Section 7: log characters with no skeletal element
psql -d "$DATABASE" -At -F $'\t' -c "
    SELECT character_id, character_name FROM characters
    WHERE element_id IS NULL ORDER BY character_id" |
while IFS=$'\t' read -r ID NAME; do
    echo "  character $ID: no skeletal element ($NAME)" \
        >> "$LOG_FILE"
done

# ── Section 8: drop the staging tables, report totals
for TABLE in $TABLES; do
    psql -d "$DATABASE" -q -c "DROP TABLE $TABLE;"
done

psql -d "$DATABASE" -At -c "
    SELECT 'Loaded ' || count(*) || ' characters'
    FROM characters"
echo "Load complete. Problems logged to: $LOG_FILE"
