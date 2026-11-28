# veilkit v0.1: Module Interfaces

This is the contract the parallel v0.1 tasks code against. The signatures
below are fixed. Change one only in coordination with every task that uses
it. Behavior requirements come from [`ACCEPTANCE.md`](ACCEPTANCE.md).

**Owners**

| Owner | Files |
|---|---|
| foundation (done) | `types.py`, `io.py`, `pyproject.toml`, `Makefile`, `.gitignore`, `LICENSE` |
| **core** | `detectors/`, `luhn.py`, `replace/`, `anonymizer.py` |
| **eval** | `eval/` |
| **demo** | `demo/` |
| **cli-docs** | `cli.py`, `__main__.py`, `README.md`, `.github/workflows/ci.yml`, `SECURITY.md`, `CONTRIBUTING.md`, `CHANGELOG.md`, other repo docs |

Rules for every task:
- Edit only files you own. Each task adds its own tests as new files under
  `tests/` (for example `tests/test_detectors_regex.py`), so tasks never
  edit the same test file.
- The Makefile target set (`install lint test demo build verify`) does not
  change. A task may only extend a recipe.
- Runtime dependencies stay at `faker` only.
- Nothing may make network calls at runtime.
- All paths below are relative to `src/veilkit/`.

## Shared data model (implemented): `types.py`

```python
class EntityType(str, Enum):  # PERSON ORG EMAIL PHONE SSN CREDIT_CARD IP_ADDRESS
    ...                       # URL API_KEY HANDLE CUSTOM DATE MONEY NUMBER_ID
TYPE_PRIORITY: tuple[EntityType, ...]   # overlap tie-break order, highest priority first
STRUCTURED_TYPES: frozenset[EntityType] # EMAIL PHONE SSN CREDIT_CARD IP_ADDRESS URL
                                        # API_KEY HANDLE NUMBER_ID
def type_rank(t: EntityType) -> int     # index in TYPE_PRIORITY (lower wins)

@dataclass(frozen=True)
class Span:
    start: int; end: int; type: EntityType; text: str
    source: str = "regex"   # regex | names | learned | gazetteer | presidio
    score: float = 1.0
    # validates offsets and len(text) == end - start; coerces a str type to EntityType
    def overlaps(self, other: Span) -> bool
```

## Records I/O (implemented): `io.py`

A record is a `dict` with the text under `field` (default `"text"`). Other
keys, such as gold `entities: [{start, end, type}]`, are kept as they are.

```python
InputKind = Literal["jsonl", "txt"]
def read_records(path: str | Path, field="text", *, stdin=None) -> tuple[list[dict], InputKind]
def write_records(records, path: str | Path, kind: InputKind, field="text", *, stdout=None) -> None
def format_records(records, kind: InputKind, field="text") -> str
def parse_jsonl(content: str, field="text", *, origin="<input>") -> list[dict]
```

- `.jsonl`: one object per non-empty line.
- Any other file: the whole file is one record.
- `-`: stdin. It is read as JSONL when every non-empty line is a JSON object,
  otherwise as one text record.
- Output uses the same kind as the input. Output `-` means stdout.
- Malformed JSONL raises `ValueError("<origin>:<line>: ...")`.

## core

`luhn.py`
```python
def luhn_valid(digits: str) -> bool          # digits only; empty/non-digit -> False
```

`detectors/__init__.py`
```python
DETECTORS = ("regex", "presidio")
def detect(text, *, gazetteer: Sequence[tuple[EntityType, str]] | None = None,
           learned: LearnedTerms | None = None, detector: str = "regex") -> list[Span]
    # non-overlapping, sorted by start; runs all detectors then resolve_overlaps
```

