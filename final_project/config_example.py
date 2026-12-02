# config_example.py — copy to config.py and fill in your own details.
#   cp config_example.py config.py
# config.py is listed in .gitignore and must never be committed.

# Project database: build_db.sh DROPS and rebuilds its tables.
DSN = "postgresql://USERNAME@localhost/homchar_final"

# Working database to export from: only ever read.
SOURCE_DSN = "postgresql://USERNAME@localhost/hominindex"
