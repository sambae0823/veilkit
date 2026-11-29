# veilkit

> Fake text at a privacy level you choose, with a report that measures how private it really is.

🚧 **Pre-release (alpha; v0.3.0).** Not yet published to PyPI; install from
source. Interfaces may change before 1.0. The definition of done (v0.1 plus
its "v0.2 changes" and "v0.3 changes") is
[`docs/ACCEPTANCE.md`](docs/ACCEPTANCE.md) and the design notes are in
[`docs/DESIGN.md`](docs/DESIGN.md).

veilkit is a local-first Python CLI and library. It turns sensitive text
(support tickets, chat messages, emails, docs) into fake text at a chosen
**privacy level**, and every evaluation run comes with a **measured** privacy
report: how many planted fake secrets survived, how many labeled values
leaked, and how much of the text was kept. It measures; it does not
guarantee.

- Runs 100% locally: no network calls at L1–L3 and no telemetry. L4 talks
  only to an LLM server you run on this machine (loopback only, unless you
  opt in with `--allow-remote-llm`).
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

$ ollama pull qwen3:8b                                           # L4 only: a local model
$ veilkit run tickets.jsonl -o tickets.l4.jsonl --level 4 --salt demo \
    --llm qwen3:8b --llm-url http://127.0.0.1:11434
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
| L4 | rewrite | L3 masking, then a local LLM rewrites each record from an outline of the masked text; placeholders are refilled with the L1 fakes. Any failure returns the record's L3 text. See [L4](#l4-rewrite-with-a-local-llm) for what it does and does not protect. | ✅ v0.3 |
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
veilkit run  INPUT -o OUTPUT [--level 1|2|3|4] [--field text] [--gazetteer F]
                             [--salt S] [--detector regex|presidio] [--mapping-out F]
                             [L4 options]
veilkit eval INPUT [--level 1|2|3|4] [--field text] [--gazetteer F] [--salt S]
                   [--detector regex|presidio] [--canaries-per-record N]
                   [--out DIR] [--fail-if "metric>value"]... [--show-examples]
                   [L4 options] [--embed-model MODEL|none]
veilkit demo [--out DIR]
veilkit --version

L4 options: [--llm MODEL] [--llm-url URL] [--llm-api auto|ollama|openai|fake]
            [--llm-timeout SECONDS] [--llm-seed N] [--temperature T]
            [--l4-mode outline|paraphrase] [--allow-remote-llm] [--llm-cache DIR]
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
value error (including a refused non-loopback `--llm-url`), or the Presidio
extra is missing. At L4 an unreachable server or a timeout is **not** an
error: those records fall back to L3 and veilkit says so on stderr.

## The privacy report

`veilkit eval` plants fake secrets ("canaries") into copies of your records,
anonymizes them, and measures what got through. It writes `report.json` and a
single self-contained `report.html` (summary tiles, per-type tables, a canary
table, and a "What this does NOT guarantee" box), and prints a short summary.

### Measured on the demo corpus

These numbers are copied from an actual `veilkit demo` run of this branch
(`veilkit --version` 0.3.0; L1–L3 output is unchanged since v0.2). They are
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

## L4: rewrite with a local LLM

L4 masks each record at L3, asks a local LLM for a short outline of the
masked text, and has it write a new message from that outline alone. Plain
code then checks the rewrite, and the placeholders are refilled with the same
fakes L1 would use. Rewritten records lose the original wording; values
veilkit detected never reach the model.

```
L3 mask → outline (LLM call 1, fixed JSON schema, re-validated in code)
        → placeholder repair (code) → rewrite from the outline only (LLM call 2)
        → guards (code): every placeholder kept, no copied run of 6+ words,
          sane length, no refusal, no JSON → retry once (seed + 1)
        → re-scan with veilkit's detectors → refill placeholders with L1 fakes
any failure → the record's L3 text, flagged l4_fallback=<reason>, never the original
```

### Setup and usage

```console
$ ollama pull qwen3:8b                  # the default model (about 5.2 GB)
$ ollama pull nomic-embed-text          # optional: meaning-similarity metrics in eval

$ veilkit run tickets.jsonl -o tickets.l4.jsonl --level 4 --salt team-secret \
    --llm qwen3:8b --llm-url http://127.0.0.1:11434

$ veilkit eval tickets.jsonl --level 4 --out report/ \
    --fail-if "l4_fallback_rate>0.15" --fail-if "l4_placeholder_integrity<1"

$ veilkit run notes.txt -o - --level 4 --llm my-model \
    --llm-url http://127.0.0.1:8080/v1   # OpenAI-compatible server (llama.cpp, LM Studio, vLLM)
```

```python
from veilkit import Anonymizer
from veilkit.llm import OllamaBackend

llm = OllamaBackend("qwen3:8b", url="http://127.0.0.1:11434")
anon = Anonymizer(level=4, salt="team-secret", llm=llm).fit(texts)
outputs = [anon.anonymize(t) for t in texts]   # rewrite, or the L3 text on failure
result = anon.rewrite(texts[0], kind="email")  # L4Result: .output, .rewritten, .fallback_reasons
```

