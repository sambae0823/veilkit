# priveil v0.1: Acceptance Criteria

This file is the definition of done for v0.1. Work is complete only when
**every box below is true** and `make verify` exits 0 on `main`.

## Product in one sentence
`priveil` is a local-first Python CLI and library. It turns sensitive text
(tickets, chat messages, emails, docs) into fake text at a chosen
**privacy level**. Every run comes with a **measured privacy report**, never an
unearned promise.

## Hard rules (non-negotiable)
1. **No real personal data anywhere in the repo.** All demo and test data is
   generated synthetically by code in this repo.
2. **Never claim a formal differential-privacy ε for text pipelines.** v0.1 has
   no DP mechanism. Docs and reports must say "measured", not "guaranteed", and
   must never claim GDPR or HIPAA compliance.
3. **Runs 100% locally.** No network calls at runtime and no telemetry.
4. **Fake values must not be real.** Use reserved or test ranges:
   - emails and URLs under the `.example` TLD (RFC 2606)
   - phone numbers with exchange `555` and line `01xx`
   - SSNs with area `000`
   - credit cards: test BIN `4000 00…`, Luhn-valid
   - IPs from RFC 5737 (`192.0.2.0/24`, `198.51.100.0/24`, `203.0.113.0/24`)
5. **The report must not contain original sensitive text by default.**
   Before/after examples are opt-in (`--show-examples`) and print a warning.
6. Python ≥ 3.10. Runtime dependency: `faker` only. Presidio is an optional
   extra (`priveil[presidio]`). Apache-2.0 license.

## Levels (v0.1 implements L1–L3)
| Level | Name | Behavior |
|---|---|---|
| L1 | pseudonymize | Replace direct identifiers with realistic, **consistent** fakes. Dates and amounts are kept. |
| L2 | generalize | L1 + dates → "Month YYYY", money → ranges (e.g. "$10k–$100k"), long numeric IDs masked |
| L3 | mask | Every detected entity → typed, consistently numbered placeholder (`[PERSON_3]`, `[EMAIL_1]`, `[DATE_2]`) |
| L4 | rewrite (planned) | Local LLM rewrites from a stripped outline. **Not in v0.1**; documented on the roadmap only. |
| L5 | synthesize (planned) | Generate from schema and description only. **Not in v0.1.** |

## Detection
Entity types: `PERSON, ORG, EMAIL, PHONE, SSN, CREDIT_CARD, IP_ADDRESS, URL,
API_KEY, HANDLE, CUSTOM, DATE, MONEY, NUMBER_ID`.

- **Regex detectors:**
  - email, URL, phone (US and international, ≥ 8 digits), SSN
  - credit card (Luhn-validated), IPv4 (octets ≤ 255)
  - API keys: `sk-`, `sk_live_`, `ghp_`, `github_pat_`, `AKIA`, `xox[abprs]-`, `AIza`, plus generic `api_key=` / `token:` / `secret=` with a value ≥ 20 chars (span covers the value only)
  - Slack-style `@handle`, dates (ISO, US slash, "Nov 24, 2025", "24 November 2025"), money (`$ € £`, `USD/EUR/GBP`, `k/M` suffixes), numeric IDs of ≥ 6 digits
- **Name detector (no ML):** a first-name dictionary (from Faker's locale
  name lists) with an exclusion list of common words (months, weekdays, Will,
  May, Grace, Hope, Bill, Mark, …). Extends to a following capitalized
  surname. Honorific cue: `Mr|Mrs|Ms|Dr|Prof` + a capitalized word.
- **Corpus learning (pre-pass):** names learned from email local parts and
  handles (`dana.kim@…`, `@dana.kim` → "Dana", "Kim", "Dana Kim"), and
  organizations learned from email domains (`globex.example` → "Globex",
  skipping webmail providers). Learned terms are matched case-insensitively
  as whole words and kept in memory only.
- **Gazetteer file:** `--gazetteer FILE`, one term per line, optional
  `TYPE<TAB>term` (default type `CUSTOM`) for codenames, customer names and
  internal terms.
- **Optional Presidio backend:** `--detector presidio`, which merges with the
  regex results. It must fail with a clear install hint if the extra is not
  installed.
- **Overlaps:** resolve by longest span first, then a fixed type priority.

## Consistent replacement (L1)
- Deterministic given `--salt` (`HMAC(salt, type|normalized value)` seeds the
  generator). The default salt is random per run and is never written to disk.
- **Person names map token by token**, so "Dana Kim", "Dana", "@dana.kim" and
  "dana.kim@globex.example" all become the same fake person ("Maya Lin",
  "Maya", "@maya.lin", "maya.lin@<fakeorg>.example").
