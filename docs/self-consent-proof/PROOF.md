# End-to-end engine proof

Subject: Akshay Damle
Mode: live; synthetic: False; state: insufficient-evidence.
Actual HTTP attempts: 69; recorded endpoint observations: 73.
Consent time: 2026-11-14T07:49:04.229356+00:00; consent record SHA-256: 336a5a25d4487a03781affbeb07b7d37b1b645bb7b21380a13b8d7b48ab2eba1.

This is an engine execution record, not a cohort accuracy claim. Possible/probable accounts remain hypotheses. Blocked endpoints are unknown, and absence receipts are retained.

## Graph

```mermaid
graph LR
seed["Consented seed"]
n0["github: akamoha"]
n1["github: codezxswin"]
n2["github: akshaydamle"]
n3["linkedin: akshay-damle-858263252"]
n4["linkedin: akshay-damle-74a7a027"]
n5["web: hospitalsurf.com"]
n6["web: aeroleads.com"]
n7["github: akshay-damle-858263252"]
n8["gitlab: akshay-damle-858263252"]
n9["keybase: akshay-damle-858263252"]
n10["x: akshay-damle-858263252"]
n11["github: akshay-damle-74a7a027"]
n12["gitlab: akshay-damle-74a7a027"]
n13["keybase: akshay-damle-74a7a027"]
n14["x: akshay-damle-74a7a027"]
n15["gitlab: akshaydamle"]
n16["keybase: akshaydamle"]
n17["x: akshaydamle"]
n18["linkedin: akshaydamle"]
n19["web: stackoverflow.com"]
n20["web: medium.com"]
n21["web: me.sh"]
n22["gitlab: codezxswin"]
n23["keybase: codezxswin"]
n24["x: codezxswin"]
n25["web: medium.com"]
n26["web: medium.com"]
n27["web: medium.com"]
n28["web: marketplace.visualstudio.com"]
n29["web: medium.com"]
n30["web: vscodeextensions.com"]
n31["gitlab: akamoha"]
n32["keybase: akamoha"]
n33["x: akamoha"]
seed -->|seed| n0
n2 -->|seed| n0
seed -->|seed| n1
seed -->|seed| n2
seed -->|context| n2
seed -->|seed| n3
seed -->|seed| n3
seed -->|seed| n3
n2 -->|crosslink| n3
n2 -->|seed| n3
n1 -->|crosslink| n3
n1 -->|crosslink| n3
n1 -->|seed| n3
seed -->|seed| n4
seed -->|seed| n4
seed -->|seed| n5
seed -->|seed| n6
n3 -->|handle| n7
n3 -->|handle| n8
n3 -->|handle| n9
n3 -->|handle| n10
n4 -->|handle| n11
n4 -->|handle| n12
n4 -->|handle| n13
n4 -->|handle| n14
n2 -->|handle| n15
n2 -->|handle| n16
n2 -->|handle| n17
n2 -->|seed| n18
n0 -->|seed| n18
n2 -->|seed| n19
n2 -->|seed| n20
n1 -->|seed| n20
n2 -->|seed| n21
n1 -->|handle| n22
n1 -->|handle| n23
n1 -->|handle| n24
n1 -->|seed| n25
n1 -->|seed| n26
n1 -->|seed| n27
n1 -->|seed| n28
n1 -->|seed| n29
n1 -->|seed| n30
n0 -->|handle| n31
n0 -->|handle| n32
n0 -->|handle| n33
```

## Every recorded hop

### Edge 1: seed (hop 0)

subject:self-akshay-damle → https://github.com/akamoha

Source: https://api.github.com/search/users?q=%22Akshay+Damle%22+in%3Afullname&per_page=10
Retrieved: 2026-11-14T08:07:04.878692+00:00; response SHA-256: fa1a3bb5ef819a4b701dc1a9a86d7d94e5577a11eab96a7795a03742f930345a.

> {"login": "Akamoha", "html_url": "https://github.com/Akamoha"}

Public platform-wide name search; candidate identity must still be corroborated

Target: ok, possible, support 0.2891.

log_odds = -2.0000 + [1.1000] = -0.9000; sigmoid(log_odds) = 0.2891; 1 distinct sources, 0 hard sources. Contribution = fixed log-LR weight × 0.93^(hop-1) × parent support. Soft-only cap 0.64; one hard-source cap 0.84; inaccessible cap 0.64. Final support = 0.2891. This is a heuristic log-odds support index, not a calibrated probability.

```json
{
  "model": "log-odds-v1",
  "prior_log_odds": -2.0,
  "families": [
    {
      "family": "https://github.com/akamoha",
      "source_url": "https://api.github.com/search/users?q=%22Akshay+Damle%22+in%3Afullname&per_page=10",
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
    "no hard source <= 0.64"
  ],
  "final_support": 0.2891
}
```

### Edge 2: seed (hop 1)

https://github.com/akshaydamle → https://github.com/akamoha

Source: https://api.groq.com/openai/v1/chat/completions#request-sha256=6623e0b72e6ecdbcc53075538c74ad8e5bdff6e4bbcabe55efb8755dce1e657e
Retrieved: 2026-11-14T08:08:32.700329+00:00; response SHA-256: 7ad856a1c7ab0a8cd18a6cf66fb1e6e61a576453a003cfbcd863e48fb31538f8.

> Akshay Damle (@Akamoha)

Search proposal for '"akshaydamle04@gmail.com"'; destination must be checked. Groq browser search executed query: "akshaydamle04@gmail.com"

Target: ok, possible, support 0.2891.

log_odds = -2.0000 + [1.1000] = -0.9000; sigmoid(log_odds) = 0.2891; 1 distinct sources, 0 hard sources. Contribution = fixed log-LR weight × 0.93^(hop-1) × parent support. Soft-only cap 0.64; one hard-source cap 0.84; inaccessible cap 0.64. Final support = 0.2891. This is a heuristic log-odds support index, not a calibrated probability.

```json
{
  "model": "log-odds-v1",
  "prior_log_odds": -2.0,
  "families": [
    {
      "family": "https://github.com/akamoha",
      "source_url": "https://api.github.com/search/users?q=%22Akshay+Damle%22+in%3Afullname&per_page=10",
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
    "no hard source <= 0.64"
  ],
  "final_support": 0.2891
}
```

### Edge 3: seed (hop 0)

subject:self-akshay-damle → https://github.com/codezxswin

Source: https://api.github.com/search/users?q=%22Akshay+Damle%22+in%3Afullname&per_page=10
Retrieved: 2026-11-14T08:07:04.878692+00:00; response SHA-256: fa1a3bb5ef819a4b701dc1a9a86d7d94e5577a11eab96a7795a03742f930345a.

> {"login": "codezxsWIN", "html_url": "https://github.com/codezxsWIN"}

Public platform-wide name search; candidate identity must still be corroborated

Target: ok, possible, support 0.2891.

log_odds = -2.0000 + [1.1000] = -0.9000; sigmoid(log_odds) = 0.2891; 1 distinct sources, 0 hard sources. Contribution = fixed log-LR weight × 0.93^(hop-1) × parent support. Soft-only cap 0.64; one hard-source cap 0.84; inaccessible cap 0.64. Final support = 0.2891. This is a heuristic log-odds support index, not a calibrated probability.

```json
{
  "model": "log-odds-v1",
  "prior_log_odds": -2.0,
  "families": [
    {
      "family": "https://github.com/codezxswin",
      "source_url": "https://api.github.com/search/users?q=%22Akshay+Damle%22+in%3Afullname&per_page=10",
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
    "no hard source <= 0.64"
  ],
  "final_support": 0.2891
}
```

### Edge 4: seed (hop 0)

subject:self-akshay-damle → https://github.com/akshaydamle

Source: https://api.github.com/search/users?q=%22Akshay+Damle%22+in%3Afullname&per_page=10
Retrieved: 2026-11-14T08:07:04.878692+00:00; response SHA-256: fa1a3bb5ef819a4b701dc1a9a86d7d94e5577a11eab96a7795a03742f930345a.

> {"login": "AkshayDamle", "html_url": "https://github.com/AkshayDamle"}

Public platform-wide name search; candidate identity must still be corroborated

Target: ok, possible, support 0.6225.

log_odds = -2.0000 + [2.5000] = 0.5000; sigmoid(log_odds) = 0.6225; 1 distinct sources, 0 hard sources. Contribution = fixed log-LR weight × 0.93^(hop-1) × parent support. Soft-only cap 0.64; one hard-source cap 0.84; inaccessible cap 0.64. Final support = 0.6225. This is a heuristic log-odds support index, not a calibrated probability.

```json
{
  "model": "log-odds-v1",
  "prior_log_odds": -2.0,
  "families": [
    {
      "family": "https://github.com/akshaydamle",
      "source_url": "https://api.github.com/users/akshaydamle",
      "mechanism": "context",
      "weight": 2.5,
      "hop": 0,
      "hop_decay": 1.0,
      "parent_support": 1.0,
      "contribution": 2.5
    }
  ],
  "independent_sources": 1,
  "hard_sources": 0,
  "log_odds": 0.5,
  "sigmoid_support": 0.6224593312018546,
  "caps": [
    "no hard source <= 0.64"
  ],
  "final_support": 0.6225
}
```

### Edge 5: context (hop 0)

subject:self-akshay-damle → https://github.com/akshaydamle

Source: https://api.github.com/users/akshaydamle
Retrieved: 2026-11-14T08:08:19.664612+00:00; response SHA-256: 964636db7f659f602107945e40a63a9f37e6e83eb0dea09ad92586c40880b438.

> {"name": "Akshay Damle", "bio": "Student at SVKM's NMIMS Mukesh Patel School of Technology Management & Engineering\r\nCurrently in 3rd Year BTI\r\nInterests : Coding, Webdevelopment", "location": null, "company": null, "blog": "", "email": null, "twitter_username": null}

Name and contextual fields match: college

Target: ok, possible, support 0.6225.

log_odds = -2.0000 + [2.5000] = 0.5000; sigmoid(log_odds) = 0.6225; 1 distinct sources, 0 hard sources. Contribution = fixed log-LR weight × 0.93^(hop-1) × parent support. Soft-only cap 0.64; one hard-source cap 0.84; inaccessible cap 0.64. Final support = 0.6225. This is a heuristic log-odds support index, not a calibrated probability.

```json
{
  "model": "log-odds-v1",
  "prior_log_odds": -2.0,
  "families": [
    {
      "family": "https://github.com/akshaydamle",
      "source_url": "https://api.github.com/users/akshaydamle",
      "mechanism": "context",
      "weight": 2.5,
      "hop": 0,
      "hop_decay": 1.0,
      "parent_support": 1.0,
      "contribution": 2.5
    }
  ],
  "independent_sources": 1,
  "hard_sources": 0,
  "log_odds": 0.5,
  "sigmoid_support": 0.6224593312018546,
  "caps": [
    "no hard source <= 0.64"
  ],
  "final_support": 0.6225
}
```

### Edge 6: seed (hop 0)

subject:self-akshay-damle → https://linkedin.com/in/akshay-damle-858263252

