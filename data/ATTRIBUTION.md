# World name corpus attribution

Stork’s Name generator prefers `world-names.sqlite3` (hundreds of thousands of
first names). If the SQLite file is missing, it falls back to
`world-names.json` (~18k curated entries).

## SQLite corpus (`world-names.sqlite3`)

Built locally with:

```bash
make corpus-db
# optional overlays:
make corpus-db BULK=/tmp/first-names.txt HADLEY=/tmp/baby-names.csv
```

Sources merged by `scripts/import_names_db.py`:

- [philipperemy/name-dataset](https://github.com/philipperemy/name-dataset) (`names-dataset` PyPI package) — first names with country/gender signals
- Curated regional shortlists from `scripts/build_world_names.py` / `world-names.json`
- Optional: [smashew/NameDatabases](https://github.com/smashew/NameDatabases) first-names dump
- Optional: Hadley Wickham `baby-names.csv` (US SSA-derived)

Country codes are mapped to Stork region chips (`en`, `ru`, `he`, `ar`, `fr`,
`de`, `es`, …) plus `intl`.

## JSON fallback (`world-names.json`)

```bash
curl -fsSL -o /tmp/first-names.txt \
  'https://raw.githubusercontent.com/smashew/NameDatabases/master/NamesDatabases/first%20names/all.txt'
.venv/bin/python scripts/build_world_names.py --bulk /tmp/first-names.txt
```

Stork does not call external name APIs at runtime.
