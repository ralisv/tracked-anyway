# Builds the results from a crawl, step by step. The notebooks (analysis, model) come in later steps.
#   make tables                    data/raw → data/tables
#   make tables CRAWL=data/pilot   data/pilot/raw → data/pilot/tables
CRAWL ?= data

.PHONY: tables
tables:
	python -m tracked_anyway.extract --crawl $(CRAWL)
