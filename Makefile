# Grocery Management System with AI — Developer Entry Points

PY := backend/.venv/bin/python
PIP := backend/.venv/bin/pip
UVICORN := backend/.venv/bin/uvicorn
PYTEST := backend/.venv/bin/pytest

.DEFAULT_GOAL := help

.PHONY: help setup install-backend install-frontend dev-api dev-web build-web test backup restore

help: ## Show available commands
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-18s\033[0m %s\n", $$1, $$2}'

setup: install-backend install-frontend ## Install backend & frontend dependencies

install-backend: ## Create venv and install Python requirements
	@test -d backend/.venv || python3 -m venv backend/.venv
	$(PIP) install --quiet --upgrade pip
	$(PIP) install --quiet -r backend/requirements.txt

install-frontend: ## Install Node frontend dependencies
	cd frontend && npm install --no-audit --no-fund

dev-api: ## Run FastAPI backend on :8000
	cd backend && .venv/bin/uvicorn main:app --reload --port 8000

dev-web: ## Run React + Vite frontend on :5173
	cd frontend && npm run dev

build-web: ## Build production frontend bundle
	cd frontend && npm run build

test: ## Run full backend test suite
	cd backend && .venv/bin/pytest -v

backup: ## Create a verified SQLite backup (BACKUP_OUT=backups/grocery.db)
	cd backend && .venv/bin/python scripts/backup_restore.py backup --db grocery_ai.db --out $${BACKUP_OUT:-backups/grocery_backup.db}

restore: ## Restore SQLite database from BACKUP_IN
	cd backend && .venv/bin/python scripts/backup_restore.py restore --backup $${BACKUP_IN:-backups/grocery_backup.db} --db grocery_ai.db
