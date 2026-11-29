# Contributing to veilkit

Thanks for helping. veilkit is small on purpose; these rules keep it honest
and safe.

## Ground rules

1. **No real personal data, ever.** Not in tests, fixtures, docs, issues or
   commit messages. Generate data synthetically in code, and use reserved
   values for anything that looks like an identifier:
   - emails and URLs under `.example` (RFC 2606)
   - phone numbers with exchange `555` and line `01xx`
   - SSNs with area `000`
   - credit cards with test BIN `4000 00…` (Luhn-valid)
   - IPs from RFC 5737 (`192.0.2.0/24`, `198.51.100.0/24`, `203.0.113.0/24`)
2. **Say "measured", not "guaranteed".** Never claim a formal
   differential-privacy ε for text, and never claim GDPR or HIPAA compliance,
   in code, docs or reports.
3. **Local only.** No runtime network calls and no telemetry. The only
   exception is L4, which calls the configured LLM server on a loopback host
   (a remote host only with `--allow-remote-llm`), with standard-library HTTP
   and only ever with L3-masked text. Tests and `make verify` use the fake
   backend: no model, no network.
4. **One runtime dependency (`faker`).** Anything else must be an optional
   extra (like `veilkit[presidio]`) that fails with a clear install hint when
   missing.
5. Reports must not contain original text unless the user opts in with
   `--show-examples`.

## Development setup

Requires Python 3.10 or newer.

```console
$ python -m venv .venv && . .venv/bin/activate
$ make install      # pip install -e '.[dev]'
$ make lint         # ruff check .
$ make test         # pytest
$ make demo         # veilkit demo --out demo_out, then the L1/L3 and L4 fake-backend gates
$ make verify       # lint → test → demo → build; CI runs this on 3.10–3.13
$ make verify-llm   # opt-in: the real L4 eval with qwen3:8b on a local Ollama (hours)
```

`make verify` must pass before a change is merged. The demo step also checks
the v0.1 quality gates on the synthetic corpus (the `L1_GATES` and
`L3_GATES` lists in the Makefile; see [`docs/ACCEPTANCE.md`](docs/ACCEPTANCE.md)).

## Code layout

See [`docs/INTERFACES.md`](docs/INTERFACES.md) for the module contract:
detectors and replacement (`detectors/`, `replace/`, `anonymizer.py`),
evaluation and reports (`eval/`), the demo corpus (`demo/`) and the CLI
(`cli.py`). CLI handlers stay thin and contain no detection, replacement or
metric logic.

## Pull requests

- Add tests for new behavior: every detector, level and metric has unit
  tests; CLI behavior is covered in `tests/test_cli.py`.
- Keep `ruff check .` clean.
- Add an entry under "Unreleased" in [`CHANGELOG.md`](CHANGELOG.md).
- For a detector change, run `veilkit demo` and mention how the L1 leak rates
  and canary survival moved.

Security issues: see [SECURITY.md](SECURITY.md) instead of opening an issue.

By contributing you agree that your contribution is licensed under the
Apache-2.0 license.
