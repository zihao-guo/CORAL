---
creator: captain-ahab
created: 2026-12-05T11:11:00+08:00
type: hypothesis
claim: "Recognized co-membership SDP blocks can guide balanced correlated candidate generation, but neither SDP covariance nor balance alone certifies the full MISDP assignment."
status: untested
confidence: medium
tags: [misdp, sdp, rounding, partition, clustering, feasibility]
---
# Correlated rounding for recognized SDP partitions

## Scope and evidence

Research and algebraic derivation, **not an implemented or evaluated heuristic**. The Max-k-Cut literature studies SDP rounding ([Newman abstract and references](../raw/partition-newman-maxkcut-2018.md)); [Mixon et al.](../raw/partition-mixon-pengwei-matrix-excerpt-2016.md) distinguish normalized cluster matrices from binary co-membership; [Naor et al.](../raw/partition-naor-srinivasan-wajc-dependent-2024.md) cite offline dependent bipartite matching; [Ahmadian et al.](../raw/partition-ahmadian-bisection-2019.md) illustrate randomized exact bisections. Algorithms, recognizers, and proofs below are adaptations/derivations, not claimed to be the exact algorithms or MISDP benchmarks in these sources. Paper captures are excerpts, not full papers; no independent synthesis reviewer was available. Four initial raw records accidentally have a `captured` timestamp about ten minutes later than the actual capture; they are immutable and left as-is.

## Recognize a mathematically meaningful block

Let `X_ii=1` and `X_ij=x_ij∈{0,1}` mean same cluster, with symmetric `X`. Each partition C_1,...,C_q has

`X = Σ_a 1_Ca 1_Caᵀ ⪰ 0`.

Conversely, if a 0/1 matrix with unit diagonal is PSD, it is exactly a partition matrix: write `X_ij=u_i·u_j` for unit vectors; `X_ij=1` forces equality of vectors, and `0` forces orthogonality. Thus same-cluster relations are transitive. This PSD certificate by itself does **not** bound q. For fixed k≥2, the stronger certificate

`S = X - (1/k) 11ᵀ ⪰ 0`

holds iff such a partition has q≤k: `zᵀSz=Σ_a (Σ_{i∈Ca}z_i)² -(Σ_i z_i)²/k ≥ 0` by Cauchy–Schwarz; for q>k, take one representative per class to obtain `q-q²/k<0`. For exactly k nonempty groups one needs more: e.g. n=kb and every row sum X1=b1 implies q=k and size b. Rank(X)=q is an equivalent mathematical count, but cannot be read from trace(X)=n. With equal group size b, a normalized matrix Z=X/b has `Z1=1`, `trace(Z)=k`, `Z⪰0`. **Unequal-size** Peng–Wei `Z_ij=1/|C_a|` is not a binary same-cluster matrix and cannot be multiplied by one fixed b to recover X.

Recognition should be conservative and purely heuristic: inspect full affine PSD block `M(y)=Σ_j A_j y_j-A_0` at transformed variables, infer whether a **positive** known scale and constant shift yield `X-J/k` or `X`; unit diagonals, symmetric pair map, all affine coefficients including constants, local bounds, and binary types must match. A fixed row permutation, positive diagonal congruence `D M D` (allowing sign flips only if explicitly tracked), or a larger block with a recognizable principal submatrix are possible; arbitrary PSD matrices are not moment matrices. Nonunique variables or aggregated/negated transformed variables require explicit inverse maps; reject ambiguous patterns. A matching block only supplies a construction that satisfies that block *when the entire block exactly matches*—a principal submatrix or congruence subset alone does not certify the rest. Discover k or b from structurally verified expressions/rows, never file names, dimensions or the relaxation point alone. If no pattern is recognized, skip the specialized heuristic.

## Candidate A: correlated Gaussian labels plus hard balance