| File | Function | Returns |
|---|---|---|
| `detectors/regex.py` | `detect_regex(text) -> list[Span]` | raw matches, which may overlap |
| `detectors/dates.py` | `detect_dates(text) -> list[Span]` | v0.2 date/time matches (called by `detect_regex`); times are `DATE` |
| `detectors/dates.py` | `match_date(value) -> DateMatch \| None` | full parse of one detected date/time value |
| `detectors/names.py` | `detect_names(text) -> list[Span]` | PERSON spans, `source="names"` |
| `detectors/orgs.py` | `detect_orgs(text) -> list[Span]` | standalone ORG spans (legal suffixes, contextual cues), `source="orgs"`; may overlap |
| `detectors/orgs.py` | `org_core(name) -> str` | the name without its legal suffix ("Orvantis Inc." -> "Orvantis") |
| `detectors/orgs.py` | `learnable_org(core) -> bool` | whether a detected org core is safe to apply corpus-wide |
| `detectors/learn.py` | `learn_from_corpus(texts) -> LearnedTerms` | learned names and orgs (email domains and standalone org mentions) |
| `detectors/learn.py` | `detect_learned(text, learned) -> list[Span]` | `source="learned"` |
| `detectors/gazetteer.py` | `load_gazetteer(path) -> list[tuple[EntityType, str]]` | parsed `TYPE<TAB>term` lines; the default type is CUSTOM |
| `detectors/gazetteer.py` | `detect_gazetteer(text, terms) -> list[Span]` | `source="gazetteer"` |
| `detectors/presidio.py` | `detect_presidio(text) -> list[Span]` | raises `PresidioUnavailableError(INSTALL_HINT)` when the extra is missing |
| `detectors/overlap.py` | `resolve_overlaps(spans) -> list[Span]` | longest first, then `TYPE_PRIORITY`, then earlier start; sorted by start |
| `detectors/money.py` | `detect_money(text) -> list[Span]` | MONEY spans, each a whole amount (US `1,234.56`, European `1.234,56`, space-grouped `1 234,56`, Swiss `1’250.50`/`1'250.50`, Indian `1,25,000`, plain; a symbol such as `$ € £ ¥ ₹ ₩ ₽ ₺ R$` or an upper-case ISO code such as `USD JPY CHF` before or after, with or without a space; `k`/`M`) |
| `detectors/money.py` | `parse_money(text) -> MoneyAmount \| None` | the amount's verbatim parts (currency, spacing, separators, precision, suffix), `.value: Decimal`, `.key` (`"USD\|1200"`) and `.render(shown) -> str` in the same format |

`LearnedTerms` is a dataclass with `names: set[str]` and `orgs: set[str]`.
It is kept in memory only.

`replace/fakes.py`: keyed generators that draw only from reserved ranges.
`FakeGenerator = Callable[[int, str], str]`, where the arguments are
`(seed, original)`. Functions: `fake_first_name(seed)`, `fake_last_name(seed)`,
`fake_org(seed)`, `fake_email/url/phone/ssn/credit_card/ip/api_key/number_id(seed, original="")`,
`generator_for(entity_type)`.

`replace/mapping.py`
```python
class Mapper:
    def __init__(self, salt: str | None = None)   # None -> random salt, never persisted
    def fake(self, entity_type, original) -> str   # consistent, token-wise for names
    def placeholder(self, entity_type, original) -> str   # "[PERSON_3]"
    def date_shift(self) -> DateShift                     # v0.2: per-salt L1 date/time shift
    def mapping(self) -> dict[str, dict[str, str]]        # {type: {original: fake}}
```

`replace/money.py`: L1 money fakes. `MoneyFaker(salt: bytes)` with
`observe(original)` and `fake(original) -> str | None`, and
`jitter_factor(salt, key, attempt=0) -> Decimal` in `[0.85, 0.98] ∪ [1.02, 1.15]`
from `HMAC(salt, MONEY|key)`. The same normalized value gets the same factor; the
fake keeps the original format and never equals (or contains) an observed
original amount. `Mapper` holds one and uses it for `fake(MONEY, …)`.
`replace/dates.py` (v0.2): the L1 date shift and the L2 date generalization.
The rules (format preservation, year-less dates, quarters, times, fallbacks)
are documented in the module docstring.
```python
@dataclass(frozen=True)
class DateShift:            # days: nonzero, ±1..364; hours: 1..23
    days: int; hours: int
    @classmethod
    def from_seed(cls, seed: int) -> DateShift
    quarters: int           # property: whole quarters, never 0
def shift_date(value: str, shift: DateShift) -> str   # original format, never verbatim
def generalize_date(value: str) -> str | None         # "Month YYYY" / "Month" / "YYYY" / part of day
```

`replace/levels.py`
```python
LEVELS = {1: "pseudonymize", 2: "generalize", 3: "mask"}
def apply_level(text, spans, level, mapper) -> str
```

