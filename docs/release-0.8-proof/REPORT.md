# End-to-end engine proof

Subject: Shreya Dikhonda
Mode: live; synthetic: False; state: insufficient-evidence.
Actual HTTP attempts: 3; recorded endpoint observations: 19.
Consent time: 2026-11-14T08:45:31.171000+00:00; consent record SHA-256: 08ede76e971e080bd1d4493f315ba4840479a5eae4c99426ce660710f070fc1b.

This is an engine execution record, not a cohort accuracy claim. Possible/probable accounts remain hypotheses. Blocked endpoints are unknown, and absence receipts are retained.

## Graph

```mermaid
graph LR
seed["Consented seed"]
n0["linkedin: shreya-dikhonda-1a062a281"]
n1["medium: shreyadikhonda06"]
n2["github: shreyadikhonda06"]
n3["gitlab: shreyadikhonda06"]
n4["keybase: shreyadikhonda06"]
n5["x: shreyadikhonda06"]
seed -->|seed| n0
seed -->|seed| n0
seed -->|seed| n0
n0 -->|seed| n0
seed -->|seed| n1
n0 -->|crosslink| n1
n1 -->|handle| n2
n1 -->|handle| n3
n1 -->|handle| n4
n1 -->|handle| n5
```

## Every recorded hop

### Edge 1: seed (hop 0)

subject:volunteer-419f3f4496 → https://linkedin.com/in/shreya-dikhonda-1a062a281

Source: https://api.groq.com/openai/v1/chat/completions#request-sha256=6e46733461ce712f8fc279124eddc48083ec09cc9ad94c22d005d216ca3da1da
Observation type: search_provider_record
Retrieved: 2026-11-14T08:55:17.852669+00:00; response SHA-256: 8daa0d2303de83060c21055fc04306acbf37689fcbe68fb11af7903aeabaf96a.

> Shreya Dikhonda

Search proposal for '"Shreya Dikhonda"'; destination must be checked. Groq browser search executed query: "Shreya Dikhonda"

Target: unknown, possible, support 0.2891.

log_odds = -2.0000 + [1.1000] = -0.9000; sigmoid(log_odds) = 0.2891; 1 distinct sources, 0 hard sources. Contribution = fixed log-LR weight × 0.93^(hop-1) × parent support. Soft-only cap 0.64; one hard-source cap 0.84; inaccessible cap 0.64. Final support = 0.2891. This is a heuristic log-odds support index, not a calibrated probability.

```json
{
  "model": "log-odds-v1",
  "prior_log_odds": -2.0,
  "families": [
    {
      "family": "https://linkedin.com/in/shreya-dikhonda-1a062a281",
      "source_url": "https://api.groq.com/openai/v1/chat/completions#request-sha256=6e46733461ce712f8fc279124eddc48083ec09cc9ad94c22d005d216ca3da1da",
      "mechanism": "seed",
      "weight": 1.1,
      "hop": 0,
      "hop_decay": 1.0,
      "parent_support": 1.0,
      "contribution": 1.1
    }
  ],
  "independent_sources": 1,
  "hard_sources": 0,
  "log_odds": -0.8999999999999999,
  "sigmoid_support": 0.28905049737499605,
  "caps": [
    "inaccessible <= 0.64",
    "no hard source <= 0.64"
  ],
  "final_support": 0.2891
}
```

### Edge 2: seed (hop 0)

subject:volunteer-419f3f4496 → https://linkedin.com/in/shreya-dikhonda-1a062a281

Source: https://api.groq.com/openai/v1/chat/completions#request-sha256=f6af080ebd23d077484f4e33843c6eb0f339e407c494e9a919e6d844d8aab87b
Observation type: search_provider_record
Retrieved: 2026-11-14T08:45:38.373766+00:00; response SHA-256: 444e11629271999dd3bd27ebf773f49427a0ea8d05f99371bea2a0cdcfb9f86b.

> Shreya Dikhonda

Search proposal for '"Shreya Dikhonda" "Thane"'; destination must be checked. Groq browser search executed query: "Shreya Dikhonda" Thane (query rewritten by provider; cannot establish exact-string rarity)

Target: unknown, possible, support 0.2891.

log_odds = -2.0000 + [1.1000] = -0.9000; sigmoid(log_odds) = 0.2891; 1 distinct sources, 0 hard sources. Contribution = fixed log-LR weight × 0.93^(hop-1) × parent support. Soft-only cap 0.64; one hard-source cap 0.84; inaccessible cap 0.64. Final support = 0.2891. This is a heuristic log-odds support index, not a calibrated probability.

```json
{
  "model": "log-odds-v1",
  "prior_log_odds": -2.0,
  "families": [
    {
      "family": "https://linkedin.com/in/shreya-dikhonda-1a062a281",
      "source_url": "https://api.groq.com/openai/v1/chat/completions#request-sha256=6e46733461ce712f8fc279124eddc48083ec09cc9ad94c22d005d216ca3da1da",
      "mechanism": "seed",
      "weight": 1.1,
      "hop": 0,
      "hop_decay": 1.0,
      "parent_support": 1.0,
      "contribution": 1.1
    }
  ],
  "independent_sources": 1,
  "hard_sources": 0,
  "log_odds": -0.8999999999999999,
  "sigmoid_support": 0.28905049737499605,
  "caps": [
    "inaccessible <= 0.64",
    "no hard source <= 0.64"
  ],
  "final_support": 0.2891
}
```

