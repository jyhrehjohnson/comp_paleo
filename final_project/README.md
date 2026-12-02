# Hominin Character State Database: final project

How are the hominin morphological characters in my working database
distributed across the skeleton, which are actually used, and which are
synonyms or duplicates?

| File | What it is |
|---|---|
| `final_report.qmd` → `final_report.html` | Project report (all six components) |
| `slides.qmd` → `slides.html` | 15-minute revealjs talk, same code as the report |
| `scripts/export_db.sh` | Shell script: exports every `hominindex_` table to `data/hominindex/*.csv` |
| `scripts/load_data.sh` | Shell script: loads `data/hominindex/*.csv` into the project database |
| `scripts/build_db.sh` | Runs everything: export → check → `load_data.sh` → reports |
| `sql/schema.sql` | `CREATE TABLE` statements and the `v_character_summary` view |
| `python/homchar_analysis.py` | All analysis queries; used by the report, slides and reports |
| `python/reports.py` | Writes every analysis table to `reports/*.csv` |
| `data/hominindex/` | CSV export of the hominindex database |
| `data/export/` | Older export of the database (before it was renamed); no longer used |
| `images/` | Screenshots of the HominIndex web app |
| `analysis figures/` | Every figure in the report, saved as PNG |
| `reports/` | Generated CSV reports |
| `_freeze/` | Saved results, so the report re-renders without the database |

## Two databases

* `hominindex` is my working database (it was called `hominincharacters`
  before I rebuilt it for the HominIndex web app). The scripts only read it.
* `homchar_final` is the project database. `build_db.sh` drops and rebuilds its
  tables every run, and refuses to run if the two names are the same.
  `DSN` in `config.py` must point at it, because the reports step reads it.

## Setup (once)

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
createdb homchar_final
cp config_example.py config.py   # then edit; config.py is git-ignored
```

## Build and render

```bash
bash scripts/export_db.sh hominindex           # export hominindex to data/hominindex/
bash scripts/load_data.sh homchar_final        # load data/hominindex/ into homchar_final
./scripts/build_db.sh homchar_final hominindex # export, check, load, write reports/
./scripts/build_db.sh homchar_final            # rebuild from the CSVs in data/hominindex/
quarto render final_report.qmd                 # renders final_report.html
```

## Recording synonyms

`reports/synonym_candidates.csv` lists pairs of characters that look similar.
For each pair you decide is a true synonym, set the junior character's
*synonym of* link in HominIndex, then export and rebuild. `load_data.sh`
copies the link to `characters.synonym_of`.
