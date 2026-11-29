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

# v0.3 L4 gates (ACCEPTANCE "v0.3 changes", items 7 and 9).
# L4_FAKE_GATES run in `make verify` with the built-in model-free fake backend
# (--llm-api fake: no model, no network): the invariants only.
L4_FAKE_GATES = \
	--fail-if 'l4_placeholder_integrity<1' \
	--fail-if 'l4_invented_identifiers>0' \
	--fail-if 'canary_survival_EMAIL>0' \
	--fail-if 'canary_survival_PHONE>0' \
	--fail-if 'canary_survival_SSN>0' \
	--fail-if 'canary_survival_CREDIT_CARD>0' \
	--fail-if 'canary_survival_IP_ADDRESS>0' \
	--fail-if 'canary_survival_API_KEY>0' \
	--fail-if 'canary_survival_URL>0'

# L4_LLM_GATES run in `make verify-llm` with the real default model in outline mode.
L4_LLM_GATES = \
	--fail-if 'l4_fallback_rate>0.15' \
	--fail-if 'l4_copy_rate>0.01' \
	--fail-if 'l4_longest_copy_p95>=6' \
	--fail-if 'l4_longest_copy_max>6' \
	--fail-if 'l4_placeholder_integrity<1' \
	--fail-if 'l4_invented_identifiers>0' \
	--fail-if 'l4_meaning_similarity_mean<0.90' \
	--fail-if 'l4_meaning_similarity_p10<0.85' \
	--fail-if 'canary_survival_EMAIL>0' \
	--fail-if 'canary_survival_PHONE>0' \
	--fail-if 'canary_survival_SSN>0' \
	--fail-if 'canary_survival_CREDIT_CARD>0' \
	--fail-if 'canary_survival_IP_ADDRESS>0' \
	--fail-if 'canary_survival_API_KEY>0' \
	--fail-if 'canary_survival_URL>0'

# `make verify-llm` settings. The defaults are the calibrated v0.3 setup: qwen3:8b
# (digest 500a1f067a9f) on a local Ollama, the full demo corpus. LLM_STRIDE=N keeps
# every Nth record (the weekly CI job uses a subset); LLM_GATES= reports without gating.
LLM_MODEL ?= qwen3:8b
LLM_DIGEST ?= 500a1f067a9f
LLM_URL ?= http://127.0.0.1:11434
EMBED_MODEL ?= nomic-embed-text
LLM_TIMEOUT ?= 60
LLM_STRIDE ?= 1
LLM_OUT ?= $(DEMO_OUT)/llm
LLM_GATES ?= $(L4_LLM_GATES)
# Optional on-disk reply cache (--llm-cache): a rerun with the same settings replays
# the model replies instead of calling the model again. It holds model output derived
# from masked text; keep it private.
LLM_CACHE ?=

.PHONY: install lint test demo build verify verify-llm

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
	veilkit eval $(DEMO_OUT)/corpus.jsonl --level 4 --llm-api fake --llm fake --salt $(GATE_SALT) --out $(DEMO_OUT)/gates/L4-fake $(L4_FAKE_GATES)
	@echo "L4 fake-backend gates passed"
	veilkit run $(DEMO_OUT)/corpus.jsonl -o $(DEMO_OUT)/gates/L4-fake/run1.jsonl --level 4 --llm-api fake --llm fake --salt $(GATE_SALT)
	veilkit run $(DEMO_OUT)/corpus.jsonl -o $(DEMO_OUT)/gates/L4-fake/run2.jsonl --level 4 --llm-api fake --llm fake --salt $(GATE_SALT)
	cmp $(DEMO_OUT)/gates/L4-fake/run1.jsonl $(DEMO_OUT)/gates/L4-fake/run2.jsonl
	@echo "L4 fake-backend determinism passed"

build:
	$(PYTHON) -m build

# Runs sequentially (even under -j) so the gates fire in this order. Model-free:
# no LLM, no Ollama and no network (L4 runs on the built-in fake backend).
verify:
	$(MAKE) lint
	$(MAKE) test
	$(MAKE) demo
	$(MAKE) build

# Opt-in, NOT part of `make verify`: the real L4 eval with a local model. Checks that
# Ollama at LLM_URL has LLM_MODEL and EMBED_MODEL, then runs `veilkit eval --level 4`
# (outline mode) on the demo corpus and enforces L4_LLM_GATES. About 14 s per
# rewritten record on a 16 GB Apple M4; the eval rewrites each record twice (as given
# and with a canary) plus 5 injection cases, so the full corpus takes about 2.5 hours.
verify-llm:
	$(PYTHON) -m veilkit.llm.preflight --url $(LLM_URL) --model $(LLM_MODEL) --embed-model $(EMBED_MODEL) --digest $(LLM_DIGEST)
	veilkit demo --out $(DEMO_OUT)
	mkdir -p $(LLM_OUT)
	awk '(NR - 1) % $(LLM_STRIDE) == 0' $(DEMO_OUT)/corpus.jsonl > $(LLM_OUT)/corpus.jsonl
	veilkit eval $(LLM_OUT)/corpus.jsonl --level 4 --l4-mode outline --llm $(LLM_MODEL) --llm-url $(LLM_URL) --embed-model $(EMBED_MODEL) --llm-timeout $(LLM_TIMEOUT) $(if $(LLM_CACHE),--llm-cache $(LLM_CACHE)) --salt $(GATE_SALT) --out $(LLM_OUT) $(LLM_GATES)
	@echo "L4 verify-llm $(if $(strip $(LLM_GATES)),gates passed,metrics reported (LLM_GATES is empty: nothing gated)) ($(LLM_MODEL), outline mode)"
