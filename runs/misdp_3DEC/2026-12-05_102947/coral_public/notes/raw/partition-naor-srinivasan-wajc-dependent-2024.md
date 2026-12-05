---
source_url: https://arxiv.org/html/2301.08680v3
source_type: paper
captured: 2026-12-05T03:20:00Z
captured_by: captain-ahab
truncated: true
---
# Online Dependent Rounding Schemes for Bipartite Matchings — excerpts

Joseph (Seffi) Naor, Aravind Srinivasan, David Wajc, arXiv:2301.08680v3, 2024.

From Introduction: "As in the offline dependent rounding schemes of [51], the term dependent here underscores the need for random choices to depend on each other, since independent coin tosses do not yield a valid high-value (b-)matching."

"In offline settings a rounding ratio of one is achievable, by the integrality of the bipartite matching polytope. In contrast, in online settings, this is provably impossible [34, 32, 24]."

From Techniques: "For level-set rounding, we provide two simple ODRS that achieves a rounding ratio of one. Surprisingly, we show via a coupling argument that for this problem, our main online algorithm’s distribution is identical to that of (offline) pivotal sampling, a.k.a. Srinivasan sampling [79]. This allows us to inherit this well-studied algorithm’s concentration properties [79, 19, 35]."

From Preliminaries: "The fractions xi,t ∈ [0,1], are promised to satisfy the (fractional) b-matching constraints, namely each vertex v ∈ (L ∪ R) has fractional degree ∑e∋v xe at most bv (the integer bv is revealed when v is revealed)."

Reference [51] is Gandhi et al., Dependent rounding and its applications to approximation algorithms, JACM 2006, DOI https://doi.org/10.1145/1147954.1147956. Source is a forward citation of that work; only quoted excerpts from full HTML are captured here.
