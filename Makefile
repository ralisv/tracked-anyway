# Builds the tables from a crawl, then runs the notebooks on them into reports/ (gitignored).
#   make tables                       data/final-crawl/raw → data/final-crawl/tables
#   make notebooks                    notebooks/*.ipynb → reports/*.ipynb, on data/final-crawl
#   make notebooks CRAWL=data/pilot   the same on another crawl
CRAWL ?= data/final-crawl
GPU = uv run --group gpu python -m tracked_anyway.ml

.PHONY: tables notebooks model-answers model-embeddings
tables:
	python -m tracked_anyway.extract --crawl $(CRAWL)

notebooks:
	mkdir -p reports
	for notebook in notebooks/*.ipynb; do papermill $$notebook reports/$$(basename $$notebook) -p CRAWL $(CRAWL) || exit 1; done

model-answers:  # on a GPU machine
	$(GPU).vlm --crawl $(CRAWL)

model-embeddings:  # on a GPU machine
	$(GPU).embed --crawl $(CRAWL)