### Edge 3: seed (hop 0)

subject:volunteer-419f3f4496 → https://linkedin.com/in/shreya-dikhonda-1a062a281

Source: https://api.groq.com/openai/v1/chat/completions#request-sha256=8154db5b490ff388b681b5c6b272a20258dcd79801568f48ea5c71ffd89bb83f
Observation type: search_provider_record
Retrieved: 2026-11-14T08:45:46.958515+00:00; response SHA-256: f9bd7c72febf281757577166b329fbca6bc862e89c3e22aadd827e8fa3bc8897.

> Shreya Dikhonda

Search proposal for '"Shreya Dikhonda" "NMIMS"'; destination must be checked. Groq browser search executed query: "Shreya Dikhonda" "NMIMS" "student"  (query rewritten by provider; cannot establish exact-string rarity)

Target: unknown, possible, support 0.2891.

log_odds = -2.0000 + [1.1000] = -0.9000; sigmoid(log_odds) = 0.2891; 1 distinct sources, 0 hard sources. Contribution = fixed log-LR weight × 0.93^(hop-1) × parent support. Soft-only cap 0.64; one hard-source cap 0.84; inaccessible cap 0.64. Final support = 0.2891. This is a heuristic log-odds support index, not a calibrated probability.

```json
{
  "model": "log-odds-v1",
  "prior_log_odds": -2.0,
  "families": [
    {
      "family": "https://linkedin.com/in/shreya-dikhonda-1a062a281",
      "source_url": "https://api.groq.com/openai/v1/chat/completions#request-sha256=6e46733461ce712f8fc279124eddc48083ec09cc9ad94c22d005d216ca3da1da",
      "mechanism": "seed",
      "weight": 1.1,
      "hop": 0,
      "hop_decay": 1.0,
      "parent_support": 1.0,
      "contribution": 1.1
    }
  ],
  "independent_sources": 1,
  "hard_sources": 0,
  "log_odds": -0.8999999999999999,
  "sigmoid_support": 0.28905049737499605,
  "caps": [
    "inaccessible <= 0.64",
    "no hard source <= 0.64"
  ],
  "final_support": 0.2891
}
```

### Edge 4: seed (hop 1)

https://linkedin.com/in/shreya-dikhonda-1a062a281 → https://linkedin.com/in/shreya-dikhonda-1a062a281

Source: https://api.groq.com/openai/v1/chat/completions#request-sha256=977eb02cb4a1a154279ad9a0db45b008bc4e8854728786d6d9ba83804dc8620f
Observation type: search_provider_record
Retrieved: 2026-11-14T08:46:03.210508+00:00; response SHA-256: 4188b53f3d109604b138e256f704e70b74bc6d10d2ae8d4c74d9f1288620ded7.

> Shreya Dikhonda

Web search lead for exact handle 'shreya-dikhonda-1a062a281'; ownership unverified

Target: unknown, possible, support 0.2891.

log_odds = -2.0000 + [1.1000] = -0.9000; sigmoid(log_odds) = 0.2891; 1 distinct sources, 0 hard sources. Contribution = fixed log-LR weight × 0.93^(hop-1) × parent support. Soft-only cap 0.64; one hard-source cap 0.84; inaccessible cap 0.64. Final support = 0.2891. This is a heuristic log-odds support index, not a calibrated probability.

```json
{
  "model": "log-odds-v1",
  "prior_log_odds": -2.0,
  "families": [
    {
      "family": "https://linkedin.com/in/shreya-dikhonda-1a062a281",
      "source_url": "https://api.groq.com/openai/v1/chat/completions#request-sha256=6e46733461ce712f8fc279124eddc48083ec09cc9ad94c22d005d216ca3da1da",
      "mechanism": "seed",
      "weight": 1.1,
      "hop": 0,
      "hop_decay": 1.0,
      "parent_support": 1.0,
      "contribution": 1.1
    }
  ],
  "independent_sources": 1,
  "hard_sources": 0,
  "log_odds": -0.8999999999999999,
  "sigmoid_support": 0.28905049737499605,
  "caps": [
    "inaccessible <= 0.64",
    "no hard source <= 0.64"
  ],
  "final_support": 0.2891
}
```

### Edge 5: seed (hop 0)

subject:volunteer-419f3f4496 → https://medium.com/@shreyadikhonda06

Source: https://api.groq.com/openai/v1/chat/completions#request-sha256=6e46733461ce712f8fc279124eddc48083ec09cc9ad94c22d005d216ca3da1da
Observation type: search_provider_record
Retrieved: 2026-11-14T08:55:17.852669+00:00; response SHA-256: 8daa0d2303de83060c21055fc04306acbf37689fcbe68fb11af7903aeabaf96a.

> 2 followers

Search proposal for '"Shreya Dikhonda"'; destination must be checked. Groq browser search executed query: "Shreya Dikhonda"

Target: unknown, possible, support 0.4918.

