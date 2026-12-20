.PHONY: test build plan deploy destroy

PY := backend/.venv/bin/python

$(PY):
	python3 -m venv backend/.venv && $(PY) -m pip install -q boto3 "moto[dynamodb]" pytest

test: $(PY)
	cd solver && ../$(PY) -m pytest -q
	./backend/build.sh && cd backend && .venv/bin/python -m pytest -q tests

build:
	./backend/build.sh

plan: build
	cd infra && terraform plan

deploy: build
	cd infra && terraform apply

destroy:
	cd infra && terraform destroy
