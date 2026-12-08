.PHONY: data lint test check

data:
	uv run triage-data

lint:
	uv run ruff check .
	uv run ruff format --check .

test:
	uv run pytest

check: lint test