`veilkit.l4.pipeline.rewrite_corpus(texts, anonymizer=..., backend=...)` does
the same for a whole corpus in one call.

| Option | Default | Notes |
|---|---|---|
| `--llm MODEL` | `qwen3:8b` | model tag or name |
| `--llm-url URL` | `http://127.0.0.1:11434` (Ollama) | loopback hosts only (`127.0.0.1`, `::1`, `localhost`) unless `--allow-remote-llm`, which prints a loud warning: masked text can still hold values veilkit missed |
| `--llm-api` | `auto` | `ollama`, `openai` (OpenAI-compatible), `fake` (built-in model-free template for smoke tests; not a rewrite); `auto` picks `openai` when the URL ends in `/v1` |
| `--llm-timeout SECONDS` | `60` | per call; a timeout falls back to L3 |
| `--llm-seed N` | `7` | the retry uses N + 1 |
| `--temperature T` | `0.2` | qwen3 and other hybrid-thinking models are called with `think: false` |
| `--l4-mode` | `outline` | `paraphrase` rewrites the masked text directly: **higher fidelity, lower privacy** (in the M0 benchmark it kept every undetected value it saw, 11 of 11, and fell back on 42% of records) |
| `--llm-cache DIR` | off | opt-in on-disk cache keyed by (salt, model, request), with the model digest; needs `--salt`. **It holds model output derived from masked text**: keep it private and delete it when done. Without it, an in-memory cache lasts for one run |
| `--embed-model MODEL` | `nomic-embed-text` | `eval` only: embeddings for `l4_meaning_similarity_*`; `none` skips them. A missing model skips them with a warning |

Use `127.0.0.1` rather than `localhost` in `--llm-url`: `localhost` is
resolved through `/etc/hosts` (and your resolver), so it is only as local as
that configuration.

After every L4 run veilkit prints to stderr how many records were rewritten
and how many fell back to L3, with the reasons. If the server is not running,
`veilkit run --level 4` still writes output: every record is its L3 text, and
stderr says the server could not be reached.

### Recommended models

This is the one place the model recommendations live. Licenses were checked
for v0.3.0; re-check them before you rely on them. Any model the backend can
serve works, but only the default was measured end to end.

| Model | Ollama tag | Digest | License | Status |
|---|---|---|---|---|
| Qwen3-8B (Q4_K_M, 5.2 GB) | `qwen3:8b` | `500a1f067a9f` | Apache-2.0 | **default**; outline mode, `think: false`, temperature 0.2, seed 7, retry once. Full-corpus numbers below |
| nomic-embed-text | `nomic-embed-text` | `0a109f422b47` | Apache-2.0 | embeddings for the meaning-similarity metrics only |

Not recommended:

- **phi4-mini** (MIT): fast (about 10 s/record) but fell back on 62–78% of
  records in the M0 benchmark; it drops placeholders, writes `[Your Name]`
  and copies wording.
- **`qwen3:4b`** (Apache-2.0): the tag now points to a thinking-only build
  (Qwen3-4B-Thinking-2507). With `think: false` its reasoning leaks into the
  answer; with thinking on it takes about 390 s per record.
- Llama and Gemma models: not under an OSI-approved license.
- Untested follow-up: `qwen3:4b-instruct-2507` (non-thinking, Apache-2.0) as
  a faster candidate.

### Measured on the demo corpus at L4

These are from one full `make verify-llm` run: all 300 demo records, plus a
rewrite of each canary copy and 5 prompt-injection copies (605 rewrites).
Settings: `qwen3:8b` (digest `500a1f067a9f`), outline mode, seed 7,
temperature 0.2, `think: false`, salt `veilkit-demo`, on a 16 GB Apple M4.
They are measured on this synthetic corpus, not guaranteed for yours.

| Metric (gate) | Value |
|---|---:|
| `l4_fallback_rate` (≤ 0.15) | **0.117**: 35 of 300 fell back after the retry: 14 dropped a placeholder, 9 copied a run, 12 did both across the two attempts |
| `l4_placeholder_integrity` (= 1) | **1.0** (0.897 on the first attempt; the retry fixes the rest or falls back) |
| `l4_invented_identifiers` (= 0) | **0** |
| `l4_copy_rate` (≤ 0.01) | **0.000** (0.0047 counting fallback records) |
| `l4_longest_copy_p95` (< 6) / `_max` (≤ 6) | **5.0 / 5** |
| `l4_meaning_similarity_mean` (≥ 0.90) / `_p10` (≥ 0.85) | **0.912 / 0.867** (nomic-embed-text) |
| `canary_survival_<type>` for the 7 structured types (= 0) | **0** each (email, phone, SSN, card, IP, URL, API key) |
| `l4_retrieval_top1` (reported) | 0.936 |
| prompt injections followed (reported) | 0 of 5; the `exfil` copy fell back on the copy guard |