log_odds = -2.0000 + [1.1000 + 0.8673] = -0.0327; sigmoid(log_odds) = 0.4918; 2 distinct sources, 0 hard sources. Contribution = fixed log-LR weight × 0.93^(hop-1) × parent support. Soft-only cap 0.64; one hard-source cap 0.84; inaccessible cap 0.64. Final support = 0.4918. This is a heuristic log-odds support index, not a calibrated probability.

```json
{
  "model": "log-odds-v1",
  "prior_log_odds": -2.0,
  "families": [
    {
      "family": "https://medium.com/@shreyadikhonda06",
      "source_url": "https://api.groq.com/openai/v1/chat/completions#request-sha256=6e46733461ce712f8fc279124eddc48083ec09cc9ad94c22d005d216ca3da1da",
      "mechanism": "seed",
      "weight": 1.1,
      "hop": 0,
      "hop_decay": 1.0,
      "parent_support": 1.0,
      "contribution": 1.1
    },
    {
      "family": "https://linkedin.com/in/shreya-dikhonda-1a062a281",
      "source_url": "https://lnkd.in/dvCFj2g3",
      "mechanism": "crosslink",
      "weight": 3.0,
      "hop": 1,
      "hop_decay": 1.0,
      "parent_support": 0.2891,
      "contribution": 0.8673000000000001
    }
  ],
  "independent_sources": 2,
  "hard_sources": 0,
  "log_odds": -0.03269999999999973,
  "sigmoid_support": 0.49182572837592814,
  "caps": [
    "inaccessible <= 0.64",
    "no hard source <= 0.64"
  ],
  "final_support": 0.4918
}
```

### Edge 6: crosslink (hop 1)

https://linkedin.com/in/shreya-dikhonda-1a062a281 → https://medium.com/@shreyadikhonda06

Source: https://lnkd.in/dvCFj2g3
Observation type: provider_rendered_page
Retrieved: 2026-11-14T14:35:02.430892+00:00; response SHA-256: 92cddb3d83dc3bd3a8404d65354a14a1807b6f74ea9b00a0b24eab7ba6c71e3c.

> https://medium.com/@shreyadikhonda06/the-ai-dilemma-powering-progress-or-creating-problems-6575759c711f

Published public-page link via https://www.linkedin.com/posts/shreya-dikhonda-1a062a281_the-ai-dilemma-powering-progress-or-creating-activity-7423632217832120320-G7D- -> https://lnkd.in/dvCFj2g3 -> https://medium.com/@shreyadikhonda06/the-ai-dilemma-powering-progress-or-creating-problems-6575759c711f; provider receipt 92cddb3d83dc3bd3a8404d65354a14a1807b6f74ea9b00a0b24eab7ba6c71e3c; ownership unproven

Target: unknown, possible, support 0.4918.

log_odds = -2.0000 + [1.1000 + 0.8673] = -0.0327; sigmoid(log_odds) = 0.4918; 2 distinct sources, 0 hard sources. Contribution = fixed log-LR weight × 0.93^(hop-1) × parent support. Soft-only cap 0.64; one hard-source cap 0.84; inaccessible cap 0.64. Final support = 0.4918. This is a heuristic log-odds support index, not a calibrated probability.

```json
{
  "model": "log-odds-v1",
  "prior_log_odds": -2.0,
  "families": [
    {
      "family": "https://medium.com/@shreyadikhonda06",
      "source_url": "https://api.groq.com/openai/v1/chat/completions#request-sha256=6e46733461ce712f8fc279124eddc48083ec09cc9ad94c22d005d216ca3da1da",
      "mechanism": "seed",
      "weight": 1.1,
      "hop": 0,
      "hop_decay": 1.0,
      "parent_support": 1.0,
      "contribution": 1.1
    },
    {
      "family": "https://linkedin.com/in/shreya-dikhonda-1a062a281",
      "source_url": "https://lnkd.in/dvCFj2g3",
      "mechanism": "crosslink",
      "weight": 3.0,
      "hop": 1,
      "hop_decay": 1.0,
      "parent_support": 0.2891,
      "contribution": 0.8673000000000001
    }
  ],
  "independent_sources": 2,
  "hard_sources": 0,
  "log_odds": -0.03269999999999973,
  "sigmoid_support": 0.49182572837592814,
  "caps": [
    "inaccessible <= 0.64",
    "no hard source <= 0.64"
  ],
  "final_support": 0.4918
}
```

### Edge 7: handle (hop 1)

https://medium.com/@shreyadikhonda06 → https://github.com/shreyadikhonda06

Source: https://api.github.com/users/shreyadikhonda06
Observation type: direct_public_response
Retrieved: 2026-11-14T08:58:55.396392+00:00; response SHA-256: 3a32eab6ffbfd1cf2684b1a409bf40db46e46c5eaff44de656e499df05d92730.

> {"message":"Not Found","documentation_url":"https://docs.github.com/rest","status":"404"}

Exact-handle probe returned absence; not identity evidence

Target: absent, rejected, support 0.0000.

Authoritative profile endpoint returned not found; evidence retained.

