## Company careers finder (Wikidata-based)

This folder contains a **new approach** (not AmbitionBox scraping / not LinkedIn scraping):

- Take a list of company names (txt/csv)
- Resolve each company to an entity via **Wikidata search**
- Read the **official website** property from Wikidata (when available)
- Probe common **careers/jobs URLs** on that website (e.g. `/careers`, `/jobs`)
- Export results to CSV

### Input formats

- `companies.txt`: one company name per line
- CSV with a `company_name` column

### Run

```bash
cd /home/priyanshsrivastava/Office/Programs/misc
source .venv/bin/activate

python company_careers_finder/wikidata_careers_finder.py \
  --in companies.txt \
  --out company_careers_finder/company_careers.csv
```

### Notes

- This is **not guaranteed** to find every company’s website (Wikidata coverage varies).
- Careers URL detection is heuristic (tries common paths and keeps the first working URL).