Source: https://api.groq.com/openai/v1/chat/completions#request-sha256=37ace8364686796b8bd2f969713fa180bed8e48383dc4c0b92aed3d384a78268
Retrieved: 2026-11-14T08:07:16.632338+00:00; response SHA-256: 2533db4267e42ca299380f459b595946f6e7b0925c3880e38186c64f3c415679.

> akshay damle

Search proposal for '"Akshay Damle" "Thane"'; destination must be checked. Groq browser search executed query: "Akshay Damle" Thane doctor (query rewritten by provider; cannot establish exact-string rarity)

Target: unknown, possible, support 0.6400.

log_odds = -2.0000 + [1.1000 + 1.8675] = 0.9675; sigmoid(log_odds) = 0.7246; 2 distinct sources, 1 hard sources. Contribution = fixed log-LR weight × 0.93^(hop-1) × parent support. Soft-only cap 0.64; one hard-source cap 0.84; inaccessible cap 0.64. Final support = 0.6400. This is a heuristic log-odds support index, not a calibrated probability.

```json
{
  "model": "log-odds-v1",
  "prior_log_odds": -2.0,
  "families": [
    {
      "family": "https://linkedin.com/in/akshay-damle-858263252",
      "source_url": "https://api.groq.com/openai/v1/chat/completions#request-sha256=37ace8364686796b8bd2f969713fa180bed8e48383dc4c0b92aed3d384a78268",
      "mechanism": "seed",
      "weight": 1.1,
      "hop": 0,
      "hop_decay": 1.0,
      "parent_support": 1.0,
      "contribution": 1.1
    },
    {
      "family": "https://github.com/akshaydamle",
      "source_url": "https://api.github.com/users/akshaydamle/social_accounts",
      "mechanism": "crosslink",
      "weight": 3.0,
      "hop": 1,
      "hop_decay": 1.0,
      "parent_support": 0.6225,
      "contribution": 1.8675000000000002
    }
  ],
  "independent_sources": 2,
  "hard_sources": 1,
  "log_odds": 0.9675000000000002,
  "sigmoid_support": 0.7246209144181192,
  "caps": [
    "inaccessible <= 0.64",
    "one hard source <= 0.84"
  ],
  "final_support": 0.64
}
```

### Edge 7: seed (hop 0)

subject:self-akshay-damle → https://linkedin.com/in/akshay-damle-858263252

Source: https://api.groq.com/openai/v1/chat/completions#request-sha256=3c39fb546ad5cc79ff20ea5126aaf5bb570e3a13edfe370ef1955a154549e3a8
Retrieved: 2026-11-14T08:07:33.414593+00:00; response SHA-256: 9f65d16631e2e57050930a4908ce20025c1ef4b3181dc13b942df5c5e32ab95b.

> Akshay Damle

Search proposal for '"Akshay Damle" "NMIMS"'; destination must be checked. Groq browser search executed query: "Damle" NMIMS professor (query rewritten by provider; cannot establish exact-string rarity)

Target: unknown, possible, support 0.6400.

log_odds = -2.0000 + [1.1000 + 1.8675] = 0.9675; sigmoid(log_odds) = 0.7246; 2 distinct sources, 1 hard sources. Contribution = fixed log-LR weight × 0.93^(hop-1) × parent support. Soft-only cap 0.64; one hard-source cap 0.84; inaccessible cap 0.64. Final support = 0.6400. This is a heuristic log-odds support index, not a calibrated probability.

```json
{
  "model": "log-odds-v1",
  "prior_log_odds": -2.0,
  "families": [
    {
      "family": "https://linkedin.com/in/akshay-damle-858263252",
      "source_url": "https://api.groq.com/openai/v1/chat/completions#request-sha256=37ace8364686796b8bd2f969713fa180bed8e48383dc4c0b92aed3d384a78268",
      "mechanism": "seed",
      "weight": 1.1,
      "hop": 0,
      "hop_decay": 1.0,
      "parent_support": 1.0,
      "contribution": 1.1
    },
    {
      "family": "https://github.com/akshaydamle",
      "source_url": "https://api.github.com/users/akshaydamle/social_accounts",
      "mechanism": "crosslink",
      "weight": 3.0,
      "hop": 1,
      "hop_decay": 1.0,
      "parent_support": 0.6225,
      "contribution": 1.8675000000000002
    }
  ],
  "independent_sources": 2,
  "hard_sources": 1,
  "log_odds": 0.9675000000000002,
  "sigmoid_support": 0.7246209144181192,
  "caps": [
    "inaccessible <= 0.64",
    "one hard source <= 0.84"
  ],
  "final_support": 0.64
}
```

### Edge 8: seed (hop 0)

subject:self-akshay-damle → https://linkedin.com/in/akshay-damle-858263252

Source: https://api.groq.com/openai/v1/chat/completions#request-sha256=bc63f8510613b45e69e9de13b9518a623874fa9fcc8b48de56655bc34c46d7d9
Retrieved: 2026-11-14T08:07:47.282094+00:00; response SHA-256: 1c01937568133bde67a4c2bfe9f8654f19c15d2e7fec6158b1182a24cb7233f6.

> Akshay Damle

Search proposal for '"Akshay Damle" "Anix AI"'; destination must be checked. Groq browser search executed query: Anix AI company (query rewritten by provider; cannot establish exact-string rarity)

Target: unknown, possible, support 0.6400.

log_odds = -2.0000 + [1.1000 + 1.8675] = 0.9675; sigmoid(log_odds) = 0.7246; 2 distinct sources, 1 hard sources. Contribution = fixed log-LR weight × 0.93^(hop-1) × parent support. Soft-only cap 0.64; one hard-source cap 0.84; inaccessible cap 0.64. Final support = 0.6400. This is a heuristic log-odds support index, not a calibrated probability.

```json
{
  "model": "log-odds-v1",
  "prior_log_odds": -2.0,
  "families": [
    {
      "family": "https://linkedin.com/in/akshay-damle-858263252",
      "source_url": "https://api.groq.com/openai/v1/chat/completions#request-sha256=37ace8364686796b8bd2f969713fa180bed8e48383dc4c0b92aed3d384a78268",
      "mechanism": "seed",
      "weight": 1.1,
      "hop": 0,
      "hop_decay": 1.0,
      "parent_support": 1.0,
      "contribution": 1.1
    },
    {
      "family": "https://github.com/akshaydamle",
      "source_url": "https://api.github.com/users/akshaydamle/social_accounts",
      "mechanism": "crosslink",
      "weight": 3.0,
      "hop": 1,
      "hop_decay": 1.0,
      "parent_support": 0.6225,
      "contribution": 1.8675000000000002
    }
  ],
  "independent_sources": 2,
  "hard_sources": 1,
  "log_odds": 0.9675000000000002,
  "sigmoid_support": 0.7246209144181192,
  "caps": [
    "inaccessible <= 0.64",
    "one hard source <= 0.84"
  ],
  "final_support": 0.64
}
```

### Edge 9: crosslink (hop 1)

https://github.com/akshaydamle → https://linkedin.com/in/akshay-damle-858263252

Source: https://api.github.com/users/akshaydamle/social_accounts
Retrieved: 2026-11-14T08:08:20.728237+00:00; response SHA-256: a5d5a597450c271b8fbb610404d209cf4030527cb72fd480b9ebe160b2f0c5a9.

> {"provider": "linkedin", "url": "https://www.linkedin.com/in/akshay-damle-858263252/"}

Explicit profile ownership link

Target: unknown, possible, support 0.6400.

log_odds = -2.0000 + [1.1000 + 1.8675] = 0.9675; sigmoid(log_odds) = 0.7246; 2 distinct sources, 1 hard sources. Contribution = fixed log-LR weight × 0.93^(hop-1) × parent support. Soft-only cap 0.64; one hard-source cap 0.84; inaccessible cap 0.64. Final support = 0.6400. This is a heuristic log-odds support index, not a calibrated probability.

```json
{
  "model": "log-odds-v1",
  "prior_log_odds": -2.0,
  "families": [
    {
      "family": "https://linkedin.com/in/akshay-damle-858263252",
      "source_url": "https://api.groq.com/openai/v1/chat/completions#request-sha256=37ace8364686796b8bd2f969713fa180bed8e48383dc4c0b92aed3d384a78268",
      "mechanism": "seed",
      "weight": 1.1,
      "hop": 0,
      "hop_decay": 1.0,
      "parent_support": 1.0,
      "contribution": 1.1
    },
    {
      "family": "https://github.com/akshaydamle",
      "source_url": "https://api.github.com/users/akshaydamle/social_accounts",
      "mechanism": "crosslink",
      "weight": 3.0,
      "hop": 1,
      "hop_decay": 1.0,
      "parent_support": 0.6225,
      "contribution": 1.8675000000000002
    }
  ],
  "independent_sources": 2,
  "hard_sources": 1,
  "log_odds": 0.9675000000000002,
  "sigmoid_support": 0.7246209144181192,
  "caps": [
    "inaccessible <= 0.64",
    "one hard source <= 0.84"
  ],
  "final_support": 0.64
}
```

### Edge 10: seed (hop 1)

https://github.com/akshaydamle → https://linkedin.com/in/akshay-damle-858263252

Source: https://api.groq.com/openai/v1/chat/completions#request-sha256=6623e0b72e6ecdbcc53075538c74ad8e5bdff6e4bbcabe55efb8755dce1e657e
Retrieved: 2026-11-14T08:08:32.700329+00:00; response SHA-256: 7ad856a1c7ab0a8cd18a6cf66fb1e6e61a576453a003cfbcd863e48fb31538f8.

> Akshay Damle

Search proposal for '"akshaydamle04@gmail.com"'; destination must be checked. Groq browser search executed query: "akshaydamle04@gmail.com"

Target: unknown, possible, support 0.6400.

log_odds = -2.0000 + [1.1000 + 1.8675] = 0.9675; sigmoid(log_odds) = 0.7246; 2 distinct sources, 1 hard sources. Contribution = fixed log-LR weight × 0.93^(hop-1) × parent support. Soft-only cap 0.64; one hard-source cap 0.84; inaccessible cap 0.64. Final support = 0.6400. This is a heuristic log-odds support index, not a calibrated probability.

```json
{
  "model": "log-odds-v1",
  "prior_log_odds": -2.0,
  "families": [
    {
      "family": "https://linkedin.com/in/akshay-damle-858263252",
      "source_url": "https://api.groq.com/openai/v1/chat/completions#request-sha256=37ace8364686796b8bd2f969713fa180bed8e48383dc4c0b92aed3d384a78268",
      "mechanism": "seed",
      "weight": 1.1,
      "hop": 0,
      "hop_decay": 1.0,
      "parent_support": 1.0,
      "contribution": 1.1
    },
    {
      "family": "https://github.com/akshaydamle",
      "source_url": "https://api.github.com/users/akshaydamle/social_accounts",
      "mechanism": "crosslink",
      "weight": 3.0,
      "hop": 1,
      "hop_decay": 1.0,
      "parent_support": 0.6225,
      "contribution": 1.8675000000000002
    }
  ],
  "independent_sources": 2,
  "hard_sources": 1,
  "log_odds": 0.9675000000000002,
  "sigmoid_support": 0.7246209144181192,
  "caps": [
    "inaccessible <= 0.64",
    "one hard source <= 0.84"
  ],
  "final_support": 0.64
}
```

