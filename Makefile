# Kestrel Bay inventory: local dev shortcuts.
# Backend commands run from backend/ inside its virtualenv.

PYTHON ?= python3
VENV := backend/.venv
ifeq ($(OS),Windows_NT)
	BIN := $(VENV)/Scripts
else
	BIN := $(VENV)/bin
endif

.PHONY: install db migrate seed test dev dev-api dev-web

install:
	$(PYTHON) -m venv $(VENV)
	$(BIN)/python -m pip install --upgrade pip
	$(BIN)/python -m pip install -r backend/requirements.txt
	cd frontend && npm install

db:
	docker compose up -d --wait db

migrate:
	cd backend && ../$(BIN)/alembic upgrade head

seed:
	cd backend && ../$(BIN)/python -m scripts.seed

test:
	cd backend && ../$(BIN)/python -m pytest

dev-api:
	cd backend && ../$(BIN)/uvicorn app.main:app --reload --port 8000

dev-web:
	cd frontend && npm run dev

dev:
	$(MAKE) -j2 dev-api dev-web
