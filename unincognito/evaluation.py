from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import json
import re
import shutil
import tempfile
import zipfile
from .engine import Engine, words
from .model import MECHANISMS, canonical, digest, now


def ratio(numerator, denominator):
    return numerator / denominator if denominator else None


def non_obvious(url, name):
    from .model import identity
    _, handle = identity(url)
    # Preregister the operational definition: neither a >=3 character name token
    # nor the entire normalized name occurs in the normalized account handle.
    h = "".join(words(handle))
    tokens = [w for w in words(name) if len(w) >= 3]
    return bool(h) and not any(t in h for t in tokens)


def metrics(runs, truth):
    high_total = high_correct = non_total = non_recovered = wrong_high = 0
    true_total = recovered_total = candidate_total = candidate_correct = 0
    correct_declines = inconclusive_declines = 0
    cases = []
    for run in runs:
        subject = truth["subjects"][run["subject_id"]]
        listed_accounts = {canonical(u) for u in subject["accounts"]}
        account_nodes = (
            [n for n in run['graph']['nodes'] if n.get('kind') == 'public_profile']
            if run.get('public_web_mode') else
            [n for n in run['graph']['nodes'] if n.get('kind') not in ('linked_identifier','email_seed','discovered_handle','public_page')]
        )
        provided_seeds = {canonical(n["url"]) for n in account_nodes if n.get("provided_seed")}
        actual = listed_accounts - provided_seeds
        discoveries=[n for n in account_nodes if canonical(n['url']) not in provided_seeds]
        high = {canonical(n["url"]) for n in discoveries if n["tier"] == "high"}
        recovered = {canonical(n["url"]) for n in discoveries if n["tier"] in ("high", "probable")}
        candidates = {canonical(n["url"]) for n in discoveries
                      if n["state"] in ("ok", "fetched") and n.get("namesake_status") != "excluded"}
        obscure = {u for u in actual if non_obvious(u, run["subject_name"])}
        high_total += len(high)
        high_correct += len(high & actual)
        wrong_high += len(high - actual)
        non_total += len(obscure)
        non_recovered += len(obscure & recovered)
        true_total += len(actual)
        recovered_total += len(actual & recovered)
        candidate_total += len(candidates)
        candidate_correct += len(candidates & actual)
        declined = run["state"] == "insufficient-evidence"
        network_unknowns = sum(e["state"] not in ("ok", "absent") for e in run["events"])
        missing_receipts = sum("Offline receipt missing" in e["note"] for e in run["events"])
        receipt_failures = sum(any(reason in e["note"] for reason in
                                  ("Offline receipt missing", "Corrupt receipt")) for e in run["events"])
        unfinished={'queued','loading','pending','unattempted','budget_exhausted','deadline_exhausted','search_limit','interrupted'}
        work=[*run.get('coverage_matrix',[]),*run.get('document_queue',[]),
              *run.get('platform_searches',{}).values(),*run.get('expansion_queue',[]),*run.get('deferred_leads',[])]
        unfinished_states=sorted({row.get('result',row.get('state')) for row in work
                                 if row.get('result',row.get('state')) in unfinished})
        stopped_by_note=any(phrase in note.lower() for note in run.get('notes',[]) for phrase in
                            ('budget exhausted','budget reached','deadline exhausted','deadline reached','query cap reached'))
        incomplete_observations = network_unknowns or bool(run.get("proof_failures")) or bool(unfinished_states) or stopped_by_note or any(
            "incomplete" in e["note"].lower() for e in run["events"]
        )
        expected_refusal = bool(subject.get("expected_decline") and declined and not recovered)
        correct_decline = expected_refusal and not incomplete_observations
        inconclusive_decline = expected_refusal and bool(incomplete_observations)
        if correct_decline:
            correct_declines += 1
        if inconclusive_decline:
            inconclusive_declines += 1
        cases.append(dict(subject_id=run["subject_id"], state=run["state"],
                          linked_identifiers=[n['url'] for n in run['graph']['nodes'] if n.get('kind')=='linked_identifier'],
                          provided_seeds=sorted(provided_seeds), seed_not_in_ground_truth=sorted(provided_seeds - listed_accounts),
                          wrong_high=sorted(high - actual), wrong_candidates=sorted(candidates - actual),
                          missed=sorted(actual - recovered), recovered=sorted(actual & recovered),
                          correct_decline=correct_decline, inconclusive_decline=inconclusive_decline,
                          network_unknowns=network_unknowns, missing_receipts=missing_receipts,
                          receipt_failures=receipt_failures,unfinished_states=unfinished_states))
    return dict(high_precision=ratio(high_correct, high_total), high_correct=high_correct, high_total=high_total,
                wrong_high=wrong_high, non_obvious_recall=ratio(non_recovered, non_total),
                non_obvious_recovered=non_recovered, non_obvious_total=non_total,
                recall=ratio(recovered_total, true_total), recovered=recovered_total, true_accounts=true_total,
                candidate_precision=ratio(candidate_correct, candidate_total),candidate_correct=candidate_correct,candidate_total=candidate_total,
                candidate_recall=ratio(candidate_correct, true_total),
                correct_declines=correct_declines, inconclusive_declines=inconclusive_declines, cases=cases)


