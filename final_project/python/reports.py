"""
reports.py — write every analysis report to reports/*.csv.

Usage:  python python/reports.py [output_dir]
Called by scripts/build_db.sh after the database is loaded.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from homchar_analysis import get_engine, write_reports  # noqa: E402

if __name__ == "__main__":
    out = sys.argv[1] if len(sys.argv) > 1 else Path(__file__).resolve().parents[1] / "reports"
    for name, (path, n) in write_reports(get_engine(), out).items():
        print(f"  {name:<22} {n:>4} rows  → {path.name}")