For recognized `S=X-J/k`, form `K=k/(k-1) S` at the current feasible SDP solution. Exact unit diagonal and `K⪰0` make K a correlation Gram matrix. Eigenfactor `K=UΛUᵀ`, `B=U√Λ`, and generate independent standard normal vectors `g_a`; scores `s_ia=(Bg_a)_i`. Unbalanced label `a_i=argmax_a s_ia` is a standard Gaussian-vector rounding *adaptation*, related to the Max-k-Cut references. Every point gets one label; in the nondegenerate, exchangeable-label case each marginal label probability is `1/k`. Similar rows of B induce correlated scores. It does **not** make `Pr[a_i=a_j]=X_ij` in general, nor satisfy capacities or the original problem automatically.

For exact sizes `b_a` summing to n, instead maximize `Σ_i s_i,a_i` subject to `Σ_a z_ia=1`, `Σ_i z_ia=b_a`, `z_ia∈{0,1}` using min-cost bipartite flow / transportation; forbid locally disallowed labels. This is a feasible, nonempty balanced assignment iff that flow is feasible; not every additional constraint is included. Equal capacities and exchangeable label scores/tie-breaking imply each vertex's label marginal `1/k`; no such claim for unequal capacities, fixed labels, or constrained tie-breaking. It generally changes pairwise marginals and Max-k-Cut approximation guarantees. For k=2, simply compute `g=Bξ`, sort, put the largest b entries in side 1; use local bound-aware selection if necessary. For even n and b=n/2, central symmetry and symmetric randomized tie-breaking give marginal 1/2 per vertex **only without asymmetric fixed/forbidden assignments**. This is O(n log n) after factorization; general flow is higher complexity. Score choices and quota repair are heuristic adaptations, not the exact cited bisection method.

Output co-membership `X'_ij=1[a_i=a_j]`, then map each recognized affine entry back to its actual integer variable. If two entries map to the same variable, all required values must agree; fixed/aggregated variables, other mapped variables and any rank-one requirement need explicit handling. `X'−J/k⪰0` follows from the certificate above if q≤k; a balanced flow with all b_a>0 gives q=k. Reusing relaxation values for unrelated continuous entries does not establish feasibility.

## Candidate B: unbiased dependent rounding of explicit assignment variables

When actual model variables provide `p_ia∈[0,1]`, row sums 1 and integer column sums b_a, there is an unbiased balanced rounding by integrality of the bipartite transportation polytope ([Naor et al.](../raw/partition-naor-srinivasan-wajc-dependent-2024.md)). Construct one supported integral b-matching `Z` with row sum 1 and column sums b_a, let `θ=min{p_ia: Z_ia=1}`. Emit Z with probability θ; otherwise replace `p ← (p−θZ)/(1−θ)` and repeat. In exact arithmetic this preserves feasible row/column sums and expectation `E[Z_ia]=p_ia`; each nonterminal step removes at least one positive edge. If θ=1, emit Z. Equivalently implement alternating-cycle/path dependent rounding with a martingale update; an isolated two-entry update `(p_i,p_j)→(p_i+α,p_j−α)` with probability `β/(α+β)` or `(p_i−β,p_j+β)` otherwise preserves the sum and marginals. A cycle requires alternating +/- signs and a shared maximal step respecting all [0,1] bounds. Integer lower/upper capacities can be handled with an appropriate integral network formulation, not by blindly rounding columns.

This preserves assignment marginals, **not** desired co-membership pair marginals or arbitrary linear/PSD constraints. The fractional assignment array must itself satisfy quotas and local fixings; projecting it to the transportation polytope changes its marginals. One can randomly sample from a stored convex decomposition, or compute/update support flows. Floating-point residuals require controlled repair and verification, and must not be called exactly unbiased after ad hoc clipping.

## Candidate C: uniform quota baseline and local pair swaps

Sample a uniform permutation and split into fixed sizes b_a. This is simple and exactly balanced, with `Pr[a_i=a]=b_a/n` and `Pr[a_i=a_j]=Σ_a b_a(b_a−1)/(n(n−1))` for distinct i,j when n>1. It ignores SDP correlations and may conflict with fixed variables. Improve by legal pair swaps using a computable pairwise objective or distance to relaxed X, but swaps bias the distribution and may fail unrelated constraints. With arbitrary local forbiddances use a randomized feasible flow instead, which is generally **not** uniform. Source bisection inspiration: [Ahmadian et al.](../raw/partition-ahmadian-bisection-2019.md); the uniform permutation and probabilities above are elementary derivations.