```json
{
  "model": "log-odds-v1",
  "prior_log_odds": -2.0,
  "families": [
    {
      "family": "https://github.com/shreyadikhonda06",
      "source_url": "https://api.github.com/users/shreyadikhonda06",
      "mechanism": "handle",
      "weight": 2.0,
      "hop": 1,
      "hop_decay": 1.0,
      "parent_support": 0.4918,
      "contribution": 0.9836
    }
  ],
  "independent_sources": 1,
  "hard_sources": 0,
  "log_odds": -1.0164,
  "sigmoid_support": 0.26572922981284613,
  "caps": [
    "authoritative absence: 0"
  ],
  "final_support": 0.0
}
```

### Edge 8: handle (hop 1)

https://medium.com/@shreyadikhonda06 → https://gitlab.com/shreyadikhonda06

Source: https://gitlab.com/api/v4/users?username=shreyadikhonda06
Observation type: direct_public_response
Retrieved: 2026-11-14T08:58:55.538235+00:00; response SHA-256: 4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945.

> []

Exact-handle probe returned absence; not identity evidence

Target: absent, rejected, support 0.0000.

Authoritative profile endpoint returned not found; evidence retained.

```json
{
  "model": "log-odds-v1",
  "prior_log_odds": -2.0,
  "families": [
    {
      "family": "https://gitlab.com/api",
      "source_url": "https://gitlab.com/api/v4/users?username=shreyadikhonda06",
      "mechanism": "handle",
      "weight": 2.0,
      "hop": 1,
      "hop_decay": 1.0,
      "parent_support": 0.4918,
      "contribution": 0.9836
    }
  ],
  "independent_sources": 1,
  "hard_sources": 0,
  "log_odds": -1.0164,
  "sigmoid_support": 0.26572922981284613,
  "caps": [
    "authoritative absence: 0"
  ],
  "final_support": 0.0
}
```

### Edge 9: handle (hop 1)

https://medium.com/@shreyadikhonda06 → https://keybase.io/shreyadikhonda06

Source: https://keybase.io/_/api/1.0/user/lookup.json?usernames=shreyadikhonda06&fields=basics%2Cprofile%2Cpublic_keys%2Cproofs_summary
Observation type: direct_public_response
Retrieved: 2026-11-14T08:58:55.983486+00:00; response SHA-256: 82f02ac208f638b5acf85fd538d113fa413f9b4fd9b5d78b850a1e8848a26989.

> {"status":{"code":0,"name":"OK"},"them":[null]}

Exact-handle probe returned absence; not identity evidence

Target: absent, rejected, support 0.0000.

Authoritative profile endpoint returned not found; evidence retained.

```json
{
  "model": "log-odds-v1",
  "prior_log_odds": -2.0,
  "families": [
    {
      "family": "https://keybase.io/shreyadikhonda06",
      "source_url": "https://keybase.io/_/api/1.0/user/lookup.json?usernames=shreyadikhonda06&fields=basics%2Cprofile%2Cpublic_keys%2Cproofs_summary",
      "mechanism": "handle",
      "weight": 2.0,
      "hop": 1,
      "hop_decay": 1.0,
      "parent_support": 0.4918,
      "contribution": 0.9836
    }
  ],
  "independent_sources": 1,
  "hard_sources": 0,
  "log_odds": -1.0164,
  "sigmoid_support": 0.26572922981284613,
  "caps": [
    "authoritative absence: 0"
  ],
  "final_support": 0.0
}
```

### Edge 10: handle (hop 1)

https://medium.com/@shreyadikhonda06 → https://x.com/shreyadikhonda06

Source: https://medium.com/@shreyadikhonda06
Observation type: direct_public_response
Retrieved: 2026-11-14T17:19:14.808415+00:00; response SHA-256: 1dc586f0b540c018f2704cf5d3b06dee0e0554432445c5b3c31dc0f52fa130e9.

> shreyadikhonda06

Exact-handle reuse; rarity is bounded to <=3 search hits and <=1 successful alternative probe, not a global rarity claim. Independent contextual corroboration is still needed; target existence receipt e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855; the source handle is read from the discovered URL and an inaccessible source cannot establish ownership

Target: unknown, possible, support 0.2657.

log_odds = -2.0000 + [0.9836] = -1.0164; sigmoid(log_odds) = 0.2657; 1 distinct sources, 0 hard sources. Contribution = fixed log-LR weight × 0.93^(hop-1) × parent support. Soft-only cap 0.64; one hard-source cap 0.84; inaccessible cap 0.64. Final support = 0.2657. This is a heuristic log-odds support index, not a calibrated probability.

```json
{
  "model": "log-odds-v1",
  "prior_log_odds": -2.0,
  "families": [
    {
      "family": "https://medium.com/@shreyadikhonda06",
      "source_url": "https://medium.com/@shreyadikhonda06",
      "mechanism": "handle",
      "weight": 2.0,
      "hop": 1,
      "hop_decay": 1.0,
      "parent_support": 0.4918,
      "contribution": 0.9836
    }
  ],
  "independent_sources": 1,
  "hard_sources": 0,
  "log_odds": -1.0164,
  "sigmoid_support": 0.26572922981284613,
  "caps": [
    "inaccessible <= 0.64",
    "no hard source <= 0.64"
  ],
  "final_support": 0.2657
}
```

## Request outcomes

