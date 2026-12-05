.DEFAULT_GOAL := help
.PHONY: help install lint format test clean

help: ## Show this help
	@grep -E '^[a-zA-Z_-]+:.*?## ' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "%-10s %s\n", $$1, $$2}'

install: ## Install the project and dev dependencies into .venv
	uv sync --locked

lint: ## Run ruff lint and format checks
	uv run --locked ruff check .
	uv run --locked ruff format --check .

format: ## Apply ruff fixes and formatting
	uv run --locked ruff check --fix .
	uv run --locked ruff format .

test: ## Run the test suite
	uv run --locked pytest

clean: ## Remove caches, build output and the virtualenv
	rm -rf .pytest_cache .ruff_cache .coverage htmlcov dist build .venv
	find . -type d -name __pycache__ -prune -exec rm -rf {} +
	find . -type d -name '*.egg-info' -prune -exec rm -rf {} +
