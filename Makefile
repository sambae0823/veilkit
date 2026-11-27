PYTHON ?= python

.PHONY: install lint test demo build verify

install:
	$(PYTHON) -m pip install -e '.[dev]'

lint:
	ruff check .

test:
	pytest

demo:
	priveil demo --out demo_out

build:
	$(PYTHON) -m build

# Runs sequentially (even under -j) so the gates fire in this order.
verify:
	$(MAKE) lint
	$(MAKE) test
	$(MAKE) demo
	$(MAKE) build
