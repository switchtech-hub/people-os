.PHONY: install up down migrate run shell test test-all coverage lint guardrails check clean

install:
	pip install -r requirements/dev.pip -r requirements/test.pip
	pre-commit install

up:
	docker compose up -d db

down:
	docker compose down

migrate:
	python manage.py migrate

makemigrations:
	python manage.py makemigrations

run:
	python manage.py runserver

shell:
	python manage.py shell_plus

test:
	pytest -m "not slow and not transactional"

test-all:
	pytest

coverage:
	pytest --cov=peopleos --cov-report=html --cov-report=term-missing
	@echo "Open htmlcov/index.html"

lint:
	pre-commit run --all-files

guardrails:
	python scripts/guardrails.py

# Everything CI runs. Run this before every push.
check: lint guardrails
	python manage.py makemigrations --check --dry-run
	pytest --cov=peopleos --cov-report=term-missing
	coverage report --include="peopleos/lib/*" --fail-under=100

clean:
	find . -type d -name __pycache__ -exec rm -rf {} + 2>/dev/null || true
	rm -rf htmlcov .coverage coverage.xml .pytest_cache