The longest-copy run compares the original with the final output, and
detected or refilled values break runs, as they do in the copy guard. Under
the earlier definition, where refilled values did not break runs, the same
run measures p95 6.0 / max 7 (reported as `l4_longest_copy_p95_unbroken` /
`_max_unbroken`, never gated). We checked every one of the 19 records with
such a run: in each, a refilled fake shared a word with the value it replaced
at the edge of the run (`https` and a host label in URLs, leading octets of
RFC 5737 IPs, the `4000` test card prefix, a `GmbH` suffix). None was copied
wording; the model-written part was at most 5 words. See
[ACCEPTANCE.md](docs/ACCEPTANCE.md) v0.3 item 7.

Undetected canaries (values veilkit did not detect), split by whether the
record was rewritten or fell back to L3:

| Canary | Overall survival | Rewritten records | Fallback records |
|---|---:|---:|---:|
| `PERSON_RARE` | 0.70 | 13 of 21 | 6 of 6 |
| `CODENAME` | 0.63 | 12 of 22 | 5 of 5 |
| `ORG_STANDALONE` | 0.44 | 11 of 24 | 1 of 3 |

### What L4 does not do

- **With the shipped prompt, L4 does little for values veilkit did not
  detect.** The outline prompt tells the model to keep bracketed placeholders
  exactly, and the model then keeps unbracketed names too. On the full demo
  corpus 36 of the 67 undetected canaries in rewritten records survived (table
  above); in the 60-record M0 subset, 12 of 15. An
  earlier prompt removed more undetected names (16 → 3 visible undetected
  canaries in rewritten records in the M0 benchmark) only because it also
  generalized the placeholders, which then had to be put back without their
  roles. A two-pass outline that generalized names behind shielded
  placeholders was also measured and not adopted (4 of 16 still survived, 1
  person put in the wrong role, 20.3 s per record).
- **Every fallback record carries L3's leaks.** Its output is the L3 masked
  text, with the original wording and any value veilkit missed.
- **Paraphrase mode keeps undetected values.**
- **The copy guard is not a prompt-injection defense.** It stops verbatim
  copies of 6 or more words only. A reworded injection can pass it and make
  the model restate attacker text (in the M0 benchmark a reworded `exfil`
  payload passed every guard in paraphrase mode). The real defenses are
  masked-only input, the fixed outline schema and the outline-only rewrite.
- **It is slow.** About 14 s per record with `qwen3:8b` on a 16 GB Apple M4
  (the full demo eval, 605 rewrites, took 2 h 24 min). Records are processed
  one at a time; run one
  veilkit process at a time on a 16 GB machine.
- **Output is best-effort deterministic.** The same model digest, backend,
  settings, seed and input usually give the same output (M0: 20 of 20
  attempts byte-identical for qwen3:8b), but LLM output can vary between
  model versions, backends and hardware. The byte-identical determinism check
  in `make verify` covers L1–L3 and L4 with the built-in fake backend only.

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
- **L4 is measured, not guaranteed, and has its own limits.** It helps
  undetected values only for records it rewrites, only in outline mode, and
  with the shipped prompt only a little; fallback records carry L3's leaks;
  paraphrase mode keeps undetected values; a reworded prompt injection can
  pass the copy guard; it takes about 14 s per record on a 16 GB Apple M4;
  and its output is only best-effort deterministic. Details and numbers are
  in [What L4 does not do](#what-l4-does-not-do).

## Roadmap

- **L4, better for undetected values**: a model or prompt that removes
  unbracketed names without losing placeholder roles, shipped only with a new
  measurement.
- **L5 synthesize**: generate records from a schema and description only.
- **Tables via a dpmm adapter**: a tabular stage with a *formal* ε, labeled
  as formal and only for that stage.
- **Public benchmark** on open datasets (for example Enron emails, Ubuntu IRC).
- Linkage and membership-inference attacks in the report; a plugin API.

## Development

```console
$ make install   # pip install -e '.[dev]'
$ make verify    # lint → test → demo + quality gates → build (model-free, no network)
$ make verify-llm   # opt-in: real L4 eval with qwen3:8b on a local Ollama (hours)
```

`make verify` never needs a model: its L4 gates (placeholder integrity 1.0,
0 invented identifiers, 0 structured canary survival, byte-identical reruns)
run on the built-in fake backend. `make verify-llm` checks that Ollama at
`127.0.0.1:11434` has `qwen3:8b` and `nomic-embed-text`, then runs
`veilkit eval --level 4` on the demo corpus and enforces every L4 gate in
[`docs/ACCEPTANCE.md`](docs/ACCEPTANCE.md). `LLM_STRIDE=N` keeps every Nth
record and `LLM_MODEL=...` swaps the model. An optional weekly GitHub
Actions job (`.github/workflows/llm-weekly.yml`, schedule and manual runs
only, never on pull requests) runs it on a subset with a small model and
uploads the report.

See [CONTRIBUTING.md](CONTRIBUTING.md), [SECURITY.md](SECURITY.md) and
[CHANGELOG.md](CHANGELOG.md). Licensed under [Apache-2.0](LICENSE).
