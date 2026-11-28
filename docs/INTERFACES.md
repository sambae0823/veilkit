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
- `eval INPUT [--level] [--field] [--gazetteer] [--salt] [--detector]
  [--canaries-per-record N] [--out DIR] [--fail-if EXPR]... [--show-examples]`
- `demo [--out DIR]` (default `demo_out`)
- `--version`