def receipt_manifest(cache):
    return {path.relative_to(cache).as_posix():digest(path.read_bytes())
            for path in sorted(Path(cache).rglob('*')) if path.is_file()}


def evaluate(store, truth_path, cache, mode, output):
    content = Path(truth_path).read_bytes()
    truth = json.loads(content)
    if not isinstance(truth.get("subjects"), dict) or not truth["subjects"]:
        raise ValueError("Ground truth must contain a nonempty subjects object")
    ids = sorted(truth["subjects"])
    enrollment_types = {bool(store.authorize(s, mode).get("synthetic", False)) for s in ids}
    if len(enrollment_types) != 1:
        raise ValueError("Synthetic and real volunteer records cannot be mixed in one evaluation")
    synthetic = enrollment_types.pop()
    if not isinstance(truth.get("synthetic"), bool) or truth["synthetic"] != synthetic:
        raise ValueError("Ground-truth label and enrollment type disagree")
    for s in ids:
        if not isinstance(truth["subjects"][s].get("accounts"), list):
            raise ValueError("Each subject needs their complete account list")
        for url in truth["subjects"][s]["accounts"]:
            canonical(url)
    variants = {"full": (), "name_only": MECHANISMS,
                **{"without_" + m: (m,) for m in MECHANISMS}}
    # Collect the union of endpoint responses; then run all variants against that
    # same immutable view. No ground-truth object is passed into the engine.
    if mode == "live":
        for subject_id in ids:
            subject=store.authorize(subject_id,mode);context=subject['context']
            if not subject.get('seed_profiles') and (not context.get('occupation','').strip() or not any(context.get(key,'').strip() for key in ('city','college','employer'))):
                raise ValueError('Clarify occupation and context for cohort subject '+subject_id+' before starting any live evaluation requests')
        for subject_id in ids:
            for disabled in variants.values():
                Engine(store, subject_id, cache, mode="live", disabled=disabled,review_only=False,use_prior_hints=False).run()
    results, all_runs = {}, {}
    out = Path(output)
    out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as temporary:
        snapshot = Path(temporary) / "receipts"
        shutil.copytree(cache, snapshot)
        frozen_receipts=receipt_manifest(snapshot)
        with zipfile.ZipFile(out / "receipt-snapshot.zip", "w", zipfile.ZIP_DEFLATED) as archive:
            for file in sorted(snapshot.rglob("*")):
                if file.is_file():
                    archive.write(file, str(file.relative_to(snapshot)))
        for label, disabled in variants.items():
            runs = [Engine(store, subject_id, snapshot, mode="offline", disabled=disabled,use_prior_hints=False).run() for subject_id in ids]
            if receipt_manifest(snapshot)!=frozen_receipts:
                raise RuntimeError('Offline replay modified the frozen response corpus; ablation comparison is invalid')
            all_runs[label] = runs
            results[label] = metrics(runs, truth)
    baseline = results["full"]["non_obvious_recall"]
    for label, result in results.items():
        result["non_obvious_drop"] = (baseline - result["non_obvious_recall"]
                                      if baseline is not None and result["non_obvious_recall"] is not None else None)
        result["replay_complete"] = all(c["receipt_failures"] == 0 for c in result["cases"])
    document = dict(created_at=now(), synthetic=synthetic, truth_sha256=digest(content),
                    receipt_snapshot_sha256=digest((out / "receipt-snapshot.zip").read_bytes()),
                    receipt_manifest_sha256=digest(json.dumps(frozen_receipts,sort_keys=True).encode()),
                    engine_source_sha256=digest(b"".join(f.read_bytes() for f in sorted(Path(__file__).parent.glob("*.py")))),
                    cohort_size=len(ids), acquisition_mode=mode,history_hints_used=False,
                    definition="Recovered = probable or high account predictions; supplied seeds and linked-ID metadata excluded from discovery metrics; non-obvious = no normalized name token of length >=3 in handle; unfinished work makes a decline inconclusive",
                    metrics=results, runs=all_runs)
    (out / "evaluation.json").write_text(json.dumps(document, indent=2), encoding="utf-8")
    (out / "REPORT.md").write_text(report(document), encoding="utf-8")
    return document


def percentage(value):
    return "N/A (no denominator)" if value is None else f"{value:.1%}"


