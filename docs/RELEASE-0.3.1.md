# 0.3.1 discovery corrections

- static/app.js: drawGraph, record and render now separate absent destinations and unknown handle-only guesses from the default graph/account leads; isProbeRecord/accountLabel preserve their audit view without implying discovery.
- engine.py: async_probe_handle now retains structured exact-handle web results, previously discarded, as unverified leads. LinkedIn slugs no longer become guessed cross-platform usernames.
- engine.py: async_seed adds a bounded app-focused name query; async_search filters unrelated name hits; add excludes Wattpad stories and known social content paths from account nodes.
- model.py: identity recognizes Wattpad user profiles, Instagram, Pinterest and Linktree profile paths. These use the existing real public HTML transport and parser; no private API is claimed.
- providers.py: groq_results preserves valid executed results when another subsearch is malformed and marks incomplete search explicitly. Generated answer text remains excluded.

Verification: 75 Python tests and six JavaScript UI regression assertions pass. Browser verification on an existing Shreya run showed six search/link leads in the default view and eight failed/unverified guesses under Probe records. This is a display correction, not confirmation that the leads belong to the subject. Final live rerun displayed four unverified leads and four probe records, with five new HTTP attempts and cached receipts. No Wattpad account was confirmed. Fresh installation passed all seven checks; details are in CLEAN-INSTALL.json. Authorized third-party live artifacts remain outside the distributable source.

Logged-in Google search is not integrated. No cookies were extracted and no private Google account data was accessed. A prior native-browser attempt was stopped by Computer Use URL verification. The live engine continues using configured search APIs.