### Edge 11: crosslink (hop 1)

https://github.com/codezxswin → https://linkedin.com/in/akshay-damle-858263252

Source: https://api.github.com/users/codezxswin/social_accounts
Retrieved: 2026-11-14T08:08:38.125598+00:00; response SHA-256: a5d5a597450c271b8fbb610404d209cf4030527cb72fd480b9ebe160b2f0c5a9.

> {"provider": "linkedin", "url": "https://www.linkedin.com/in/akshay-damle-858263252/"}

Explicit profile ownership link

Target: unknown, possible, support 0.6400.

log_odds = -2.0000 + [1.1000 + 1.8675] = 0.9675; sigmoid(log_odds) = 0.7246; 2 distinct sources, 1 hard sources. Contribution = fixed log-LR weight × 0.93^(hop-1) × parent support. Soft-only cap 0.64; one hard-source cap 0.84; inaccessible cap 0.64. Final support = 0.6400. This is a heuristic log-odds support index, not a calibrated probability.

```json
{
  "model": "log-odds-v1",
  "prior_log_odds": -2.0,
  "families": [
    {
      "family": "https://linkedin.com/in/akshay-damle-858263252",
      "source_url": "https://api.groq.com/openai/v1/chat/completions#request-sha256=37ace8364686796b8bd2f969713fa180bed8e48383dc4c0b92aed3d384a78268",
      "mechanism": "seed",
      "weight": 1.1,
      "hop": 0,
      "hop_decay": 1.0,
      "parent_support": 1.0,
      "contribution": 1.1
    },
    {
      "family": "https://github.com/akshaydamle",
      "source_url": "https://api.github.com/users/akshaydamle/social_accounts",
      "mechanism": "crosslink",
      "weight": 3.0,
      "hop": 1,
      "hop_decay": 1.0,
      "parent_support": 0.6225,
      "contribution": 1.8675000000000002
    }
  ],
  "independent_sources": 2,
  "hard_sources": 1,
  "log_odds": 0.9675000000000002,
  "sigmoid_support": 0.7246209144181192,
  "caps": [
    "inaccessible <= 0.64",
    "one hard source <= 0.84"
  ],
  "final_support": 0.64
}
```

### Edge 12: crosslink (hop 1)

https://github.com/codezxswin → https://linkedin.com/in/akshay-damle-858263252

Source: https://api.github.com/repos/codezxswin/codezxswin/readme
Retrieved: 2026-11-14T08:08:39.296548+00:00; response SHA-256: 246c98fd90ba7343c1b7dc5be9facb2f47b7e3dbbf5d147b634efa6b5118df7f.

> https://www.linkedin.com/in/akshay-damle-858263252/

Explicit profile ownership link

Target: unknown, possible, support 0.6400.

log_odds = -2.0000 + [1.1000 + 1.8675] = 0.9675; sigmoid(log_odds) = 0.7246; 2 distinct sources, 1 hard sources. Contribution = fixed log-LR weight × 0.93^(hop-1) × parent support. Soft-only cap 0.64; one hard-source cap 0.84; inaccessible cap 0.64. Final support = 0.6400. This is a heuristic log-odds support index, not a calibrated probability.

```json
{
  "model": "log-odds-v1",
  "prior_log_odds": -2.0,
  "families": [
    {
      "family": "https://linkedin.com/in/akshay-damle-858263252",
      "source_url": "https://api.groq.com/openai/v1/chat/completions#request-sha256=37ace8364686796b8bd2f969713fa180bed8e48383dc4c0b92aed3d384a78268",
      "mechanism": "seed",
      "weight": 1.1,
      "hop": 0,
      "hop_decay": 1.0,
      "parent_support": 1.0,
      "contribution": 1.1
    },
    {
      "family": "https://github.com/akshaydamle",
      "source_url": "https://api.github.com/users/akshaydamle/social_accounts",
      "mechanism": "crosslink",
      "weight": 3.0,
      "hop": 1,
      "hop_decay": 1.0,
      "parent_support": 0.6225,
      "contribution": 1.8675000000000002
    }
  ],
  "independent_sources": 2,
  "hard_sources": 1,
  "log_odds": 0.9675000000000002,
  "sigmoid_support": 0.7246209144181192,
  "caps": [
    "inaccessible <= 0.64",
    "one hard source <= 0.84"
  ],
  "final_support": 0.64
}
```

### Edge 13: seed (hop 1)

https://github.com/codezxswin → https://linkedin.com/in/akshay-damle-858263252

Source: https://api.groq.com/openai/v1/chat/completions#request-sha256=8214e1e6c148c39cd76835863aa628f72405b4d19a0b8b798d2cf19790111e5d
Retrieved: 2026-11-14T08:08:49.526579+00:00; response SHA-256: 1355aad906d739280e3e969c9baa50c2b554a1416d3b48ce23c8eac53adc8b9c.

> Akshay Damle

Search proposal for '"akshaydamle.code@gmail.com"'; destination must be checked. Groq browser search executed query: "akshaydamle.code@gmail.com"

Target: unknown, possible, support 0.6400.

log_odds = -2.0000 + [1.1000 + 1.8675] = 0.9675; sigmoid(log_odds) = 0.7246; 2 distinct sources, 1 hard sources. Contribution = fixed log-LR weight × 0.93^(hop-1) × parent support. Soft-only cap 0.64; one hard-source cap 0.84; inaccessible cap 0.64. Final support = 0.6400. This is a heuristic log-odds support index, not a calibrated probability.

```json
{
  "model": "log-odds-v1",
  "prior_log_odds": -2.0,
  "families": [
    {
      "family": "https://linkedin.com/in/akshay-damle-858263252",
      "source_url": "https://api.groq.com/openai/v1/chat/completions#request-sha256=37ace8364686796b8bd2f969713fa180bed8e48383dc4c0b92aed3d384a78268",
      "mechanism": "seed",
      "weight": 1.1,
      "hop": 0,
      "hop_decay": 1.0,
      "parent_support": 1.0,
      "contribution": 1.1
    },
    {
      "family": "https://github.com/akshaydamle",
      "source_url": "https://api.github.com/users/akshaydamle/social_accounts",
      "mechanism": "crosslink",
      "weight": 3.0,
      "hop": 1,
      "hop_decay": 1.0,
      "parent_support": 0.6225,
      "contribution": 1.8675000000000002
    }
  ],
  "independent_sources": 2,
  "hard_sources": 1,
  "log_odds": 0.9675000000000002,
  "sigmoid_support": 0.7246209144181192,
  "caps": [
    "inaccessible <= 0.64",
    "one hard source <= 0.84"
  ],
  "final_support": 0.64
}
```

### Edge 14: seed (hop 0)

subject:self-akshay-damle → https://linkedin.com/in/akshay-damle-74a7a027

Source: https://api.groq.com/openai/v1/chat/completions#request-sha256=37ace8364686796b8bd2f969713fa180bed8e48383dc4c0b92aed3d384a78268
Retrieved: 2026-11-14T08:07:16.632338+00:00; response SHA-256: 2533db4267e42ca299380f459b595946f6e7b0925c3880e38186c64f3c415679.

> Akshay Damle

Search proposal for '"Akshay Damle" "Thane"'; destination must be checked. Groq browser search executed query: "Akshay Damle" Thane doctor (query rewritten by provider; cannot establish exact-string rarity)

Target: unknown, possible, support 0.2891.

log_odds = -2.0000 + [1.1000] = -0.9000; sigmoid(log_odds) = 0.2891; 1 distinct sources, 0 hard sources. Contribution = fixed log-LR weight × 0.93^(hop-1) × parent support. Soft-only cap 0.64; one hard-source cap 0.84; inaccessible cap 0.64. Final support = 0.2891. This is a heuristic log-odds support index, not a calibrated probability.

