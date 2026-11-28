# Security Policy

veilkit handles sensitive text, so security reports are welcome and taken
seriously.

## Supported versions

| Version | Supported |
|---|---|
| 0.1.x (pre-release) | ✅ |

## Reporting a vulnerability

Please **do not open a public issue** for a vulnerability, and never include
real personal data in a report.

Report privately through the repository host's private vulnerability
reporting ("Report a vulnerability" under the Security tab) once the project
is published. Include:

- the veilkit version (`veilkit --version`) and Python version;
- the smallest **synthetic** input that reproduces the problem (use reserved
  values such as `*.example` addresses and `555-01xx` phone numbers);
- what you expected and what happened.

We aim to acknowledge reports within 7 days.

## What counts as a security issue

- A runtime network call or any telemetry (veilkit must run fully locally).
  The one exception is L4 (`--level 4`), which talks to the configured LLM
  server; a call to a non-loopback host without `--allow-remote-llm`, or any
  original (unmasked) text reaching the LLM, is a security issue.
- L4 returning original text instead of the rewrite or the L3 fallback.
- Original sensitive text written somewhere it should not be: into
  `report.json`/`report.html` without `--show-examples`, into logs, or to disk
  other than the requested output or `--mapping-out` file.
- The random per-run salt being written to disk.
- Fake values generated outside the reserved ranges (for example a real
  domain, a real-looking SSN, or a routable IP).
- A crash or input that makes veilkit silently pass text through unchanged at
  a level where it should have replaced it.

## What is not a vulnerability

Detection misses that the documentation already lists as limitations (rare
names, unknown codenames, no NER without Presidio) are expected and measured
by the report. Please file them as ordinary issues with a synthetic example;
they are still useful.

veilkit gives **measured** privacy, not a guarantee. It makes no formal
differential-privacy claim and no GDPR or HIPAA compliance claim.

## Handling the outputs safely

- A `--mapping-out` file is a re-identification key. Protect it like the
  original data, or delete it.
- A fixed `--salt` lets anyone who knows it reproduce the mapping. Treat it as
  a secret.
- Reports made with `--show-examples` contain original text. Do not share them.