- Case style is preserved (Title / UPPER / lower).
- The same org → the same invented org name everywhere. Invented names come
  from built-in syllables, so they are not real brands.
- No two different originals map to the same fake, and no fake equals its
  original.
- Optional `--mapping-out FILE` writes the original→fake map, with a loud
  warning that it is a re-identification key. It is off by default.

## Evaluation and the privacy report
`priveil eval INPUT --level N` must:
1. **Canaries:** insert fake secrets into copies of the records (default: 1
   per record, configurable). There is one canary per type: EMAIL, PHONE, SSN,
   CREDIT_CARD, IP_ADDRESS, API_KEY, URL, PERSON_COMMON (in the dictionary),
   PERSON_RARE (from a curated list of names deliberately absent from the
   dictionary), and CODENAME (unknown, absent from the gazetteer).
   - **Survival rate per type:** exact, case-insensitive match. Numeric types
     also count a match after normalizing to digits only.
   - **Partial survival for names:** any token of ≥ 3 chars still appears as a
     whole word.
   - PERSON_RARE and CODENAME are reported as **"expected limitations"**.
2. **Labeled metrics** (when records carry `entities: [{start,end,type}]`):
   - per-type detection recall
   - false-positive spans (over-redaction)
   - per-type **leak rate**: gold original values still present verbatim in
     the output
3. **Utility:**
   - text retention: token-level SequenceMatcher ratio, original vs output
   - mean length ratio
   - **consistency** at L1: the share of original values that always map to
     the same fake
4. Writes `report.json` and a single-file, self-contained, good-looking
   `report.html`:
   - summary tiles and per-type tables with bars
   - a canary table
   - a "What this does NOT guarantee" box
   - works in light and dark mode
5. `--fail-if "metric>value"` (repeatable) exits non-zero when violated. Metric
   names are the keys of `report.json["summary"]`.

## Demo corpus
`priveil demo --out DIR` generates a reproducible (fixed-seed) labeled corpus
of about 300 records: support tickets, Slack messages and emails for the
fictional companies of "Acme".
- Names come from a curated list that **is not** the detector dictionary, and
  some are deliberately rare, so the benchmark isn't circular.
- It runs eval at L1, L2 and L3 and writes the per-level reports plus an
  `index.html` that compares the levels (chart).

## CLI
- `priveil run INPUT -o OUTPUT [--level 1|2|3] [--field text] [--gazetteer F] [--salt S] [--detector regex|presidio] [--mapping-out F]`
  - Input is `.jsonl` (field `text` by default), `.txt` (the whole file is one
    document) or `-` for stdin.
- `priveil eval …` (as above)
- `priveil demo --out DIR`
- `priveil --version`
- Python API: `from priveil import anonymize`, then
  `anonymize(text, level=1, salt=None, gazetteer=None) -> str`, plus an
  `Anonymizer` class for corpora.

## Quality gates: `make verify` must pass all of these
- [ ] `ruff check .` clean
- [ ] `pytest` passes, with unit tests for every detector, Luhn, overlap
      resolution, consistent mapping (name ↔ email ↔ handle), every level,
      the canary survival logic, `--fail-if` parsing, and a CLI smoke test
- [ ] `priveil demo` runs. On the demo corpus at **L1**:
  - leak rate = 0 for EMAIL, PHONE, SSN, CREDIT_CARD, IP_ADDRESS, API_KEY, URL, HANDLE
  - canary survival = 0 for the same types
  - PERSON leak rate ≤ 0.10
  - PERSON_COMMON canary survival ≤ 0.10
  - consistency = 1.0
  - false-positive spans ≤ 5% of detected spans
- [ ] At **L3**: leak rate = 0 for every structured type
- [ ] The same salt gives byte-identical output (determinism test)
- [ ] The wheel builds (`python -m build` or `uv build`)

## Repo deliverables
- `pyproject.toml` (hatchling, `priveil` console script)
- `src/priveil/` package
- `tests/`
- `Makefile` (`install`, `lint`, `test`, `demo`, `verify`)
- `.github/workflows/ci.yml` (3.10–3.13 matrix running `make verify`)
- `README.md`:
  - a 30-second quickstart
  - a levels table
  - a sample report screenshot or text excerpt
  - an honest **Limitations** section (no NER without Presidio, rare names
    and unknown codenames can leak, no formal DP)
  - the roadmap (L4 LLM rewrite, L5, tables via a dpmm adapter, public
    benchmark)
- `LICENSE` (Apache-2.0), `SECURITY.md`, `CONTRIBUTING.md`, `CHANGELOG.md`
- `.gitignore` (ignores generated demo output)