```json
{
  "model": "log-odds-v1",
  "prior_log_odds": -2.0,
  "families": [
    {
      "family": "https://linkedin.com/in/akshay-damle-74a7a027",
      "source_url": "https://api.groq.com/openai/v1/chat/completions#request-sha256=37ace8364686796b8bd2f969713fa180bed8e48383dc4c0b92aed3d384a78268",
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

### Edge 15: seed (hop 0)

subject:self-akshay-damle → https://linkedin.com/in/akshay-damle-74a7a027

Source: https://api.groq.com/openai/v1/chat/completions#request-sha256=3c39fb546ad5cc79ff20ea5126aaf5bb570e3a13edfe370ef1955a154549e3a8
Retrieved: 2026-11-14T08:07:33.414593+00:00; response SHA-256: 9f65d16631e2e57050930a4908ce20025c1ef4b3181dc13b942df5c5e32ab95b.

> akshay damle

Search proposal for '"Akshay Damle" "NMIMS"'; destination must be checked. Groq browser search executed query: "Damle" NMIMS professor (query rewritten by provider; cannot establish exact-string rarity)

Target: unknown, possible, support 0.2891.

log_odds = -2.0000 + [1.1000] = -0.9000; sigmoid(log_odds) = 0.2891; 1 distinct sources, 0 hard sources. Contribution = fixed log-LR weight × 0.93^(hop-1) × parent support. Soft-only cap 0.64; one hard-source cap 0.84; inaccessible cap 0.64. Final support = 0.2891. This is a heuristic log-odds support index, not a calibrated probability.

```json
{
  "model": "log-odds-v1",
  "prior_log_odds": -2.0,
  "families": [
    {
      "family": "https://linkedin.com/in/akshay-damle-74a7a027",
      "source_url": "https://api.groq.com/openai/v1/chat/completions#request-sha256=37ace8364686796b8bd2f969713fa180bed8e48383dc4c0b92aed3d384a78268",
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

### Edge 16: seed (hop 0)

subject:self-akshay-damle → https://hospitalsurf.com/doctor/dr-akshay-damle

Source: https://api.groq.com/openai/v1/chat/completions#request-sha256=37ace8364686796b8bd2f969713fa180bed8e48383dc4c0b92aed3d384a78268
Retrieved: 2026-11-14T08:07:16.632338+00:00; response SHA-256: 2533db4267e42ca299380f459b595946f6e7b0925c3880e38186c64f3c415679.

> Dr. Akshay Damle - Hospital Surf

Search proposal for '"Akshay Damle" "Thane"'; destination must be checked. Groq browser search executed query: "Akshay Damle" Thane doctor (query rewritten by provider; cannot establish exact-string rarity)

Target: unknown, possible, support 0.2891.

log_odds = -2.0000 + [1.1000] = -0.9000; sigmoid(log_odds) = 0.2891; 1 distinct sources, 0 hard sources. Contribution = fixed log-LR weight × 0.93^(hop-1) × parent support. Soft-only cap 0.64; one hard-source cap 0.84; inaccessible cap 0.64. Final support = 0.2891. This is a heuristic log-odds support index, not a calibrated probability.

```json
{
  "model": "log-odds-v1",
  "prior_log_odds": -2.0,
  "families": [
    {
      "family": "https://hospitalsurf.com",
      "source_url": "https://api.groq.com/openai/v1/chat/completions#request-sha256=37ace8364686796b8bd2f969713fa180bed8e48383dc4c0b92aed3d384a78268",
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

### Edge 17: seed (hop 0)

subject:self-akshay-damle → https://aeroleads.com/in/akshay-damle-74a7a027

Source: https://api.groq.com/openai/v1/chat/completions#request-sha256=37ace8364686796b8bd2f969713fa180bed8e48383dc4c0b92aed3d384a78268
Retrieved: 2026-11-14T08:07:16.632338+00:00; response SHA-256: 2533db4267e42ca299380f459b595946f6e7b0925c3880e38186c64f3c415679.

> Akshay Damle Email & Phone Number @ Ghar cha Dabba

Search proposal for '"Akshay Damle" "Thane"'; destination must be checked. Groq browser search executed query: "Akshay Damle" Thane doctor (query rewritten by provider; cannot establish exact-string rarity)

Target: unknown, possible, support 0.2891.

log_odds = -2.0000 + [1.1000] = -0.9000; sigmoid(log_odds) = 0.2891; 1 distinct sources, 0 hard sources. Contribution = fixed log-LR weight × 0.93^(hop-1) × parent support. Soft-only cap 0.64; one hard-source cap 0.84; inaccessible cap 0.64. Final support = 0.2891. This is a heuristic log-odds support index, not a calibrated probability.

```json
{
  "model": "log-odds-v1",
  "prior_log_odds": -2.0,
  "families": [
    {
      "family": "https://aeroleads.com",
      "source_url": "https://api.groq.com/openai/v1/chat/completions#request-sha256=37ace8364686796b8bd2f969713fa180bed8e48383dc4c0b92aed3d384a78268",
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

### Edge 18: handle (hop 1)

https://linkedin.com/in/akshay-damle-858263252 → https://github.com/akshay-damle-858263252

Source: https://api.github.com/users/akshay-damle-858263252
Retrieved: 2026-11-14T08:07:59.064616+00:00; response SHA-256: 3a32eab6ffbfd1cf2684b1a409bf40db46e46c5eaff44de656e499df05d92730.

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
      "family": "https://github.com/akshay-damle-858263252",
      "source_url": "https://api.github.com/users/akshay-damle-858263252",
      "mechanism": "handle",
      "weight": 2.0,
      "hop": 1,
      "hop_decay": 1.0,
      "parent_support": 0.64,
      "contribution": 1.28
    }
  ],
  "independent_sources": 1,
  "hard_sources": 0,
  "log_odds": -0.72,
  "sigmoid_support": 0.32739298293223956,
  "caps": [
    "authoritative absence: 0"
  ],
  "final_support": 0.0
}
```

### Edge 19: handle (hop 1)

https://linkedin.com/in/akshay-damle-858263252 → https://gitlab.com/akshay-damle-858263252

Source: https://gitlab.com/api/v4/users?username=akshay-damle-858263252
Retrieved: 2026-11-14T08:07:59.239611+00:00; response SHA-256: 4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945.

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
      "source_url": "https://gitlab.com/api/v4/users?username=akshay-damle-858263252",
      "mechanism": "handle",
      "weight": 2.0,
      "hop": 1,
      "hop_decay": 1.0,
      "parent_support": 0.64,
      "contribution": 1.28
    }
  ],
  "independent_sources": 1,
  "hard_sources": 0,
  "log_odds": -0.72,
  "sigmoid_support": 0.32739298293223956,
  "caps": [
    "authoritative absence: 0"
  ],
  "final_support": 0.0
}
```

### Edge 20: handle (hop 1)

https://linkedin.com/in/akshay-damle-858263252 → https://keybase.io/akshay-damle-858263252

Source: https://linkedin.com/in/akshay-damle-858263252
Retrieved: 2026-11-14T08:07:47.506054+00:00; response SHA-256: e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855.

> akshay-damle-858263252

Exact-handle reuse; rarity is bounded to <=3 search hits and <=1 successful alternative probe, not a global rarity claim. Independent contextual corroboration is still needed; target existence receipt 440336045ef3eafdb7d304c7deadd4e20c674bb06e2f371c19acf779044bd466; the source handle is read from the discovered URL and an inaccessible source cannot establish ownership

Target: unknown, possible, support 0.3274.

log_odds = -2.0000 + [1.2800] = -0.7200; sigmoid(log_odds) = 0.3274; 1 distinct sources, 0 hard sources. Contribution = fixed log-LR weight × 0.93^(hop-1) × parent support. Soft-only cap 0.64; one hard-source cap 0.84; inaccessible cap 0.64. Final support = 0.3274. This is a heuristic log-odds support index, not a calibrated probability.

```json
{
  "model": "log-odds-v1",
  "prior_log_odds": -2.0,
  "families": [
    {
      "family": "https://linkedin.com/in/akshay-damle-858263252",
      "source_url": "https://linkedin.com/in/akshay-damle-858263252",
      "mechanism": "handle",
      "weight": 2.0,
      "hop": 1,
      "hop_decay": 1.0,
      "parent_support": 0.64,
      "contribution": 1.28
    }
  ],
  "independent_sources": 1,
  "hard_sources": 0,
  "log_odds": -0.72,
  "sigmoid_support": 0.32739298293223956,
  "caps": [
    "inaccessible <= 0.64",
    "no hard source <= 0.64"
  ],
  "final_support": 0.3274
}
```

### Edge 21: handle (hop 1)

https://linkedin.com/in/akshay-damle-858263252 → https://x.com/akshay-damle-858263252

Source: https://linkedin.com/in/akshay-damle-858263252
Retrieved: 2026-11-14T08:07:47.506054+00:00; response SHA-256: e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855.

> akshay-damle-858263252

Exact-handle reuse; rarity is bounded to <=3 search hits and <=1 successful alternative probe, not a global rarity claim. Independent contextual corroboration is still needed; target existence receipt e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855; the source handle is read from the discovered URL and an inaccessible source cannot establish ownership

Target: unknown, possible, support 0.3274.

log_odds = -2.0000 + [1.2800] = -0.7200; sigmoid(log_odds) = 0.3274; 1 distinct sources, 0 hard sources. Contribution = fixed log-LR weight × 0.93^(hop-1) × parent support. Soft-only cap 0.64; one hard-source cap 0.84; inaccessible cap 0.64. Final support = 0.3274. This is a heuristic log-odds support index, not a calibrated probability.

```json
{
  "model": "log-odds-v1",
  "prior_log_odds": -2.0,
  "families": [
    {
      "family": "https://linkedin.com/in/akshay-damle-858263252",
      "source_url": "https://linkedin.com/in/akshay-damle-858263252",
      "mechanism": "handle",
      "weight": 2.0,
      "hop": 1,
      "hop_decay": 1.0,
      "parent_support": 0.64,
      "contribution": 1.28
    }
  ],
  "independent_sources": 1,
  "hard_sources": 0,
  "log_odds": -0.72,
  "sigmoid_support": 0.32739298293223956,
  "caps": [
    "inaccessible <= 0.64",
    "no hard source <= 0.64"
  ],
  "final_support": 0.3274
}
```

### Edge 22: handle (hop 1)

https://linkedin.com/in/akshay-damle-74a7a027 → https://github.com/akshay-damle-74a7a027

Source: https://api.github.com/users/akshay-damle-74a7a027
Retrieved: 2026-11-14T08:08:07.387364+00:00; response SHA-256: 3a32eab6ffbfd1cf2684b1a409bf40db46e46c5eaff44de656e499df05d92730.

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
      "family": "https://github.com/akshay-damle-74a7a027",
      "source_url": "https://api.github.com/users/akshay-damle-74a7a027",
      "mechanism": "handle",
      "weight": 2.0,
      "hop": 1,
      "hop_decay": 1.0,
      "parent_support": 0.2891,
      "contribution": 0.5782
    }
  ],
  "independent_sources": 1,
  "hard_sources": 0,
  "log_odds": -1.4218,
  "sigmoid_support": 0.1943795554603295,
  "caps": [
    "authoritative absence: 0"
  ],
  "final_support": 0.0
}
```

### Edge 23: handle (hop 1)

https://linkedin.com/in/akshay-damle-74a7a027 → https://gitlab.com/akshay-damle-74a7a027

Source: https://gitlab.com/api/v4/users?username=akshay-damle-74a7a027
Retrieved: 2026-11-14T08:08:07.482134+00:00; response SHA-256: 4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945.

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
      "source_url": "https://gitlab.com/api/v4/users?username=akshay-damle-74a7a027",
      "mechanism": "handle",
      "weight": 2.0,
      "hop": 1,
      "hop_decay": 1.0,
      "parent_support": 0.2891,
      "contribution": 0.5782
    }
  ],
  "independent_sources": 1,
  "hard_sources": 0,
  "log_odds": -1.4218,
  "sigmoid_support": 0.1943795554603295,
  "caps": [
    "authoritative absence: 0"
  ],
  "final_support": 0.0
}
```

### Edge 24: handle (hop 1)

https://linkedin.com/in/akshay-damle-74a7a027 → https://keybase.io/akshay-damle-74a7a027

Source: https://linkedin.com/in/akshay-damle-74a7a027
Retrieved: 2026-11-14T08:07:59.724305+00:00; response SHA-256: e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855.

> akshay-damle-74a7a027

Exact-handle reuse; rarity is bounded to <=3 search hits and <=1 successful alternative probe, not a global rarity claim. Independent contextual corroboration is still needed; target existence receipt 440336045ef3eafdb7d304c7deadd4e20c674bb06e2f371c19acf779044bd466; the source handle is read from the discovered URL and an inaccessible source cannot establish ownership

Target: unknown, possible, support 0.1944.

log_odds = -2.0000 + [0.5782] = -1.4218; sigmoid(log_odds) = 0.1944; 1 distinct sources, 0 hard sources. Contribution = fixed log-LR weight × 0.93^(hop-1) × parent support. Soft-only cap 0.64; one hard-source cap 0.84; inaccessible cap 0.64. Final support = 0.1944. This is a heuristic log-odds support index, not a calibrated probability.

```json
{
  "model": "log-odds-v1",
  "prior_log_odds": -2.0,
  "families": [
    {
      "family": "https://linkedin.com/in/akshay-damle-74a7a027",
      "source_url": "https://linkedin.com/in/akshay-damle-74a7a027",
      "mechanism": "handle",
      "weight": 2.0,
      "hop": 1,
      "hop_decay": 1.0,
      "parent_support": 0.2891,
      "contribution": 0.5782
    }
  ],
  "independent_sources": 1,
  "hard_sources": 0,
  "log_odds": -1.4218,
  "sigmoid_support": 0.1943795554603295,
  "caps": [
    "inaccessible <= 0.64",
    "no hard source <= 0.64"
  ],
  "final_support": 0.1944
}
```

### Edge 25: handle (hop 1)

