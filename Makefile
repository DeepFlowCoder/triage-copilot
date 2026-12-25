.PHONY: data lint test e2e check

data:
	uv run triage-data

lint:
	uv run ruff check .
	uv run ruff format --check .

test:
	uv run pytest

e2e:
	uv run pytest -m e2e tests/e2e

check: lint test