`anonymizer.py` (re-exported from `veilkit`)
```python
class Anonymizer:
    def __init__(self, level=1, salt=None, gazetteer=None, detector="regex")
        # gazetteer: path or [(EntityType, term)]
    def fit(self, texts) -> Anonymizer                      # corpus-learning pre-pass
    def anonymize(self, text) -> str
    def anonymize_with_spans(self, text) -> tuple[str, list[Span]]  # spans in the ORIGINAL text
    def mapping(self) -> dict[str, dict[str, str]]
def anonymize(text, level=1, salt=None, gazetteer=None) -> str
```

## eval

`eval/canaries.py`
```python
CANARY_KINDS = ("EMAIL", "PHONE", "SSN", "CREDIT_CARD", "IP_ADDRESS", "API_KEY", "URL",
                "PERSON_COMMON", "PERSON_RARE", "CODENAME", "ORG_STANDALONE")
EXPECTED_LIMITATIONS = {"PERSON_RARE", "CODENAME"}
@dataclass(frozen=True) class Canary: kind: str; value: str; record_index: int
def make_canary(kind, rng: random.Random) -> str
def insert_canaries(records, per_record=1, *, field="text", seed=0) -> tuple[list[dict], list[Canary]]
def canary_survived(canary, output) -> bool            # case-insensitive; numeric also digits-only
def canary_partially_survived(canary, output) -> bool  # names: any token >= 3 chars as a whole word
```

`eval/metrics.py`: `detection_metrics(gold, predicted) -> dict`,
`leaked_values(text, gold, output) -> list[dict]`, `text_retention(original, output) -> float`,
`length_ratio(original, output) -> float`,
`consistency(observations: Sequence[tuple[type, original, replacement]]) -> float`.

`eval/runner.py`
```python
def run_eval(records, level, *, field="text", canaries_per_record=1, salt=None,
             gazetteer=None, detector="regex", show_examples=False, seed=0) -> dict
```
`report["summary"]` is a flat `{metric_name: number}` dict. Its keys are the
names that `--fail-if` accepts.

`eval/report.py`: `render_html(report) -> str` and
`write_report(report, out_dir) -> tuple[Path, Path]`, which writes
`report.json` and `report.html` and returns their paths.

`eval/failif.py`: `OPERATORS = (">=", "<=", "==", "!=", ">", "<")`,
`parse_fail_if(expr) -> tuple[str, str, float]` (raises `ValueError` on bad
input), and `check_fail_if(summary, exprs) -> list[str]`, which returns one
message per violation. An unknown metric counts as a violation.

## demo

`demo/corpus.py`: `DEFAULT_SEED`, `STANDALONE_ORGS` (invented orgs mentioned
only standalone, mapped to their legal suffix) and
`generate_corpus(seed=DEFAULT_SEED, n=300) -> list[dict]`. Each record has the
form `{"id", "kind", "text", "entities": [{start, end, type}]}`.

`demo/names.py` holds `COMMON_FIRST_NAMES`, `RARE_FIRST_NAMES` and `LAST_NAMES`.
These lists must not be the detector dictionary, and the rare names must be
absent from it.

`demo/runner.py`: `run_demo(out_dir) -> dict` writes `corpus.jsonl`,
`L1/ L2/ L3/` (each with a `report.{json,html}`) and `index.html`.

## cli-docs

`cli.py` has `build_parser()` and `main(argv=None) -> int`. The handlers
already call the APIs above and contain no business logic. Exit codes:

| Code | Meaning |
|---|---|
| 0 | ok |
| 1 | a `--fail-if` check was violated, or the feature is not implemented yet |
| 2 | usage, I/O or value error, or the Presidio extra is missing |

Flags:
- `run INPUT -o OUTPUT [--level] [--field] [--gazetteer] [--salt] [--detector] [--mapping-out]`
  (v0.3: `--level 4` and the L4 flags, see "M3 integration" below)
- `eval INPUT [--level] [--field] [--gazetteer] [--salt] [--detector]
  [--canaries-per-record N] [--out DIR] [--fail-if EXPR]... [--show-examples]`
- `demo [--out DIR]` (default `demo_out`)
- `--version`

## v0.3 L4 interfaces

