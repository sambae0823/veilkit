# Changelog

All notable changes to this project are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the project uses
[Semantic Versioning](https://semver.org/).

## [Unreleased]

### Added
- Standalone organization detection with no email domain: legal suffixes
  (`Inc.`, `LLC`, `GmbH`, ...), contextual cues (`Zantoro wants the renewal`,
  `customer Zantoro`), gazetteer ORG terms, and corpus learning that applies
  an org seen anywhere to the whole corpus. New `ORG_STANDALONE` canary and
  standalone-org records in the demo corpus.

### Changed
- Renamed from priveil to veilkit: the distribution, the import package
  (`veilkit`), the CLI command (`veilkit`) and the `veilkit[presidio]` extra.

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