def report(evaluation):
    full = evaluation["metrics"]["full"]
    heading = "Synthetic software evaluation" if evaluation["synthetic"] else "Volunteer cohort evaluation"
    lines = [f"# {heading}", "", f"Generated {evaluation['created_at']}; cohort size {evaluation['cohort_size']}.", "",
             "These are synthetic test-world results, not real-person accuracy or a real-world chain demonstration."
             if evaluation["synthetic"] else "Consent and complete account lists were supplied locally; raw records remain with the study operator.",
             "", "## Claim", "",
             "Evidence chaining aims to recover accounts with unrelated handles while retaining auditable sources and refusing unsupported conclusions.",
             "", "## Method", "", evaluation["definition"] + ".",
             "Ground truth is read by the evaluator and is never provided to the discovery engine. "
             "The full system, name-only baseline, and five mechanism removals use the same recorded response corpus. "
             "All variants disable hints from saved investigations; only enrollment inputs and current responses guide discovery. "
             "Support scores are hand-set heuristics, not calibrated probabilities. "
             "Candidate precision includes all accessible proposals; it is separate from high-confidence precision.",
             "", "## Results", "",
             f"High-confidence precision: {full['high_correct']}/{full['high_total']} ({percentage(full['high_precision'])}).",
             f"Non-obvious recovery: {full['non_obvious_recovered']}/{full['non_obvious_total']} ({percentage(full['non_obvious_recall'])}).",
             f"Confident wrong identifications: {full['wrong_high']}.",
             f"Overall recovered: {full['recovered']}/{full['true_accounts']} ({percentage(full['recall'])}).",
             f"Correct deliberate declines: {full['correct_declines']}.",
             f"Inconclusive expected declines due to incomplete observations: {full['inconclusive_declines']}.",
             "", "## Ablation", "",
             "| Configuration | Non-obvious recall | Drop vs full | Wrong high | Replay complete |",
             "|---|---:|---:|---:|---|"]
    for name, result in evaluation["metrics"].items():
        lines.append(f"| {name} | {percentage(result['non_obvious_recall'])} | {percentage(result['non_obvious_drop'])} | "
                     f"{result['wrong_high']} | {result['replay_complete']} |")
    lines += ["", "Ablations measure overlapping mechanisms; their drops need not add to the full result. "
              "A configuration with missing or corrupt replay receipts is not a valid complete ablation. "
              "Failure/blocked receipts remain real limitations even when replay is complete.",
              "", "## Cases and failures", ""]
    for case in full["cases"]:
        lines += [f"### {case['subject_id']}", "", f"State: {case['state']}; correct decline: {case['correct_decline']}; inconclusive decline: {case['inconclusive_decline']}.",
                  f"Provided seeds (excluded from recovery denominator): {', '.join(case['provided_seeds']) or 'none'}.",
                  f"Provided seeds absent from ground truth (check intake): {', '.join(case['seed_not_in_ground_truth']) or 'none'}.",
                  f"Recovered: {', '.join(case['recovered']) or 'none'}.",
                  f"Missed at probable/high: {', '.join(case['missed']) or 'none'}.",
                  f"Wrong high: {', '.join(case['wrong_high']) or 'none'}.",
                  f"Wrong accessible candidates: {', '.join(case['wrong_candidates']) or 'none'}.",
                  f"Unknown endpoint observations: {case['network_unknowns']}; missing receipts: {case['missing_receipts']}; receipt failures: {case['receipt_failures']}.", ""]
        if case["inconclusive_decline"]:
            lines.append("The system appropriately withheld identification, but blocked, incomplete, or budget-limited observations "
                         "cannot establish a successful deliberate unchainable-subject case. This refusal is excluded from correct-decline counts.")
        if case["wrong_candidates"]:
            lines.append("This case exposes a candidate-generation error: name/context or a public mention proposed an unrelated account. "
                         "The case is retained, including its score and sources. Inspect evaluation.json before changing the scorer; "
                         "do not remove difficult candidates from the benchmark.")
    lines += ["", "## Limitations", "",
              "No private pages, login bypass, breached data, minors, face recognition, street-level location or nonconsenting subjects. "
              "Web indexing and platform access are incomplete. LinkedIn and X frequently cannot be inspected publicly and remain unknown. "
              "RDAP registrants are often redacted. Keybase proof verification covers Ed25519 v1/v2 GitHub gist bindings; "
              "OpenPGP packets and other proof services are rejected as unsupported. Active keys and revocation status rely on Keybase HTTPS, "
              "rather than complete client-side Merkle verification. Search result counts do not prove global handle rarity; "
              "hard handle reuse is restricted to distinctive strings with few observed hits and only one successful alternative probe. "
              "Unsigned commit email is forgeable. Bounded requests, hops and candidate counts limit recall. "
              "Two pages may still be controlled by the same actor; distinct-source counting does not establish independent human authorship. "
              "High confidence is a review tier, never proof that an account belongs to someone.",
              "", "## Real study status", "",
              "The eight-to-twelve-volunteer study and real chain demonstration have not been performed in this environment. "
              "Run enrollment, blind live collection and evaluation locally with the private consent records. "
              "Do not substitute synthetic metrics for the thesis's real-person result."
              if evaluation["synthetic"] else
              "Review the cohort size against the preregistered eight-to-twelve volunteers, investigate every wrong high result, "
              "and include a genuine error and a correct insufficient-evidence case if observed. Do not invent either to meet a report outline."]
    return "\n".join(lines) + "\n"