https://linkedin.com/in/akshay-damle-74a7a027 → https://x.com/akshay-damle-74a7a027

Source: https://linkedin.com/in/akshay-damle-74a7a027
Retrieved: 2026-11-14T08:07:59.724305+00:00; response SHA-256: e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855.

> akshay-damle-74a7a027

Exact-handle reuse; rarity is bounded to <=3 search hits and <=1 successful alternative probe, not a global rarity claim. Independent contextual corroboration is still needed; target existence receipt e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855; the source handle is read from the discovered URL and an inaccessible source cannot establish ownership

Target: unknown, possible, support 0.1944.

log_odds = -2.0000 + [0.5782] = -1.4218; sigmoid(log_odds) = 0.1944; 1 distinct sources, 0 hard sources. Contribution = fixed log-LR weight × 0.93^(hop-1) × parent support. Soft-only cap 0.64; one hard-source cap 0.84; inaccessible cap 0.64. Final support = 0.1944. This is a heuristic log-odds support index, not a calibrated probability.

```json
{
  "model": "log-odds-v1",
  "prior_log_odds": -2.0,
  "families": [
    {
      "family": "https://linkedin.com/in/akshay-damle-74a7a027",
      "source_url": "https://linkedin.com/in/akshay-damle-74a7a027",
      "mechanism": "handle",
      "weight": 2.0,
      "hop": 1,
      "hop_decay": 1.0,
      "parent_support": 0.2891,
      "contribution": 0.5782
    }
  ],
  "independent_sources": 1,
  "hard_sources": 0,
  "log_odds": -1.4218,
  "sigmoid_support": 0.1943795554603295,
  "caps": [
    "inaccessible <= 0.64",
    "no hard source <= 0.64"
  ],
  "final_support": 0.1944
}
```

### Edge 26: handle (hop 1)

https://github.com/akshaydamle → https://gitlab.com/akshaydamle

Source: https://gitlab.com/api/v4/users?username=akshaydamle
Retrieved: 2026-11-14T08:08:26.571478+00:00; response SHA-256: 4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945.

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
      "source_url": "https://gitlab.com/api/v4/users?username=akshaydamle",
      "mechanism": "handle",
      "weight": 2.0,
      "hop": 1,
      "hop_decay": 1.0,
      "parent_support": 0.6225,
      "contribution": 1.245
    }
  ],
  "independent_sources": 1,
  "hard_sources": 0,
  "log_odds": -0.7549999999999999,
  "sigmoid_support": 0.31973280330135156,
  "caps": [
    "authoritative absence: 0"
  ],
  "final_support": 0.0
}
```

### Edge 27: handle (hop 1)

https://github.com/akshaydamle → https://keybase.io/akshaydamle

Source: https://keybase.io/_/api/1.0/user/lookup.json?usernames=akshaydamle&fields=basics%2Cprofile%2Cpublic_keys%2Cproofs_summary
Retrieved: 2026-11-14T08:08:26.857395+00:00; response SHA-256: 82f02ac208f638b5acf85fd538d113fa413f9b4fd9b5d78b850a1e8848a26989.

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
      "family": "https://keybase.io/akshaydamle",
      "source_url": "https://keybase.io/_/api/1.0/user/lookup.json?usernames=akshaydamle&fields=basics%2Cprofile%2Cpublic_keys%2Cproofs_summary",
      "mechanism": "handle",
      "weight": 2.0,
      "hop": 1,
      "hop_decay": 1.0,
      "parent_support": 0.6225,
      "contribution": 1.245
    }
  ],
  "independent_sources": 1,
  "hard_sources": 0,
  "log_odds": -0.7549999999999999,
  "sigmoid_support": 0.31973280330135156,
  "caps": [
    "authoritative absence: 0"
  ],
  "final_support": 0.0
}
```

### Edge 28: handle (hop 1)

https://github.com/akshaydamle → https://x.com/akshaydamle

Source: https://api.github.com/users/akshaydamle
Retrieved: 2026-11-14T08:08:19.664612+00:00; response SHA-256: 964636db7f659f602107945e40a63a9f37e6e83eb0dea09ad92586c40880b438.

> akshaydamle

Exact-handle reuse; rarity is bounded to <=3 search hits and <=1 successful alternative probe, not a global rarity claim. Independent contextual corroboration is still needed; target existence receipt e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855; the source handle is read from the discovered URL and an inaccessible source cannot establish ownership

Target: unknown, possible, support 0.3197.

log_odds = -2.0000 + [1.2450] = -0.7550; sigmoid(log_odds) = 0.3197; 1 distinct sources, 0 hard sources. Contribution = fixed log-LR weight × 0.93^(hop-1) × parent support. Soft-only cap 0.64; one hard-source cap 0.84; inaccessible cap 0.64. Final support = 0.3197. This is a heuristic log-odds support index, not a calibrated probability.

```json
{
  "model": "log-odds-v1",
  "prior_log_odds": -2.0,
  "families": [
    {
      "family": "https://github.com/akshaydamle",
      "source_url": "https://api.github.com/users/akshaydamle",
      "mechanism": "handle",
      "weight": 2.0,
      "hop": 1,
      "hop_decay": 1.0,
      "parent_support": 0.6225,
      "contribution": 1.245
    }
  ],
  "independent_sources": 1,
  "hard_sources": 0,
  "log_odds": -0.7549999999999999,
  "sigmoid_support": 0.31973280330135156,
  "caps": [
    "inaccessible <= 0.64",
    "no hard source <= 0.64"
  ],
  "final_support": 0.3197
}
```

### Edge 29: seed (hop 1)

https://github.com/akshaydamle → https://linkedin.com/in/akshaydamle

Source: https://api.groq.com/openai/v1/chat/completions#request-sha256=6623e0b72e6ecdbcc53075538c74ad8e5bdff6e4bbcabe55efb8755dce1e657e
Retrieved: 2026-11-14T08:08:32.700329+00:00; response SHA-256: 7ad856a1c7ab0a8cd18a6cf66fb1e6e61a576453a003cfbcd863e48fb31538f8.

> Akshay Damle

Search proposal for '"akshaydamle04@gmail.com"'; destination must be checked. Groq browser search executed query: "akshaydamle04@gmail.com"

Target: unknown, possible, support 0.2116.

log_odds = -2.0000 + [0.6848] = -1.3152; sigmoid(log_odds) = 0.2116; 1 distinct sources, 0 hard sources. Contribution = fixed log-LR weight × 0.93^(hop-1) × parent support. Soft-only cap 0.64; one hard-source cap 0.84; inaccessible cap 0.64. Final support = 0.2116. This is a heuristic log-odds support index, not a calibrated probability.

```json
{
  "model": "log-odds-v1",
  "prior_log_odds": -2.0,
  "families": [
    {
      "family": "https://linkedin.com/in/akshaydamle",
      "source_url": "https://api.groq.com/openai/v1/chat/completions#request-sha256=6623e0b72e6ecdbcc53075538c74ad8e5bdff6e4bbcabe55efb8755dce1e657e",
      "mechanism": "seed",
      "weight": 1.1,
      "hop": 1,
      "hop_decay": 1.0,
      "parent_support": 0.6225,
      "contribution": 0.6847500000000001
    }
  ],
  "independent_sources": 1,
  "hard_sources": 0,
  "log_odds": -1.3152499999999998,
  "sigmoid_support": 0.211609655232612,
  "caps": [
    "inaccessible <= 0.64",
    "no hard source <= 0.64"
  ],
  "final_support": 0.2116
}
```

### Edge 30: seed (hop 1)

https://github.com/akamoha → https://linkedin.com/in/akshaydamle

Source: https://api.groq.com/openai/v1/chat/completions#request-sha256=c8ed811b2699a3cf65616e16d7ccebc4e7183cbfa1ff003d5df98587fa1bc86c
Retrieved: 2026-11-14T08:09:14.577835+00:00; response SHA-256: 787162c0d187a591aa08a71f960d0f44531b7b6da4fb0f5fd64c5e3d7a2030e6.

> Akshay Damle

Search proposal for '"akshaydamle95@gmail.com"'; destination must be checked. Groq browser search executed query: "akshaydamle95@gmail.com"

Target: unknown, possible, support 0.2116.

log_odds = -2.0000 + [0.6848] = -1.3152; sigmoid(log_odds) = 0.2116; 1 distinct sources, 0 hard sources. Contribution = fixed log-LR weight × 0.93^(hop-1) × parent support. Soft-only cap 0.64; one hard-source cap 0.84; inaccessible cap 0.64. Final support = 0.2116. This is a heuristic log-odds support index, not a calibrated probability.

```json
{
  "model": "log-odds-v1",
  "prior_log_odds": -2.0,
  "families": [
    {
      "family": "https://linkedin.com/in/akshaydamle",
      "source_url": "https://api.groq.com/openai/v1/chat/completions#request-sha256=6623e0b72e6ecdbcc53075538c74ad8e5bdff6e4bbcabe55efb8755dce1e657e",
      "mechanism": "seed",
      "weight": 1.1,
      "hop": 1,
      "hop_decay": 1.0,
      "parent_support": 0.6225,
      "contribution": 0.6847500000000001
    }
  ],
  "independent_sources": 1,
  "hard_sources": 0,
  "log_odds": -1.3152499999999998,
  "sigmoid_support": 0.211609655232612,
  "caps": [
    "inaccessible <= 0.64",
    "no hard source <= 0.64"
  ],
  "final_support": 0.2116
}
```

### Edge 31: seed (hop 1)

https://github.com/akshaydamle → https://stackoverflow.com/users/akshay-damle

Source: https://api.groq.com/openai/v1/chat/completions#request-sha256=6623e0b72e6ecdbcc53075538c74ad8e5bdff6e4bbcabe55efb8755dce1e657e
Retrieved: 2026-11-14T08:08:32.700329+00:00; response SHA-256: 7ad856a1c7ab0a8cd18a6cf66fb1e6e61a576453a003cfbcd863e48fb31538f8.

> User Akshay Damle - Stack Overflow

Search proposal for '"akshaydamle04@gmail.com"'; destination must be checked. Groq browser search executed query: "akshaydamle04@gmail.com"

Target: unknown, possible, support 0.2116.

log_odds = -2.0000 + [0.6848] = -1.3152; sigmoid(log_odds) = 0.2116; 1 distinct sources, 0 hard sources. Contribution = fixed log-LR weight × 0.93^(hop-1) × parent support. Soft-only cap 0.64; one hard-source cap 0.84; inaccessible cap 0.64. Final support = 0.2116. This is a heuristic log-odds support index, not a calibrated probability.

```json
{
  "model": "log-odds-v1",
  "prior_log_odds": -2.0,
  "families": [
    {
      "family": "https://stackoverflow.com",
      "source_url": "https://api.groq.com/openai/v1/chat/completions#request-sha256=6623e0b72e6ecdbcc53075538c74ad8e5bdff6e4bbcabe55efb8755dce1e657e",
      "mechanism": "seed",
      "weight": 1.1,
      "hop": 1,
      "hop_decay": 1.0,
      "parent_support": 0.6225,
      "contribution": 0.6847500000000001
    }
  ],
  "independent_sources": 1,
  "hard_sources": 0,
  "log_odds": -1.3152499999999998,
  "sigmoid_support": 0.211609655232612,
  "caps": [
    "inaccessible <= 0.64",
    "no hard source <= 0.64"
  ],
  "final_support": 0.2116
}
```

