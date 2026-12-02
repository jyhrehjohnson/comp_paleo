#!/usr/bin/env bash
# export_db.sh
# Save every HominIndex table in my PostgreSQL database as a CSV.
# The database is only read, never changed.
# Usage: ./scripts/export_db.sh <database>
# Run it from the final_project folder.

# Section 1: check the argument and the connection
if [ $# -ne 1 ]; then
    echo "Usage: $0 <database>"
    exit 1
fi
if ! psql -d "$1" -q -c "SELECT 1" > /dev/null; then
    echo "Error: cannot connect to database $1"
    exit 1
fi

# Section 2: settings
DATABASE="$1"
EXPORT_DIR="data/hominindex"
LOG_FILE="logs/export.log"
mkdir -p "$EXPORT_DIR" logs

# Section 3: clear the log and list the app's tables
> "$LOG_FILE"
echo "Exporting tables from: $DATABASE" |
    tee -a "$LOG_FILE"
TABLES=$(psql -d "$DATABASE" -At -c "SELECT tablename
    FROM pg_tables WHERE schemaname = 'public'
    AND tablename LIKE 'hominindex\_%' ORDER BY tablename")

# Section 4: copy each table out to a CSV
# (via a .tmp file, so a failed copy keeps the old CSV)
for TABLE in $TABLES; do
    FILE="$EXPORT_DIR/$TABLE.csv"
    if psql -d "$DATABASE" -q 2> /dev/null \
            -c "\copy $TABLE TO '$FILE.tmp' CSV HEADER"; then
        mv "$FILE.tmp" "$FILE"
        # Section 5: report the row count
        ROWS=$(psql -d "$DATABASE" -At \
               -c "SELECT COUNT(*) FROM $TABLE")
        echo "  $TABLE: $ROWS rows" | tee -a "$LOG_FILE"
    else
        rm -f "$FILE.tmp"
        echo "  $TABLE: export failed, old CSV kept" |
            tee -a "$LOG_FILE"
    fi
done

echo "Done. CSVs are in $EXPORT_DIR"
