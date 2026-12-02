#!/usr/bin/env bash
# build_db.sh
# Export my working hominindex database (export_db.sh), load the export
# into the project database (load_data.sh), and write the analysis reports.
# Usage: ./scripts/build_db.sh <project_db> [source_db]
# Example: ./scripts/build_db.sh homchar_final hominindex
# Leave out <source_db> to load the CSVs already in data/hominindex/.
# The reports step reads config.py, so its DSN must point at <project_db>.

if [ $# -lt 1 ] || [ $# -gt 2 ]; then
    echo "Usage: $0 <project_db> [source_db]"
    exit 1
fi

PROJECT_DB="$1"
SOURCE_DB="${2:-}"
EXPORT_DIR="data/hominindex"
LOG_FILE="logs/build.log"

# The load drops tables, so never run it on the source database
if [ "$PROJECT_DB" = "$SOURCE_DB" ]; then
    echo "Error: <project_db> must be a different database from <source_db>"
    exit 1
fi

set -e                          # stop if any step fails
cd "$(dirname "$0")/.."         # run from the project folder
mkdir -p "$EXPORT_DIR" logs

# Clear the log file
> "$LOG_FILE"

# Stop now if either database can't be reached
psql -d "$PROJECT_DB" -q -c "SELECT 1" > /dev/null
if [ -n "$SOURCE_DB" ]; then
    psql -d "$SOURCE_DB" -q -c "SELECT 1" > /dev/null
fi

# 1. Export the source database (it is only read; see export_db.sh)
if [ -n "$SOURCE_DB" ]; then
    bash scripts/export_db.sh "$SOURCE_DB"
else
    echo "No source database given: using the CSVs in $EXPORT_DIR"
fi
echo ""

# 2. Check the export: valid UTF-8, and no text lost as '????'
echo "Checking the export"
for FILE in "$EXPORT_DIR"/*.csv; do
    if ! iconv -f UTF-8 -t UTF-8 "$FILE" > /dev/null 2>&1; then
        echo "  $(basename "$FILE"): not valid UTF-8" | tee -a "$LOG_FILE"
    fi
    grep -n '??' "$FILE" | while IFS=: read -r LINE_NUM REST; do
        echo "  $(basename "$FILE") line $LINE_NUM: text lost before export (????)" | tee -a "$LOG_FILE"
    done
done
echo ""

# 3. Load the export into the project database (see load_data.sh)
bash scripts/load_data.sh "$PROJECT_DB"
echo ""

# 4. Write the CSV reports (Python reads the connection from config.py)
python3 python/reports.py reports
echo ""

echo "Build complete. Problems logged to: $LOG_FILE and logs/load_data.log"
