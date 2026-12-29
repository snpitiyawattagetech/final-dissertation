PY := .venv/bin/python

.PHONY: setup mock db clean-data features train explain all app test real rebuild reports backup

setup:            ## create virtualenv + install dependencies
	/opt/homebrew/bin/python3.13 -m venv .venv && .venv/bin/pip install -r requirements.txt

mock:             ## regenerate synthetic data (deterministic) in 01_raw_sources/mock_synthetic
	$(PY) scripts/generate_mock_data.py --seed 42

db:               ## create database + reference tables
	$(PY) -m src.cli --source mock init

clean-data:       ## clean + align + audit
	$(PY) -m src.cli --source mock clean align audit

features:
	$(PY) -m src.cli --source mock features

train:            ## rolling-origin training + evaluation (~2 min)
	$(PY) -m src.cli --source mock train

explain:          ## permutation importance + SHAP + stability (~3 min)
	$(PY) -m src.cli --source mock explain

all:              ## full MOCK rebuild (synthetic test data)
	$(PY) -m src.cli --source mock all

deploy-db:        ## write compressed database snapshots for hosting (03_database/deploy/)
	.venv/bin/python -m src.db.deploy

app:              ## launch the dashboard
	.venv/bin/streamlit run 08_dashboard/dashboard.py

test:
	$(PY) -m pytest tests -q -p no:warnings

real:             ## REAL data: ingest 01_raw_sources -> train -> explain -> reports (incremental)
	$(PY) -m src.cli --source real pipeline

rebuild:          ## REAL data: delete and rebuild 03_database/dengue_real.db from the raw sources
	$(PY) -m src.cli --source real rebuild

reports:          ## REAL data: regenerate 04_reports, 05_figures, 02_processed_data, 07_model_results
	$(PY) -m src.cli --source real reports

backup:           ## REAL data: back up the database to 03_database/backups/
	$(PY) -m src.cli --source real backup
