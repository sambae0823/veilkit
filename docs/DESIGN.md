# veilkit: Design Notes

## Why
Teams need realistic fake versions of sensitive text (support tickets, chat,
email) to build and test AI systems without exposing real customer data.

Today people string together a personal-data detector and some ad-hoc
scripts, then hope the result is private enough. veilkit packages the steps
behind one **level dial** and attaches a **measured privacy report** to every
run.

## Honesty principle
Differential privacy ε is a mathematical guarantee. It only holds when a
mechanism adds calibrated noise. Name swapping and LLM rewriting give no such
guarantee. So veilkit:
- reports **measured** privacy for text: planted-canary survival, leak rate
  against labels, and, later, linkage and membership attacks
- shows a formal ε only for stages that really provide one (future: a tables
  stage via dpmm), labeled as "formal"

## Pipeline
```
input → detect (regex + names + corpus-learned + gazetteer [+ Presidio])
      → replace (consistent, keyed fakes from reserved ranges)        L1
      → generalize (dates → month, money → ranges, IDs masked)        L2
      → mask (typed placeholders)                                     L3
      → rewrite with a local LLM from an outline of the L3 text       L4
      → synthesize from schema only                      (planned)    L5
      → measure (canaries, labeled leak rate, utility) → report.json + report.html
```

## L4: rewrite with a local LLM (v0.3)
L4 is built on L3, not instead of it. The model only ever sees L3-masked text,
so values veilkit detects never reach it. Per record:

```
L3 mask → outline (LLM call 1: fixed JSON schema, re-validated in code)
        → placeholder repair (code) → rewrite from the outline only (LLM call 2)
        → guards (code: placeholder integrity, copy run < 6 words, shape, refusal)
          → fail: retry once (seed + 1) → fail again: the record's L3 text
        → re-scan (detectors on the rewrite) → refill placeholders with L1 fakes
```

- **Fail closed.** Every failure (server unreachable, timeout, invalid
  outline, a guard failing twice) returns the record's L3 text, flagged with
  the reason. L4 never returns original text.
- **Local by default.** The LLM server must be on a loopback host unless the
  user passes `--allow-remote-llm`. HTTP is standard-library `urllib`; the
  runtime dependency is still `faker` only.
- **Measured, not guaranteed.** What L4 adds over L3 is only that rewritten
  records lose the original wording. With the shipped outline prompt it does
  little for values veilkit did not detect: the model keeps unbracketed names.
  The README gives the full-corpus numbers and the limits.
- **Why one outline pass.** The outline prompt tells the model to keep bracketed
  placeholders exactly. Asking it in the same prompt to also generalize
  unbracketed names made it generalize the placeholders too, and repair then
  put them back without their roles. A second outline pass that generalized
  names after placeholders were shielded was measured and not adopted: on a
  60-record subset 4 of 16 undetected canaries still survived (the bar was 3
  of 15), it put one person in the wrong role, and it cost 20.3 s per record.
- **Determinism is best-effort.** The same model digest, backend, settings,
  seed and input usually give the same output, but LLM output can vary
  between model versions, backends and hardware. `make verify` checks L4
  determinism with the built-in fake backend only.

## Why the demo corpus isn't circular
The demo data's names come from a curated list that is separate from the
detector's dictionary, and some names are deliberately rare. That way the
benchmark shows real-world-like recall, including failures.

## Future work
- L5 synthesize from a schema and description
- a better L4 privacy/fidelity trade-off for undetected values (another model
  or prompt, measured before it ships)
- linkage and membership-inference attacks
- tables via dpmm (formal ε)
- a public benchmark on open datasets (Enron emails, Ubuntu IRC)
- a plugin API