### Edge 32: seed (hop 1)

https://github.com/akshaydamle → https://medium.com/@akshaydamle.code

Source: https://api.groq.com/openai/v1/chat/completions#request-sha256=6623e0b72e6ecdbcc53075538c74ad8e5bdff6e4bbcabe55efb8755dce1e657e
Retrieved: 2026-11-14T08:08:32.700329+00:00; response SHA-256: 7ad856a1c7ab0a8cd18a6cf66fb1e6e61a576453a003cfbcd863e48fb31538f8.

> Akshay Damle – Medium

Search proposal for '"akshaydamle04@gmail.com"'; destination must be checked. Groq browser search executed query: "akshaydamle04@gmail.com"

Target: unknown, possible, support 0.2116.

log_odds = -2.0000 + [0.6848] = -1.3152; sigmoid(log_odds) = 0.2116; 1 distinct sources, 0 hard sources. Contribution = fixed log-LR weight × 0.93^(hop-1) × parent support. Soft-only cap 0.64; one hard-source cap 0.84; inaccessible cap 0.64. Final support = 0.2116. This is a heuristic log-odds support index, not a calibrated probability.

```json
{
  "model": "log-odds-v1",
  "prior_log_odds": -2.0,
  "families": [
    {
      "family": "https://medium.com",
      "source_url": "https://api.groq.com/openai/v1/chat/completions#request-sha256=6623e0b72e6ecdbcc53075538c74ad8e5bdff6e4bbcabe55efb8755dce1e657e",
      "mechanism": "seed",
      "weight": 1.1,
      "hop": 1,
      "hop_decay": 1.0,
      "parent_support": 0.6225,
      "contribution": 0.6847500000000001
    }
  ],
  "independent_sources": 1,
  "hard_sources": 0,
  "log_odds": -1.3152499999999998,
  "sigmoid_support": 0.211609655232612,
  "caps": [
    "inaccessible <= 0.64",
    "no hard source <= 0.64"
  ],
  "final_support": 0.2116
}
```

### Edge 33: seed (hop 1)

https://github.com/codezxswin → https://medium.com/@akshaydamle.code

Source: https://api.groq.com/openai/v1/chat/completions#request-sha256=8214e1e6c148c39cd76835863aa628f72405b4d19a0b8b798d2cf19790111e5d
Retrieved: 2026-11-14T08:08:49.526579+00:00; response SHA-256: 1355aad906d739280e3e969c9baa50c2b554a1416d3b48ce23c8eac53adc8b9c.

> Akshay Damle – Medium

Search proposal for '"akshaydamle.code@gmail.com"'; destination must be checked. Groq browser search executed query: "akshaydamle.code@gmail.com"

Target: unknown, possible, support 0.2116.

log_odds = -2.0000 + [0.6848] = -1.3152; sigmoid(log_odds) = 0.2116; 1 distinct sources, 0 hard sources. Contribution = fixed log-LR weight × 0.93^(hop-1) × parent support. Soft-only cap 0.64; one hard-source cap 0.84; inaccessible cap 0.64. Final support = 0.2116. This is a heuristic log-odds support index, not a calibrated probability.

```json
{
  "model": "log-odds-v1",
  "prior_log_odds": -2.0,
  "families": [
    {
      "family": "https://medium.com",
      "source_url": "https://api.groq.com/openai/v1/chat/completions#request-sha256=6623e0b72e6ecdbcc53075538c74ad8e5bdff6e4bbcabe55efb8755dce1e657e",
      "mechanism": "seed",
      "weight": 1.1,
      "hop": 1,
      "hop_decay": 1.0,
      "parent_support": 0.6225,
      "contribution": 0.6847500000000001
    }
  ],
  "independent_sources": 1,
  "hard_sources": 0,
  "log_odds": -1.3152499999999998,
  "sigmoid_support": 0.211609655232612,
  "caps": [
    "inaccessible <= 0.64",
    "no hard source <= 0.64"
  ],
  "final_support": 0.2116
}
```

### Edge 34: seed (hop 1)

https://github.com/akshaydamle → https://me.sh/profile/akshay-damle

Source: https://api.groq.com/openai/v1/chat/completions#request-sha256=6623e0b72e6ecdbcc53075538c74ad8e5bdff6e4bbcabe55efb8755dce1e657e
Retrieved: 2026-11-14T08:08:32.700329+00:00; response SHA-256: 7ad856a1c7ab0a8cd18a6cf66fb1e6e61a576453a003cfbcd863e48fb31538f8.

> Akshay Damle - LinkedIn

Search proposal for '"akshaydamle04@gmail.com"'; destination must be checked. Groq browser search executed query: "akshaydamle04@gmail.com"

Target: ok, possible, support 0.2116.

log_odds = -2.0000 + [0.6848] = -1.3152; sigmoid(log_odds) = 0.2116; 1 distinct sources, 0 hard sources. Contribution = fixed log-LR weight × 0.93^(hop-1) × parent support. Soft-only cap 0.64; one hard-source cap 0.84; inaccessible cap 0.64. Final support = 0.2116. This is a heuristic log-odds support index, not a calibrated probability.

```json
{
  "model": "log-odds-v1",
  "prior_log_odds": -2.0,
  "families": [
    {
      "family": "https://me.sh",
      "source_url": "https://api.groq.com/openai/v1/chat/completions#request-sha256=6623e0b72e6ecdbcc53075538c74ad8e5bdff6e4bbcabe55efb8755dce1e657e",
      "mechanism": "seed",
      "weight": 1.1,
      "hop": 1,
      "hop_decay": 1.0,
      "parent_support": 0.6225,
      "contribution": 0.6847500000000001
    }
  ],
  "independent_sources": 1,
  "hard_sources": 0,
  "log_odds": -1.3152499999999998,
  "sigmoid_support": 0.211609655232612,
  "caps": [
    "no hard source <= 0.64"
  ],
  "final_support": 0.2116
}
```

### Edge 35: handle (hop 1)

https://github.com/codezxswin → https://gitlab.com/codezxswin

Source: https://gitlab.com/api/v4/users?username=codezxswin
Retrieved: 2026-11-14T08:08:45.887807+00:00; response SHA-256: 4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945.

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
      "source_url": "https://gitlab.com/api/v4/users?username=codezxswin",
      "mechanism": "handle",
      "weight": 2.0,
      "hop": 1,
      "hop_decay": 1.0,
      "parent_support": 0.2891,
      "contribution": 0.5782
    }
  ],
  "independent_sources": 1,
  "hard_sources": 0,
  "log_odds": -1.4218,
  "sigmoid_support": 0.1943795554603295,
  "caps": [
    "authoritative absence: 0"
  ],
  "final_support": 0.0
}
```

### Edge 36: handle (hop 1)

https://github.com/codezxswin → https://keybase.io/codezxswin

Source: https://keybase.io/_/api/1.0/user/lookup.json?usernames=codezxswin&fields=basics%2Cprofile%2Cpublic_keys%2Cproofs_summary
Retrieved: 2026-11-14T08:08:46.114359+00:00; response SHA-256: 82f02ac208f638b5acf85fd538d113fa413f9b4fd9b5d78b850a1e8848a26989.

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
      "family": "https://keybase.io/codezxswin",
      "source_url": "https://keybase.io/_/api/1.0/user/lookup.json?usernames=codezxswin&fields=basics%2Cprofile%2Cpublic_keys%2Cproofs_summary",
      "mechanism": "handle",
      "weight": 2.0,
      "hop": 1,
      "hop_decay": 1.0,
      "parent_support": 0.2891,
      "contribution": 0.5782
    }
  ],
  "independent_sources": 1,
  "hard_sources": 0,
  "log_odds": -1.4218,
  "sigmoid_support": 0.1943795554603295,
  "caps": [
    "authoritative absence: 0"
  ],
  "final_support": 0.0
}
```

### Edge 37: handle (hop 1)

https://github.com/codezxswin → https://x.com/codezxswin

Source: https://api.github.com/users/codezxswin
Retrieved: 2026-11-14T08:08:37.074510+00:00; response SHA-256: a0e0da7fe7382f69e7255fac07a6cde9cb1bda6458bd2d7875bf05336b40fda1.

> codezxswin

Exact-handle reuse; rarity is bounded to <=3 search hits and <=1 successful alternative probe, not a global rarity claim. Independent contextual corroboration is still needed; target existence receipt e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855; the source handle is read from the discovered URL and an inaccessible source cannot establish ownership

Target: unknown, possible, support 0.1944.

log_odds = -2.0000 + [0.5782] = -1.4218; sigmoid(log_odds) = 0.1944; 1 distinct sources, 0 hard sources. Contribution = fixed log-LR weight × 0.93^(hop-1) × parent support. Soft-only cap 0.64; one hard-source cap 0.84; inaccessible cap 0.64. Final support = 0.1944. This is a heuristic log-odds support index, not a calibrated probability.

```json
{
  "model": "log-odds-v1",
  "prior_log_odds": -2.0,
  "families": [
    {
      "family": "https://github.com/codezxswin",
      "source_url": "https://api.github.com/users/codezxswin",
      "mechanism": "handle",
      "weight": 2.0,
      "hop": 1,
      "hop_decay": 1.0,
      "parent_support": 0.2891,
      "contribution": 0.5782
    }
  ],
  "independent_sources": 1,
  "hard_sources": 0,
  "log_odds": -1.4218,
  "sigmoid_support": 0.1943795554603295,
  "caps": [
    "inaccessible <= 0.64",
    "no hard source <= 0.64"
  ],
  "final_support": 0.1944
}
```

### Edge 38: seed (hop 1)

https://github.com/codezxswin → https://medium.com/@akshaydamle.code/idor-explained-941505123efd

Source: https://api.groq.com/openai/v1/chat/completions#request-sha256=8214e1e6c148c39cd76835863aa628f72405b4d19a0b8b798d2cf19790111e5d
Retrieved: 2026-11-14T08:08:49.526579+00:00; response SHA-256: 1355aad906d739280e3e969c9baa50c2b554a1416d3b48ce23c8eac53adc8b9c.

> Medium

Search proposal for '"akshaydamle.code@gmail.com"'; destination must be checked. Groq browser search executed query: "akshaydamle.code@gmail.com"

Target: unknown, possible, support 0.1568.

log_odds = -2.0000 + [0.3180] = -1.6820; sigmoid(log_odds) = 0.1568; 1 distinct sources, 0 hard sources. Contribution = fixed log-LR weight × 0.93^(hop-1) × parent support. Soft-only cap 0.64; one hard-source cap 0.84; inaccessible cap 0.64. Final support = 0.1568. This is a heuristic log-odds support index, not a calibrated probability.

