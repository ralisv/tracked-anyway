# Builds the tables from a crawl. The notebooks in notebooks/ read them; each says how to run it.
#   make tables                    data/raw → data/tables
#   make tables CRAWL=data/pilot   data/pilot/raw → data/pilot/tables
CRAWL ?= data

.PHONY: tables
tables:
	python -m tracked_anyway.extract --crawl $(CRAWL)
