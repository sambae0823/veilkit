PYTHON ?= python
DEMO_OUT ?= demo_out
# Fixed salt so the gate runs are reproducible (the same salt `veilkit demo` uses).
GATE_SALT = veilkit-demo

# Quality gates from docs/ACCEPTANCE.md (v0.1 plus "Quality gates (v0.2)"), as
# --fail-if expressions on report.json["summary"] keys. A check FAILS the build
# when its comparison holds. ORG_STANDALONE canary survival is reported, not gated.
# tests/test_verify_gates.py keeps this list in step with ACCEPTANCE.md.
L1_GATES = \
	--fail-if 'leak_rate_EMAIL>0' \
	--fail-if 'leak_rate_PHONE>0' \
	--fail-if 'leak_rate_SSN>0' \
	--fail-if 'leak_rate_CREDIT_CARD>0' \
	--fail-if 'leak_rate_IP_ADDRESS>0' \
	--fail-if 'leak_rate_API_KEY>0' \
	--fail-if 'leak_rate_URL>0' \
	--fail-if 'leak_rate_HANDLE>0' \
	--fail-if 'canary_survival_EMAIL>0' \
	--fail-if 'canary_survival_PHONE>0' \
	--fail-if 'canary_survival_SSN>0' \
	--fail-if 'canary_survival_CREDIT_CARD>0' \
	--fail-if 'canary_survival_IP_ADDRESS>0' \
	--fail-if 'canary_survival_API_KEY>0' \
	--fail-if 'canary_survival_URL>0' \
	--fail-if 'leak_rate_PERSON>0.10' \
	--fail-if 'canary_survival_PERSON_COMMON>0.10' \
	--fail-if 'consistency<1' \
	--fail-if 'false_positive_rate>0.05' \
	--fail-if 'leak_rate_DATE>0' \
	--fail-if 'leak_rate_MONEY>0' \
	--fail-if 'leak_rate_ORG>0.10'

L3_GATES = \
	--fail-if 'leak_rate_EMAIL>0' \
	--fail-if 'leak_rate_PHONE>0' \
	--fail-if 'leak_rate_SSN>0' \
	--fail-if 'leak_rate_CREDIT_CARD>0' \
	--fail-if 'leak_rate_IP_ADDRESS>0' \
	--fail-if 'leak_rate_URL>0' \
	--fail-if 'leak_rate_API_KEY>0' \
	--fail-if 'leak_rate_HANDLE>0' \
	--fail-if 'leak_rate_NUMBER_ID>0' \
	--fail-if 'leak_rate_structured>0' \
	--fail-if 'leak_rate_ORG>0.10'

.PHONY: install lint test demo build verify

install:
	$(PYTHON) -m pip install -e '.[dev]'

lint:
	ruff check .

test:
	pytest

# Writes the demo reports, then enforces the quality gates at L1 and L3
# (veilkit eval exits 1 on any violated --fail-if, which fails the build).
demo:
	veilkit demo --out $(DEMO_OUT)
	veilkit eval $(DEMO_OUT)/corpus.jsonl --level 1 --salt $(GATE_SALT) --out $(DEMO_OUT)/gates/L1 $(L1_GATES)
	@echo "L1 quality gates passed"
	veilkit eval $(DEMO_OUT)/corpus.jsonl --level 3 --salt $(GATE_SALT) --out $(DEMO_OUT)/gates/L3 $(L3_GATES)
	@echo "L3 quality gates passed"

build:
	$(PYTHON) -m build

# Runs sequentially (even under -j) so the gates fire in this order.
verify:
	$(MAKE) lint
	$(MAKE) test
	$(MAKE) demo
	$(MAKE) build