The L4 pipeline (`l4/`, ACCEPTANCE v0.3 items 2-4) reuses detection,
placeholder numbering, re-scan and refill only through the public seams
below. No L4 code calls a leading-underscore `Anonymizer` member
(`tests/test_l4_seams.py` checks this). The seams are additive: L1-L3
behaviour and output are unchanged, and `anonymize_with_spans(text)` is exactly
`anonymize_at(text, self.level)`.

`anonymizer.py` (new `Anonymizer` methods)
```python
PLACEHOLDER_RE: re.Pattern      # an L3 placeholder token: "[PERSON_3]", "[IP_ADDRESS_1]"

class Anonymizer:
    def anonymize_at(self, text, level) -> tuple[str, list[Span]]
        # anonymize_with_spans at an explicit level (1-3), sharing this instance's
        # mapping: [PERSON_1] at level 3 and its level-1 fake come from one state
    def detect(self, text) -> list[Span]
        # spans veilkit detects (corpus-learned + per-document terms, as anonymize);
        # registers nothing; used to re-scan LLM output
    def replace_spans(self, text, spans, level) -> str
        # observe each span's value (so no fake equals it), then replace at level;
        # level-3 placeholders are remembered for refill; overlapping spans skipped
    def issued_placeholders(self) -> frozenset[str]
        # placeholder tokens this instance produced at level 3 (no original values)
    def refill(self, text) -> str
        # every issued placeholder -> its level-1 fake for the same original; tokens
        # this instance did not issue are left as they are
```

`refill` gives the same fake an L1 run gives when the instance produced its
L1 fakes in L1 order. `l4.pipeline.mask_corpus` ensures this by calling
`anonymize_at(text, 3)` and then `anonymize_at(text, 1)` for each text in
corpus order. `mapping()` then reports the L1 fakes, which are what L4 output
contains.

`l4/types.py` and `llm/base.py` hold the shared M2 contract: `L4Settings`,
`L4Result`, `FALLBACK_REASONS`, `ChatRequest`, `LLMBackend`, `LLMError`.

`l4/pipeline.py`
```python
MODES = ("outline", "paraphrase")
def rewrite_corpus(texts: list[str], *, anonymizer: Anonymizer, backend: LLMBackend,
                   settings: L4Settings = L4Settings(),
                   kinds: list[str | None] | None = None) -> list[L4Result]
    # fits `anonymizer` on texts, masks the whole corpus at L3, then per record:
    # outline -> repair -> rewrite -> guards (retry once, seed + 1) -> re-scan -> refill;
    # any failure -> exactly the L3 text with fallback_reasons. One result per input.
def mask_corpus(texts, anonymizer) -> list[tuple[str, list[str]]]   # (masked, required)
def rewrite_record(masked, required, kind, *, anonymizer, backend, settings) -> L4Result
def run_attempt(masked, required, kind, *, backend, settings, seed) -> Attempt
def rescan(rewrite, anonymizer) -> tuple[str, int]   # hits outside brackets -> placeholders
```

Pipeline rules that are not visible in the signatures:
- `kinds` is record metadata. The model's idea of the kind is never used: the
  outline schema has no `kind`, and an outline that carries one is
  `invalid_outline`. Known kinds (`email`, `slack`/`chat`, `ticket`) are
  named in the rewrite prompt; any other value is sent as "message".
- Backend errors (`LLMError`) end the record at once (no retry) with
  `err.reason` (`unreachable` when the reason is not in `FALLBACK_REASONS`).
  They never propagate.
- `fallback_reasons` is the union of every attempt's reasons, in
  `FALLBACK_REASONS` order.
- `attempts` counts attempts whose first call the backend answered (0 when
  the server was unreachable). `repaired` is true when repair fired on any
  attempt.
- An empty or whitespace-only record falls back with `shape` without calling
  the model.

`l4/outline.py`: `validate_outline(raw) -> dict | None` (code-side schema
check: exactly `intent`, `facts` (non-empty list of non-empty strings),
`tone`, `length` in `short|medium|long`; a surrounding code fence or `<think>`
block is stripped first), `repair_outline(outline, required) -> (outline,
repaired)` (appends `"Also mentions: [X], [Y]"`), `clean_output(text)`.