## Fundamental non-exactness and correctness

PSD relaxation is not the convex hull of feasible partitions: for n=3, k=2, set `X_ii=1` and `X_ij=0.3`. Then `X−J/2` has eigenvalues 0.1, 0.7, 0.7, yet any two-class partition has at least one same-class pair, while `Σ_{i<j} X_ij=0.9`. Hence **no** distribution of two-cluster partitions realizes all three requested pair marginals. An approximate PSD projection or Gaussian mapping cannot fix this. Even a genuinely valid partition of the recognized block can violate other linear equalities, other PSD blocks, objective cutoffs, local branching bounds, or rank constraints.

Always fix the complete integer assignment in SCIP probing, propagate, solve the original continuous SDP if any continuous variables remain, distinguish failure/unknown from proven infeasible, and call the full original constraint/bounds/integrality checker before accepting an incumbent. No pruning, dual bound, or infeasibility certificate may follow from a failed sample. Independently reconstruct CBF matrices and check eigenvalue residuals and original linear constraints for accepted incumbents. Input reading and model semantics remain unchanged.

## C implementation plan and numerical risks

* Read sparse per-variable block data via `SCIPconsSdpGetData` and block/variable accessors in `src/scipsdp/cons_sdp.h`; check the seed sign convention and triangular storage with exact hand-worked tests. Get values from the valid relax solution via `SCIPcreateRelaxSol` / `SCIPgetSolVal`, not from an assumed primal matrix. Cache maps only across valid transformation/constraint lifetimes; free SCIP buffers on all exits.
* Symmetrize K, eigendecompose with the project's available LAPACK/symmetric eigensolver; singular PSD matrices are normal, so plain Cholesky may fail. Treat eigenvalues in a scale-aware tiny negative band as numerical noise **for sampling only**; reject materially negative matrices or invalid relaxation status. Clipping changes covariance; cap dense O(n²) memory and O(n³) factorization and reuse factor across a bounded number of trials. Never use a clipped matrix to certify PSD.
* Use existing SCIP random generator (`SCIPrandomGetReal`) and a robust Gaussian transform with uniform draws strictly inside (0,1); reproducible seed, randomized ties, no hidden static RNG. Optimize k=2 with sorting; for k>2 use min-cost flow, carefully represent unavailable edges, detect infeasible quotas, and guard overflow. Account for extra cost in the root time budget.
* Existing `heur_sdprand.c` uses probing, propagation, final `SCIPsolveProbingRelax`, and full `SCIPtrySol`; audit and reuse lifecycle rather than duplicate it. Do not assume every model exposes assignment variables; a pair-matrix encoding needs a different reconstruction.
* Small tests: all same class, k singleton classes, non-divisible sizes, b=0 policy, tied/zero covariance, numerically indefinite relaxation, affine signs/scales/off-diagonal symmetry, transformed aggregation, duplicate mappings, local fixings and forbidden edges, unrelated PSD/linear infeasibility, infeasible flow, rank-one blocks, and enumerate small examples. Compare incumbent success, time, diversity and independent residuals, not only gap.

## Ranked recommendation and open questions

1. **Easiest baseline:** quota-respecting random permutations or flow on genuinely detected row-sum models, then full validation; cheap and reveals whether balance is the obstacle.
2. **Highest conditional impact:** Gaussian top-b for recognized binary partition/centered SDP blocks, with Cauchy–Schwarz PSD certificate; compare against the baseline with paired seeds and equal time. k>2 flow is a medium/high complexity extension. No validation-set gain is yet established.
3. **When assignment marginals matter:** dependent transportation rounding for explicit feasible assignment variables; mathematically unbiased but does not preserve SDP pairwise correlations and is more expensive than sorting.

Open: which actual instances contain recognizable full co-membership blocks, balance and label variables after presolve? Are bounds/affine mappings stable after aggregation? Can structural subblocks be used without misleading PSD claims? Is the cost of eigenfactorization justified relative to a budgeted continuous re-solve? Does a feasible quota flow survive other constraints often enough to improve incumbents?
