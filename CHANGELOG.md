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