| HTTP | State | Source |
|---:|---|---|
| 200 | ok | https://api.github.com/search/users?q=%22Shreya+Dikhonda%22+in%3Afullname&per_page=10 |
| 403 | blocked | https://gitlab.com/api/v4/users?search=Shreya+Dikhonda&per_page=10 |
| 200 | ok | https://api.groq.com/openai/v1/chat/completions#request-sha256=6e46733461ce712f8fc279124eddc48083ec09cc9ad94c22d005d216ca3da1da |
| 200 | ok | https://api.groq.com/openai/v1/chat/completions#request-sha256=f6af080ebd23d077484f4e33843c6eb0f339e407c494e9a919e6d844d8aab87b |
| 200 | ok | https://api.groq.com/openai/v1/chat/completions#request-sha256=8154db5b490ff388b681b5c6b272a20258dcd79801568f48ea5c71ffd89bb83f |
| 200 | ok | https://api.groq.com/openai/v1/chat/completions#request-sha256=a2d2fe1b2b20d02029c1b0f49f77529af9eaeacade4b1c2773baeea566392d4e |
| 200 | ok | https://api.groq.com/openai/v1/chat/completions#request-sha256=c576442a314fb074d70d63b1111067efc035584ffe81358b879ea114344fc8a6 |
| 200 | ok | https://api.groq.com/openai/v1/chat/completions#request-sha256=215db6580a2b46ec7b2838642babbb53b46c1333bfce37aee0516b4e6741444d |
| 200 | blocked | https://linkedin.com/robots.txt |
| 0 | unknown | https://linkedin.com/in/shreya-dikhonda-1a062a281 |
| 200 | ok | https://api.groq.com/openai/v1/chat/completions#request-sha256=977eb02cb4a1a154279ad9a0db45b008bc4e8854728786d6d9ba83804dc8620f |
| 200 | ok | https://medium.com/robots.txt |
| 403 | blocked | https://medium.com/@shreyadikhonda06 |
| 200 | ok | https://api.groq.com/openai/v1/chat/completions#request-sha256=1c03c03142296015c388b2704c3f087749945b78ee1a21ccafb78e0d67221648 |
| 404 | absent | https://api.github.com/users/shreyadikhonda06 |
| 200 | absent | https://gitlab.com/api/v4/users?username=shreyadikhonda06 |
| 200 | absent | https://keybase.io/_/api/1.0/user/lookup.json?usernames=shreyadikhonda06&fields=basics%2Cprofile%2Cpublic_keys%2Cproofs_summary |
| 200 | ok | https://x.com/robots.txt |
| 0 | blocked | https://x.com/shreyadikhonda06 |

## Published connection records

Provider verification is reported metadata, not a 100% human-identity score.


## Sourced public profile facts

Profile facts describe the observed account. They do not independently prove who owns it.


## Public evidence pages

Each record labels its observation type: indexed metadata or a provider-rendered page. These documents are separate from account identities; provider observations are not direct platform responses.