`l4/guards.py`: `check_rewrite(masked, rewrite, required=None, copy_n=6) ->
GuardReport` with `reasons` (subset of `integrity`, `copy`, `shape`, `refusal`,
`json_output`, in that order), `integrity_ok`, `missing`, `unexpected` (bracket
tokens that are not input placeholders), `near_misses`, `longest_copy`,
`share8` (reported only, never a reason) and `length_ratio`. Helpers:
`placeholders`, `tokens`, `longest_copy`, `share8`, `near_misses`,
`looks_like_json`, `REFUSAL_RE`, `LENGTH_RANGE = (0.3, 3.0)`.

`l4/prompts.py`: `OUTLINE_SCHEMA` and the fixed system/user prompts for the
outline, rewrite and paraphrase calls. The prompts are measured behaviour:
change them only together with a new measurement.

### M3 integration (CLI, Python API, `make verify-llm`)

`anonymizer.py`: level 4 on the public class. `REWRITE_LEVEL = 4` is not in
`replace.levels.LEVELS` (L4 is built on levels 1 and 3), so `anonymize_at`
and `replace_spans` still accept 1-3 only.
```python
class Anonymizer:
    def __init__(self, level=1, salt=None, gazetteer=None, detector="regex",
                 llm: LLMBackend | None = None, l4_settings: L4Settings | None = None)
        # level 4 needs llm; llm/l4_settings below level 4 raise ValueError
    def rewrite(self, text, kind=None) -> L4Result
        # level 4 only: mask_record + rewrite_record on this (fitted) instance
    # anonymize()/anonymize_with_spans() at level 4 return rewrite(text).output
    # and the spans detected in the original text
def anonymize(text, level=1, salt=None, gazetteer=None, llm=None) -> str
```

`l4/pipeline.py`: `mask_record(text, anonymizer) -> (masked, required,
spans)` masks one text on a fitted anonymizer (L3, then its L1 fakes in L1
order); `mask_corpus` is `fit` plus `mask_record` per text.

`llm/fake.py`: `template_reply(request) -> str`, a model-free stand-in that
answers the outline call with a valid outline naming each required
placeholder and the rewrite/paraphrase call with a templated message that
uses each placeholder once. It passes the guards and invents nothing. The
CLI uses it for `--llm-api fake` (with `FakeEmbedder`), and `make verify`
uses that for its L4 gates.

`llm/preflight.py`: `check(url, models, digest=None) -> list[str]` (problems;
empty when ready) and `main(argv)`, run as `python -m veilkit.llm.preflight`
by `make verify-llm`. One `/api/tags` call, loopback only; a digest mismatch
is a stderr warning, not a failure.

`eval/l4_metrics.py`: an `LLMError` from the embedder omits the
`l4_meaning_similarity_*` and `l4_retrieval_top1` keys and puts the reason in
`report["l4"]["similarity"]["note"]`, so a failed embedding call cannot lose
a long run (a gate on those keys then fails as an unknown metric).

`cli.py`, `--level 4` (`run` and `eval`): `--llm` (`qwen3:8b`), `--llm-url`
(`http://127.0.0.1:11434`), `--llm-api auto|ollama|openai|fake` (`auto`:
`openai` when the URL path ends in `/v1`), `--llm-timeout` (60),
`--llm-seed` (7), `--temperature` (0.2), `--l4-mode outline|paraphrase`,
`--allow-remote-llm`, `--llm-cache DIR` (needs `--salt`; warns); `eval` adds
`--embed-model` (`nomic-embed-text`, `none` to skip; one probe call up front,
and a failure skips the metrics with a warning). The chat backend is always
wrapped in `CachedBackend`. `run` calls `rewrite_corpus` with an
`Anonymizer(level=4, llm=...)` and record kinds from the `kind` field; `eval`
calls `run_eval(level=4, llm=..., embedder=..., l4_settings=...)`. Both print
`l4_fallback_summary(...)` to stderr: records rewritten, records that fell
back and why, and a server-unreachable line when every fallback was
`unreachable`. L4 flags are ignored at levels 1-3.

Makefile: `demo` (and so `verify`) adds the `L4_FAKE_GATES` eval and a `cmp`
of two fake-backend `run --level 4` outputs. `verify-llm` (not part of
`verify`) runs the preflight, `veilkit demo`, keeps every `LLM_STRIDE`-th
record and runs `veilkit eval --level 4 --l4-mode outline` with
`LLM_GATES` (default `L4_LLM_GATES`). `tests/test_verify_llm.py` keeps both
gate lists in step with ACCEPTANCE v0.3 items 7 and 9.
