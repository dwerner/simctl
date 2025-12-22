# Sims 4 Mod Development
PYTHON := .venv/bin/python

.PHONY: build clean

build:
	$(PYTHON) tools/build.py

clean:
	rm -rf dist/*.ts4script
	rm -rf src/scripts/*/__pycache__
