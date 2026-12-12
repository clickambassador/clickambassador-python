.PHONY: generate sync check test
PY ?= python

generate:  ## regenerate src/clickambassador/_generated from openapi/*.json
	$(PY) scripts/generate.py
	$(PY) -m ruff check -q --select I --fix src/clickambassador/_generated
	$(PY) -m ruff format -q src/clickambassador/_generated

sync:  ## fetch the live API document, then regenerate
	$(PY) scripts/generate.py --fetch
	$(PY) -m ruff check -q --select I --fix src/clickambassador/_generated
	$(PY) -m ruff format -q src/clickambassador/_generated

check:
	$(PY) -m ruff check .
	$(PY) -m ruff format --check .
	$(PY) -m mypy

test:
	$(PY) -m pytest