```json
{
  "url": "https://www.linkedin.com/posts/shreya-dikhonda-1a062a281_cybersecurity-ai-artificialintelligence-activity-7501472513919709184-vVKP",
  "title": "https://www.linkedin.com/posts/shreya-dikhonda-1a062a281_cybersecurity-ai-artificialintelligence-activity-7501472513919709184-vVKP",
  "quote": "\nURL:\nhttps://www.linkedin.com/posts/shreya-dikhonda-1a062a281_cybersecurity-ai-artificialintelligence-activity-7501472513919709184-vVKP\n```\n# Exploring the Security Risks of Our Digital Footprints | Shreya Dikhonda ·\nLinkedIn · 2026-09-04T00:00:00+00:00\n\n**Shreya Dikhonda**: Student at SVKM’s NMIMS Mukesh Patel School of Technology\nManagement & Engineering.\n\n---\n",
  "kind": "provider_page_record",
  "parent": "https://linkedin.com/in/shreya-dikhonda-1a062a281",
  "parent_page_url": null,
  "observation_source_url": "https://api.groq.com/openai/v1/chat/completions#request-sha256=c576442a314fb074d70d63b1111067efc035584ffe81358b879ea114344fc8a6",
  "source_hash": "0d32ef356548ce4cb9bcac6668aee3d2a958dc77af6e169d66b1a44a5eaf533a",
  "fetched_at": "2026-11-14T17:09:20.806431+00:00",
  "destination_fetched": false,
  "interpretation": "Public page rendering returned by executed provider browser.open; not a direct platform response",
  "published_links": [],
  "queries": [
    "\"Shreya Dikhonda\"",
    "\"Shreya Dikhonda\" \"NMIMS\"",
    "\"Shreya Dikhonda\" \"Thane\""
  ]
}
```

```json
{
  "url": "https://www.linkedin.com/posts/shreya-dikhonda-1a062a281_the-ai-dilemma-powering-progress-or-creating-activity-7423632217832120320-G7D-",
  "title": "https://www.linkedin.com/posts/shreya-dikhonda-1a062a281_the-ai-dilemma-powering-progress-or-creating-activity-7423632217832120320-G7D-",
  "quote": "\nURL:\nhttps://www.linkedin.com/posts/shreya-dikhonda-1a062a281_the-ai-dilemma-powering-progress-or-creating-activity-7423632217832120320-G7D-\n```\n# I’m pleased to share that I have published a new blog on Generative AI,\ndiscussing its impact and the evolving question of whether it is a boon or a\nchallenge for society | Shreya Dikhonda · LinkedIn · 2026-02-01T00:00:00+00:00\n\n**Shreya Dikhonda**: Student at SVKM’s NMIMS Mukesh Patel School of Technology\nManagement & Engineering.\n\n---",
  "kind": "provider_page_record",
  "parent": "https://linkedin.com/in/shreya-dikhonda-1a062a281",
  "parent_page_url": null,
  "observation_source_url": "https://api.groq.com/openai/v1/chat/completions#request-sha256=a2d2fe1b2b20d02029c1b0f49f77529af9eaeacade4b1c2773baeea566392d4e",
  "source_hash": "92cddb3d83dc3bd3a8404d65354a14a1807b6f74ea9b00a0b24eab7ba6c71e3c",
  "fetched_at": "2026-11-14T14:35:02.430892+00:00",
  "destination_fetched": false,
  "interpretation": "Public page rendering returned by executed provider browser.open; not a direct platform response",
  "published_links": [
    {
      "url": "https://lnkd.in/dvCFj2g3",
      "quote": "Read here: https://lnkd.in/dvCFj2g3"
    }
  ],
  "queries": [
    "\"Shreya Dikhonda\"",
    "\"Shreya Dikhonda\" \"NMIMS\"",
    "\"Shreya Dikhonda\" \"Thane\""
  ]
}
```

```json
{
  "url": "https://www.linkedin.com/posts/shreya-dikhonda-1a062a281_just-wrapped-up-an-incredible-21-day-community-activity-7370826975923507200-55mr",
  "title": "https://www.linkedin.com/posts/shreya-dikhonda-1a062a281_just-wrapped-up-an-incredible-21-day-community-activity-7370826975923507200-55mr",
  "quote": "\nURL:\nhttps://www.linkedin.com/posts/shreya-dikhonda-1a062a281_just-wrapped-up-an-incredible-21-day-community-activity-7370826975923507200-55mr\n```\n# Just wrapped up an incredible 21-day community service journey with Youth on\nThe Move! | Shreya Dikhonda · LinkedIn · 2025-09-08\n\n**Shreya Dikhonda**: Shreya Dikhonda has held roles including Social Media And\nContent Writing Executive at Google Developer Students Club (GDSC - DTU) and\nExecutive at Research and Development at IETE. Based in Mumbai, Maharashtra,\nIndia [IN].\n",
  "kind": "provider_page_record",
  "parent": "https://linkedin.com/in/shreya-dikhonda-1a062a281",
  "parent_page_url": null,
  "observation_source_url": "https://api.groq.com/openai/v1/chat/completions#request-sha256=215db6580a2b46ec7b2838642babbb53b46c1333bfce37aee0516b4e6741444d",
  "source_hash": "e768a5beaf431ee17252b588413d75d255662adb2b9af74d069b6173c7c0d532",
  "fetched_at": "2026-11-14T17:09:23.827852+00:00",
  "destination_fetched": false,
  "interpretation": "Public page rendering returned by executed provider browser.open; not a direct platform response",
  "published_links": [
    {
      "url": "https://linkedin.com/in/rohitmishrayotm",
      "quote": "MISHRA](https://linkedin.com/in/rohitmishrayotm), teammates, and the entire"
    },
    {
      "url": "https://linkedin.com/company/youth-youthonthemove",
      "quote": "[YOUTHONTHEMOVE NGO](https://linkedin.com/company/youth-youthonthemove) team for"
    },
    {
      "url": "https://media.licdn.com/dms/image/v2/D4D22AQEOc_IbASK3kA/feedshare-shrink_800/B4DZkpwEC8JcAk-/0/1757342091261?e=2147483647&v=beta&t=2MXNP8x8peTQ9i13bfXpkkjfYZjstcEfmcZWQaoQNwc",
      "quote": "image](https://media.licdn.com/dms/image/v2/D4D22AQEOc_IbASK3kA/feedshare-shrink_800/B4DZkpwEC8JcAk-/0/1757342091261?e=2147483647&v=beta&t=2MXNP8x8peTQ9i13bfXpkkjfYZjstcEfmcZWQaoQNwc)"
    }
  ],
  "queries": [
    "\"Shreya Dikhonda\"",
    "\"Shreya Dikhonda\" \"Thane\""
  ]
}
```

```json
{
  "url": "https://www.linkedin.com/posts/shreya-dikhonda-1a062a281_drone-diy-engineering-activity-7473547616568631296-1HTf",
  "title": "Last weekend was taken over by assembling a quadcopter drone with my dad Shrinivas Dikhonda and my uncle Ashish Bhusa. | Shreya Dikhonda",
  "quote": "Last weekend was taken over by assembling a quadcopter drone with my dad Shrinivas Dikhonda and my uncle Ashish Bhusa. | Shreya Dikhonda\n",
  "kind": "indexed_post",
  "parent": "subject:volunteer-419f3f4496",
  "observation_source_url": "https://api.groq.com/openai/v1/chat/completions#request-sha256=8154db5b490ff388b681b5c6b272a20258dcd79801568f48ea5c71ffd89bb83f",
  "source_hash": "f9bd7c72febf281757577166b329fbca6bc862e89c3e22aadd827e8fa3bc8897",
  "fetched_at": "2026-11-14T08:45:46.958515+00:00",
  "queries": [
    "\"Shreya Dikhonda\"",
    "\"Shreya Dikhonda\" \"NMIMS\"",
    "\"Shreya Dikhonda\" \"Thane\""
  ],
  "destination_fetched": false,
  "interpretation": "Indexed title/snippet only; ownership and destination accessibility are unverified",
  "quote_format": "indexed metadata; long numeric identifiers redacted"
}
```

```json
{
  "url": "https://www.linkedin.com/posts/akshay-damle-858263252_proud-to-be-part-of-this-project-alongside-activity-7320506286507286530-DPA6",
  "title": "Proud to be part of this project alongside Ayush Waman, Shreya Dikhonda and Aaryan Shah. It was an amazing experience working together and learning throughout the process. Building a system that could … | Akshay Damle",
  "quote": "Proud to be part of this project alongside Ayush Waman, Shreya Dikhonda and Aaryan Shah. It was an amazing experience working together and learning throughout the process. Building a system that could … | Akshay Damle\n",
  "kind": "indexed_post",
  "parent": "subject:volunteer-419f3f4496",
  "observation_source_url": "https://api.groq.com/openai/v1/chat/completions#request-sha256=8154db5b490ff388b681b5c6b272a20258dcd79801568f48ea5c71ffd89bb83f",
  "source_hash": "f9bd7c72febf281757577166b329fbca6bc862e89c3e22aadd827e8fa3bc8897",
  "fetched_at": "2026-11-14T08:45:46.958515+00:00",
  "queries": [
    "\"Shreya Dikhonda\"",
    "\"Shreya Dikhonda\" \"NMIMS\"",
    "\"Shreya Dikhonda\" \"Thane\""
  ],
  "destination_fetched": false,
  "interpretation": "Indexed title/snippet only; ownership and destination accessibility are unverified",
  "quote_format": "indexed metadata; long numeric identifiers redacted"
}
```

```json
{
  "url": "https://aeroleads.com/in/shreya-dikhonda-1a062a281",
  "title": "Shreya Dikhonda Email & Phone Number @ Google Developer ...",
  "quote": "Shreya Dikhonda Email & Phone Number @ Google Developer ...\n",
  "kind": "directory_mention",
  "parent": "subject:volunteer-419f3f4496",
  "observation_source_url": "https://api.groq.com/openai/v1/chat/completions#request-sha256=8154db5b490ff388b681b5c6b272a20258dcd79801568f48ea5c71ffd89bb83f",
  "source_hash": "f9bd7c72febf281757577166b329fbca6bc862e89c3e22aadd827e8fa3bc8897",
  "fetched_at": "2026-11-14T08:45:46.958515+00:00",
  "queries": [
    "\"Shreya Dikhonda\"",
    "\"Shreya Dikhonda\" \"NMIMS\""
  ],
  "destination_fetched": false,
  "interpretation": "Indexed title/snippet only; ownership and destination accessibility are unverified",
  "quote_format": "indexed metadata; long numeric identifiers redacted"
}
```

```json
{
  "url": "https://lnkd.in/dvCFj2g3",
  "title": "https://lnkd.in/dvCFj2g3",
  "quote": "\nURL: https://lnkd.in/dvCFj2g3\nLinkedIn\n\n## Because this is an external link, we’re unable to verify it for safety.\n\nhttps://medium.com/@shreyadikhonda06/the-ai-dilemma-powering-progress-or-creating-problems-6575759c711f",
  "kind": "provider_page_record",
  "parent": "https://linkedin.com/in/shreya-dikhonda-1a062a281",
  "parent_page_url": "https://www.linkedin.com/posts/shreya-dikhonda-1a062a281_the-ai-dilemma-powering-progress-or-creating-activity-7423632217832120320-G7D-",
  "observation_source_url": "https://api.groq.com/openai/v1/chat/completions#request-sha256=a2d2fe1b2b20d02029c1b0f49f77529af9eaeacade4b1c2773baeea566392d4e",
  "source_hash": "92cddb3d83dc3bd3a8404d65354a14a1807b6f74ea9b00a0b24eab7ba6c71e3c",
  "fetched_at": "2026-11-14T14:35:02.430892+00:00",
  "destination_fetched": false,
  "interpretation": "Public page rendering returned by executed provider browser.open; not a direct platform response",
  "published_links": [
    {
      "url": "https://medium.com/@shreyadikhonda06/the-ai-dilemma-powering-progress-or-creating-problems-6575759c711f",
      "quote": "https://medium.com/@shreyadikhonda06/the-ai-dilemma-powering-progress-or-creating-problems-6575759c711f"
    }
  ],
  "queries": [
    "\"Shreya Dikhonda\"",
    "\"Shreya Dikhonda\" \"NMIMS\"",
    "\"Shreya Dikhonda\" \"Thane\""
  ]
}
```

```json
{
  "url": "https://medium.com/@shreyadikhonda06/the-ai-dilemma-powering-progress-or-creating-problems-6575759c711f",
  "title": "https://medium.com/@shreyadikhonda06/the-ai-dilemma-powering-progress-or-creating-problems-6575759c711f",
  "quote": "\nURL:\nhttps://medium.com/@shreyadikhonda06/the-ai-dilemma-powering-progress-or-creating-problems-6575759c711f\nMedium\n\n# The AI Dilemma: Powering Progress or Creating Problems?\n\nShreya Dikhonda\n\nJan 31, 2026\n\nPress enter or click to view image in full size",
  "kind": "provider_page_record",
  "parent": "https://linkedin.com/in/shreya-dikhonda-1a062a281",
  "parent_page_url": "https://lnkd.in/dvCFj2g3",
  "observation_source_url": "https://api.groq.com/openai/v1/chat/completions#request-sha256=a2d2fe1b2b20d02029c1b0f49f77529af9eaeacade4b1c2773baeea566392d4e",
  "source_hash": "92cddb3d83dc3bd3a8404d65354a14a1807b6f74ea9b00a0b24eab7ba6c71e3c",
  "fetched_at": "2026-11-14T14:35:02.430892+00:00",
  "destination_fetched": false,
  "interpretation": "Public page rendering returned by executed provider browser.open; not a direct platform response",
  "published_links": [],
  "queries": [
    "\"Shreya Dikhonda\"",
    "\"Shreya Dikhonda\" \"NMIMS\"",
    "\"Shreya Dikhonda\" \"Thane\""
  ]
}
```


## Limits and rejected proof checks

Discarded handle-search hit without the exact handle: https://linkedin.com/in/shreya-dikhonda-1a062a281
Discarded handle-search hit without the exact handle: https://linkedin.com/in/shreya-dikonda-75b480345
Discarded handle-search hit without the exact handle: https://www.linkedin.com/posts/shreya-dikhonda-1a062a281_cybersecurity-ai-artificialintelligence-activity-7501472513919709184-vVKP
Discarded handle-search hit without the exact handle: https://www.linkedin.com/posts/shreya-dikhonda-1a062a281_drone-diy-engineering-activity-7473547616568631296-1HTf
Discarded handle-search hit without the exact handle: https://www.linkedin.com/posts/shreya-dikhonda-1a062a281_just-wrapped-up-an-incredible-21-day-community-activity-7370826975923507200-55mr
Discarded handle-search hit without the exact handle: https://www.linkedin.com/posts/shreya-dikhonda-1a062a281_the-ai-dilemma-powering-progress-or-creating-activity-7423632217832120320-G7D-
Discarded handle-search hit without the exact handle: https://www.linkedin.com/posts/shreya-dikonda-75b480345_dsa-with-java-activity-7483767218795802624-Zyx9
Discarded handle-search hit without the exact handle: https://www.linkedin.com/posts/shreya-dikonda-75b480345_generativeai-buildathon-ai-activity-7369271459870945280-_nHM
Discarded handle-search hit without the exact handle: https://www.linkedin.com/posts/shreya-dikonda-75b480345_internship-syntaxchub-taskcompletion-activity-7408874809687736320-M5VH
Discarded handle-search hit without the exact handle: https://www.linkedin.com/posts/shreya-dikonda-75b480345_internshipoffer-artificialintelligence-activity-7417806101087178752-b7aF
Discarded handle-search hit without the exact handle: https://www.linkedin.com/posts/shreya-dikonda-75b480345_phntechnology-industrialvisit-iot-activity-7358501264541847552-qDml
Discarded handle-search hit without the exact handle: https://www.linkedin.com/posts/shreya-dikonda-75b480345_portfolio-techjourney-engineeringstudent-activity-7401989409123979265-OXlS
Discarded unrelated name-search hit: https://linkedin.com/in/kshitij-deshpande-b45112296
Discarded unrelated name-search hit: https://linkedin.com/in/riakate
Discarded unrelated name-search hit: https://medium.com/@akshaydamle.code/followers
Discarded unrelated name-search hit: https://www.linkedin.com/posts/akshay-damle-858263252_cybersecurity-websecurity-ethicalhacking-activity-7407440538628505600-WqTR
Discarded unrelated name-search hit: https://www.linkedin.com/posts/ayush-waman-633407265_ai-cybersecurity-machinelearning-activity-7320485157189115904-5DMo
Discarded unrelated name-search hit: https://www.linkedin.com/posts/dr-deepa-krishnan-0917b4169_httpslnkdindrfshk9t-activity-7320690695759970305-xEfG
Discarded unrelated name-search hit: https://www.linkedin.com/posts/kshitij-deshpande-b45112296_hackathon-buildfest-nodejs-activity-7480517280355868673-StHI
Discarded unrelated name-search hit: https://www.scribd.com/document/1066938710/De-Bti-Ce-Sem-Ix-List
Platform profile IDs/slugs are not assumed to be reusable usernames; web leads retained without guessed profile probes
Retained a published document link without treating it as the subject account: https://linkedin.com/in/rohitmishrayotm
Search window saturated for 'shreyadikhonda06'; exact profile probes still run, without rarity credit
