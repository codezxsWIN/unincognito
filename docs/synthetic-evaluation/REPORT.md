# Synthetic software evaluation

Generated 2026-11-14T13:47:09.628816+00:00; cohort size 4.

These are synthetic test-world results, not real-person accuracy or a real-world chain demonstration.

## Claim

Evidence chaining aims to recover accounts with unrelated handles while retaining auditable sources and refusing unsupported conclusions.

## Method

Recovered = probable or high; provided seed accounts excluded from discovery denominators; non-obvious = no normalized name token of length >=3 in handle.
Ground truth is read by the evaluator and is never provided to the discovery engine. The full system, name-only baseline, and five mechanism removals use the same recorded response corpus. Support scores are hand-set heuristics, not calibrated probabilities. Candidate precision includes all accessible proposals; it is separate from high-confidence precision.

## Results

High-confidence precision: 0/0 (N/A (no denominator)).
Non-obvious recovery: 4/6 (66.7%).
Confident wrong identifications: 0.
Overall recovered: 5/11 (45.5%).
Correct deliberate declines: 2.
Inconclusive expected declines due to incomplete observations: 1.

## Ablation

| Configuration | Non-obvious recall | Drop vs full | Wrong high | Replay complete |
|---|---:|---:|---:|---|
| full | 66.7% | 0.0% | 0 | True |
| name_only | 0.0% | 66.7% | 0 | True |
| without_handle | 50.0% | 16.7% | 0 | True |
| without_crosslink | 33.3% | 33.3% | 0 | True |
| without_email | 50.0% | 16.7% | 0 | True |
| without_proof | 50.0% | 16.7% | 0 | True |
| without_domain | 33.3% | 33.3% | 0 | True |

Ablations measure overlapping mechanisms; their drops need not add to the full result. A configuration with missing or corrupt replay receipts is not a valid complete ablation. Failure/blocked receipts remain real limitations even when replay is complete.

## Cases and failures

### blocked

State: insufficient-evidence; correct decline: False; inconclusive decline: True.
Provided seeds (excluded from recovery denominator): none.
Provided seeds absent from ground truth (check intake): none.
Recovered: none.
Missed at probable/high: https://x.com/aria_chen.
Wrong high: none.
Wrong accessible candidates: none.
Unknown endpoint observations: 1; missing receipts: 0; receipt failures: 0.

The system appropriately withheld identification, but blocked, incomplete, or budget-limited observations cannot establish a successful deliberate unchainable-subject case. This refusal is excluded from correct-decline counts.
### chain

State: complete; correct decline: False; inconclusive decline: False.
Provided seeds (excluded from recovery denominator): none.
Provided seeds absent from ground truth (check intake): none.
Recovered: https://github.com/obsidiankite, https://github.com/quietfern, https://github.com/silversignal, https://gitlab.com/obsidiankite, https://miralab.example.org.
Missed at probable/high: https://github.com/mirav, https://keybase.io/nimbuskey.
Wrong high: none.
Wrong accessible candidates: none.
Unknown endpoint observations: 0; missing receipts: 0; receipt failures: 0.

### collision

State: insufficient-evidence; correct decline: True; inconclusive decline: False.
Provided seeds (excluded from recovery denominator): none.
Provided seeds absent from ground truth (check intake): none.
Recovered: none.
Missed at probable/high: https://github.com/devshah.
Wrong high: none.
Wrong accessible candidates: https://github.com/devshah-other.
Unknown endpoint observations: 0; missing receipts: 0; receipt failures: 0.

This case exposes a candidate-generation error: name/context or a public mention proposed an unrelated account. The case is retained, including its score and sources. Inspect evaluation.json before changing the scorer; do not remove difficult candidates from the benchmark.
### sparse

State: insufficient-evidence; correct decline: True; inconclusive decline: False.
Provided seeds (excluded from recovery denominator): none.
Provided seeds absent from ground truth (check intake): none.
Recovered: none.
Missed at probable/high: https://github.com/junpark, https://gitlab.com/unlinkedj.
Wrong high: none.
Wrong accessible candidates: none.
Unknown endpoint observations: 0; missing receipts: 0; receipt failures: 0.


## Limitations

No private pages, login bypass, breached data, minors, face recognition, street-level location or nonconsenting subjects. Web indexing and platform access are incomplete. LinkedIn and X frequently cannot be inspected publicly and remain unknown. RDAP registrants are often redacted. Keybase proof verification covers Ed25519 v1/v2 GitHub gist bindings; OpenPGP packets and other proof services are rejected as unsupported. Active keys and revocation status rely on Keybase HTTPS, rather than complete client-side Merkle verification. Search result counts do not prove global handle rarity; hard handle reuse is restricted to distinctive strings with few observed hits and only one successful alternative probe. Unsigned commit email is forgeable. Bounded requests, hops and candidate counts limit recall. Two pages may still be controlled by the same actor; distinct-source counting does not establish independent human authorship. High confidence is a review tier, never proof that an account belongs to someone.

## Real study status

The eight-to-twelve-volunteer study and real chain demonstration have not been performed in this environment. Run enrollment, blind live collection and evaluation locally with the private consent records. Do not substitute synthetic metrics for the thesis's real-person result.
