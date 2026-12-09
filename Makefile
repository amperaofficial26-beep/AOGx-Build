.PHONY: install dev run test lint format docker

install:
	python3 -m pip install -r requirements.txt

dev:
	python3 -m pip install -r requirements-dev.txt

run:
	python3 -m uvicorn aogx_build.main:app --host 0.0.0.0 --port 8000 --reload

test:
	python3 -m pytest

lint:
	python3 -m compileall -q aogx_build

format:
	python3 -m pip install ruff && ruff format aogx_build tests

docker:
	docker build -t aogi-build .
