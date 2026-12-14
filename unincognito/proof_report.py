"""Human-readable receipts and arithmetic from an actual completed scan."""
import json
from pathlib import Path


def write_proof(result, output):
    nodes = {n["url"]: n for n in result["graph"]["nodes"]}
    events = result.get("events", [])
    lines = ["# End-to-end engine proof", "", f"Subject: {result['subject_name']}",
             f"Mode: {result['mode']}; synthetic: {result.get('synthetic', False)}; state: {result['state']}.",
             f"Actual HTTP attempts: {result['requests']}; recorded endpoint observations: {len(events)}.",
             f"Consent time: {result['consent_at']}; consent record SHA-256: {result['consent_sha256']}.",
             "", "This is an engine execution record, not a cohort accuracy claim. Possible/probable accounts remain hypotheses. "
             "Blocked endpoints are unknown, and absence receipts are retained.", "", "## Graph", "", "```mermaid", "graph LR"]
    ids = {url: f"n{i}" for i, url in enumerate(nodes)}
    ids["subject:" + result["subject_id"]] = "seed"
    lines.append('seed["Consented seed"]')
    for url, node in nodes.items():
        label = (node["platform"] + ": " + node["handle"]).replace('"', "'").replace("[", "(").replace("]", ")")
        if node.get('kind')=='linked_identifier':
            label += ' (ID: ' + node['account_id'] + ')'
        lines.append(f'{ids[url]}["{label}"]')
    for edge in result["graph"]["edges"]:
        if edge["parent"] in ids:
            lines.append(f'{ids[edge["parent"]]} -->|{edge["mechanism"]}| {ids[edge["target"]]}')
    lines += ["```", "", "## Every recorded hop", ""]
    for i, edge in enumerate(result["graph"]["edges"], 1):
        node = nodes[edge["target"]]
        lines += [f"### Edge {i}: {edge['mechanism']} (hop {edge['hop']})", "",
                  f"{edge['parent']} → {edge['target']}", "", f"Source: {edge['source_url']}", f"Observation type: {edge.get('observation_type', 'historical record; inspect source details')}",
                  f"Retrieved: {edge['fetched_at']}; response SHA-256: {edge['source_hash']}.", "",
                  *["> " + line for line in edge["quote"].splitlines()], "", edge["detail"], "",
                  (f"Target: unscored identifier, {node['state']}; identity score not applied." if node.get('kind') in ('linked_identifier','discovered_handle','email_seed') else
                   f"Target: {node['state']}, {node['tier']}, support {node['score']:.4f}."), "",
                  node["explanation"], "", "```json", json.dumps(node.get("calculation", {}), indent=2), "```", ""]
    lines += ["## Request outcomes", "", "| HTTP | State | Source |", "|---:|---|---|"]
    for event in events:
        lines.append(f"| {event['status']} | {event['state']} | {event['url']} |")
    lines += ['', '## Published connection records', '',
              'Provider verification is reported metadata, not a 100% human-identity score.', '']
    for record in result.get('connections', []):
        lines += ['```json', json.dumps(record, indent=2, ensure_ascii=False), '```', '']
    lines += ['', '## Sourced public profile facts', '',
              'Profile facts describe the observed account. They do not independently prove who owns it.', '']
    for node in nodes.values():
        if node.get('facts'):
            lines += [node['url'], '', '```json', json.dumps(node['facts'], indent=2, ensure_ascii=False), '```', '']
    lines += ['', '## Public evidence pages', '',
              'Each record labels its observation type: indexed metadata or a provider-rendered page. These documents are separate from account identities; provider observations are not direct platform responses.', '']
    for page in result.get('evidence_pages',[]):
        lines += ['```json',json.dumps(page,indent=2,ensure_ascii=False),'```','']
    lines += ['', '## Full platform probe ledger', '',
              'These are account existence/access observations, not human ownership proof. Unrequested and inapplicable destinations are labelled explicitly.', '']
    for probe in result.get('platform_probes',[]):
        lines += ['```json',json.dumps(probe,indent=2,ensure_ascii=False),'```','']
    if result.get('expansion_history'):
        lines += ['', '## Operator deep-dive history', '',
                  'Each expansion has a fresh request budget. Profile ownership confirmation grants traversal permission and is not identity scoring evidence.', '',
                  '```json',json.dumps(result['expansion_history'],indent=2,ensure_ascii=False),'```','']
    if result.get('expansion_ledger'):
        lines += ['', '## This expansion: why its seed existed and what it found', '',
                  'The discovery ledger is retained separately from new expansion findings, facts, probes and request events.', '',
                  '```json',json.dumps(result['expansion_ledger'],indent=2,ensure_ascii=False),'```','']
    lines += ["", "## Limits and rejected proof checks", "", *result.get("notes", []),
              *[json.dumps(failure) for failure in result.get("proof_failures", [])], ""]
    destination = Path(output)
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text("\n".join(lines), encoding="utf-8")
    return destination
