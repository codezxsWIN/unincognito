# Release package verification

The final source archive is regenerated from the whitelisted source, tests, scripts, fixtures and documentation. Runtime databases, receipt caches and credentials are excluded. The final archive undergoes integrity testing, credential scanning, extracted regression testing and comparison of every entry against the current source, including static assets and documentation.

Fresh installation evidence is in CLEAN-INSTALL.json. It records isolated installed imports, installation, 140 Python tests, CLI seed/scan/proof/evaluator and HTTP consent intake. Its engine hash matches release-0.8-proof/graph.json and the final production Python files. Browser-verified static changes include consent reset for both intake name fields. Nine JavaScript assertions pass.

Archive byte comparison, exact file count, SHA-256 and timestamp are recorded outside the ZIP at outputs/redesign-verification/package-verification.json to avoid a self-referential archive hash. This file is regenerated after the final archive is written.
