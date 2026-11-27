# priveil: Design Notes

## Why
Teams need realistic fake versions of sensitive text (support tickets, chat,
email) to build and test AI systems without exposing real customer data.

Today people string together a personal-data detector and some ad-hoc
scripts, then hope the result is private enough. priveil packages the steps
behind one **level dial** and attaches a **measured privacy report** to every
run.

## Honesty principle
Differential privacy ε is a mathematical guarantee. It only holds when a
mechanism adds calibrated noise. Name swapping and LLM rewriting give no such
guarantee. So priveil:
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
      → rewrite with a local LLM from an outline         (planned)    L4
      → synthesize from schema only                      (planned)    L5
      → measure (canaries, labeled leak rate, utility) → report.json + report.html
```

## Why the demo corpus isn't circular
The demo data's names come from a curated list that is separate from the
detector's dictionary, and some names are deliberately rare. That way the
benchmark shows real-world-like recall, including failures.

## Future work
- L4 rewrite via Ollama
- linkage and membership-inference attacks
- tables via dpmm (formal ε)
- a public benchmark on open datasets (Enron emails, Ubuntu IRC)
- a plugin API