```json
{
  "model": "log-odds-v1",
  "prior_log_odds": -2.0,
  "families": [
    {
      "family": "https://medium.com",
      "source_url": "https://api.groq.com/openai/v1/chat/completions#request-sha256=8214e1e6c148c39cd76835863aa628f72405b4d19a0b8b798d2cf19790111e5d",
      "mechanism": "seed",
      "weight": 1.1,
      "hop": 1,
      "hop_decay": 1.0,
      "parent_support": 0.2891,
      "contribution": 0.31801000000000007
    }
  ],
  "independent_sources": 1,
  "hard_sources": 0,
  "log_odds": -1.6819899999999999,
  "sigmoid_support": 0.15683213986255978,
  "caps": [
    "inaccessible <= 0.64",
    "no hard source <= 0.64"
  ],
  "final_support": 0.1568
}
```

### Edge 39: seed (hop 1)

https://github.com/codezxswin → https://medium.com/@akshaydamle.code/burp-suite-intruder-89d4deb4db05

Source: https://api.groq.com/openai/v1/chat/completions#request-sha256=8214e1e6c148c39cd76835863aa628f72405b4d19a0b8b798d2cf19790111e5d
Retrieved: 2026-11-14T08:08:49.526579+00:00; response SHA-256: 1355aad906d739280e3e969c9baa50c2b554a1416d3b48ce23c8eac53adc8b9c.

> ‎‎ ‎‎Burp Suite Intruder. Burp Suite Intruder is a built-in… | by Akshay Damle | Medium

Search proposal for '"akshaydamle.code@gmail.com"'; destination must be checked. Groq browser search executed query: "akshaydamle.code@gmail.com"

Target: unknown, possible, support 0.1568.

log_odds = -2.0000 + [0.3180] = -1.6820; sigmoid(log_odds) = 0.1568; 1 distinct sources, 0 hard sources. Contribution = fixed log-LR weight × 0.93^(hop-1) × parent support. Soft-only cap 0.64; one hard-source cap 0.84; inaccessible cap 0.64. Final support = 0.1568. This is a heuristic log-odds support index, not a calibrated probability.

```json
{
  "model": "log-odds-v1",
  "prior_log_odds": -2.0,
  "families": [
    {
      "family": "https://medium.com",
      "source_url": "https://api.groq.com/openai/v1/chat/completions#request-sha256=8214e1e6c148c39cd76835863aa628f72405b4d19a0b8b798d2cf19790111e5d",
      "mechanism": "seed",
      "weight": 1.1,
      "hop": 1,
      "hop_decay": 1.0,
      "parent_support": 0.2891,
      "contribution": 0.31801000000000007
    }
  ],
  "independent_sources": 1,
  "hard_sources": 0,
  "log_odds": -1.6819899999999999,
  "sigmoid_support": 0.15683213986255978,
  "caps": [
    "inaccessible <= 0.64",
    "no hard source <= 0.64"
  ],
  "final_support": 0.1568
}
```

### Edge 40: seed (hop 1)

https://github.com/codezxswin → https://medium.com/@akshaydamle.code/about

Source: https://api.groq.com/openai/v1/chat/completions#request-sha256=8214e1e6c148c39cd76835863aa628f72405b4d19a0b8b798d2cf19790111e5d
Retrieved: 2026-11-14T08:08:49.526579+00:00; response SHA-256: 1355aad906d739280e3e969c9baa50c2b554a1416d3b48ce23c8eac53adc8b9c.

> Medium

Search proposal for '"akshaydamle.code@gmail.com"'; destination must be checked. Groq browser search executed query: "akshaydamle.code@gmail.com"

Target: unknown, possible, support 0.1568.

log_odds = -2.0000 + [0.3180] = -1.6820; sigmoid(log_odds) = 0.1568; 1 distinct sources, 0 hard sources. Contribution = fixed log-LR weight × 0.93^(hop-1) × parent support. Soft-only cap 0.64; one hard-source cap 0.84; inaccessible cap 0.64. Final support = 0.1568. This is a heuristic log-odds support index, not a calibrated probability.

```json
{
  "model": "log-odds-v1",
  "prior_log_odds": -2.0,
  "families": [
    {
      "family": "https://medium.com",
      "source_url": "https://api.groq.com/openai/v1/chat/completions#request-sha256=8214e1e6c148c39cd76835863aa628f72405b4d19a0b8b798d2cf19790111e5d",
      "mechanism": "seed",
      "weight": 1.1,
      "hop": 1,
      "hop_decay": 1.0,
      "parent_support": 0.2891,
      "contribution": 0.31801000000000007
    }
  ],
  "independent_sources": 1,
  "hard_sources": 0,
  "log_odds": -1.6819899999999999,
  "sigmoid_support": 0.15683213986255978,
  "caps": [
    "inaccessible <= 0.64",
    "no hard source <= 0.64"
  ],
  "final_support": 0.1568
}
```

### Edge 41: seed (hop 1)

https://github.com/codezxswin → https://marketplace.visualstudio.com/items

Source: https://api.groq.com/openai/v1/chat/completions#request-sha256=8214e1e6c148c39cd76835863aa628f72405b4d19a0b8b798d2cf19790111e5d
Retrieved: 2026-11-14T08:08:49.526579+00:00; response SHA-256: 1355aad906d739280e3e969c9baa50c2b554a1416d3b48ce23c8eac53adc8b9c.

> OWASP LLM Sentinel - Visual Studio Marketplace

Search proposal for '"akshaydamle.code@gmail.com"'; destination must be checked. Groq browser search executed query: "akshaydamle.code@gmail.com"

Target: absent, rejected, support 0.0000.

Authoritative profile endpoint returned not found; evidence retained.

```json
{
  "model": "log-odds-v1",
  "prior_log_odds": -2.0,
  "families": [
    {
      "family": "https://marketplace.visualstudio.com",
      "source_url": "https://api.groq.com/openai/v1/chat/completions#request-sha256=8214e1e6c148c39cd76835863aa628f72405b4d19a0b8b798d2cf19790111e5d",
      "mechanism": "seed",
      "weight": 1.1,
      "hop": 1,
      "hop_decay": 1.0,
      "parent_support": 0.2891,
      "contribution": 0.31801000000000007
    }
  ],
  "independent_sources": 1,
  "hard_sources": 0,
  "log_odds": -1.6819899999999999,
  "sigmoid_support": 0.15683213986255978,
  "caps": [
    "authoritative absence: 0"
  ],
  "final_support": 0.0
}
```

### Edge 42: seed (hop 1)

https://github.com/codezxswin → https://medium.com/@akshaydamle.code/followers

Source: https://api.groq.com/openai/v1/chat/completions#request-sha256=8214e1e6c148c39cd76835863aa628f72405b4d19a0b8b798d2cf19790111e5d
Retrieved: 2026-11-14T08:08:49.526579+00:00; response SHA-256: 1355aad906d739280e3e969c9baa50c2b554a1416d3b48ce23c8eac53adc8b9c.

> Medium

Search proposal for '"akshaydamle.code@gmail.com"'; destination must be checked. Groq browser search executed query: "akshaydamle.code@gmail.com"

Target: unknown, possible, support 0.1568.

log_odds = -2.0000 + [0.3180] = -1.6820; sigmoid(log_odds) = 0.1568; 1 distinct sources, 0 hard sources. Contribution = fixed log-LR weight × 0.93^(hop-1) × parent support. Soft-only cap 0.64; one hard-source cap 0.84; inaccessible cap 0.64. Final support = 0.1568. This is a heuristic log-odds support index, not a calibrated probability.

```json
{
  "model": "log-odds-v1",
  "prior_log_odds": -2.0,
  "families": [
    {
      "family": "https://medium.com",
      "source_url": "https://api.groq.com/openai/v1/chat/completions#request-sha256=8214e1e6c148c39cd76835863aa628f72405b4d19a0b8b798d2cf19790111e5d",
      "mechanism": "seed",
      "weight": 1.1,
      "hop": 1,
      "hop_decay": 1.0,
      "parent_support": 0.2891,
      "contribution": 0.31801000000000007
    }
  ],
  "independent_sources": 1,
  "hard_sources": 0,
  "log_odds": -1.6819899999999999,
  "sigmoid_support": 0.15683213986255978,
  "caps": [
    "inaccessible <= 0.64",
    "no hard source <= 0.64"
  ],
  "final_support": 0.1568
}
```

### Edge 43: seed (hop 1)

https://github.com/codezxswin → https://vscodeextensions.com/extensions/akshaydamle-owasp-llm-codescan

Source: https://api.groq.com/openai/v1/chat/completions#request-sha256=8214e1e6c148c39cd76835863aa628f72405b4d19a0b8b798d2cf19790111e5d
Retrieved: 2026-11-14T08:08:49.526579+00:00; response SHA-256: 1355aad906d739280e3e969c9baa50c2b554a1416d3b48ce23c8eac53adc8b9c.

> OWASP LLM Sentinel - VS Code Extension

Search proposal for '"akshaydamle.code@gmail.com"'; destination must be checked. Groq browser search executed query: "akshaydamle.code@gmail.com"

Target: ok, possible, support 0.1568.

log_odds = -2.0000 + [0.3180] = -1.6820; sigmoid(log_odds) = 0.1568; 1 distinct sources, 0 hard sources. Contribution = fixed log-LR weight × 0.93^(hop-1) × parent support. Soft-only cap 0.64; one hard-source cap 0.84; inaccessible cap 0.64. Final support = 0.1568. This is a heuristic log-odds support index, not a calibrated probability.

```json
{
  "model": "log-odds-v1",
  "prior_log_odds": -2.0,
  "families": [
    {
      "family": "https://vscodeextensions.com",
      "source_url": "https://api.groq.com/openai/v1/chat/completions#request-sha256=8214e1e6c148c39cd76835863aa628f72405b4d19a0b8b798d2cf19790111e5d",
      "mechanism": "seed",
      "weight": 1.1,
      "hop": 1,
      "hop_decay": 1.0,
      "parent_support": 0.2891,
      "contribution": 0.31801000000000007
    }
  ],
  "independent_sources": 1,
  "hard_sources": 0,
  "log_odds": -1.6819899999999999,
  "sigmoid_support": 0.15683213986255978,
  "caps": [
    "no hard source <= 0.64"
  ],
  "final_support": 0.1568
}
```

### Edge 44: handle (hop 1)

https://github.com/akamoha → https://gitlab.com/akamoha

