# HominIndex: a hominin character database (final project)

How are the hominin morphological characters in my working database
distributed across the skeleton, which are actually used, and which are
synonyms or duplicates?

| File | What it is |
|---|---|
| `final_report.qmd` → `final_report.html` | Project report (all six components) |
| `johnson_final_presentation.pptx` | Slides for the 15-minute talk |
| `scripts/export_db.sh` | Shell script: exports every `hominindex_` table to `data/hominindex/*.csv` |
| `scripts/load_data.sh` | Shell script: loads `data/hominindex/*.csv` into the project database |
| `sql/schema.sql` | `CREATE TABLE` statements and the `v_character_summary` view |
| `sql/hominindex_schema.sql` | Structure of the hominindex tables, for reference (no data) |
| `python/homchar_analysis.py` | All analysis queries, used by the report |
| `config_example.py` | Template for `config.py`, which holds the database connection |
| `data/hominindex/` | CSV export of the hominindex database |
| `images/` | Screenshots of the HominIndex web app |
| `analysis figures/` | Every figure in the report, saved as PNG |
| `reports/` | CSV reports written when the report renders |
| `references.bib` | References cited in the report |

## Two databases

* `hominindex` is my working database (it was called `hominincharacters`
  before I rebuilt it for the HominIndex web app). The scripts only read it.
* `homchar_final` is the project database. `load_data.sh` drops and rebuilds
  its tables every run. `DSN` in `config.py` must point at it.

## Setup (once)

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
createdb homchar_final
cp config_example.py config.py   # then edit; config.py is git-ignored
```

## Run

From the `final_project` folder:

```bash
bash scripts/export_db.sh hominindex     # 1. export the working database
bash scripts/load_data.sh homchar_final  # 2. load the project database
quarto render final_report.qmd           # 3. analyse and write the report
```

## Recording synonyms

`reports/synonym_candidates.csv` lists pairs of characters that look similar.
For each pair you decide is a true synonym, set the junior character's
*synonym of* link in HominIndex, then run the three steps again.
`load_data.sh` copies the link to `characters.synonym_of`.
