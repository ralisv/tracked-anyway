# Builds the tables from a crawl, then runs the notebooks on them into reports/ (gitignored).
#   make tables                       data/final-crawl/raw → data/final-crawl/tables
#   make notebooks                    notebooks/*.ipynb → reports/*.ipynb, on data/final-crawl
#   make notebooks CRAWL=data/pilot   the same on another crawl
CRAWL ?= data/final-crawl

.PHONY: tables notebooks
tables:
	python -m tracked_anyway.extract --crawl $(CRAWL)

notebooks:
	mkdir -p reports
	for notebook in notebooks/*.ipynb; do papermill $$notebook reports/$$(basename $$notebook) -p CRAWL $(CRAWL) || exit 1; done