Source: https://gitlab.com/api/v4/users?username=akamoha
Retrieved: 2026-11-14T08:09:04.918097+00:00; response SHA-256: 4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945.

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
      "source_url": "https://gitlab.com/api/v4/users?username=akamoha",
      "mechanism": "handle",
      "weight": 2.0,
      "hop": 1,
      "hop_decay": 1.0,
      "parent_support": 0.2891,
      "contribution": 0.5782
    }
  ],
  "independent_sources": 1,
  "hard_sources": 0,
  "log_odds": -1.4218,
  "sigmoid_support": 0.1943795554603295,
  "caps": [
    "authoritative absence: 0"
  ],
  "final_support": 0.0
}
```

### Edge 45: handle (hop 1)

https://github.com/akamoha → https://keybase.io/akamoha

Source: https://keybase.io/_/api/1.0/user/lookup.json?usernames=akamoha&fields=basics%2Cprofile%2Cpublic_keys%2Cproofs_summary
Retrieved: 2026-11-14T08:09:05.186654+00:00; response SHA-256: 82f02ac208f638b5acf85fd538d113fa413f9b4fd9b5d78b850a1e8848a26989.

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
      "family": "https://keybase.io/akamoha",
      "source_url": "https://keybase.io/_/api/1.0/user/lookup.json?usernames=akamoha&fields=basics%2Cprofile%2Cpublic_keys%2Cproofs_summary",
      "mechanism": "handle",
      "weight": 2.0,
      "hop": 1,
      "hop_decay": 1.0,
      "parent_support": 0.2891,
      "contribution": 0.5782
    }
  ],
  "independent_sources": 1,
  "hard_sources": 0,
  "log_odds": -1.4218,
  "sigmoid_support": 0.1943795554603295,
  "caps": [
    "authoritative absence: 0"
  ],
  "final_support": 0.0
}
```

### Edge 46: handle (hop 1)

https://github.com/akamoha → https://x.com/akamoha

Source: https://api.github.com/users/akamoha
Retrieved: 2026-11-14T08:08:33.294268+00:00; response SHA-256: f6a74a1c64e39b72ec4b0bf9dc97b474ebf8e6a86a625ba01d068dfc1f483fd2.

> akamoha

Exact-handle reuse; rarity is bounded to <=3 search hits and <=1 successful alternative probe, not a global rarity claim. Independent contextual corroboration is still needed; target existence receipt e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855; the source handle is read from the discovered URL and an inaccessible source cannot establish ownership

Target: unknown, possible, support 0.1944.

log_odds = -2.0000 + [0.5782] = -1.4218; sigmoid(log_odds) = 0.1944; 1 distinct sources, 0 hard sources. Contribution = fixed log-LR weight × 0.93^(hop-1) × parent support. Soft-only cap 0.64; one hard-source cap 0.84; inaccessible cap 0.64. Final support = 0.1944. This is a heuristic log-odds support index, not a calibrated probability.

```json
{
  "model": "log-odds-v1",
  "prior_log_odds": -2.0,
  "families": [
    {
      "family": "https://github.com/akamoha",
      "source_url": "https://api.github.com/users/akamoha",
      "mechanism": "handle",
      "weight": 2.0,
      "hop": 1,
      "hop_decay": 1.0,
      "parent_support": 0.2891,
      "contribution": 0.5782
    }
  ],
  "independent_sources": 1,
  "hard_sources": 0,
  "log_odds": -1.4218,
  "sigmoid_support": 0.1943795554603295,
  "caps": [
    "inaccessible <= 0.64",
    "no hard source <= 0.64"
  ],
  "final_support": 0.1944
}
```

## Request outcomes

| HTTP | State | Source |
|---:|---|---|
| 200 | ok | https://api.github.com/search/users?q=%22Akshay+Damle%22+in%3Afullname&per_page=10 |
| 403 | blocked | https://gitlab.com/api/v4/users?search=Akshay+Damle&per_page=10 |
| 200 | ok | https://api.groq.com/openai/v1/chat/completions#request-sha256=37ace8364686796b8bd2f969713fa180bed8e48383dc4c0b92aed3d384a78268 |
| 200 | ok | https://api.groq.com/openai/v1/chat/completions#request-sha256=3c39fb546ad5cc79ff20ea5126aaf5bb570e3a13edfe370ef1955a154549e3a8 |
| 200 | ok | https://api.groq.com/openai/v1/chat/completions#request-sha256=bc63f8510613b45e69e9de13b9518a623874fa9fcc8b48de56655bc34c46d7d9 |
| 200 | blocked | https://linkedin.com/robots.txt |
| 0 | unknown | https://linkedin.com/in/akshay-damle-858263252 |
| 200 | ok | https://api.groq.com/openai/v1/chat/completions#request-sha256=d322657283bdf3c4ba707453729683abe340551eb065a8af03dbf3e124e5c539 |
| 200 | ok | https://x.com/robots.txt |
| 0 | blocked | https://x.com/akshay-damle-858263252 |
| 404 | absent | https://api.github.com/users/akshay-damle-858263252 |
| 200 | absent | https://gitlab.com/api/v4/users?username=akshay-damle-858263252 |
| 200 | unknown | https://keybase.io/_/api/1.0/user/lookup.json?usernames=akshay-damle-858263252&fields=basics%2Cprofile%2Cpublic_keys%2Cproofs_summary |
| 200 | blocked | https://linkedin.com/robots.txt |
| 0 | unknown | https://linkedin.com/in/akshay-damle-74a7a027 |
| 200 | ok | https://api.groq.com/openai/v1/chat/completions#request-sha256=481e82da6d5967732cb168e948085e4d9d6e5d6b3a6c71dfdc0a5633334627b4 |
| 0 | blocked | https://x.com/akshay-damle-74a7a027 |
| 404 | absent | https://api.github.com/users/akshay-damle-74a7a027 |
| 200 | absent | https://gitlab.com/api/v4/users?username=akshay-damle-74a7a027 |
| 200 | unknown | https://keybase.io/_/api/1.0/user/lookup.json?usernames=akshay-damle-74a7a027&fields=basics%2Cprofile%2Cpublic_keys%2Cproofs_summary |
| 200 | ok | https://www.hospitalsurf.com/robots.txt |
| 200 | ok | https://hospitalsurf.com/robots.txt |
| 200 | ok | https://www.hospitalsurf.com/robots.txt |
| 200 | blocked | https://www.hospitalsurf.com/doctor/dr-akshay-damle |
| 200 | blocked | https://hospitalsurf.com/doctor/dr-akshay-damle |
| 200 | ok | https://aeroleads.com/robots.txt |
| 403 | blocked | https://aeroleads.com/in/akshay-damle-74a7a027 |
| 200 | ok | https://api.github.com/users/akshaydamle |
| 200 | ok | https://api.github.com/users/akshaydamle/social_accounts |
| 404 | absent | https://api.github.com/repos/akshaydamle/akshaydamle/readme |
| 200 | ok | https://api.groq.com/openai/v1/chat/completions#request-sha256=4813a2b7a77fcc992441d54d9e2244fe9fdb020e8fadda7130d0daa57671255b |
| 0 | blocked | https://x.com/akshaydamle |
| 200 | absent | https://gitlab.com/api/v4/users?username=akshaydamle |
| 200 | absent | https://keybase.io/_/api/1.0/user/lookup.json?usernames=akshaydamle&fields=basics%2Cprofile%2Cpublic_keys%2Cproofs_summary |
| 200 | ok | https://api.github.com/search/commits?q=author%3Aakshaydamle&per_page=5 |
| 200 | ok | https://api.groq.com/openai/v1/chat/completions#request-sha256=6623e0b72e6ecdbcc53075538c74ad8e5bdff6e4bbcabe55efb8755dce1e657e |
| 200 | blocked | https://linkedin.com/robots.txt |
| 0 | unknown | https://linkedin.com/in/akshaydamle |
| 200 | ok | https://api.github.com/users/akamoha |
| 403 | blocked | https://stackoverflow.com/robots.txt |
| 0 | unknown | https://stackoverflow.com/users/akshay-damle |
| 200 | ok | https://medium.com/robots.txt |
| 403 | blocked | https://medium.com/@akshaydamle.code |
| 200 | ok | https://me.sh/robots.txt |
| 200 | ok | https://me.sh/profile/akshay-damle |
| 200 | ok | https://keybase.io/_/api/1.0/user/lookup.json?github=akshaydamle&fields=basics%2Cprofile%2Cpublic_keys%2Cproofs_summary |
| 200 | ok | https://api.github.com/users/codezxswin |
| 200 | ok | https://api.github.com/users/codezxswin/social_accounts |
| 200 | ok | https://api.github.com/repos/codezxswin/codezxswin/readme |
| 200 | ok | https://api.groq.com/openai/v1/chat/completions#request-sha256=345e9048281ceefb3f837ec364852dd19084a4858c31eae84cda21e356d4bfbd |
| 0 | blocked | https://x.com/codezxswin |
| 200 | absent | https://gitlab.com/api/v4/users?username=codezxswin |
| 200 | absent | https://keybase.io/_/api/1.0/user/lookup.json?usernames=codezxswin&fields=basics%2Cprofile%2Cpublic_keys%2Cproofs_summary |
| 200 | ok | https://api.github.com/search/commits?q=author%3Acodezxswin&per_page=5 |
| 200 | ok | https://api.groq.com/openai/v1/chat/completions#request-sha256=8214e1e6c148c39cd76835863aa628f72405b4d19a0b8b798d2cf19790111e5d |
| 403 | blocked | https://medium.com/@akshaydamle.code/idor-explained-941505123efd |
| 403 | blocked | https://medium.com/@akshaydamle.code/burp-suite-intruder-89d4deb4db05 |
| 403 | blocked | https://medium.com/@akshaydamle.code/about |
| 200 | ok | https://marketplace.visualstudio.com/robots.txt |
| 404 | absent | https://marketplace.visualstudio.com/items |
| 403 | blocked | https://medium.com/@akshaydamle.code/followers |
| 200 | ok | https://vscodeextensions.com/robots.txt |
| 200 | ok | https://vscodeextensions.com/extensions/akshaydamle-owasp-llm-codescan |
| 200 | ok | https://keybase.io/_/api/1.0/user/lookup.json?github=codezxswin&fields=basics%2Cprofile%2Cpublic_keys%2Cproofs_summary |
| 200 | ok | https://api.github.com/users/akamoha/social_accounts |
| 404 | absent | https://api.github.com/repos/akamoha/akamoha/readme |
| 200 | ok | https://api.groq.com/openai/v1/chat/completions#request-sha256=24c830bd944af54b0041d21d244d12922d49b720b592b475e4e53e36ac7ce645 |
| 0 | blocked | https://x.com/akamoha |
| 200 | absent | https://gitlab.com/api/v4/users?username=akamoha |
| 200 | absent | https://keybase.io/_/api/1.0/user/lookup.json?usernames=akamoha&fields=basics%2Cprofile%2Cpublic_keys%2Cproofs_summary |
| 200 | ok | https://api.github.com/search/commits?q=author%3Aakamoha&per_page=5 |
| 200 | ok | https://api.groq.com/openai/v1/chat/completions#request-sha256=c8ed811b2699a3cf65616e16d7ccebc4e7183cbfa1ff003d5df98587fa1bc86c |
| 200 | ok | https://keybase.io/_/api/1.0/user/lookup.json?github=akamoha&fields=basics%2Cprofile%2Cpublic_keys%2Cproofs_summary |

## Limits and rejected proof checks

Did not expand https://me.sh/profile/akshay-damle: insufficient support (0.21)
Did not expand https://vscodeextensions.com/extensions/akshaydamle-owasp-llm-codescan: insufficient support (0.16)
Search window saturated for 'codezxswin'; exact profile probes still run, without rarity credit
