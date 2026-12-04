# PeakWatch developer commands.
#   make up                 run everything in Docker
#   make install && make dev  run everything locally (Python 3.11+, Node 20)
#   make test               backend + mock test suites
PY := $(CURDIR)/.venv/bin/python
SHELL := /bin/bash

.PHONY: install dev seed test up

install:
	python3 -m venv .venv
	$(PY) -m pip install -q -r backend/requirements-dev.txt -r mock_ies/requirements-dev.txt
	cd frontend && npm ci

# Runs the three services together; Ctrl-C stops all of them.
dev:
	set -a; [ -f .env ] && . ./.env; set +a; \
	export SIM_START=$$(date +%s); \
	trap 'kill 0' INT TERM; \
	(cd backend && $(PY) ../seed/seed.py && $(PY) -m uvicorn app.main:app --port 8400) & \
	$(PY) -m uvicorn mock_ies.main:app --port 8401 & \
	(cd frontend && npm run dev) & \
	wait

seed:
	cd backend && $(PY) ../seed/seed.py

test:
	$(PY) -m pytest -q

# SIM_START = the launch instant, shared by backend and mock for the fast test clock.
up:
	SIM_START=$$(date +%s) docker compose up --build
