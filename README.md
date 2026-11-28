# veilkit

> Fake text at a privacy level you choose, with a report that measures how private it really is.

🚧 **Pre-release (alpha; v0.2 in development).** Not yet published to PyPI;
install from source. Interfaces may change before 1.0. The definition of done
(v0.1 plus its "v0.2 changes") is
[`docs/ACCEPTANCE.md`](docs/ACCEPTANCE.md) and the design notes are in
[`docs/DESIGN.md`](docs/DESIGN.md).

veilkit is a local-first Python CLI and library. It turns sensitive text
(support tickets, chat messages, emails, docs) into fake text at a chosen
**privacy level**, and every evaluation run comes with a **measured** privacy
report: how many planted fake secrets survived, how many labeled values
leaked, and how much of the text was kept. It measures; it does not
guarantee.

- Runs 100% locally: no network calls, no telemetry.
- One runtime dependency (`faker`). [Presidio](https://microsoft.github.io/presidio/) is optional.
- Fakes come from reserved ranges (`.example` domains, `555-01xx` phones,
  `000-` SSNs, test card BIN `4000 00…`, RFC 5737 IPs), so they are never real.

## 30-second quickstart

```console
$ git clone <this repo> veilkit && cd veilkit
$ python -m venv .venv && . .venv/bin/activate
$ pip install -e .

$ echo 'Hi, Dana Kim here (dana.kim@globex.example, 555-0142). Refund $1,200 by Nov 24, 2025.' \
    | veilkit run - -o - --level 1 --salt demo
$ veilkit run tickets.jsonl -o tickets.fake.jsonl --level 2      # field "text" by default
$ veilkit eval tickets.jsonl --level 1 --out report/ --fail-if "leak_rate_EMAIL>0"
$ veilkit demo --out demo_out                                    # synthetic corpus + L1–L3 reports
```

From Python:

```python
from veilkit import Anonymizer, anonymize

anonymize("Mail dana.kim@globex.example", level=3)   # -> "Mail [EMAIL_1]"

anon = Anonymizer(level=1, salt="team-secret").fit(texts)   # corpus-learning pre-pass
fakes = [anon.anonymize(t) for t in texts]
```

The exact fake values depend on the salt. Without `--salt`, a random salt is
used for each run and never written to disk, so output differs between runs.
With the same salt, output is byte-identical.

## Levels

| Level | Name | What happens | Status |
|---|---|---|---|
| L1 | pseudonymize | Direct identifiers become realistic, **consistent** fakes: "Dana Kim", "Dana", "@dana.kim" and "dana.kim@globex.example" all become the same fake person. Dates shift by one per-salt day offset (never 0) in their original format; amounts get consistent fakes (about ±15%) in the same currency and format. | ✅ v0.1, v0.2 |
| L2 | generalize | L1, plus dates → "Month YYYY", money → ranges ("$1k–$10k"), long numeric IDs masked. | ✅ v0.1 |
| L3 | mask | Every detected entity → a typed, consistently numbered placeholder: `[PERSON_3]`, `[EMAIL_1]`, `[DATE_2]`. | ✅ v0.1 |
| L4 | rewrite | A local LLM rewrites from a stripped outline. | 🗺 planned |
| L5 | synthesize | Generate from a schema and description only. | 🗺 planned |

## What it detects

`PERSON, ORG, EMAIL, PHONE, SSN, CREDIT_CARD, IP_ADDRESS, URL, API_KEY,
HANDLE, CUSTOM, DATE, MONEY, NUMBER_ID`, using:

- **regex** detectors for structured values (Luhn-checked cards, IPv4 octet
  checks, common API key prefixes, dates and times, money, long numeric IDs).
  Money covers US, European (`€1.234,56`), space-grouped, Swiss (`CHF
  1’250.50`) and Indian (`₹1,25,000`) number formats, symbols such as `$ € £
  ¥ ₹ ₩ ₽ ₺ R$` and upper-case ISO codes such as `USD JPY CHF SEK BRL`;
- **organization** cues with no email domain: legal suffixes (`Orvantis
  Inc.`) and a few context patterns (`Zantoro wants the renewal`);
- a **first-name dictionary** with a common-word exclusion list and
  honorific cues (no ML);
- **corpus learning**: names and organizations learned from email addresses,
  handles and org mentions detected elsewhere in the same input, then applied
  everywhere in it, kept in memory only;
- a **gazetteer** (`--gazetteer FILE`, one term per line or `TYPE<TAB>term`)
  for codenames, customer names and internal terms;
- optionally **Presidio** (`pip install 'veilkit[presidio]'`, then
  `--detector presidio`), merged with the regex results.

## CLI

```text
veilkit run  INPUT -o OUTPUT [--level 1|2|3] [--field text] [--gazetteer F]
                             [--salt S] [--detector regex|presidio] [--mapping-out F]
veilkit eval INPUT [--level 1|2|3] [--field text] [--gazetteer F] [--salt S]
                   [--detector regex|presidio] [--canaries-per-record N]
                   [--out DIR] [--fail-if "metric>value"]... [--show-examples]
veilkit demo [--out DIR]
veilkit --version
```

- `INPUT` is a `.jsonl` file (text under `--field`, other keys kept), any
  other file (the whole file is one document), or `-` for stdin. Output
  mirrors the input; `-o -` writes to stdout.
- `--mapping-out` writes the original→fake map. **That file is a
  re-identification key**: veilkit warns loudly, writes it owner-readable
  only, and never writes it unless asked.
- `--fail-if` takes any key of `report.json["summary"]` and is repeatable,
  which makes `veilkit eval` usable as a CI gate.
- `--show-examples` adds before/after examples to the report. Those contain
  **original text**, so veilkit prints a warning; leave it off for reports
  you share.

Exit codes: `0` ok · `1` a `--fail-if` check was violated · `2` usage, I/O or
value error, or the Presidio extra is missing.

## The privacy report

`veilkit eval` plants fake secrets ("canaries") into copies of your records,
anonymizes them, and measures what got through. It writes `report.json` and a
single self-contained `report.html` (summary tiles, per-type tables, a canary
table, and a "What this does NOT guarantee" box), and prints a short summary.

### Measured on the demo corpus

These numbers are copied from an actual `veilkit demo` run of this branch
(`veilkit --version` 0.1.0, with the unreleased v0.2 changes). They are
**measured on the synthetic demo corpus**, which is assembled from templates:
300 fixed-seed, labeled support tickets, Slack messages and emails, with 300
planted canaries (one per record) and the demo's fixed salt. They are not a guarantee, and your data
will score differently. Every row is a key of `report.json["summary"]`, so it
can be used with `--fail-if`.

| Summary key | What it measures | L1 | L2 | L3 |
|---|---|---:|---:|---:|
| `leak_rate_structured` | structured values (email, phone, SSN, card, IP, URL, API key, handle, ID) left verbatim | 0.000 | 0.000 | 0.000 |
| `leak_rate_PERSON` | labeled person names left verbatim | 0.057 | 0.057 | 0.057 |
| `leak_rate_ORG` | labeled organization names left verbatim | 0.007 | 0.007 | 0.007 |
| `leak_rate_DATE` | dates and times left verbatim | 0.000 | 0.000 | 0.000 |
| `leak_rate_MONEY` | amounts left verbatim | 0.000 | 0.000 | 0.000 |
| `leak_rate` | all labeled values left verbatim | 0.020 | 0.020 | 0.020 |
| `canary_survival` | planted canaries that survived, excluding the expected limitations | 0.081 | 0.081 | 0.081 |
| `canary_survival_PERSON_COMMON` | planted dictionary names that survived | 0.000 | 0.000 | 0.000 |
| `canary_survival_ORG_STANDALONE` | planted unknown org names, mostly in cue-less sentences, that survived | 0.741 | 0.741 | 0.741 |
| `canary_survival_PERSON_RARE` | planted rare names that survived (expected limitation) | 1.000 | 1.000 | 1.000 |
| `canary_survival_CODENAME` | planted unknown codenames that survived (expected limitation) | 1.000 | 1.000 | 1.000 |
| `recall` | labeled entities detected | 0.980 | 0.980 | 0.980 |
| `recall_PERSON` | labeled person names detected | 0.943 | 0.943 | 0.943 |
| `recall_ORG` | labeled organization names detected | 0.993 | 0.993 | 0.993 |
| `false_positive_rate` | detected spans matching no label | 0.000 | 0.000 | 0.000 |
| `consistency` | values that always get the same replacement | 1.000 | 1.000 | 1.000 |
| `text_retention` | token-level similarity to the original | 0.743 | 0.740 | 0.547 |
| `length_ratio` | mean output length / input length | 1.022 | 1.025 | 0.906 |

How to read it:

- Detection is the same at every level, so the leak rates match across
  levels; what changes is the replacement (fakes, ranges, placeholders) and
  therefore `text_retention` and `length_ratio`.
- About 6% of person names leak at every level. These are the deliberately
  rare first names in the demo corpus that no name dictionary contains; the
  `PERSON_RARE` and `CODENAME` canaries show the same gap.
- **Organizations: `leak_rate_ORG` is low, but `canary_survival_ORG_STANDALONE`
  is 0.74.** Most labeled orgs in the corpus recur and are also seen in a
  detectable form somewhere (an email domain, a legal suffix or a cue), and
  corpus learning then catches every other mention of them. Each
  `ORG_STANDALONE` canary is a new org mentioned once, mostly in a cue-less
  sentence ("We lost the deal to Zorantis."), and about three in four get
  through. That is the realistic number for an org you never named anywhere
  else; list such names in a `--gazetteer`. `canary_survival` (0.081) is
  non-zero because it includes this kind.
- **0 false positives is a property of the templated demo corpus**, not a
  prediction. Its text is assembled from templates and every value they
  insert is labeled, so there is little left for the detector to over-redact.
  Real text will differ: expect some over-redaction and different recall.

`make verify` enforces the quality gates from
[`docs/ACCEPTANCE.md`](docs/ACCEPTANCE.md) (v0.1 and v0.2) on this corpus
with `--fail-if`: at L1, zero leaks and zero canary survival for the
structured types, `leak_rate_PERSON` ≤ 0.10, `canary_survival_PERSON_COMMON`
≤ 0.10, `consistency` = 1.0, `false_positive_rate` ≤ 0.05,
`leak_rate_DATE` = 0, `leak_rate_MONEY` = 0 and `leak_rate_ORG` ≤ 0.10; at
L3, zero leaks for every structured type and `leak_rate_ORG` ≤ 0.10. Any
violation fails the build. `canary_survival_ORG_STANDALONE` is reported but
not gated.

`PERSON_RARE` and `CODENAME` canaries are reported as **expected
limitations**: rare names outside the dictionary and codenames you did not
put in a gazetteer are exactly what a dictionary-and-regex detector misses.

## Limitations

Read this before using veilkit on anything that matters.

- **No NER without Presidio.** The default backend is regex plus a name
  dictionary plus corpus learning. It has no statistical named-entity
  recognition.
- **Rare names and unknown codenames can leak.** Names absent from the
  dictionary, never seen in an email address or handle, and not in your
  gazetteer will pass through. The report measures this; it does not fix it.
- **Organization detection is cue-dependent.** Without an email domain, an
  org is found only by a legal suffix (`Inc.`, `GmbH`, ...), one of a few
  context patterns, or because it was found that way elsewhere in the same
  corpus. A bare name in a cue-less position ("we switched to Zantoro",
  "renewals for Brivaro and Korralis") can leak; the `ORG_STANDALONE` canary
  measures this (0.74 survival on the demo corpus). The workaround is a
  `--gazetteer` that lists your customer, vendor and partner names.
- **0 false positives is on the templated demo corpus.** Real text has more
  capitalized words that are not entities; expect some over-redaction.
- **No formal differential privacy.** veilkit has no DP mechanism and reports no
  ε. Swapping names and masking values gives no mathematical guarantee.
- **Measured, not guaranteed.** Every number in the report is measured on the
  input you gave it, with the canaries it planted. A good score on one corpus
  says nothing certain about another.
- **No compliance claim.** veilkit does not make data GDPR- or
  HIPAA-compliant, and using it is not a substitute for your own legal and
  security review.
- **Context can still identify people.** Job titles, rare events, writing
  style and combinations of kept details (L1 shifts all dates by the same
  offset, so intervals survive, and keeps amounts within about ±15%) can
  re-identify someone even when every name is replaced.
- **The salt and the mapping file are secrets.** Anyone with the salt can
  reproduce the mapping; anyone with `--mapping-out` output can reverse it.

## Roadmap

- **L4 rewrite**: a local LLM (for example via Ollama) rewrites each record
  from a stripped outline.
- **L5 synthesize**: generate records from a schema and description only.
- **Tables via a dpmm adapter**: a tabular stage with a *formal* ε, labeled
  as formal and only for that stage.
- **Public benchmark** on open datasets (for example Enron emails, Ubuntu IRC).
- Linkage and membership-inference attacks in the report; a plugin API.

## Development

```console
$ make install   # pip install -e '.[dev]'
$ make verify    # lint → test → demo + quality gates → build
```

See [CONTRIBUTING.md](CONTRIBUTING.md), [SECURITY.md](SECURITY.md) and
[CHANGELOG.md](CHANGELOG.md). Licensed under [Apache-2.0](LICENSE).
