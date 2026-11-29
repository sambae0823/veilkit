# Changelog

All notable changes to this project are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the project uses
[Semantic Versioning](https://semver.org/).

## [Unreleased]

## [0.3.0] - Pre-release

v0.3 adds **L4: rewrite with a local LLM**. It also ships the v0.2 changes
listed under "v0.2 changes" below, which were never released as a separate
version. Not yet published to PyPI.

### Added
- **L4 rewrite** (`--level 4`): L3 masking, then a local LLM writes an outline
  of the masked text (fixed JSON schema, re-validated in code) and rewrites
  the record from that outline alone. Code-side guards check placeholder
  integrity, copied runs of 6+ words, length, refusals and JSON output; a
  failure retries once and then falls back to the record's L3 text, never the
  original. The rewrite is re-scanned with veilkit's detectors and its
  placeholders are refilled with the L1 fakes. `--l4-mode paraphrase`
  rewrites the masked text directly (higher fidelity, lower privacy).
- LLM backends with standard-library HTTP only: Ollama (default,
  `http://127.0.0.1:11434`), OpenAI-compatible local servers (llama.cpp
  server, LM Studio, vLLM) and a model-free fake backend. LLM URLs must be on
  a loopback host unless `--allow-remote-llm` is passed, which prints a loud
  warning. Replies are cached per run in memory; `--llm-cache DIR` opts in to
  an on-disk cache (it holds model output derived from masked text).
- CLI flags for `veilkit run|eval --level 4`: `--llm`, `--llm-url`,
  `--llm-api`, `--llm-timeout`, `--llm-seed`, `--temperature`, `--l4-mode`,
  `--allow-remote-llm`, `--llm-cache`, and `--embed-model` for `eval`. Every
  L4 run reports on stderr how many records fell back to L3 and why; with an
  unreachable server every record is its L3 text and stderr says so.
- Python API: `Anonymizer(level=4, llm=...)`, `Anonymizer.rewrite()` (returns
  an `L4Result`), `anonymize(..., llm=...)` and
  `veilkit.l4.pipeline.rewrite_corpus`. L1–L3 output is unchanged.
- L4 eval metrics in `report.json` and `report.html`: fallback rate and
  reasons, copy rate and longest copied run (rewritten and all records;
  detected and refilled values break runs, as in the copy guard, and the
  earlier definition is reported as `*_unbroken`),
  placeholder integrity (final and first attempt), invented identifiers,
  meaning similarity and retrieval (with an embedding model), canary
  survival split by rewritten and fallback records, and five prompt-injection
  cases (reported, not gated).
- `make verify` gates L4 on the fake backend (placeholder integrity 1.0,
  0 invented identifiers, 0 structured canary survival) and checks that two
  L4 fake-backend runs are byte-identical. It stays model-free.
- `make verify-llm` (opt-in): checks the local Ollama server and models, then
  runs the L4 eval on the demo corpus with `qwen3:8b` and enforces every L4
  gate. An optional weekly GitHub Actions job runs it on a subset with a
  small model; it never runs on pull requests.

### Notes
- L4 is **measured, not guaranteed**. With the shipped outline prompt it does
  little for values veilkit did not detect; fallback records carry L3's
  leaks; paraphrase mode keeps undetected values; a reworded prompt injection
  can pass the copy guard; it takes about 14 s per record on a 16 GB Apple
  M4; and LLM output is only best-effort deterministic. See the README.

## v0.2 changes (never released separately; shipped in 0.3.0)

### Added
- Standalone organization detection with no email domain: legal suffixes
  (`Inc.`, `LLC`, `GmbH`, ...), contextual cues (`Zantoro wants the renewal`,
  `customer Zantoro`), gazetteer ORG terms, and corpus learning that applies
  an org seen anywhere to the whole corpus. New `ORG_STANDALONE` canary and
  standalone-org records in the demo corpus.
- Date and time formats `Feb 21st`, `21.02.2025`, `2/21`, `Q1 2025`,
  weekday-prefixed dates (`Friday, February 21, 2025`, one span including the
  weekday) and times (`3pm`, `15:30`), detected at every level.
- Money in full European format (`€1.234,56` is one span; no `[MONEY_1],56`
  at L3) and in more currencies: `¥ ₹ ₩ ₽ ₺ ₪ ₱ ₴`, prefixed dollars (`R$`,
  `C$`, `A$`, `HK$`, ...), upper-case ISO codes before or after the number
  (`JPY`, `CNY`, `INR`, `CHF`, `CAD`, `AUD`, `SEK`, `NOK`, `DKK`, `BRL`, `KRW`,
  `NZD`, `HKD`, `SGD`, `MXN`, `ZAR`, `PLN`, `CZK`, `TRY`, `RUB`, ...), the Swiss
  apostrophe thousands separator (`CHF 1’250.50`, `CHF 1'250.50`) and Indian
  lakh grouping (`₹1,25,000`).
- Regression test for the sentence `ok synced with Ravi Iqbal (@ravi.iqbal)
  and Zantoro wants the renewal at £619.08, signing on 2025-02-21`.
- `make verify` gates `leak_rate_DATE = 0` and `leak_rate_MONEY = 0` at L1
  and `leak_rate_ORG ≤ 0.10` at L1 and L3, on top of every v0.1 gate.
  `ORG_STANDALONE` canary survival is reported, not gated.

### Changed
- Renamed from priveil to veilkit: the distribution, the import package
  (`veilkit`), the CLI command (`veilkit`) and the `veilkit[presidio]` extra.
- L1 no longer keeps dates and amounts. Dates shift by one per-salt day
  offset (never 0) across the corpus and keep their original format; amounts
  get a consistent fake with about ±15% per-salt jitter that keeps the
  currency, separators and precision and never equals the original. Reports
  no longer label DATE or MONEY as "kept by design at L1".
- The `ORG_STANDALONE` canary now uses a dozen everyday sentences, most with
  no org cue (sentence-final, after verbs and prepositions, in lists),
  instead of the single cue phrase "<Org> wants the renewal.", and about half
  of the demo's standalone-org records now mention orgs that way too. The
  old phrasing matched the detector's cues and overstated detection: canary
  survival went from 0.00 to the real, much higher value (see the README).

## [0.1.0] - Pre-release

First pre-release. Not yet published to PyPI.

### Added
- Privacy levels L1 (pseudonymize), L2 (generalize) and L3 (mask). L4 and L5
  are on the roadmap only.
- Detection of `PERSON, ORG, EMAIL, PHONE, SSN, CREDIT_CARD, IP_ADDRESS, URL,
  API_KEY, HANDLE, CUSTOM, DATE, MONEY, NUMBER_ID` with regex detectors, a
  first-name dictionary with honorific cues, corpus learning from email
  addresses and handles, gazetteer files, and an optional Presidio backend
  (`veilkit[presidio]`).
- Consistent, salted replacement: names map token by token across full
  names, first names, handles and email addresses; case style is preserved;
  all fakes come from reserved ranges.
- `veilkit eval`: canary insertion and survival, labeled recall, false
  positives and leak rate, utility metrics, `report.json` and a
  self-contained `report.html`, and `--fail-if` gates.
- `veilkit demo`: a fixed-seed synthetic corpus of about 300 records with
  reports at L1, L2 and L3 and a comparison page.
- `veilkit run` for `.jsonl`, plain-text and stdin input, with an opt-in
  `--mapping-out` re-identification key (written owner-readable only, with a
  warning).
- Python API: `anonymize()` and `Anonymizer`.
- CI on Python 3.10–3.13 running `make verify`, which enforces the v0.1
  quality gates on the demo corpus with `--fail-if` at L1 and L3.

### Notes
- Privacy is **measured, not guaranteed**. There is no formal differential
  privacy and no GDPR or HIPAA compliance claim.
