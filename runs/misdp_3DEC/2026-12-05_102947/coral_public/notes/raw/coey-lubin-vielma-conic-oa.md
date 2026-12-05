---
source_url: https://optimization-online.org/wp-content/uploads/2018/08/6774.pdf
source_type: paper
captured: 2026-12-05T02:31:28.021511+00:00
captured_by: captain-ahab
extraction: pdftotext -layout; equations may be corrupted
---

  Outer Approximation With Conic Certificates
      For Mixed-Integer Convex Problems∗
          Chris Coey§ , Miles Lubin§ , and Juan Pablo Vielma‡
               MIT Operations Research Center
                      §

               MIT Sloan School of Management
                      ‡

   coey@mit.edu, miles.lubin@gmail.com, jvielma@mit.edu

                                  August 17, 2018


                                       Abstract
          A mixed-integer convex (MI-convex) optimization problem is one that
      becomes convex when all integrality constraints are relaxed. We present
      a branch-and-bound LP outer approximation algorithm for an MI-convex
      problem transformed to MI-conic form. The polyhedral relaxations are
      refined with K⇤ cuts derived from conic certificates for continuous primal-
      dual conic subproblems. Under the assumption that all subproblems are
      well-posed, the algorithm detects infeasibility or unboundedness or returns
      an optimal solution in finite time. Using properties of the conic certificates,
      we show that the K⇤ cuts imply certain practically-relevant guarantees
      about the quality of the polyhedral relaxations, and demonstrate how to
      maintain helpful guarantees when the LP solver uses a positive feasibility
      tolerance. We discuss how to disaggregate K⇤ cuts in order to tighten the
      polyhedral relaxations and thereby improve the speed of convergence, and
      propose fast heuristic methods of obtaining useful K⇤ cuts. Our new open
      source MI-conic solver Pajarito (github.com/JuliaOpt/Pajarito.jl) uses an
      external mixed-integer linear (MILP) solver to manage the search tree and
      an external continuous conic solver for subproblems. Benchmarking on a
      library of mixed-integer second-order cone (MISOCP) problems, we find
      that Pajarito greatly outperforms Bonmin (the leading open source alter-
      native) and is competitive with CPLEX’s specialized MISOCP algorithm.
      We demonstrate the robustness of Pajarito by solving diverse MI-conic
      problems involving mixtures of positive semidefinite, second-order, and
      exponential cones, and provide evidence for the practical value of our
      analyses and enhancements of K⇤ cuts.
   ∗ M. Lubin is now at Google. The authors thank MOSEK for access to alpha releases of

MOSEK 9 and Russell Bent and Emre Yamangil for support for and early contributions to
Pajarito. This work has been partially funded by the National Science Foundation under grant
CMMI-1351619, the Department of Energy Computational Science Graduate Fellowship under
grant DE-FG02-97ER25308, and the Oﬃce of Naval Research under grant N00014-18-1-2079.


                                             1
Contents
1 Mixed-Integer Convex Optimization                                          3
  1.1 Branch-And-Bound Algorithms . . . . . . . . . . . . . . . . . . .      3
  1.2 Mixed-Integer Conic Form . . . . . . . . . . . . . . . . . . . . . .   4
  1.3 Overview And Contributions . . . . . . . . . . . . . . . . . . . .     5

2 A Branch-And-Bound LP Outer Approximation Algorithm                         6
  2.1 Continuous Subproblems And Conic Duality . . . . . . . . . . . .        7
  2.2 Dynamic Polyhedral Relaxations . . . . . . . . . . . . . . . . . .      9
  2.3 The Conic-Certificate-Based Algorithm . . . . . . . . . . . . . . .    10

3 Polyhedral Relaxation Guarantees From Conic Certificates               13
  3.1 Under An Exact LP Solver . . . . . . . . . . . . . . . . . . . . . 13
  3.2 Under An LP Solver With A Feasibility Tolerance . . . . . . . . 15

4 Tightening Polyhedral Relaxations                                         16
  4.1 Extreme Ray Disaggregation . . . . . . . . . . . . . . . . . . . . 17
  4.2 Initial Fixed Polyhedral Relaxations . . . . . . . . . . . . . . . . 18
  4.3 Separation Of Infeasible Points . . . . . . . . . . . . . . . . . . . 19

5 Pajarito Solver And Related Software                                       19
  5.1 Julia And MathProgBase . . . . . . . . . . . . . . . . . . . . . . 20
  5.2 Accessing Pajarito . . . . . . . . . . . . . . . . . . . . . . . . . . 20
  5.3 Basic Algorithmic Implementations . . . . . . . . . . . . . . . . . 23
  5.4 Some Advanced Algorithmic Enhancements . . . . . . . . . . . . 27

6 Computational Experiments                                                 28
  6.1 Presentation Of Results . . . . . . . . . . . . . . . . . . . . . . . 28
  6.2 MISOCP Solver Performance Comparisons . . . . . . . . . . . . 30
  6.3 Comparative Testing Of Algorithmic Variants . . . . . . . . . . . 32

A The Standard Primitive Nonpolyhedral Cones                                 38
  A.1 Exponential Cone . . . . . . . . . . . . . . . . . . . . . . . . . . . 38
  A.2 Second-Order Cone . . . . . . . . . . . . . . . . . . . . . . . . . . 39
  A.3 Positive Semidefinite Cone . . . . . . . . . . . . . . . . . . . . . . 40

B The Second-Order Cone Extended Formulation                                 41

C SOCP Outer Approximation For PSD Cones                                     42

Bibliography                                                                 44




                                      2
1     Mixed-Integer Convex Optimization
A mixed-integer convex (MI-convex) problem is a finite-dimensional optimiza-
tion problem that minimizes a convex objective function over convex constraints
and integrality restrictions on a subset of the variables. Belotti et al. [2013] and
Bonami et al. [2012] review MI-convex applications and Lubin et al. [2017b] char-
acterize which nonconvex feasible regions are MI-convex-representable. Since
an MI-convex problem without integrality restrictions is just a convex prob-
lem, MI-convex optimization generalizes both mixed-integer linear optimization
(MILP) and convex optimization. This structure also leads to eﬀective branch-
and-bound (B&B) algorithms, which recursively partition the possible values of
the integer variables in a search tree and obtain objective bounds and feasible
solutions from eﬃciently-solvable subproblems.

1.1     Branch-And-Bound Algorithms
A nonlinear B&B (B&B-NL) algorithm for a MI-convex problem solves a nonlin-
ear subproblem that includes all of the convex constraints at every node of the
search tree. The Bonmin solver package [Bonami et al., 2008] implements a B&B-
NL variant by calling the derivative-oracle-based nonlinear programming (NLP)
solver Ipopt to solve the subproblems. The relatively new SCIP-SDP [Gally
et al., 2018] B&B-NL implementation for mixed-integer semidefinite (MISDP)
problems uses a primal-dual conic interior-point solver for the SDP subproblems.
    Typically, B&B-NL methods need to solve a large number of very similar
nonlinear subproblems to near-global optimality and feasibility in order to obtain
accurate objective bounds. Linear optimization (LP) solvers based on the Sim-
plex algorithm are able to rapidly reoptimize after variable bounds are changed
or linear cuts are added, thus typically benefiting from warm-starting much more
so than state-of-the-art NLP or conic solvers. B&B LP outer approximation
(B&B-OA) algorithms take advantage of LP warm-starting by solving a poly-
hedral relaxation of the nonlinear subproblem at every node. Implementations
often take advantage of the speed and stability of advanced MILP branch-and-cut
solvers.
    B&B-OA algorithms diﬀer in how they refine the polyhedral relaxations of the
nonlinear constraints and how they obtain feasible solutions. In a separation-
based algorithm, no nonlinear solver is used. At each node the LP optimal
point is first checked for feasibility for the convex constraints; if the violation
exceeds a positive tolerance, valid cuts separating the point are added to the
LP, otherwise the point may be accepted as a new incumbent if it is integral.1
Quesada and Grossmann [1992] and Leyﬀer [1993] describe subproblem-based
B&B-OA algorithms that solve smooth subproblems at a subset of the nodes.
   1 Commercial mixed-integer second-order cone optimization (MISOCP) solvers use

separation-based algorithms, but also occasionally solve SOCP subproblems to obtain feasible
solutions and fathom nodes. SCIP-SDP oﬀers both B&B-NL and separation-based B&B-OA
methods for mixed-integer semidefinite problems.




                                             3
The subproblems provide points at which cuts based on gradient inequalities
can be derived.2
     Bonami et al. [2008] found that Bonmin’s B&B-OA method generally outper-
forms its B&B-NL method. Since both of these methods rely on NLP subprob-
lems, they frequently fail in the presence of nonsmoothness. Continuous conic
solvers are more numerically robust than derivative-oracle-based NLP solvers
on nonsmooth problems (such as SOCPs and SDPs). For the special case of
MISOCP, Drewes and Ulbrich [2012] propose a conic subproblem-based B&B-
OA algorithm that derives cuts from subgradients satisfying subproblem KKT
optimality conditions, and hence does not require smoothness assumptions.
     Another advantage of conic solvers is that they return simple certificates
proving primal or dual infeasibility or optimality of a primal-dual solution pair
[Permenter et al., 2015]. Using the theory of conic duality, it is possible to
describe an elegant OA algorithm for generic MI-conic problems that uses conic
certificates returned by primal-dual conic solvers, with no need to examine KKT
conditions or solve a second modified subproblem in the case of infeasibility (as
in the algorithm by Drewes and Ulbrich [2012]). Lubin et al. [2016] propose this
idea in an iterative OA algorithm. However a B&B algorithm using a single
search tree, instead of solving a sequence of MILP instances each with their own
search tree, is more flexible and likely to be significantly faster in practice. We
fill this gap with the first conic-certificate-based B&B-OA algorithm.

1.2     Mixed-Integer Conic Form
We use the following general form for a mixed-integer conic (MI-conic) problem:
                          8
                          >
                          >  inf cT x :                                                  (2a)
                          < x2RN
                      M          b     Ax 2 K ⇢ RM                                       (2b)
                          >
                          >
                          :
                                        xi 2 Z               8i 2 JIK,                   (2c)
where K is a closed convex cone, i.e. a closed subset of RM that contains all
conic (nonnegative) combinations of its points [Ben-Tal and Nemirovski, 2001a]:

                 ↵ 1 y1 + ↵ 2 y2 2 K       8↵1 , ↵2    0      8y1 , y2 2 K.               (3)
The decision variables in M are represented by the column vector x 2 RN ,
 so the objective (2a) minimizes a linear function of x subject to (denoted by
‘:’) the constraints (2b) and (2c). The index set of integer decision variables
 is JIK = {1, . . . , I}, so the integrality constraints (2c) restrict only the first I
variables x1 , . . . , xI to the set of integers Z. The conic constraint (2b), which
 restricts the aﬃne transformation b Ax of x to K, is a convex constraint, so
   2 For a convex function f : Rn ! R, the set X = {x 2 Rn : f (x)  0} is convex. If f is

smooth, then given a point x̄ 2 Rn , the following gradient cut yields a polyhedral relaxation
of X :
                                f (x̄) + (rf (x̄))T (x x̄)  0.                            (1)




                                              4
relaxing the integrality constraints (2c) results in a convex conic optimization
problem.
    Any MI-convex problem can be expressed in MI-conic form, by homogenizing
the convex constraints, for example through perspective transformations [Boyd
and Vandenberghe, 2004, Lubin et al., 2016]. Disciplined Convex Program-
ming (DCP) modeling packages such as CVX [Grant and Boyd, 2014], CVXPy
[Diamond and Boyd, 2016], and Convex.jl [Udell et al., 2014] perform conic
transformations automatically, conveniently enabling modelers to access power-
ful conic solvers such as ECOS [Domahidi et al., 2013], SCS [O’Donoghue et al.,
2016], MOSEK [Mosek ApS, 2016], and CSDP [Borchers, 1999].
    Conic solvers recognize the cone K as a Cartesian product of standard prim-
itive cones [Friberg, 2016]. A primitive closed convex cone cannot be written
as a Cartesian product of two or more lower-dimensional closed convex cones.
Lubin et al. [2017a] claim that the following classes of standard primitive cones
are extremely versatile, encoding all of the problems in the Conic Benchmark
Library (CBLIB) compiled by Friberg [2016], and all 333 MI-convex problems
in MINLPLIB2 [Vigerske, 2018].
Linear cones naturally express aﬃne constraints; any mixed-integer linear op-
     timization (MILP) problem can be written in M form using nonnegative,
     nonpositive, and zero cones.
Second-order cones (and rotated-second-order cones) are widely used to model
    rational powers, norms, and geometric means, as well as convex quadratic
    objectives and constraints [Ben-Tal and Nemirovski, 2001a].
Positive semidefinite cones can model robust norms and functions of eigen-
     values [Ben-Tal and Nemirovski, 2001a], and sum-of-squares constraints
     for polynomial optimization problems [Parrilo, 2003].
Exponential cones can model exponentials, logarithms, entropy, and powers,
    as well as log-sum-exp functions that arise from convex transformations of
    geometric programs [Serrano, 2015].
We note that conic representations are useful for constructing tight formulations
for disjunctions or unions of convex sets [Lubin et al., 2017b,c, Vielma, 2018].

1.3    Overview And Contributions
In section 2, we start by reviewing the relevant foundations of conic duality
and certificates. We then introduce the notion of K⇤ cuts, and describe how to
refine LP OAs of conic constraints using certificates obtained from continuous
primal-dual conic solvers. For a MI-conic problem M, we propose the first B&B-
OA algorithm based on conic certificates. We show that our algorithm detects
infeasibility or unboundedness or terminates with an optimal solution in finite
time under minimal assumptions.
    In section 3, we demonstrate that a K⇤ cut from a conic certificate implies
useful guarantees about the infeasibility or optimal objective of an LP OA,


                                       5
suggesting that our algorithm can often fathom a node immediately after solving
the LP rather than proceeding to the expensive conic subproblem solve. We
consider how these guarantees may be lost in the more realistic setting of an LP
solver with a positive feasibility tolerance, and propose a practical methodology
for scaling a certificate K⇤ cut to recover similar guarantees.
    In section 4, we describe how to strengthen the LP OAs by disaggregating K⇤
cuts, and show that this methodology maintains the guarantees from section 3.
We argue for initializing the LP OAs using initial fixed K⇤ cuts, and oﬀer a
procedure for cheaply obtaining separation K⇤ cuts to cut oﬀ an infeasible LP
OA solution. These proposed techniques require minimal modifications to our
algorithm and are practical to implement. In appendix A, we specialize these
techniques for the second-order, positive semidefinite, and exponential cones.
    In section 5, we describe the software architecture and algorithmic imple-
mentation of Pajarito, our open source MI-convex solver.3 This section may be
of particular interest to advanced users and developers of mathematical opti-
mization software. We emphasize that our implementations diverge from the
idealized algorithmic description in section 2, because of our decision to leverage
powerful external mixed-integer linear (MILP) solvers through limited, solver-
independent interfaces. In appendix B, we describe how Pajarito lifts K⇤ cuts
for the second-order cone using an extended formulation, resulting in tighter
LP OAs. In appendix C, we show how Pajarito can optionally tighten OAs for
PSD cone constraints by strengthening K⇤ cuts to rotated second-order cone
constraints, which can be added to an MISOCP OA model.
    In section 6, we summarize computational experiments demonstrating the
speed and robustness of Pajarito. We benchmark Pajarito and several MISOCP
solver packages, and conclude that Pajarito is the fastest and most-reliable open
source solver for MISOCP. Finally, we compare the performance of several of
Pajarito’s algorithmic variants on MI-conic instances involving mixtures of posi-
tive semidefinite, second-order, and exponential cones, demonstrating practical
advantages of several methodological contributions from sections 3 and 4 and
appendix A.


2     A Branch-And-Bound LP Outer Approxima-
      tion Algorithm
For a MI-conic problem M, we propose a branch-and-bound LP outer approxi-
mation (B&B-OA) algorithm, the first such method based on conic certificates.
In section 2.1, we describe the continuous conic subproblems that a nonlinear
branch-and-bound (B&B-NL) algorithm would solve at each node, and review
   3 The new version of Pajarito that we implemented for this paper is the first conic-certificate-

based OA solver. Although Pajarito solver was introduced in Lubin et al. [2016], this early
implementation used NLP solvers instead of primal-dual conic solvers for continuous subprob-
lems, and was built to assess the value of extended formulations by counting iterations before
convergence. To avoid confusing users, we recently moved this old NLP-based functionality
out of Pajarito and into Pavito solver at github.com/JuliaOpt/Pavito.jl.



                                                6
the relevant foundations of conic duality. In section 2.2, we introduce the no-
tion of K⇤ cuts and describe how to refine polyhedral relaxations of the conic
subproblems using information from conic certificates. Finally, we outline our
B&B-OA algorithm in section 2.3, and discuss finiteness of convergence.

2.1     Continuous Subproblems And Conic Duality
Recall from M that the first I variables in x are constrained to be integer. Branch-
and-bound algorithms recursively partition the valid integer assignments, so for
convenience we assume known finite lower bounds l0 2 ZI and upper bounds
u0 2 ZI on the integer variables x1 , . . . xI . At a node of the branch-and-bound
search tree with lower bounds l 2 ZI and upper bounds u 2 ZI on x1 , . . . , xI ,
the natural continuous conic subproblem is C(l, u):
                                8
                                >
                                >      inf        cT x :                              (4a)
                                >
                                >      x
                                >
                                >
                                >
                                <          b      Ax 2 K                              (4b)
                      C(l, u)                li       xi 2 R              8i 2 JIK    (4c)
                                >
                                >
                                >
                                >            ui       x i 2 R+            8i 2 JIK    (4d)
                                >
                                >
                                >
                                :
                                                      x 2 RN ,                        (4e)

where the bound constraints (4c) and (4d) are expressed in conic form using the
nonpositive cone R (the nonpositive reals) and the nonnegative cone R+ (the
nonnegative reals).
    There exist primal-dual conic algorithms for C(l, u) that are powerful in both
theory and practice. The foundation for these methods and for much of this
paper is the elegant theory of conic duality, described by Ben-Tal and Nemirovski
[2001a], Boyd and Vandenberghe [2004]. Recall that the cone K in C(l, u) is a
closed convex cone; we let K⇤ denote the dual cone of K, i.e. the set of points
that have nonnegative inner product with all points in K:

                           K⇤ = {z 2 RM : y T z                   0, 8y 2 K}.           (5)

K⇤ is also a closed convex cone [Boyd and Vandenberghe, 2004]. The standard
conic dual of C(l, u) can be written as C⇤ (l, u):
                           8
                           >
                           >    sup            bT z        lT µ       uT ⌫ :          (6a)
                           >
                           >   z,µ,⌫
                           >
                           >
                           >
                           >                                             z 2 K⇤       (6b)
                           <
                 ⇤
                C (l, u)                                                µ2R    I
                                                                                      (6c)
                           >
                           >
                           >
                           >
                           >
                           >                                             ⌫ 2 RI+      (6d)
                           >
                           >
                           :                           T          0       0      N
                                           c + A z + µ + ⌫ 2 {0} ,                    (6e)

where for ease of exposition we let µ0 = (µ1 , . . . , µI , 0, . . . , 0) 2 RN and similarly
for ⌫ 0 . Note that the nonnegative and nonpositive cones are both self-dual, i.e.


                                                      7
R⇤ = R and R⇤+ = R+ . The zero cone {0} (containing only the origin) is dual
to the free cone R. The variables z in the dual constraint (6b) are associated
with the primal constraint (4b), and similarly for (6c) and (4c), (6d) and (4d),
and (4e) and (6e).
    If the conic primal-dual pair C(l, u)–C⇤ (l, u) is well-posed, then conic duality
can be thought of as a simple generalization of LP duality.4 In particular, the
inf and sup can be replaced with min and max, and the possible status combina-
tions for C(l, u) and C⇤ (l, u) are: both infeasible, one unbounded and the other
infeasible, or both feasible and bounded with equal objective values attained
by optimal solutions. The conditions for well-posedness in conic duality are de-
scribed by Friberg [2016], and are outside the scope of this paper, so we assume
that any primal-dual subproblem we encounter has the well-posed property.
    Friberg [2016] discusses certificates that provide easily-verifiable proofs of
unboundedness or infeasibility of the primal or dual problems or of optimality
of a given pair of primal and dual points. In terms of the primal subproblem
C(l, u), the three possible mutually-exclusive cases and their interpretations are
as follows.
A dual improving ray certifies that C(l, u) is infeasible, via the conic gen-
    eralization of Farkas’ lemma. The improving ray (z̄, µ̄, ⌫   ¯ ) 2 RM +2I of
    C (l, u) is a feasible direction for C (l, u) along which the objective value
     ⇤                                    ⇤

    of any feasible point of C⇤ (l, u) can be improved indefinitely. It satisfies
    the following conditions:

                                       bT z̄       lT µ̄       uT ⌫
                                                                  ¯>0                         (7a)
                                                                           ⇤
                                                                 z̄ 2 K                       (7b)
                                                                 µ̄  0                       (7c)
                                                                 ¯ 0
                                                                 ⌫                            (7d)
                                               T           0      0
                                                       ¯ = 0.
                                           A z̄ + µ̄ + ⌫                                      (7e)

       Clearly, if C⇤ (l, u) itself has a feasible point, then it is unbounded, otherwise
       it is infeasible.5
A primal improving ray and a primal feasible point certifies that C(l, u)
    is unbounded, because the improving ray is a feasible direction along which
    the objective value of the feasible point can be improved indefinitely. The
    improving ray x̄ 2 RN of C(l, u) also implies infeasibility of C⇤ (l, u) and
    satisfies the following conditions:

                                        cT x̄ < 0                                             (8a)
                                         Ax̄ 2 K                                              (8b)
                                          x̄i = 0              8i 2 JIK,                      (8c)
   4 If K is polyhedral, then K⇤ is polyhedral, and hence C(l, u) and C⇤ (l, u) are both LPs.

All LPs are well-posed.
   5 Conditions (7b) to (7e) imply that (z̄, µ̄, ⌫
                                                 ¯ ) is feasible for a modified C⇤ (l, u) problem in
which c = 0.


                                                   8
      and the feasible point x̂ 2 RN of C(l, u) simply satisfies the primal feasi-
      bility conditions (4b) to (4e). Note that if the objective coeﬃcients of the
      continuous variables are all zero (cI+1 = . . . = cN = 0), then conditions
      (8a) and (8c) can never be satisfied, so there cannot be a primal improving
      ray.6

A complementary solution pair certifies optimality for C(l, u) of the primal
    feasible point x̂ 2 RN in the pair (x̂, (ẑ, µ̂, ⌫
                                                     ˆ )), via conic weak duality. The
    dual feasible point (ẑ, µ̂, ⌫
                                 ˆ ) 2 RM +2I is also optimal for C⇤ (l, u), and the
    pair have equal primal and dual objective values:

                                 cT x̂ =    bT ẑ   lT µ̂   uT ⌫
                                                               ˆ.                        (9)

2.2     Dynamic Polyhedral Relaxations
Recall from equation (5) that y 2 K if and only if z T y 0, 8z 2 K⇤ . This
implies that a nonpolyhedral conic constraint b Ax 2 K has the following
equivalent semi-infinite linear representation:

                            z T (b    Ax)     0      8z 2 K⇤ .                          (10)

We refer to a point z 2 K⇤ as a K⇤ point, and call the corresponding linear
constraint z T (b Ax)       0 a K⇤ cut. A K⇤ cut cannot exclude any point x
that satisfies b Ax 2 K, so any finite set of K⇤ cuts defines a valid polyhedral
relaxation of the conic constraint (4b).
    Given a finite set Z ⇢ K⇤ of K⇤ points, consider modifying the subproblem
C(l, u) by relaxing the conic constraint and instead imposing the finite number
of K⇤ cuts implied by Z. We refer to the resulting LP as P(Z, l, u), which we
choose to write in inequality form rather than conic form:
                             8
                             >
                             >    min cT x :                               (11a)
                             >
                             >      x
                             >
                             <
                                           xi li       8i 2 JIK            (11b)
                  P(Z, l, u)
                             >
                             >             xi  ui     8i 2 JIK            (11c)
                             >
                             >
                             >
                             : z T (b Ax) 0           8z 2 Z.              (11d)

    Since P(Z, l, u) and C(l, u) have the same objective function, and the feasible
set of P(Z, l, u) is a polyhedral relaxation of the feasible set of C(l, u), solving
P(Z, l, u) with an LP solver may give us useful information about C(l, u). If
P(Z, l, u) is infeasible, then C(l, u) must be infeasible. If P(Z, l, u) has an
optimal objective value of L, then C(l, u) is either infeasible or has an optimal
objective no smaller than L. In these cases, we may be able to immediately
fathom the node by infeasibility or by bound, or even use a fractional opti-
mal solution for P(Z, l, u) to make a branching decision, without needing to
  6 This matches intuition because if the continuous variables have zero objective coeﬃcients

and the integer variables are bounded, M cannot be unbounded.



                                             9
solve C(l, u). However, if P(Z, l, u) is unbounded, it does not provide useful
information about the status or optimal value of C(l, u).
    An LP solver based on the Simplex algorithm is able to rapidly reoptimize
P(Z, l, u) at each new node, after the integer variable bounds are updated and
any new K⇤ cuts are added. As noted by Skajaa et al. [2013], state-of-the-art
conic solvers benefit much less from warm-starting, so it may be computationally
faster to sacrifice some information about the conic subproblems in order to avoid
some expensive conic subproblem solves.
    In analogy to B&B-OA algorithms based on gradient cuts, we add a new cut
after every infeasible or bounded conic subproblem solve. Our key innovation,
however, is to obtain this cut directly from the conic certificate found by the conic
subproblem solver. Suppose that at some node, a primal-dual conic subproblem
solver yields a dual improving ray (z̄, µ̄, ⌫    ¯ ): from condition (7b), z̄ 2 K⇤ , so z̄
is a K point. Now suppose that the subproblem solver yields a complementary
       ⇤

solution (x̂, (ẑ, µ̂, ⌫
                       ˆ )): by the dual feasibility condition (6b), ẑ 2 K⇤ , so ẑ is a K⇤
point. In both cases, a subvector of the ray or solution for the dual subproblem
C⇤ (l, u) allows us to augment Z ⇢ K⇤ , refining our LP OA model P(Z, l, u).
In section 3, we use conic duality theory to show that these K⇤ cuts derived
from certificates encode important information about conic subproblems into
the subsequent polyhedral relaxations.

2.3     The Conic-Certificate-Based Algorithm
Our conic-certificate-based B&B-OA algorithm for the MI-conic problem M is
outlined in algorithm 1. Recall that M is in minimization form. Algorithm 1
maintains an upper bound U (initially 1), a corresponding best feasible solution
set X (initially empty), and a set of active nodes N of the search tree. A node
(l, u, L) is characterized by the finite variable bound vectors l and u and a lower
bound value L. The node’s lower bound L signifies that all feasible solutions
for M that satisfy the node’s bounds on integer variables have an objective
value of at least L. The node set N is initialized to contain only the root node
(l0 , u0 , 1), where l0 , u0 2 RI are the finite initial global bounds on the integer
variables.
      On line 5, the main loop removes a node (l, u, L) from N . If the node’s
lower bound L is no smaller than the current global best upper bound U , line 7
fathoms the node by bound as it cannot yield a better incumbent. Otherwise,
line 8 solves the node’s LP OA model P(Z, l, u), taking advantage of an LP
warm-start from a previous node.
      If P(Z, l, u) is infeasible, line 10 immediately fathoms the node by infeasibil-
ity. If P(Z, l, u) has an optimal solution x̂, then its optimal objective value is
the tightest lower bound known for C(l, u) (in section 3.1.2, we prove cT x̂ L is
a consequence of the K⇤ cuts), so line 12 updates L to cT x̂. Line 14 fathoms the
node by bound if L is no better than the incumbent value U , otherwise if x̂ is frac-
tional (i.e. it violates an integrality constraint (2c)), line 17 branches on it.7 The
   7 We could instead remove lines 15-17 and solve the conic subproblem even if the LP solution




                                              10
 Algorithm 1: Conic-certificate-based branch-and-bound LP outer approx-
 imation for M.
 1 initialize incumbent solution set X to ?, upper bound U to 1
 2 initialize K point set Z to ?
                ⇤

 3 initialize node list N with root node (l , u , 1)
                                           0   0

 4 while N contains nodes do
 5     remove a node (l, u, L) from N
 6     if lower bound L U then
 7          continue                                  . fathomed by bound
 8      call LP solver on P(Z, l, u)
 9      if get an infeasibility proof then
10          continue                              . fathomed by infeasibility
11      else if get an optimal solution x̂ then
12          update L to cT x̂
13          if L U then
14              continue                               . fathomed by bound
15          else if x̂ is fractional then
16              add branch nodes to N using x̂ and L
17              continue                                         . branched
18      call primal-dual continuous conic solver on C(l, u)
19      if get a dual improving ray (z̄, µ̄, ⌫
                                             ¯ ) then
20          add K⇤ point z̄ to Z
21          continue                                  . fathomed by infeasibility
22      else if get a primal improving ray x̄ and feasible point x̂ then
23          if x̂ is integral then
24              update U to 1
25              break                                       . proven unbounded
26      else if get a complementary solution (x̂, (ẑ, µ̂, ⌫
                                                           ˆ )) then
27         add K⇤ point ẑ to Z
28         update L to cT x̂
29         if L U then
30             continue                                      . fathomed by bound
31         else if x̂ is integral then
32             update X to {x̂} and U to cT x̂
33             continue                                . fathomed by integrality
34      add branch nodes to N using x̂ (fractional) and L
35   return X , U




                                        11
branch procedure strictly partitions the node’s integer bounds l and u by picking
an i 2 JIK : x̂i 2   / Z and adding two child nodes to N : (l, (u1 , . . . , bx̂i c, . . . , uN ), L)
and ((l1 , . . . , dx̂i e, . . . , lN ), u, L).
    If the node is not fathomed or branched on immediately after the LP solve
(before line 18), then P(Z, l, u) is either unbounded or has an optimal solution
x̂ that is integral (i.e. x̂i 2 Z, 8i 2 JIK) with optimal value cT x̂ < U . Then
line 18 solves the conic subproblem C(l, u) with the primal-dual continuous conic
solver. Recall from section 2.1 our assumption that the primal-dual subproblem
pair C(l, u)–C⇤ (l, u) is well-posed, so the conic solver returns one of the three
possible certificates, which we handle as follows.
A dual improving ray on line 19 provides a K⇤ point, which line 20 adds
    to Z (as described in section 2.2). This certificate proves that C(l, u) is
    infeasible, so line 21 fathoms the node by infeasibility.
A primal improving ray and feasible point on line 22 certifies that C(l, u)
    is unbounded. Since the primal improving ray conditions (8a) to (8c)
    are the same for any conic subproblem, every subproblem is infeasible
    or unbounded, so M is either infeasible or unbounded. The incumbent
    solution set must be empty and U = 1. Line 23 checks whether the
    feasible point x̂ is integral. If so, it is a feasible solution for M, so M is
    unbounded and line 25 terminates the main loop.
A complementary solution on line 26 provides a K⇤ point that line 27 adds
    to Z (as described in section 2.2) and an optimal solution x̂ for C(l, u).
    The optimal objective value gives the tightest lower bound known for the
    node, so line 28 updates L to cT x̂, and line 30 fathoms by bound if this
    value is no better than U . Line 31 checks if x̂ is integral, in which case
    it becomes the new incumbent solution for M on line 32, and the node is
    fathomed by integrality on line 33.

     If the node is not fathomed immediately after the conic solve (before line 34),
then x̂ is a feasible solution for C(l, u) that is fractional. L is either 1 (in the
primal improving ray case) or finite (in the complementary solution case), and
is the best known lower bound for the node. Line 34 branches on x̂ using the
same branch procedure we describe above for line 17.
     Since the initial bounds on the integer variables are finite, and the main
loop of algorithm 1 either fathoms each node or strictly partitions its integer
bounds or terminates the algorithm, it follows that algorithm 1 terminates
finitely. From the fact that P(Z, l, u) is a valid polyhedral relaxation of C(l, u),
and from the correctness of our inferences from the subproblem certificates, it is
clear algorithm 1 terminates correctly, under the assumption of well-posed conic
subproblems. On line 35, if U = 1, then M is proven infeasible, otherwise if U
is finite, then X contains an optimal solution for M, otherwise U = 1 and M
is proven unbounded.
is fractional, rather than branching. This variation may perform better if the conic subproblem
solves are quite fast in practice.


                                                 12
    We note that without using the LP P(Z, l, u) (i.e. removing lines 8 to 17
and not creating and augmenting Z on lines 2, 20 and 27), we get a simple conic-
certificate-based B&B-NL algorithm for C(l, u), for which finite termination
guarantees and correctness follow from the same assumptions and arguments.
We have omitted any discussion of node selection or fractional variable selection
for branching. MILP solvers can use LP certificates to make intelligent selections,
and we expect that some of these LP-based criteria are generalizeable to the
conic case, as conic duality theory is a simple extension of LP duality under the
well-posed assumption.


3       Polyhedral Relaxation Guarantees From Conic
        Certificates
Recall from section 2.2 that K⇤ cuts yield valid polyhedral relaxations of the
conic constraint b Ax 2 K, and a certificate K⇤ cut can be obtained directly
from the conic certificate for an infeasible or bounded and feasible subproblem
C(l, u). We demonstrate in section 3.1 that a certificate K⇤ cut implies useful
guarantees about the infeasibility or optimal objective of the LP OAs, suggesting
that algorithm 1 can often fathom a node immediately after solving the LP OA
rather than proceeding to the expensive conic subproblem solve.8 In section 3.2,
we consider how these guarantees may be lost in the more realistic setting
of an LP solver with a positive feasibility tolerance, and propose a practical
methodology for scaling a certificate K⇤ cut to recover similar guarantees.

3.1     Under An Exact LP Solver
We continue to assume well-posedness of every conic subproblem at every node.
We consider what a certificate K⇤ from the conic subproblem C(l, u) at a node
with integer variable bounds l, u implies about the LP OA P(Z, l, u) at a
diﬀerent node with bounds l, u.                                    ˜ ˜
                           ˜ ˜
3.1.1     Certificate Cuts From Dual Improving Rays
Suppose (z̄, µ̄, ⌫
                 ¯ ) is an improving ray of the dual subproblem C⇤ (l, u), certifying
infeasibility of C(l, u). Using properties (7a) to (7e) of this certificate, any point
x 2 RN satisfying the integer variable bounds li  xi  ui , 8i 2 JIK at the new
                                                  ˜          ˜
   8 By similar arguments, we expect that the certificate K⇤ cut may be useful at nearby nodes

for duality based prepossessing such as reduced cost fixing [Gally et al., 2018, sec. 7] or conflict
analysis [Witzig et al., 2017].




                                                13
node also satisfies:

   z̄ T (b   Ax) = bT z̄          xT AT z̄                                                                      (12a)
                         T         T       0           T   0
                                    ¯
                  = b z̄ + x µ̄ + x ⌫                                                                           (12b)
                                                                 X
                   bT z̄ + xT µ̄0 + xT ⌫
                                        ¯0 +                            ((li        xi )µ̄i + (ui    xi )¯
                                                                                                         ⌫i )   (12c)
                                                                 i2JIK
                                                                          ˜                    ˜

                  = bT z̄ + lT µ̄ + uT ⌫
                                       ¯                                                                        (12d)
                      T
                           ˜T       ˜ T                                     T                   T
                  = (b z̄ + l µ̄ + u ⌫  ¯)         l) µ̄ (u u) ⌫ (l  ¯.           (12e)
                                                  ˜              ˜
     From property (7a) of the certificate, bT z̄ + lT µ̄ + uT ⌫
                                                               ¯ < 0. If li  li  ui 
ui , 8i 2 JIK, then (l l)T µ̄ 0 and (u u)T ⌫                                 ˜
                                                  ¯ 0. In this case, the value     ˜
                                                                                   (12e)
                       ˜                    ˜
is negative, so from (12a) to (12e), the certificate K cut z̄ (b Ax)
                                                            ⇤      T
                                                                                    0 is
violated. Therefore, the certificate K⇤ cut from the infeasible subproblem C(l, u)
guarantees infeasibility of any LP OA P(Z, l, u) in the subtree of the node with
integer variable bounds l, u.                  ˜ ˜
     More importantly for algorithm 1, the certificate K⇤ cut is likely to remain
violated at ‘nearby’ nodes outside of this subtree, as the conditions (12a) to (12e)
have a natural interpretation from global sensitivity analysis. Perturbing the
integer variable bounds from l, u to l, u changes the upper bound on z̄ T (b Ax)
through a linear dependence on the ˜values
                                        ˜    µ  0 and ⌫ 0 of the dual variables
in the improving ray of C (l, u).
                            ⇤



3.1.2    Certificate Cuts From Dual Optimal Solutions
Suppose (x̂, (ẑ, µ̂, ⌫
                      ˆ )) is a complementary solution pair for the subproblem
C(l, u), certifying optimality of the solution pair. Using the strong duality con-
ditions (property (9) and feasibility for C(l, u) and C⇤ (l, u)), any point x 2 RN
satisfying the integer variable bounds li  xi  ui , 8i 2 JIK at the new node and
the certificate K⇤ cut ẑ T (b Ax) 0˜ has objective
                                                  ˜      value:

        cT x =   (AT ẑ + µ̂0 + ⌫
                                ˆ 0 )T x                                                                        (13a)
                     T             T           0       0
             =   ẑ Ax                ˆ)
                              x (µ̂ + ⌫                                                                         (13b)
                     T        T                        T         T      0       0
             =   b ẑ + ẑ (b                  Ax)                     ˆ)
                                                               x (µ̂ + ⌫                                        (13c)
                     T        T        0           0
                 b ẑ                ˆ)
                             x (µ̂ + ⌫                                                                          (13d)
                                                           X
                     T        T        0           0
                 b ẑ                ˆ)
                             x (µ̂ + ⌫                           ((li       xi )µ̂i + (ui       xi )ˆ
                                                                                                    ⌫i )        (13e)
                                                           i2JIK
                                                                   ˜                   ˜

             =   bT ẑlT µ̂ uT ⌫
                               ˆ                                                                                (13f)
                  T
                      ˜ T
                            ˜ T                                         T                   T
             = ( b ẑ l µ̂ u ⌫  ˆ ) + (l  l) µ̂ + (u u) ⌫ ˆ            (13g)
                 T                  T
                                          ˜            ˜         T
            = c x̂ + (l l) µ̂ + (u u) ⌫   ˆ.                           (13h)
                         ˜            ˜
   If li  li  ui  ui , 8i 2 JIK, then (l l)T µ̂    0 and (u u)T ⌫ ˆ     0.
           ˜     ˜                            ˜    T              ˜
In this case, the value (13h) is no smaller than c x̂, the lower bound  from
the subproblem C(l, u). Therefore, the certificate K⇤ cut from the feasible


                                                            14
 subproblem C(l, u) guarantees that the optimal value of any LP OA P(Z, l, u)
                                                                               ˜ ˜
 in the subtree of the node with integer variable bounds l, u does not decrease,
                              9
 but may actually improve.
     More importantly for algorithm 1, at ‘nearby’ nodes outside of this subtree,
 the objective bounds implied by the certificate K⇤ cut in the LP OA model are
 likely to remain fairly tight. Perturbing the integer variable bounds from l, u to
 l, u changes the lower bound on cT x through a linear dependence on the values
˜µ ˜ 0 and ⌫ 0 of the dual variables in the complementary solution pair for
 C(l, u).

3.2     Under An LP Solver With A Feasibility Tolerance
So far, we have been assuming that the LP solver computes a solution that satis-
fies all the K⇤ cuts in the LP OAs exactly. In practice, LP solvers based on the
Simplex method (except those that use rational arithmetic) enforce constraints
up to an absolute constraint-wise violation tolerance > 0 (typically set by
the user). Therefore, a more realistic assumption is that any solution returned
by the LP solver does not violate any K⇤ cut by more than , i.e. a K⇤ point
z eﬀectively yields a ‘relaxed K⇤ cut’ z T (b Ax)          . Under this relaxed
condition, we may lose the ‘within-subtree’ guarantees described in section 3.1.
However, noting that any positive scaling of a K⇤ point is still a K⇤ point, we
demonstrate how to recover the infeasibility guarantee from section 3.1.1 exactly,
and the objective bound guarantee from section 3.1.2 to within a given relative
objective gap tolerance. Such an analysis appears to be novel in the MI-convex
literature.

3.2.1    Certificate Cuts From Dual Improving Rays
Suppose (z̄, µ̄, ⌫
                 ¯ ) is an improving ray of the dual subproblem C⇤ (l, u). From
the property (7a) of the certificate and the conditions (12a) to (12e), any point
x 2 RN satisfying the integer variable bounds li  xi  ui , 8i 2 JIK and the
relaxed certificate K⇤ cut condition z̄ T (b Ax)         must satisfy:

                    0 > bT z̄ + lT µ̄ + uT ⌫
                                           ¯         z̄ T (b   Ax)     .                (14)

Therefore, if > 0 is suﬃciently large, the relaxed certificate K⇤ cut condition
fails to enforce the infeasibility guarantee from section 3.1.1.
    However, for a positive multiplier ¯ > 0 satisfying:

                             ¯>                                > 0,                     (15)
                                    bT z̄    lT µ̄     uT ⌫
                                                          ¯
we have ¯ (bT z̄ + lT µ̄ + uT ⌫
                              ¯) <          . Therefore, the relaxed scaled certificate
K⇤ cut condition ¯ z̄ T (b Ax)               recovers the infeasibility guarantee within
   9 If algorithm 1 branches on line 34 after solving a bounded and feasible conic subproblem

to get the tightest lower bound, then when examining a child node, this objective guarantee
ensures the node’s lower bound L does not decrease when we update it to the optimal value
of the LP OA on line 12.


                                             15
the subtree of the node from which the certificate is obtained. Note that the
scaling factor (15) depends only on , problem data, and the certificate for the
infeasible subproblem C(l, u). We can modify algorithm 1 on line 20 to add the
scaled K⇤ point ¯ z̄ to Z.

3.2.2    Certificate Cuts From Dual Optimal Solutions
Suppose (x̂, (ẑ, µ̂, ⌫
                      ˆ )) is a complementary solution pair for the subproblem
C(l, u). From the conditions (13a) to (13h), any point x 2 RN satisfying
the integer variable bounds li  xi  ui , 8i 2 JIK and the relaxed certificate K⇤
cut condition ẑ T (b Ax)          has objective value:

              cT x      bT ẑ + ẑ T (b   Ax)      lT µ̂   uT ⌫
                                                              ˆ   L   .       (16)

Recall L = cT x̂ = bT ẑ lT µ̂ uT ⌫     ˆ is the optimal objective value of C(l, u)
and C⇤ (l, u). Therefore, the relaxed certificate K⇤ cut condition only enforces
the objective guarantee from section 3.1.2 to an absolute tolerance of . In
general, it makes little sense for an objective guarantee to depend on the the LP
solver’s feasibility tolerance.
    Instead, for a relative optimality gap tolerance ✏ > 0, we can easily motivate
a relative objective gap condition such as:

                                    L cT x
                                              ✏.                             (17)
                                     |L| + ✓

Consider a positive multiplier ˆ > 0 satisfying:

                                ˆ                  > 0.                       (18)
                                      ✏(|L| + ✓)

Modifying the conditions (16) for the relaxed scaled certificate K⇤ cut condition
ˆ ẑ T (b Ax)     , we get cT x L        /ˆ . Rearranging, this implies:

                            L cT x
                                                   ✏,                       (19)
                             |L| + ✓   ˆ (|L| + ✓)

so by scaling the certificate K⇤ cut by ˆ , we achieve the relative objective gap
guarantee (17) within the subtree of the node from which the certificate is
obtained. Note that the scaling factor (18) depends only on ✏, , problem data,
and the certificate for the bounded and feasible subproblem C(l, u). We can
modify algorithm 1 on line 27 to add the scaled K⇤ point ˆ ẑ to Z.


4       Tightening Polyhedral Relaxations
In section 4.1, we outline a two-stage procedure for disaggregating K⇤ cuts to
get stronger polyhedral relaxations, and show how to maintain the certificate
K⇤ cut guarantees from section 3. In section 4.2, we argue for initializing the


                                          16
polyhedral relaxations using initial fixed K⇤ cuts, and in section 4.3, we describe
a procedure for cheaply obtaining separation K⇤ cuts to cut oﬀ an infeasible LP
OA solution. All of our proposed techniques for tightening the LP OAs require
minimal modifications to algorithm 1 and are practical to implement.

4.1     Extreme Ray Disaggregation
Consider a set of K⇤ points Z = {z 1 , . . . , z J } ⇢ K⇤ . By aggregating the corre-
sponding K⇤ cuts, we see they imply infinitely many K⇤ cuts:

                          z T (b    Ax)      0        8z 2 cone(Z),                        (20)

where cone(Z) is the conic hull of Z, i.e. the set of conic (nonnegative) combi-
nations of z 1 , . . . , z J :

                cone(Z) = {↵1 z 1 + · · · ↵J z J : ↵1 , . . . , ↵j   0} ⇢ K⇤ .             (21)

Thus for a redundant K⇤ point z J+1 2 cone(Z), the polyhedral relaxation of
the conic constraint b Ax 2 K implied by Z [ {z J+1 } is no stronger than
that implied by Z alone. An extreme ray of K⇤ is a point z 2 K⇤ that cannot
be written as a nontrivial conic combination of other points in K⇤ that are not
positive rescalings of z. To maximize the eﬃciency of our polyhedral relaxations,
we propose adding only extreme rays of K⇤ to the K⇤ point set Z maintained
by algorithm 1.
    Recall from section 1.2 that our closed convex cone K is encoded as a Carte-
sian product K = K1 ⇥ · · · ⇥ KK of standard primitive cones K1 , . . . , KK (e.g.
nonnegative, second-order, exponential, and positive semidefinite cones). A
primitive closed convex cone cannot be written as a Cartesian product of two
or more lower-dimensional closed convex cones [Friberg, 2016]. If K is separable,
then its dual cone K⇤ is also separable:

                      K⇤ = (K1 ⇥ · · · ⇥ KK )⇤ = K1⇤ ⇥ · · · ⇥ KK
                                                                ⇤
                                                                  .                        (22)

We exploit this separability and our understanding of the structure of the stan-
dard primitive cones to disaggregate a K⇤ point z into extreme rays of K⇤ .
   First, we note that z = (z̃ 1 , . . . , z̃ K ) 2 K⇤ , where z̃ k 2 Kk⇤ , 8k 2 JKK.
Second, for each k 2 JKK, we disaggregate z̃ k into extreme rays of the primitive
standard dual cone Kk⇤ . This step is trivial for linear cones. For second-order,
positive semidefinite, and exponential cones, we describe practical computational
                                                                          P
procedures for dual disaggregation in appendix A.10 We have z̃ k = j2JJk K z̃ k,j ,
where z̃ k,j 6= 0 is an extreme ray of Kk⇤ , for all j 2 JJk K. We choose these
extreme rays so that none is a positive scaling of another, and Jk does not
exceed dim(Kk⇤ ). Note that Jk = 0 if z̃ k = 0.
   For some k 2 JKK and j 2 JJk K, consider the point z k,j = (0, . . . , 0, z̃ k,j , 0, . . . , 0),
which is nonzero only on the elements corresponding to the kth primitive dual
  10 For example, if K is a positive semidefinite cone, we disaggregate z̃ k 2 K⇤ by performing
                      k                                                         k
an eigendecomposition on it; see appendix A.3.2.


                                                 17
cone. Since any cone contains the origin 0, and z̃ k,j 2 Kk⇤ , z k,j 2 K⇤ by equation
(22). Furthermore, since z̃ k,j is an extreme ray of Kk⇤ , it cannot be written as
a nontrivial sum of extreme rays of Kk⇤ , and so z k,j cannot be written as a
nontrivial sum of extreme rays of K⇤ . Thus z k,j is an extreme rayPof K⇤ .
    Our two-stage disaggregation procedure for z 2 K⇤ yields              k2JKK Jk 
dim(K) = M extreme rays of K⇤ :
                                     X X
                                z=            z k,j .                            (23)
                                         k2JKK j2JJk K

Besides adding potentially multiple K⇤ points to Z, no modifications are needed
to the description of algorithm 1. Since z is clearly contained in the conic hull
of these K⇤ points, there is no loss of strength in the polyhedral relaxations, so
the certificate K⇤ guarantees from section 3.1 are maintained. The polyhedral
relaxations are potentially much tighter, improving the power of the LP OA for
fathoming a node by infeasibility or objective bound without proceeding to an
expensive conic subproblem solve.11
    We can also recover the guarantees from section 3.2 for an LP solver with
a feasibility tolerance > 0. We assume z is a certificate K⇤ point that has
already been scaled accordingPto section 3.2. After disaggregating z, we scale
each extreme ray up by J = k2JKK Jk before adding it to Z. The J relaxed
scaled disaggregated K⇤ cut conditions are:

                   (Jz k,j )T (b    Ax)               8k 2 JKK, j 2 JJk K.                  (24)

Summing and using equation (23), and dividing by J, we see that these conditions
imply the relaxed scaled original K⇤ cut condition z T (b Ax)         .

4.2     Initial Fixed Polyhedral Relaxations
We can modify algorithm 1 on line 2 to initialize a nonempty set Z of initial
fixed K⇤ extreme rays that are not derived from subproblem certificates, but
depend only on the geometry of K⇤ . If K is a separable product of standard
primitive cones, we can obtain initial fixed K⇤ extreme rays by treating each
primitive cone constraint separately. In particular, a linear cone constraint need
not be relaxed at all, since it is equivalent to one K⇤ cut (for a nonnegative
or nonpositive cone) or two K⇤ cuts (for the zero cone). In appendix A, we
describe simple sets of initial fixed K⇤ extreme rays for second-order, positive
semidefinite, or exponential primitive cones.12 We show in appendix A how
knowledge of the initial fixed K⇤ extreme rays allows us to tailor our extreme ray
disaggregation procedures from section 4.1 for certificate K⇤ points to further
  11 The LP solver may need to deal with more cuts at nodes visited early in the search tree,

but is ultimately likely to need to examine fewer nodes overall and solve fewer expensive conic
subproblems, so the tradeoﬀ can be worthwhile.
  12 For example, for a positive semidefinite cone, we use the extreme rays of the polyhedral cone

of diagonally dominant symmetric matrices as initial fixed K⇤ extreme rays; see appendix A.3.1.




                                               18
increase the strength of the polyhedral relaxations and reduce redundancy in
Z.13

4.3     Separation Of Infeasible Points
Inspired by separation-based OA algorithms, we can modify algorithm 1 on
line 16 to add separation K⇤ points to Z that cut oﬀ a fractional optimal LP
solution x̂ that violates the conic constraint, right before branching on x̂. We
show that a separation K⇤ point exists when b Ax̂ 2    / K. Since K is closed and
convex, there exists a hyperplane (z, ✓) that separates ŷ = b Ax̂ from K, i.e.
z T ŷ < ✓ and z T y ✓, 8y 2 K. Since the problem inf y2K z T y is homogeneous
(as K is a cone) and the optimal value is bounded below by finite ✓, the optimal
value must equal zero. So ✓  0, implying z T ŷ < 0 and z T y 0, 8y 2 K. Thus
z 2 K⇤ (by definition (5) of K⇤ ), and it implies a K⇤ cut that separates x̂ from
the feasible set of the conic constraint.
     A separation K⇤ point may fail to improve the objective lower bound from
the LP OA, and does not in general possess the sort of guarantees from section 3
that a certificate K⇤ point implies. However, deriving a separation K⇤ point can
be much cheaper than solving a continuous conic subproblem. If K is a separable
product of standard primitive cones, we can obtain separation K⇤ extreme rays
easily by treating each primitive cone constraint separately. In appendix A, we
describe practical computational methods for obtaining separation K⇤ extreme
rays for primitive conic constraints involving second-order, positive semidefinite,
or exponential cones.14


5     Pajarito Solver And Related Software
We describe the software architecture and algorithmic implementation of Pa-
jarito, our open source MI-convex solver.15 This section may be of particular
interest to advanced users and developers of mathematical optimization software.
We emphasize that our implementations diverge from the idealized description of
algorithm 1 in section 2.3, because of our decision to leverage powerful external
mixed-integer linear (MILP/MIP) solvers through limited, solver-independent
interfaces. Developers of MI-conic software with low-level control of the MIP
search tree are able to implement features of algorithm 1 that we are not capable
of in Pajarito.
  13 However, to be able to recover the guarantees from section 3.2 under an LP solver with

a feasibility tolerance, we would need the ability to dynamically scale up the initial fixed K⇤
points.
  14 For example, we obtain separation K⇤ extreme rays for a point that violates a positive

semidefinite cone constraint by performing an eigendecomposition on it; see appendix A.3.3.
  15 In Pajarito’s readme file (github.com/JuliaOpt/Pajarito.jl) we provide more guidance on

the recommended ways of using the solver, as well as default options and tolerances.




                                              19
5.1     Julia And MathProgBase
Pajarito is the first MI-convex solver written in the relatively young Julia lan-
guage [Bezanson et al., 2017]. MI-convex solvers such as ↵-ECP, Artelys Knitro,
Bonmin, DICOPT, FilMINT, MINLP_BB, and SBB, which are reviewed by
Bonami et al. [2012], are to our knowledge written in C, C++, or Fortran. Julia
is a high-level programming language that can match the performance of these
lower-level languages for writing solvers with much less boilerplate code [Lubin
and Dunning, 2015]. Pajarito’s compact codebase is thoroughly commented,
and conveniently reusable and extensible by other researchers. We implement
an extensive testing infrastructure with hundreds of unit tests. Since Pajarito’s
first release, several other MINLP solvers have been written in Julia and are
available through MathProgBase, such as POD [Nagarajan et al., 2017], Juniper
[Kröger et al., 2018], and Katana.16
     Pajarito is integrated with the powerful MathProgBase abstraction layer.
MathProgBase is a standardized API in Julia for interacting with optimization
solvers, designed in part to allow the user to write solver-independent code.17 The
breadth of problem classes covered by MathProgBase is described at juliaopt.org
and distinguishes it from similar abstraction layers such as OSI [Saltzman et al.,
2004], a COIN-OR library in C++. It includes specifications for continuous
and mixed-integer solvers that use linear/quadratic, conic, or oracle-based NLP
(nonlinear programming) forms.
     In section 5.2, we describe accessing Pajarito through MathProgBase’s conic
interface (see top of figure 1). The user specifies external MIP and continuous
primal-dual conic solvers (including solver options) from the available solvers
(i.e., those accessible though MathProgBase) and passes each solver object as an
option into a function that creates a Pajarito solver object. In section 5.3, we
summarize Pajarito’s main algorithmic implementations. Pajarito uses the mod-
eling package JuMP to conveniently build and manage the external MIP solver’s
OA model. JuMP itself interacts with the MIP solver via MathProgBase’s lin-
ear/quadratic interface (see bottom right of figure 1). To solve a continuous
conic subproblem for a conic certificate, Pajarito calls the external primal-dual
conic solver through the conic interface (see bottom left of figure 1).18

5.2     Accessing Pajarito
Pajarito’s use of conic form is a significant architectural diﬀerence from most
existing MI-convex solvers, which interact with a MI-convex instance almost
exclusively through oracles to query values and derivatives of the constraint and
objective functions. MathProgBase conic form can be described compactly from
a constraint matrix in sparse or dense format, right-hand side and objective
  16 See github.com/lanl-ansi/POD.jl, github.com/lanl-ansi/Juniper.jl, and github.com/lanl-

ansi/Katana.jl.
  17 MathProgBase is being replaced by a redesigned API, MathOptInterface. The process of

building Pajarito has motivated many of the planned improvements in MathOptInterface.
  18 MathProgBase documents the conic and linear/quadratic interfaces at mathprog-

basejl.readthedocs.io/en/latest. JuMP is documented at juliaopt.org/JuMP.jl/0.18/.


                                           20
                                MI-convex model:
                           CBF, Convex.jl, CVXPY, JuMP


                                     conic interface


                                    MI-conic solver:
                                        Pajarito

                                              linear/quadratic interface
                  conic interface
                                                   (through JuMP)

    Continuous solver:                                           MILP solver:
      CSDP, ECOS,                                             CBC, CPLEX, GLPK,
    MOSEK, SCS, SDPA                                          Gurobi, MOSEK, SCIP

               Figure 1: Pajarito’s integration with MathProgBase.


coeﬃcient vectors, variable and constraint cones expressed as lists of standard
primitive cones (1-dimensional vector sets) with corresponding ordered row in-
dices, and a vector of variable types (each continuous, binary, or general integer).
In addition to the basic linear cones (nonnegative, nonpositive, zero, and free
cones), Pajarito recognizes three standard primitive nonpolyhedral cones intro-
duced in section 1.2: exponential cones (see appendix A.1), second-order cones
(see appendix A.2), and positive semidefinite cones (see appendix A.3).19
    Friberg [2016] designed the Conic Benchmark Format (CBF) as a file for-
mat originally to support mixed-integer second-order cone (SOCP) and positive
semidefinite cone (SDP) instances. In collaboration with Henrik Friberg, we
extended the format to support exponential cones in Version 2, and developed
a Julia interface ConicBenchmarkUtilities.jl to provide utilities for translating
between CBF and MathProgBase conic format.20 One may use Pajarito to
solve any instance in the Conic Benchmark Library (CBLIB), which contains
thousands of benchmark problems from a wide variety of sources.
    Lubin et al. [2016] demonstrate that all 333 known MI-convex instances in
MINLPLib2 [Vigerske, 2018] are representable with linear, second-order, expo-
nential, and power cones. Since a power cone constraint is representable with
linear and exponential cone constraints, Pajarito can be used to solve any of
the MI-convex instances in MINLPLib2. We translated 115 instances from the
MINLPLIB2 library to CBF and contributed them to CBLIB.21 Many of the
  19 As we note in appendix A.2, Pajarito also recognizes rotated second-order cones, but for

simplicity converts them to second-order cones during preprocessing.
  20 Pajarito’s extensive unit tests rely on small example instances loaded from CBF files.
  21 Lubin et al. [2016] first translated these instances from the MINLPLIB2 library into Con-

vex.jl models. We used ConicBenchmarkUtilities.jl to translate these to CBF. The instances,
available at github.com/mlubin/MICPExperiments, are 48 ‘rsyn’ instances, 48 ‘syn’ instances,
6 ‘tls’ instances, 12 ‘clay’ instances, and the challenging ‘gams01’ instance.



                                             21
MINLPLIB2 instances have tiny values artificially-introduced in order to work
around potential numerical issues with smooth derivative-based NLP solvers
[Günlük and Linderoth, 2012], which we manually removed before converting to
conic form. For example, the instance ‘rsyn0805h’ has a constraint:
         ✓                    ✓                 ◆◆
              x289       6              x285
                           log 1 +                 (10 6 + b306 )  0,   (25)
           10 6 + b306   5          10 6 + b306

where b306 , x285 , x289 are scalar variables. Without the artificial 10 6 values, a
conic encoding of the NLP constraint (25) in terms of the exponential cone E is:

                             (b306 + x285 , b306 , 5/6 x289 ) 2 E.                         (26)
    Within Julia, the modeling packages JuMP [Dunning et al., 2017] and Con-
vex.jl [Udell et al., 2014] each provide a convenient way for users to specify
MI-convex problems, call Pajarito solver, and interpret solutions. JuMP is par-
ticularly useful for a large, sparse problem involving complex indexing schemes for
variables, expressions, or constraints. It eﬃciently builds a MathProgBase conic
form representation of a problem involving second-order or positive semidefinite
cones, but currently does not recognize exponential cones.
    Convex.jl, unlike JuMP, is a Disciplined Convex Programming (DCP) mod-
eling package. It defines a list of atoms for the user to model a MI-convex
problem with and performs automatic verification of convexity of the continuous
relaxation by applying simple composition rules described by Grant et al. [2006].
It converts the problem into a MI-conic instance in MathProgBase conic form
through epigraph and perspective transformations that introduce additional
variables and constraints in conic form using only the standard primitive cones
recognized by Pajarito. CVXPY [Diamond and Boyd, 2016] is a Python-based
DCP modeling package analogous to Convex.jl. In collaboration with Steven
Diamond and Baris Ungun, we developed cmpb.jl (github.com/mlubin/cmpb),
a prototype C API to MathProgBase that enables Pajarito to be called on a
problem modeled with CVXPY.
    We illustrate Convex.jl and JuMP modeling using a simple MI-convex exam-
ple described by Boyd and Vandenberghe [2004, ch. 7.5]: ‘E-optimal experimental
design’.22 While we can solve E-optimal experimental design exactly using Pa-
jarito, Boyd and Vandenberghe [2004, ch. 7.5] choose to relax the integrality
constraints in order to use a continuous convex solver before rounding the frac-
tional solution heuristically. To begin, we set up the Pajarito solver object using
a GLPK MILP solver object and a SCS conic solver object, each with internal
options set. Pajarito performs a sanity check on the combination of options and
solvers specified.23 Next, we model and solve the problem using Convex.jl as
  22 More Pajarito examples can be found at github.com/JuliaOpt/Pajarito.jl/blob/master/examples.
  23 MathProgBase does not attempt to provide an abstraction for solver parameters like

convergence tolerances. In cases where we need certain tolerances on the continuous conic
and MIP solvers in order for Pajarito to converge to a requested tolerance, it is the user’s
responsibility to set these tolerances. For example, we ask users to manually adjust the MIP
solver’s linear feasibility tolerance and integer feasibility tolerance for improved convergence
behavior. These cases are documented in Pajarito’s readme file.


                                              22
follows, where p, m, n 2 R and V 2 Rn⇥p are problem data. Alternatively, we
model and solve the problem using JuMP as follows. Pajarito manipulates the
conic data and performs sanity checks. We refer to the resulting preprocessed
representation of the instance as M. After Pajarito executes one of the OA
algorithms described in section 5.3 on M, the user can use Convex.jl or JuMP to
conveniently query information such as Pajarito’s solve status, objective bound,
objective value, and solution.

5.3     Basic Algorithmic Implementations
We discuss the main conic-certificate-based methods Pajarito uses to solve the
preprocessed MI-conic model M. We omit many options, enhancements, and
numerical details that can be understood from the Pajarito readme file and
from browsing the high-level Julia code and comments.24 In section 5.3.1, we
summarize the initialization procedure for the OA model, an MILP relaxation
of M that Pajarito constructs and later refines (with extreme ray K⇤ cuts) using
JuMP. In section 5.3.2, we describe the ‘iterative’ method, an extension of
the simple sequential OA algorithm by Lubin et al. [2017a]. In section 5.3.3,
we describe the ‘MIP-solver-driven’ (MSD) method, so-called because it relies
on the power of the branch-and-cut MIP solver to manage convergence in a
single tree. Since MathProgBase’s solver-independent abstraction for MIP solver
callbacks is designed primarily around shared behavior between CPLEX and
Gurobi, Pajarito is limited to interacting with the MIP solver through a lazy cut
callback function and a heuristic callback function. Although the MSD method
is generally much faster than the iterative method, the latter may be used with
MILP solvers for which callback functionality is unavailable or unreliable.

5.3.1    Initializing The MIP OA Model
We first solve the continuous relaxation of M (in which only the integrality con-
straints are relaxed), using the primal-dual conic solver (see top of figure 2).25
If the conic solver indicates this relaxation is infeasible, then M must be infea-
sible, so we terminate with an ‘infeasible’ status. If the conic solver returns a
complementary solution pair, the optimal value gives an objective lower bound
L > 1 for M. Otherwise, we set L = 1. We initialize the objective upper
bound U for M to 1.
    Using JuMP, we build the initial OA model, adding the variables and in-
tegrality constraints and setting the objective (see bottom of figure 2). We
then add initial fixed cuts for each primitive cone, as we describe in section 4.2.
Primitive linear cone constraints are imposed entirely (as equivalent LP equality
   24 For explaining computational experiments, section 6.3 briefly introduces several other

algorithmic variants that we do not discuss here, such as separation-based methods that do
not utilize conic certificates.
   25 The conic relaxation is analogous to the first node subproblem in algorithm 1, but without

finite integer variable bounds. We preprocess this conic model slightly to tighten any non-
integral bounds on the integer variables.




                                              23
or inequality constraints), and for each primitive nonpolyhedral cone, we add a
small number of initial fixed cuts (defined in appendix A).
    A complementary solution pair from the conic relaxation solve yields a K⇤
point, so we perform an extreme ray disaggregation from section 4.1 and add
certificate cuts for each primitive nonpolyhedral cone (using the procedures in
appendix A). These continuous relaxation certificate cuts technically guarantee
that the root node of the OA model has an optimal value no smaller than L.26
This is important because we cannot handle unboundedness of the OA model.

                        solve continuous relaxation                infeasible


               let U = 1, L = relaxation objective value


             build MILP OA model, add initial fixed cuts,
                    add relaxation certificate cuts


                    Figure 2: Pajarito’s OA model initialization.


5.3.2    Iterative Method
The iterative method, following initialization in figure 2, is outlined in figure 3.
At each iteration of the main loop, Pajarito solves the current OA model using
 the MIP solver.27 If the OA model is infeasible, M must be infeasible, so we
 terminate with an ‘infeasible’ status. If it is unbounded, Pajarito fails with
 an ‘OA fail’ error status, as we are unable to handle unbounded rays. If the
 MIP solver returns an optimal solution to the OA model, this OA solution
 satisfies the integrality constraints and initial fixed cuts, but in general not all
 of nonpolyhedral primitive cone constraints. The MIP solver’s objective bound
 provides a lower bound for M, so we update L. Pajarito terminates with an
‘optimal’ status if the relative optimality gap condition (17) on L, U is satisfied.28
     If after solving the OA model we have an optimal OA solution and the
 objective bounds haven’t converged, we check whether the OA sub-solution on
 the integer variables has been encountered before. If so, we check the conic
 feasibility of the OA solution. We calculate the absolute violation on each
 primitive nonpolyhedral cone constraint as the violation of the appropriate
 separation cut (defined in appendix A). If the worst absolute violation does not
 exceed Pajarito’s feasibility tolerance (set by the user), then the OA solution
  26 This can be seen from a simple modification of the complementary solution case polyhedral

relaxation guarantee we prove in section 3.1.2, with trivial integer variable bounds.
  27 We suggest the user set the MIP solver’s relative optimality gap tolerance to its smallest

possible value.
  28 Pajarito uses ✓ = 10 5 (to avoid division by 0). The gap tolerance ✏ > 0 is specified by

the user, but defaults to 10 5 .


                                              24
is considered feasible. In this case, since the solution is optimal for the OA
model, we can consider it optimal for M, so we update the incumbent and upper
bound and terminate the solve immediately. If the OA solution is not considered
feasible, we add all of the separation cuts that are (significantly) violated to the
OA model.
    If the integer sub-solution has not already been encountered at a previous
iteration, then we solve a continuous conic subproblem in which the integer
variables are fixed to their values in the integer sub-solution. This subproblem is
analogous to C(l, u) from section 2.1, with l = u.29 Since it is more constrained
than the OA model, the conic subproblem is bounded or infeasible. If the conic
subproblem solver fails to return a certificate, we backtrack and perform the
separation procedure (as if the integer sub-solution repeated). Otherwise, we
scale the certificate’s dual solution or dual ray according to section 3.2 (using the
tolerance values set as Pajarito options), then disaggregate the scaled K⇤ point
and add extreme ray certificate cuts to the OA model (as we described for the
continuous relaxation certificate in section 5.3.1). In the case of a complementary
solution pair, the primal solution yields a feasible point for M, since it satisfies
both the integrality and conic constraints. If it has an objective value better than
U , we update U and the incumbent solution and check the relative optimality
gap condition again.30
    After adding separation or certificate cuts, we warm-start the MIP solver
with our incumbent and re-execute the main loop. The procedure in figure 3 is
iterated until L and U converge or the MIP solver detects infeasibility.31 Note
that since we only add cuts to the OA model on every loop, if the first OA model
is bounded, then all subsequent (refined) OA models are bounded or infeasible,
and the sequence of lower bounds L is nondecreasing.32

5.3.3     MIP-Solver-Driven Method
The MSD method, following initialization in figure 2, is outlined in figure 4. As
 in the iterative method, Pajarito returns an ‘OA fail’ status if the MIP solver
 detects unboundedness (as we are unable to handle unbounded rays), or an
‘infeasible’ status in the case of infeasibility.33 The MIP-solver-independent call-
  29 In preprocessing, we remove any subproblem equality constraints that eﬀectively have no

variables when an integer sub-solution is fixed. For eﬃcient loading of the subproblem data
at each iteration, we only change the constant vector b of the preprocessed conic subproblem,
as this is the only data that changes.
  30 Conic solvers typically do not use an absolute primitive constraint-wise feasibility tolerance,

as Pajarito does for checking feasibility of OA solutions for the conic constraint. Our incumbent
may not satisfy this notion of feasibility, since we do not perform a feasibility check on the
conic solver’s primal subproblem solutions.
  31 If the user sets a time limit, Pajarito may terminate with the status ‘user limit’. Pajarito

sets the time limit on each MIP or conic solve to the remaining time. Note that the vast
majority of Pajarito execution time is spent in MIP or conic solves.
  32 In case of failures of strong duality at some conic subproblems, Pajarito may fail to

converge, as there exists no finite set of cuts that can tighten the lower bound suﬃciently to
meet the upper bound. See Lubin et al. [2016] for a discussion of strong duality in OA.
  33 If the user sets a time limit, Pajarito sets a time limit on the MIP solver, and terminates

with a ‘user limit’ status if this limit is reached.


                                                25
                                                                           infeasible
                                       solve OA model
                                                                            OA fail

                                 let L = objective bound;
                                                                           optimal
                                      L, U converged?              yes
                                                no
                              integer sub-solution repeated?

                                          no         yes
                 solve subproblem; feasible?                solution conic feasible?
                                 yes           no          no        yes

                  update U and incumbent                   update U and incumbent


                     add certificate cuts                       add separation cuts


                          warm-start OA model with incumbent

          Figure 3: Pajarito’s iterative method, following initialization.


back interface allows us to pass in lazy cuts in during a lazy callback and feasible
solutions during a heuristic callback, however we cannot exert any control over
branching decisions, node selection, fathoming, or node lower bound updating.
    The MIP solver calls the lazy callback function whenever it finds an integer-
feasible OA solution at a node. During a lazy callback, we first check whether the
integral OA solution from the MIP solver is repeated. If so, we derive separation
cuts to add as lazy constraints; if none can be added, the MIP solver considers
the solution feasible and may update its incumbent. If the integer sub-solution
is repeated, we solve a new (bounded or infeasible) conic subproblem. Since
we lack the ability to query the node’s integer variable bounds, we only solve
subproblems with fixed integer sub-solutions, as in the iterative method. If the
conic solver returns a certificate, we scale and disaggregate the K⇤ point (as
we described for the iterative method in section 5.3.2), and add extreme ray
cuts as lazy constraints.34 In the case of a complementary solution pair, the
primal solution yields a feasible point for M, which we store. During a heuristic
callback, if there is a stored feasible solution to M that has never been added
as a heuristic solution, we add it.
    Since there are no guarantees on when or how frequently the MIP solver
  34 The MIP solver is not guaranteed to respect the cuts that we add, and we may need to

re-add the same cuts during multiple lazy callbacks (unlike in the iterative method, where cuts
previously added are respected). We actually store a dictionary from the integer sub-solution
to the cuts. For each repeated integer sub-solution, we re-add these saved certificate cuts, in
addition to the new separation cuts.


                                               26
calls the heuristic callback function, we may not be able to indirectly update the
MIP solver’s incumbent and upper bound when we are able to. Partly for this
reason, Pajarito maintains its own upper bound and incumbent (not illustrated
in figure 4, which we update during lazy callbacks. During each lazy callback,
we ask the MIP solver for its lower bound and check our relative optimality gap
condition (as we described for the iterative method). If the condition is met,
we force the MIP solver to terminate early. In this case, or if the MIP solver
terminates with an optimal solution and we verify that the relative optimality gap
condition is met, we return our incumbent solution with an ‘optimal’ status.35

                                                                          infeasible
           heuristic callback
                                        call branch-and-cut
          add stored solution                                              OA fail
                                        solver on OA model
                                                    integral               optimal
             lazy callback                          solution

                                   integer sub-solution repeated?

                                              no       yes
                   solve subproblem; feasible?               solution conic feasible?

                             yes no                                      no

          store solution        add certificate cuts           add separation cuts


Figure 4: Pajarito’s MIP-solver-driven (MSD) method, following initialization.


5.4     Some Advanced Algorithmic Enhancements
We conclude with several key optional OA enhancements we implemented in
Pajarito. First, Pajarito by default uses an extended formulation for each second-
order cone constraint. Vielma et al. [2017] demonstrate on a testset of mixed-
integer second-order cone (MISOCP) problems that OA algorithms tend to
converge much faster when using this extended representation for each second-
order cone constraint.36 In appendix B, we describe how to lift a K⇤ cut for the
second-order cone into K⇤ cuts for the extended formulation. This technique
also allows us to describe a much more economical set of initial fixed K⇤ cuts
for the second-order cone.
    Second, Pajarito can optionally use a MISOCP OA model instead of a MILP
OA model. There exist several powerful MISOCP solvers that can be used, or
  35 Note the user is responsible for setting the desired relative optimality gap tolerance on

both the MIP solver and on Pajarito directly.
  36 DCP modeling software implementations such as Convex.jl do not perform this transfor-

mation because they are simply designed to access conic solvers. Pajarito keeps the original
second-order cone formulation in the conic subproblems because conic solvers are likely to
perform better with this representation than with the higher-dimensional extended formulation.


                                             27
Pajarito itself may be used. Since a second-order cone constraint can imply an
infinite number of K⇤ cuts, Pajarito can achieve tighter relaxations of the conic
constraint in the OA model. Of course, this can only make practical sense for
certain types of problems that aren’t pure MISOCP. One potential use case
is where the MI-conic problem has second-order cones as well as exponential
and/or positive semidefinite cones, but the only stable and eﬃcient continuous
conic solvers we have access to are for SOCP problems. In this case, we can
use Pajarito with the SOCP solver as an MISOCP solver, and pass this into a
second Pajarito solver that uses a conic solver for mixed-cone problems. This
arrangement helps minimize the number of calls to the less-eﬀective conic solver.
Another use case is for problems involving positive semidefinite cone constraints.
We demonstrate in appendix C how to strengthen K⇤ cuts for PSD constraints
to rotated-second-order cone constraints.37


6     Computational Experiments
Our computational experiments demonstrate the speed and robustness of our
open source MI-conic solver Pajarito. As we emphasize in section 5.3, our algo-
rithmic implementations diﬀer from the description of algorithm 1, because of our
practical decision to use branch-and-cut MILP solvers through a limited, solver-
independent interface. In section 6.1, we summarize our metrics for comparing
the practical performance of diﬀerent MI-conic solvers and describe our presen-
tation of tables and performance profile plots. In section 6.2, we benchmark
Pajarito (version 0.5.1) and several open source and commercial mixed-integer
second-order cone (MISOCP) solver packages accessible through MathProgBase
on a MISOCP library, and conclude that Pajarito is the fastest and most-reliable
open source solver for MISOCP. In section 6.3, we compare the performance
of several of Pajarito’s algorithmic variants on MI-conic instances involving
mixtures of positive semidefinite, second-order, and exponential cones, demon-
strating practical advantages of the methodological extensions we describe in sec-
tions 3 and 4 and appendix A. The scripts and data we use to run our experiments
are available in the supplement github.com/chriscoey/PajaritoSupplement.

6.1     Presentation Of Results
We define a ‘solver’ as a MathProgBase solver object given a particular complete
set of algorithmic options.38 We define an ‘instance’ as a particular MI-conic
problem (stored in CBF format; see section 5.2) that is known to be feasible
and bounded (but an optimal solution or the optimal objective value is not
necessarily known). For a particular instance, a solver may return a ‘solution’,
  37 For the MSD method, since most MISOCP solvers don’t currently allow adding lazy

quadratic constraints, only the initial fixed cuts can be strengthened in this way.
  38 Each solver we test is deterministic, i.e. it performs consistently across diﬀerent runs on a

particular dedicated system.




                                               28
which is a vector of real floating point numbers representing an assignment of
the variables of the instance (not necessarily feasible for the constraints).
   First, we compare the performances of a group of MI-conic solvers on a
particular testset of instances by counting the number of instances for which
each solver returns and apparently proves ‘approximate optimality’ of a solution.
To be more precise, we use the following four categories to characterize a solver’s
apparent success or failure on an instance.
ex (exclude) means either the solver incorrectly claims the instance is infeasible
     or unbounded, or the solver returns a solution it claims is approximately-
     optimal but we detect one of the following inconsistencies.
          • The solution significantly violates at least one primitive cone con-
            straint or integrality constraint.39
          • The relative objective gap condition (equation (17)) for optimality is
            significantly violated.40
          • The objective value or objective bound significantly diﬀers from that
            of a preponderance of other solvers.41
co (converge) means the solver returns a solution that it claims is (approxi-
     mately) optimal (and it is not excluded for the reasons above).
li (reach limit) means the solver does not terminate before the time limit, or
      (rarely) the solver reaches a memory limit and is forced to terminate.
er (error) means the solver crashes or terminates with an error message.
   Second, we compare aggregate quantitative measures of solver performance.
We define the shifted geometric mean g̃ of L positive values p1 , . . . , pL as:
                                     Y          1
                          g̃(p, q) =   (pl + q) L q,                             (27)
                                          l2JLK

where q > 0 is the shift [Achterberg, 2009]. Unlike the standard geometric mean
g̃(p, 0), the shifted geometric mean decreases the relative influence of smaller
values in p, thus giving less weight to very ‘easy’ instances (small values are
preferable for all of our metrics). We shift by q = 10 seconds for execution
times, q = 1 iterations for iteration counts, and q = 10 nodes for MIP-solver-
reported node counts. For comparing a particular group of solvers S1 , . . . , Sn
on a particular performance metric (such as execution time), we calculate for
   39 Absolute violation of a primitive cone constraint is calculated as worst violation of the

inequalities defining the standard cone (see appendix A), and our tolerances are 10 6 for
linear cones, 10 5 for second-order and exponential cones, and 10 4 for positive semidefinite
cones. Variable-wise integrality violation is calculated as distance to the nearest integer, and
our tolerance is 10 6 .
   40 Our optimality condition (17) matches that used by most MIP solvers. We set the constant

✓ = 10 5 (to avoid division by zero) and use the tolerance ✏ = 10 5 . We ensure we do not
exclude in the case that the gap we calculate is sensitive to a solver’s diﬀerent value of ✓.
   41 This is assessed semi-manually from output of our scripts.




                                              29
each solver Si the following three shifted geomeans, each over a diﬀerent subset
of the testset.
aco (all solvers converge) is calculated over the instances for which S1 , . . . , Sn
     all have a ‘co’ status.
tco (this solver converges) is calculated over the instances for which Si has a
     ‘co’ status.
all (all instances) is calculated over all instances. Missing execution times are
      set to the time limit, and missing iteration/node counts are ignored.
    Finally, we employ ‘performance profiles’, described by Dolan and Moré
[2002], Gould and Scott [2016], to visually compare the relative execution times
and iteration or node counts of pairs of solvers. Again, we decrease the relative
influence of very easy instances by shifting the metrics by the same shift values
q we use for shifted geomeans. A performance profile is a plot that should be
interpreted as follows: for a fixed factor F on the horizontal axis (a linear scale
from 1 to the value at the bottom right of the plot), the level of solver Si on the
vertical axis (a linear scale from 0 to 1) represents the proportion Pi of instances
(out of the instances for which at least one of the pair of solvers has a ‘co’ status)
for which Si has a ‘co’ status and a (shifted) performance metric that is within
a factor of F of per-instance best achieved by either solver. So, at F = 1 (i.e.
on the left vertical axis), Pi is the fraction of solved instances on which solver
Si has the best performance. As F increases, we can infer that solver Si has
reliably better performance than solver Sj if Pi remains above Pj .

6.2     MISOCP Solver Performance Comparisons
 Our open source Pajarito solvers, ‘Iter-GLPK’ and ‘Iter-CBC’, use the iterative
 method (see section 5.3.2) with ECOS [Domahidi et al., 2013] for continuous conic
 subproblems and CBC or GLPK for MILPs.42 Our two restricted-license Pajarito
 solvers, ‘Iter-CPLEX’ (using the iterative method) and ‘MSD-CPLEX’ (using
 the MIP-solver-driven method; see section 5.3.3), call MOSEK’s continuous
 conic solver and CPLEX’s MILP solver.
     The open source Bonmin solver package is described in detail by Bonami
 et al. [2008] and uses CBC to manage branching and Ipopt to solve continuous
 NLP (derivative-based nonlinear programming) subproblems.43 Our ‘Bonmin-
 BB’ solver uses the nonlinear B&B method (no polyhedral approximation),
‘Bonmin-OA’ uses the B&B OA method, and ‘Bonmin-OA-D’ is equivalent
 to the ‘Bonmin-OA’ solver but applied to transformed instances that use the
 second-order cone extended formulation we describe in section 5.4. Our two
 restricted-license MISOCP solvers are ‘SCIP’ and ‘CPLEX’. Unlike Bonmin,
  42 We do not test the Pajarito’s MIP-solver-driven method with CBC or GLPK MIP solvers

because their support for MathProgBase callbacks is limited.
  43 We are unaware of any mainstream open source solvers designed for MISOCP. The

functional representation of the second-order cone has points of nondiﬀerentiability that may
cause Bonmin to crash or suﬀer numerical issues.


                                             30
 these MISOCP solvers use the second-order cone extended formulation inter-
 nally.44
     These nine MISOCP solvers are each given a relative optimality gap tolerance
 of 10 5 . The ‘SCIP’ and ‘CPLEX’ solvers are given an absolute linear-constraint-
wise feasibility tolerance of 10 8 , and ‘CPLEX’ is given an integrality tolerance of
10 9 . The MILP solvers used by Pajarito are given an absolute linear-constraint-
wise feasibility tolerance of 10 8 , an integrality tolerance of 10 9 , and a relative
 optimality gap tolerance of 0 for ‘Iter-GLPK’, ‘Iter-CBC’, and ‘Iter-CPLEX’
 and 10 5 for ‘MSD-CPLEX’. Due to limited resources, we set a one hour time
 limit for each run of a solver on an instance, and run all solvers (including the
 MILP and conic solvers called by Pajarito) in single-threaded mode.
     We use a testset of 120 MISOCP instances drawn from the larger CBLIB
 library, recently compiled by Friberg [2016]. The testset contains randomly
 selected subsets of most of the major families of models in CBLIB. We exclude
 instances that are not bounded and feasible, or are solved in under 5 seconds
 by all solvers, or are unable to be solved by all solvers in under an hour. Our
 computations are performed on the Amazon EC2 cloud computing platform with
‘m4.xlarge’ computing nodes having 16GB of RAM.45 As the computing nodes
 are virtual machines, timing results on EC2 are subject to random variability,
 but repeated runs suggest the variation is suﬃciently small to avoid impacting
 our conclusions. The nodes run Ubuntu 16.04 with Julia version 0.6.0. Version
 information for the Julia packages can be obtained from the supplement.
     Table 1 summarizes the status counts and shifted geomeans of performance
 metrics on instance subsets (explained in section 6.1) for the nine MISOCP
 solvers on the 120 MISOCP instances. The Bonmin solvers fail on most instances,
 and overall solve significantly fewer instances than the open source Pajarito
 solvers. Pajarito tends perform faster using CBC rather than GLPK.46 Figure 5a
 is a performance profile (explained in section 6.1) comparing the execution times
 of the open source Pajarito (with CBC) solver and the instance-wise best of the
 three Bonmin solvers. From these results, we claim that Pajarito with ECOS
 and CBC is the fastest and most reliable open source MISOCP solver.
     Using CPLEX, Pajarito’s MSD method is significantly faster and more reli-
 able than its iterative method.47 The performance profile figure 5b compares the
 execution times of Pajarito’s MSD method using CPLEX’s MILP solver against
 CPLEX’s specialized MISOCP solver. The execution time comparisons between
‘CPLEX’ and ‘MSD-CPLEX’ are ambiguous, however we argue that, at least by
 our metrics, Pajarito is a more reliable MISOCP solver.
  44 CPLEX is available under an academic or commercial licence, and SCIP is an academic

solver that is not released under an OSI-approved open source license. We use CPLEX version
12.7.0 and SCIP version 4.0.0.
  45 See aws.amazon.com/ec2/instance-types.
  46 However, for most of the 9 excluded instances from ‘Iter-CBC’, we verify that CBC is

responsible for the significant integrality violations that result in exclusion.
  47 For ‘MSD-CPLEX’, the two errors occur where Pajarito claims a solution is suboptimal

and has an objective gap no worse than 1.04 ⇥ 10 5 , and the one exclusion occurs where
Pajarito’s solution violates a linear constraint by 9.78 ⇥ 10 6 .




                                            31
                                               statuses           time (s)

                                 solver        co   li    er ex   aco    tco       all

                                 Bonmin-BB     34   44 11 31 38.0 83.8 463




                  open source
                                 Bonmin-OA     25   53 29 13 64.2 64.5 726
                                 Bonmin-OA-D   30   48 29 13 15.1 61.6 610
                                 Iter-GLPK     56   60 3 1 2.0 29.7 377
                                 Iter-CBC      78   30 3 9 1.6 50.3 163

                                 SCIP          74   35    8   3    3.2   41.5 160
                    restricted


                                 CPLEX         90   16    5   9    0.9   16.1 50
                                 Iter-CPLEX    86   26    0   8    0.4   37.0 106
                                 MSD-CPLEX     97   20    2   1    0.4   18.2 56

                 Table 1: MISOCP solver performance summary.


                   Iter-CBC
                                                                                         CPLEX
                                                              MSD-CPLEX




                   Bonmin best

                                                8                                                     8

(a) Open source Bonmin (instance-wise                    (b) CPLEX MISOCP and Pajarito MSD
best of 3) and Pajarito iterative solvers.               solvers.

         Figure 5: MISOCP solver execution time performance profiles.


6.3     Comparative Testing Of Algorithmic Variants
To compare the performance of several of Pajarito’s algorithmic variants, we
use a testset of 95 MI-conic instances involving mixtures of positive semidefinite
(PSD), second-order, and exponential cones. These instances are all bounded
and feasible and come from the following four sources.48
Discrete experimental design (14 instances). Recall from section 5.2 that
     Boyd and Vandenberghe [2004, Ch. 7.5] describes MI-convex experimen-
     tal design problems. We generate ‘A-optimal’ and ‘E-optimal’ instances
     that include PSD cones, and ‘D-optimal’ instances that include PSD and
     exponential cones.
Portfolios with mixed risk constraints (16 instances). We formulate a port-
     folio problem that maximizes expected returns subject to some combina-
     torial constraints on stocks and three types of convex risk constraints on
  48 Formulations   for    instances     we     generated                    can         be   found   at
github.com/JuliaOpt/Pajarito.jl/tree/master/examples.


                                                    32
        subsets of stocks with known covariances. Each instance includes multiple
        exponential cones from entropy risk constraints, second-order cones from
        norm risk constraints, and PSD cones from robust norm risk constraints.
Retrofit-synthesis of process networks (32 instances). We select a repre-
    sentative subset of the two CBLIB families ‘syn’ and ‘rsyn’. Each instance
    includes exponential cones.
A subset of the MISOCP testset (33 instances). We select a representative
     subset of the CBLIB families ‘estein’, ‘ccknapsack’, ‘sssd’, ‘uflquad’, and
    ‘portfoliocard’.
    We use Pajarito with Gurobi (version 7.5.2) as the MILP solver and MOSEK
(version 9.0.0.29-alpha) as the continuous conic solver.49 Pajarito is given a
relative optimality gap tolerance of 10 5 . Gurobi is given an absolute linear-
constraint-wise feasibility tolerance of 10 8 , an integrality tolerance of 10 9 , and
a relative optimality gap tolerance of 0 when the iterative method is used and
10 5 when the MSD method is used. We set a one hour time limit for each
run of a solver on an instance, and limit Gurobi and MOSEK to 8 threads. We
run the computations on dedicated hardware with 16 Intel Xeon E5-2650 CPUs
(2GHz) and 64GB of RAM. Repeated runs suggest the variation is suﬃciently
small to avoid impacting our conclusions. The machine runs Ubuntu 17.10 and
Julia 0.6.2. Version information for the Julia packages can be obtained from the
supplement.

6.3.1     Initial Fixed Cuts, Certificate Cuts, And Separation Cuts
Recall from section 5.3 that Pajarito by default uses three diﬀerent types of
K⇤ cuts: initial fixed cuts, certificate cuts, and separation cuts. For both the
iterative and MSD methods, we compare the following four important algorithmic
variants of OA that use diﬀerent combinations of these three cut types.
c means initial fixed cuts on linear primitive cones only, and certificate cuts on
    nonpolyhedral primitive cones.
cs means initial fixed cuts on linear primitive cones only, and certificate cuts
    on nonpolyhedral primitive cones, and separation cuts when apparently
    needed for convergence. The separation cuts allow us to cut oﬀ signifi-
    cantly infeasible OA solutions, so Pajarito can also obtain (approximately)
    feasible solutions from OA solutions found by the MILP solver.
ics means initial fixed cuts on all primitive cones, certificate cuts on nonpoly-
     hedral primitive cones, and separation cuts when apparently needed for
     convergence. This is Pajarito’s default approach, as described in sec-
     tion 5.3.
  49 MOSEK 9 is the first version to recognize exponential cones.




                                             33
is means initial fixed cuts on all primitive cones, and separation cuts only. No
     conic solver is used, hence all (approximately) feasible solutions found are
     OA solutions.
     Table 2 summarizes the status counts and shifted geomeans of performance
metrics on instance subsets. Although the MSD method is significantly faster
than the iterative method, we see similar relative performances for the four
types of cuts under iterative versus MSD. When using certificate cuts only
(‘c’), Pajarito often failed to converge to the desired optimality gap (though it
typically came very close), likely due to the inexactness of the certificates from
the numerical continuous conic solver. By also using separation cuts on repeated
integer sub-solutions and accepting (approximately) conic feasible OA solutions
as incumbents, Pajarito is able to converge on many more instances. Starting
with initial fixed cuts (‘ics’) further increases Pajarito’s robustness, particularly
for the MSD method. Comparing the ‘ics’ variant with the separation-based
variant with initial fixed cuts (‘is’), we see significantly faster overall performance
and fewer iterations or nodes when using the continuous conic solver and adding
certificate cuts. The performance profiles figures 6a to 6d compare the execu-
tion times or iteration/node counts for the ‘ics’ and ‘is’ solvers, unambiguously
demonstrating superiority of Pajarito’s default ‘ics’ method.

                  statuses           time (s)                 subproblems          iters or nodes
          cuts




                  co   li    er ex   aco        tco    all    aco     tco    all   aco     tco       all

           c      72   1 21 1         5.59 6.47 7.17           5.31   5.36   4.23 5.48 5.53 4.46
           cs     88   1 3 3          5.56 12.72 14.38         5.31   6.97   6.36 5.48 7.22 6.84
   Iter




          ics     89   2 0 4          4.73 11.57 14.77         4.17   5.93   6.03 4.32 6.15 6.32
           is     84   1 0 10         8.35 14.53 22.08          -      -      -   13.41 16.52 18.07

           c      76   0 18 1         2.37      3.40   3.50 12.63 15.80 12.70      223     438       348
           cs
   MSD




                  88   0 5 2          3.33      6.47   7.76 18.96 26.77 24.87      295     843       815
          ics     92   0 1 2          2.20      6.31   6.52 15.62 24.58 24.95      273     796       857
           is     84   1 0 10         3.12      5.29   7.49   -     -     -        522     932      1345

                             Table 2: K⇤ cut types performance summary.


6.3.2            Extreme Ray Disaggregation
To test the eﬃcacy of the K⇤ extreme ray disaggregation technique we describe
 in section 4.1 and appendix A, we run Pajarito using only certificate cuts (the
‘c’ variant described in section 6.3.1), with and without disaggregation. Note
 that disabling disaggregation disables use of the second-order cone extended
 formulation, which has no benefit without disaggregation.
     Table 3 summarizes the status counts and shifted geomeans of performance
 metrics on instance subsets, and the performance profiles figures 7a to 7d com-
 pare the execution times or iteration/node counts. For both the iterative and


                                                         34
MSD methods, disaggregation improves performance on nearly every solved in-
stance. For the iterative method, it enables the pure-certificate-based variant
to converge on more than double the number of instances, and it more than
halves the execution time and iteration count. Without disaggregation, the MSD
method manages to converge on many more instances than the iterative method.
Disaggregation greatly improves the performance of the MSD method, though
the comparison is not quite as striking as for the iterative method.

                   statuses               time (s)                 subproblems          iters or nodes
          disag




                   co      li   er ex     aco        tco    all    aco     tco    all   aco     tco         all

          oﬀ 33 10 52                 0 10.95 11.11 17.20 11.63 12.41 11.82 11.95 12.74 12.51
   Iter




          on 72 1 21                  1 4.47 6.47 7.17 4.04 5.36 4.23 4.25 5.53 4.46

          oﬀ 51
   MSD




                           3 41       0    1.74      6.18   6.71 15.51 50.51 27.98        70    613      261
          on 76            0 18       1    1.06      3.40   3.50 7.57 15.80 12.70         36    438      348

                          Table 3: K⇤ cut disaggregation performance summary.


6.3.3             Certificate-Based Scaling
To test the eﬃcacy of the K⇤ certificate cut scaling technique for an LP solver
with a feasibility tolerance we describe in section 3.2, we run Pajarito using
only certificate cuts (the ‘c’ variant described in section 6.3.1), with and without
scaling. We set a larger feasibility tolerance on these four Pajarito solvers
( = 10 6 instead of 10 8 , which we used for all other tests), to reduce the
chance that any observed eﬀects are caused by numerical issues near machine
epsilon.
    Table 4 summarizes the status counts and shifted geomeans of performance
metrics on instance subsets, and the performance profiles figures 8a to 8d com-
pare the execution times or iteration/node counts. For both the iterative and
MSD methods, using scaling improves the robustness of the pure-certificate-
based variant, allowing us to converge on 6 or 7 additional instances. On the
subset of instances solved by all four solvers (the ‘aco’ columns), scaling slightly
reduces conic subproblem counts and iteration or node counts, but has small
and ambiguous eﬀects on the execution times.

                          statuses           time (s)              subproblems          iters or nodes
                  scale




                          co    li   er ex   aco      tco   all    aco     tco    all   aco    tco    all

                  oﬀ 63         1 28      3 4.54 4.41 6.59          5.15   5.03   4.23 5.18 5.06 4.40
          Iter




                  on 69         1 22      3 4.35 5.20 6.73          4.90   4.92   3.88 4.99 4.99 4.04

                  oﬀ 60
          MSD




                                0 30      5 2.68 2.77 3.15 12.44 14.48 12.78 193               240    366
                  on 67         0 26      2 2.92 4.02 3.86 11.88 15.77 12.07 188               392    393

          Table 4: K⇤ certificate cut scaling performance summary (larger ).


                                                              35
ics                                            ics
                                               is
is




                                    6                                      4

      (a) Iter - execution time.               (b) MSD - execution time.

                    ics                                     ics

                                                            is


                    is




                                    6                                      12

      (c) Iter - iteration count.               (d) MSD - node count.

                 Figure 6: K⇤ cut types performance profiles.




                                        36
                    on                                             on




                                                                   oﬀ

                    oﬀ


                                     3                                          8

      (a) Iter - execution time.                    (b) MSD - execution time.

                    on                                             on




                                                                   oﬀ

                    oﬀ


                                    12                                          80

      (c) Iter - iteration count.                       (d) MSD - node count.

            Figure 7: K⇤ cut disaggregation performance profiles.
on                                            on

oﬀ                                            oﬀ




                                    2                                            2

      (a) Iter - execution time.                    (b) MSD - execution time.

 on                                                on

 oﬀ                                                oﬀ




                                    2                                            6

      (c) Iter - iteration count.                       (d) MSD - node count.

          Figure 8: K⇤ certificate cut scaling performance profiles.


                                         37
A       The Standard Primitive Nonpolyhedral Cones
As we discussed in section 5.2, Pajarito recognizes three standard primitive
nonpolyhedral cones defined by MathProgBase: exponential, second-order, and
positive semidefinite cones. Here, we tailor the general techniques for tightening
OAs from section 4 to a primitive cone constraint involving one of these three
cones. In particular, we describe the initial fixed OAs (see section 4.2), extreme
ray disaggregations (see section 4.1), and separation procedures (see section 4.3)
implemented in Pajarito.
   These ideas could be adapted to other primitive nonpolyhedral cones if the
user desires. For example, consider a convex constraint (in NLP form) f (t)  r,
where f : Rn ! R is a non-homogeneous convex function. If we define a closed
convex cone using the closure of the epigraph of the perspective of f :

                   Kf = cl{(r, s, t) 2 R2+n : s > 0, r          sf (t/s)},                (28)

then the equivalent conic constraint is (r, 1, t) 2 Kf . From Zhang [2014], the
dual cone of Kf is the closure of the perspective of the epigraph of the convex
conjugate of f , f ⇤ (w) = sup{ wT t f (t) : t 2 dom f }:

                 Kf⇤ = cl{(u, v, w) 2 R2+n : u > 0, v           uf ⇤ (w/u)}.              (29)

Note Kf⇤ 6= Kf ⇤ because of the permuting of the first two indices.

A.1     Exponential Cone
The exponential cone E is defined from the convex univariate exponential function
f (t) = exp(t) in equation (28):

          E = cl{(r, s, t) 2 R3 : s > 0, r        s exp(t/s)}                             (30)
            = {(r, 0, t) : r     0, t  0} [ {(r, s, t) : s > 0, r    s exp(t/s)}.

The convex conjugate is f ⇤ (w) = w          w log( w), so by equation (29), the dual
cone of the exponential cone is:

  E ⇤ = cl{(u, v, w) 2 R3 : u > 0, w < 0, v          w   w log( w/u)}                     (31)
      = {(u, v, 0) : u, v      0} [ {(u, v, w) : u > 0, w < 0, v      w      w log(   w/u)}.



A.1.1    Initial Fixed Polyhedral Relaxation
Suppose we have a primitive cone constraint (r, s, t) 2 E. We use the two E ⇤
extreme rays (1, 0, 0), (0, 1, 0) to impose the simple bound constraints r, s 0.
We use more E ⇤ extreme rays of the form (1, w w log( w), w) by picking several
diﬀerent values w < 0. Note the corresponding cuts separate any point (0, 0, t)
satisfying t > 0.




                                             38
A.1.2     Extreme Ray Disaggregation
Suppose we have the E ⇤ point (u, v, w). If w = 0, the point is already a non-
negative combination of the initial fixed E ⇤ points from appendix A.1.1, so we
discard it. If w < 0, we use the E ⇤ extreme ray (u, w w log( w/u), w), which
when added to some nonnegative multiple of (0, 1, 0), gives (u, v, w).50

A.1.3     Separation Of An Infeasible Point
Suppose we want to separate a point (r, s, t) 2
                                              / E that satisfies the initial fixed
cuts. Then r, s     0 and if r = s = 0 then t  0. If s = 0, then t > 0 and
r > 0, and we use the E ⇤ extreme ray (t/r, 2 + 2 log(2r/t), 2). If s > 0, then
r < s exp(t/s), and we use the E ⇤ extreme ray (1, (t/s 1) exp(t/s), exp(t/s)).

A.2      Second-Order Cone
For n 2, the second-order cone is the epigraph of the `2 -norm, which is convex
and homogeneous:

                            L1+n = {(r, t) 2 R1+n : r          ktk2 }.                    (32)

We sometimes drop the dimension 1 + n when implied by context. This cone is
self-dual (L⇤ = L). We also define the (self-dual) rotated second-order cone:

                    V 2+n = {(r, s, t) 2 R2+n : r, s        0, 2rs       ktk22 }.         (33)

Note that V is an invertible
                         p linear transformation
                                      p                of L, since (r, s, t) 2 V 2+n if
and only if (r + s, r s, 2t1 , . . . , 2tn ) 2 L 2+n
                                                     , so for simplicity we restrict
attention to L.51

A.2.1     Initial Fixed Polyhedral Relaxation
Suppose we have a primitive cone constraint (r, t) 2 L1+n . First, we note that
the `1 -norm lower-bounds the `2 -norm, since for any t 2 Rn we have:

                                  ktk1 = max |ti |  ktk2 .                               (34)
                                            i2JnK


Let e(i) 2 Rn be the ith unit vector in n dimensions. We use the 2n L⇤ extreme
rays (1, ±e(i)), 8i 2 JnK, which imply the conditions r |ti |, 8i 2 JnK, equivalent
to the homogenized box relaxation r ktk1 . Second, we note that the `1 -norm
also provides a lower bound for the `2 -norm, since for any t 2 Rn we have:
                                    X          p
                             ktk1 =     |ti |  nktk2 .                        (35)
                                          i2JnK

  50 This also projects (u, v, w) 2
                                  / E ⇤ with u > 0, w < 0 onto E ⇤ .
  51 As noted in section 5.2, Pajarito transforms any V constraints to equivalent L constraints

during preprocessing.



                                                  39
                                          p
We use the 2n L⇤ extreme rays (1, / n), 8 2 { 1, 1}n , which imply the ho-
                                         p
mogenized diamond relaxation r ktk1/ n. Although the number of initial fixed
cuts is exponential in the dimension n, in appendix B we describe how to use an
extended formulation introduced by Vielma et al. [2017] with n auxiliary vari-
ables to imply an initial fixed OA that is no weaker but uses only a polynomial
number of cuts. Note that the L⇤ point (1, 0), which corresponds to the simple
variable bound r 0, is a nontrivial conic combination of these initial fixed L⇤
extreme rays.

A.2.2    Extreme Ray Disaggregation
Suppose we have the L⇤ point (u, w). If w = 0, the point is already a nonnegative
multiple of the L⇤ point (1, 0), so we discard it. Otherwise, we use the L⇤ extreme
ray (kwk2 , w), which when added to some nonnegative multiple of (1, 0), gives
the original point (u, w).52

A.2.3    Separation Of An Infeasible Point
Suppose we want to separate a point (r, t) 2
                                           / L that satisfies the initial fixed
cuts. Then r 0 and so t 6= 0, and we use the L⇤ extreme ray (1, t/ktk2 ).

A.3     Positive Semidefinite Cone
For n 2, we define the n ⇥ n-dimensional positive semidefinite (PSD) matrix
cone Sn+ as a subset of the symmetric matrices Sn = {T 2 Rn⇥n : T = T T },
avoiding the need to enforce symmetry constraints. From the minimum eigen-
value function min : Sn ! R, we have:

                           Sn+ = {T 2 Sn :        min (T )        0}.         (36)
                                                              P
For W , T 2 Sn , we use the trace inner product hW , T i =      i,j2JnK Wi,j Ti,j .
Sn+ is self-dual and its extreme rays are the rank-1 PSD matrices [Ben-Tal and
Nemirovski, 2001a], i.e. any !! T for ! 2 Rn . An extreme ray (Sn+ )⇤ cut has
the form:
                              h!! T , T i = ! T T ! 0.                      (37)
In appendix C, we describe how to strengthen extreme ray S⇤+ cuts to rotated
second-order cone constraints (for MISOCP OA; see section 5.4).
    Recall that our MI-conic form M uses vector cone definitions, as does Math-
ProgBase. Mosek ApS [2016] refers to the matrix cone Sn+ ⇢ Sn as the smat
PSD cone, and to its equivalent vectorized definition S          ⇢R          as the
                                                        n(n+1)/2    n(n+1)/2


svec PSD cone. In svec space, we use the usual vector inner product, and S
is also self-dual. The invertible linear transformations for an smat-space point
 52 This also projects (u, w) 2
                              / L⇤ with u < kwk              ⇤.
                                                  2 onto L




                                           40
T 2 Sn and an svec-space point t 2 R                   are:
                                                 /2
                                             n(n+1)


                        p               p                 p
      svec(T ) = (T1,1 , 2T2,1 , . . . , 2Tn,1 , T2,2 , 2T3,2 , . . . , Tn,n ),          (38a)
                 2             p                      p 3
                     t1    t1/ 2        ···     tn/ 2
                 6 t2 p                                 p 7
                 6 / 2     tn+1         · · · t2n 1/ 27
                 6
      smat(t) = 6 .           ..                    ..     7.                            (38b)
                                        ..                 7
                 4 ..          .            .        .     5
                      p          p
                   tn/ 2 tn 1/ 2 · · ·        tn(n+1)/2

A.3.1     Initial Fixed Polyhedral Relaxation
Suppose we have a primitive cone constraint T 2 Sn+ . Let e(i) 2 Rn be the ith
unit vector in n dimensions. For each i 2 JnK, we let ! = e(i) in the extreme
ray S⇤+ cut (37), which imposes the diagonal nonnegativity condition Ti,i        0
necessary for PSDness. For each i, j 2 JnK : i > j, we let ! = e(i) ± e(j) in (37),
which enforces the condition Ti,i + Tj,j 2|Ti,j | necessary for PSDness. Ahmadi
and Hall [2015] discuss an LP inner approximation of the PSD cone called the
cone of diagonally dominant (DD) matrices. Our initial fixed S⇤+ points !! T
are exactly the extreme rays of the DD cone, so our initial fixed OA is the dual
cone of the DD cone.

A.3.2     Extreme Ray Disaggregation
Suppose we have the S⇤+ point W , notPnecessarily and extreme ray of S⇤+ . We
perform an eigendecomposition W = i2JnK i !            ˜ iT , where for all i 2 JnK, i
                                                    ˜ i!
                          ˜ i is its corresponding eigenvector.53 Since W is PSD,
is the ith eigenvalue and !
every eigenvalue is nonnegative, and therep are rank(W )54 n positive eigenvalues.
For each i 2 JnK : i > 0, we let ! =          ˜ i in (37). These extreme ray S⇤+
                                             i!
cuts aggregate to imply the original S⇤+ cut hW , T i 0.

A.3.3     Separation Of An Infeasible Point
Suppose we want
              P to separate a point T 2 S \S+ . We perform an eigendecom-
                                              n   n

position T = i2JnK i ⌧i ⌧iT , for which at least one eigenvalue is negative. For
each i 2 JnK : i < 0, we let ! = ⌧i in (37) (note h⌧i ⌧iT , T i = ⌧iT T ⌧i = i < 0).


B       The Second-Order Cone Extended Formulation
Recall the definitions of the second-order cone L and the rotated-second-order
cone V in appendix A.2. Both L and V are self-dual. As discussed in section 5.4,
Pajarito can optionally use an extended formulation (EF) for second-order cone
constraints, leading to tighter polyhedral relaxations. Vielma et al. [2017] show
  53 Note that for real symmetric matrices, all eigenvalues are real. We select the eigenvectors

to be orthonormal.
  54 By dropping any i 2 JnK :                               ⇤       ⇤
                                 i < 0, this projects W 2 S\S+ onto S+ .




                                              41
that the constraint (r, t) 2 L1+n is equivalent to the following 1 + n constraints
on r, t, and the auxiliary variables ⇡ 2 Rn :
                             X
                                2⇡i  r                                     (39a)
                                i2JnK

                               (r, ⇡i , ti ) 2 V 3    8i 2 JnK.                           (39b)

By projecting out the ⇡ variables, the equivalence is obvious. Constraints (39b)
imply r       0 and ⇡i     0 and 2r⇡i     t2i for all i 2 JnK. Aggregating
                                                                        P the latter
conditions and using the linear inequality (39a), we see r2               i2JnK 2r⇡i
P
        t
   i2JnK i
          2
            , which is equivalent to the original  constraint (for r  0).  We only use
                                                                     55
L 1+n
       and V here, so for convenience we drop the dimensions.
               3

    Suppose (u, w) is a L⇤ extreme ray, so from appendix A.2.2, we have w 6= 0
and u = kwk2 > 0. Then ur + wT t                0 is a L⇤ cut. Note that the linear
constraint (39a) in the EF implies:

                         ur      X                 X ✓ w2 r                ◆
                                                           i
           ur + wT t         +u      ⇡i + w T t =             + u⇡i + wi ti .      (40)
                          2                               2u
                                  i2JnK               i2JnK

For each i 2 JnK, consider the V ⇤ extreme ray (wi2/2u, u, wi ), which implies a V ⇤
cut for the ith constraint (39b) in the EF. The RHS of (40) is an aggregation of
these n V ⇤ cuts, which means the V ⇤ cuts imply the L⇤ cut condition ur +wT t
0. Therefore, there is no loss of strength in the polyhedral relaxations, and we
maintain the certificate K⇤ cut guarantees from section 3.1.56
    We now apply this lifting procedure to the initial fixed L⇤ points described in
appendix A.2.1. The L⇤ points for the `1 -norm relaxation are (1, ±e(i)), 8i 2
JnK; for each i 2 JnK, we get three unique V ⇤ extreme rays (0, 1, 0) (for wi = 0)
and (1/2, 1, ±1) (for wi = ±1). The L⇤ points for the `1 -norm relaxation are
      p
(1, / n), 8 2 { 1, 1}n ; for each i 2 JnK, we get two unique V ⇤ extreme rays
             p                p
(1/2n, 1, ±1/ n) (for wi = ±1/ n). The polyhedral relaxation implied by these 5n
V points in the EF (39a) and (39b) is at least as strong as that implied by the
  ⇤

2n + 2n L⇤ points from appendix A.2.1, so our initial fixed OA can be imposed
much more economically with the EF.


C      SOCP Outer Approximation For PSD Cones
Recall the definitions of the self-dual smat-space PSD cone S+ in appendix A.3
and the self-dual rotated-second-order cone V in appendix A.2.57 For a primitive
cone constraint T 2 Sn+ , we demonstrate how to strengthen an (Sn+ )⇤ extreme
  55 Ben-Tal and Nemirovski [2001b] introduced an alternative extended formulation for the

L1+n . See Vielma et al. [2017] for a discussion and computational comparison of various L1+n
extended formulations in the context of a separation-based B&B-OA algorithm for MISOCP.
  56 Without the ability to rescale the linear constraint (39a), we cannot recover the guarantees

under an LP solver with a feasibility tolerance from section 3.2. However, Pajarito heuristically
scales up each V ⇤ point by a factor n.
  57 V 3 is in fact a simple linear transformation of S2 .
                                                       +



                                                42
ray cut h!! T , T i      0 to up to n diﬀerent V 3 constraints. As discussed in
section 5.4, Pajarito can optionally solve an MISOCP OA model including these
V 3 constraints, leading to tighter relaxations of a challenging Sn+ constraint.
    Fix the index i 2 JnK. Let ! = !i be the ith element of !, and ! =
                                        ¯                                      ¯
(!j )j2JnK\{i} 2 Rn 1 be the (column) subvector of ! with the ith element
removed. Similarly, let t = Ti,i and t = (Ti,j )j2JnK\{i} 2 R         n 1
                                                                          , and let
                             ¯               ¯
T = (Tk,j )k,j2JnK\{i} 2 Sn 1 be the submatrix of T with the ith column and row
¯
removed. Kim et al. [2003] prove a variant of the standard Schur-complement
result that T 2 Sn+ if and only if t 0 and:
                                       ¯
                                           T 2 Sn+ 1                          (41a)
                                           ¯
                                           T     n 1
                                    tT t t 2 S + .                            (41b)
                                   ¯¯ ¯¯
Consider the 3-dimensional rotated second-order cone constraint:
                                           p
                               (t, ! T T !, 2! T t) 2 V 3 .                    (42)
                                ¯ ¯ ¯¯       ¯ ¯
By the definition of V, constraint (42) is equivalent to the conditions t 0 and:
                                                                        ¯
                                     !T T ! 0                                 (43a)
                                      ¯ ¯¯
                                    T             T 2
                                  ! (tT )! (! t) .                            (43b)
                                  ¯ ¯¯ ¯       ¯ ¯
Condition (41a) implies condition (43a), by the dual cone definition (5). Since
(! T t)2 = ! T ttT !, condition (43b) is equivalent to ! T (tT ttT )! 0. Thus, by
 ¯ ¯       ¯ ¯¯ ¯                                       ¯ ¯¯ ¯¯ ¯
the dual cone definition again, condition (41b) implies condition (43b). Therefore,
constraint (42) is a valid relaxation of the PSD constraint T 2 Sn+ . Furthermore,
from Theorem 3.3 of Kim et al. [2003], constraint (42) holds if and only if:
            hW , T i     0      8W 2 Sn+ : (Wk,j = !k !j , 8k, j 2 JnK\{i}).               (44)
Thus constraint (42) potentially implies an infinite family of (Sn+ )⇤ cuts, including
the original (Sn+ )⇤ cut h!! T , T i 0.58 Note that the choice of i 2 JnK is arbitrary,
so we can derive n diﬀerent V constraints of the form (42).59
    We now apply this strengthening procedure to the initial fixed (Sn+ )⇤ extreme
rays described in appendix A.3.1. Letting ! = e(i) ± e(j) for each i, j 2 JnK :
j > i in constraint (42), we get the n(n 1)/2 initial fixed V constraints:
                                  p
                    (Ti,i , Tj,j , 2Ti,j ) 2 V 3 8i, j 2 JnK : j > i.             (45)
These constraints enforce that every 2 ⇥ 2 principal matrix of T is PSD, a nec-
essary but insuﬃcient condition for T 2 Sn+ . Ahmadi and Hall [2015] discuss an
SOCP inner approximation of the PSD cone called the cone of scaled diagonally
dominant (SDD) matrices. Our initial fixed SOCP OA is the dual SDD matrix
cone, a strict subset of the polyhedral dual DD matrix cone that corresponds to
our initial fixed LP OA from appendix A.3.1.
  58 We do not explore how to scale these V constraints to recover the guarantees from sec-

tion 3.2 for an SOCP solver with an absolute feasibility tolerance.
  59 For strengthening separation or certificate K⇤ cuts, Pajarito heuristically picks one of the

n possible V constraints by choosing i as the coordinate of the largest absolute value in !.


                                              43
Bibliography
T. Achterberg. SCIP: Solving constraint integer programs.       Mathematical
  Programming Computation, 1(1):1–41, 2009.

A. A. Ahmadi and G. Hall. Sum of squares basis pursuit with linear and second
  order cone programming. arXiv preprint arXiv:1510.01597, 2015.
P. Belotti, C. Kirches, S. Leyﬀer, J. Linderoth, J. Luedtke, and A. Mahajan.
  Mixed-integer nonlinear optimization. Acta Numerica, 22:1–131, 2013. ISSN
  1474-0508.

A. Ben-Tal and A. Nemirovski. Lectures on Modern Convex Optimization.
  Society for Industrial and Applied Mathematics, 2001a.
A. Ben-Tal and A. Nemirovski. On polyhedral approximations of the second-
  order cone. Mathematics of Operations Research, 26(2):193–205, 2001b.

J. Bezanson, A. Edelman, S. Karpinski, and V. B. Shah. Julia: A fresh approach
   to numerical computing. SIAM Review, 59(1):65–98, 2017.
P. Bonami, L. T. Biegler, A. R. Conn, G. Cornuéjols, I. E. Grossmann,
  C. D. Laird, J. Lee, A. Lodi, F. Margot, N. Sawaya, and A. Wächter. An
  algorithmic framework for convex mixed integer nonlinear programs. Discrete
  Optimization, 5(2):186–204, 2008. ISSN 1572-5286.
P. Bonami, M. Kılınç, and J. Linderoth. Algorithms and software for convex
  mixed integer nonlinear programs. In J. Lee and S. Leyﬀer, editors, Mixed
  Integer Nonlinear Programming, volume 154 of The IMA Volumes in Math-
  ematics and its Applications, pages 1–39. Springer New York, 2012. ISBN
  978-1-4614-1926-6.

B. Borchers. Csdp, ac library for semidefinite programming.      Optimization
  methods and Software, 11(1-4):613–623, 1999.
S. Boyd and L. Vandenberghe. Convex Optimization. Cambridge University
  Press, 2004. ISBN 0521833787.

S. Diamond and S. Boyd. CVXPY: A python-embedded modeling language
  for convex optimization. Journal of Machine Learning Research, 17(83):1–5,
  2016.
E. D. Dolan and J. J. Moré. Benchmarking optimization software with
  performance profiles. Mathematical Programming, 91(2):201–213, 2002. ISSN
  0025-5610.
A. Domahidi, E. Chu, and S. Boyd. ECOS: An SOCP solver for embedded
  systems. In European Control Conference (ECC), pages 3071–3076, 2013.




                                     44
S. Drewes and S. Ulbrich. Subgradient based outer approximation for mixed
  integer second order cone programming. In J. Lee and S. Leyﬀer, editors,
  Mixed Integer Nonlinear Programming, volume 154 of The IMA Volumes in
  Mathematics and its Applications, pages 41–59. Springer New York, 2012.
  ISBN 978-1-4614-1926-6. doi: 10.1007/978-1-4614-1927-3_2.

I. Dunning, J. Huchette, and M. Lubin. JuMP: A modeling language for
   mathematical optimization. SIAM Review, 59(2):295–320, 2017. doi: 10.
   1137/15M1020575.
H. A. Friberg. CBLIB 2014: a benchmark library for conic mixed-integer
  and continuous optimization. Mathematical Programming Computation, 8(2):
  191–214, 2016. ISSN 1867-2957.
T. Gally, M. E. Pfetsch, and S. Ulbrich. A framework for solving mixed-integer
  semidefinite programs. Optimization Methods and Software, 33(3):594–632,
  2018. doi: 10.1080/10556788.2017.1322081.
N. Gould and J. Scott. A note on performance profiles for benchmarking
  software. ACM Transactions on Mathematical Software, 43(2), 2016. ISSN
  0098-3500.
M. Grant and S. Boyd. Cvx: Matlab software for disciplined convex program-
 ming, version 2.1. cvxr.com/cvx, 2014.

M. Grant, S. Boyd, and Y. Ye. Disciplined convex programming. In L. Lib-
 erti and N. Maculan, editors, Global Optimization, volume 84 of Nonconvex
 Optimization and Its Applications, pages 155–210. Springer US, 2006. ISBN
 978-0-387-28260-2.
O. Günlük and J. Linderoth. Perspective reformulation and applications. In
  J. Lee and S. Leyﬀer, editors, Mixed Integer Nonlinear Programming, volume
  154 of The IMA Volumes in Mathematics and its Applications, pages 61–89.
  Springer New York, 2012. ISBN 978-1-4614-1926-6.
S. Kim, M. Kojima, and M. Yamashita. Second order cone programming
  relaxation of a positive semidefinite constraint. Optimization Methods and
  Software, 18(5):535–541, 2003.

O. Kröger, C. Coﬀrin, H. Hijazi, and H. Nagarajan. Juniper: An open-source
  nonlinear branch-and-bound solver in julia, 2018.
S. Leyﬀer. Deterministic Methods for Mixed Integer Nonlinear Programming.
  PhD thesis, University of Dundee, 12 1993.

M. Lubin and I. Dunning. Computing in operations research using Julia. IN-
 FORMS Journal on Computing, 27(2):238–248, 2015.




                                     45
M. Lubin, E. Yamangil, R. Bent, and J. P. Vielma. Extended formulations in
 mixed-integer convex programming. In Q. Louveaux and M. Skutella, editors,
 Integer Programming and Combinatorial Optimization: 18th International
 Conference, IPCO 2016, Liège, Belgium, June 1-3, 2016, Proceedings, pages
 102–113. Springer International Publishing, 2016. ISBN 978-3-319-33461-5.
 doi: 10.1007/978-3-319-33461-5_9.

M. Lubin, E. Yamangil, R. Bent, and J. P. Vielma. Polyhedral approximation
 in mixed-integer convex optimization. Mathematical Programming, Sep 2017a.
 ISSN 1436-4646. doi: 10.1007/s10107-017-1191-y. URL https://doi.org/
 10.1007/s10107-017-1191-y.

M. Lubin, I. Zadik, and J. P. Vielma. Mixed-integer convex representabil-
 ity. In F. Eisenbrand and J. Könemann, editors, Integer Programming and
 Combinatorial Optimization - 19th International Conference, IPCO 2017, Wa-
 terloo, ON, Canada, June 26-28, 2017, Proceedings, volume 10328 of Lec-
 ture Notes in Computer Science, pages 392–404. Springer, 2017b. ISBN
 978-3-319-59249-7.    doi: 10.1007/978-3-319-59250-3_32.       URL https:
 //doi.org/10.1007/978-3-319-59250-3_32.
M. Lubin, I. Zadik, and J. P. Vielma. Regularity in mixed-integer convex
 representability. arXiv preprint arXiv:1706.05135, 2017c.
Mosek    ApS.             Modeling  Cookbook     revision                2.0.1.
 docs.mosek.com/MOSEKModeling Cookbook-letter.pdf accessed               2017-
 04-12, 2016.
H. Nagarajan, M. Lu, S. Wang, R. Bent, and K. Sundar. An adaptive, multi-
  variate partitioning algorithm for global optimization of nonconvex programs.
  arXiv preprint arXiv:1707.02514, 2017.

B. O’Donoghue, E. Chu, N. Parikh, and S. Boyd. Conic optimization via
  operator splitting and homogeneous self-dual embedding. Journal of Op-
  timization Theory and Applications, 169(3):1042–1068, 2016. ISSN 1573-
  2878. doi: 10.1007/s10957-016-0892-3. URL http://dx.doi.org/10.1007/
  s10957-016-0892-3.
P. A. Parrilo. Semidefinite programming relaxations for semialgebraic problems.
  Mathematical programming, 96(2):293–320, 2003.
F. Permenter, H. A. Friberg, and E. D. Andersen. Solving conic optimization
  problems via self-dual embedding and facial reduction: a unified approach.
  Optimization Online, September, 2015.

I. Quesada and I. Grossmann. An LP/NLP based branch and bound algo-
   rithm for convex MINLP optimization problems. Computers & Chemi-
   cal Engineering, 16(10):937–947, 1992. ISSN 0098-1354. doi: 10.1016/
   0098-1354(92)80028-8. URL www.sciencedirect.com/science/article/
   pii/0098135492800288.


                                      46
M. Saltzman, L. Ladáanyi, and T. Ralphs. The COIN-OR Open Solver Interface:
 Technology overview. Presented at CORS/INFORMS Banﬀ., 5 2004. URL
 https://www.coin-or.org/Presentations/CORS2004-OSI.pdf.
S. A. Serrano. Algorithms for unsymmetric cone optimization and an implemen-
  tation for problems with the exponential cone. PhD thesis, Stanford University,
   2015.
A. Skajaa, E. D. Andersen, and Y. Ye. Warmstarting the homogeneous and
  self-dual interior point method for linear and conic quadratic problems. Math-
  ematical Programming Computation, pages 1–25, 2013.
M. Udell, K. Mohan, D. Zeng, J. Hong, S. Diamond, and S. Boyd. Convex opti-
 mization in Julia. In Proceedings of HPTCDL ’14, pages 18–28, Piscataway,
 NJ, USA, 2014. IEEE Press. ISBN 978-1-4799-7020-9.
J. P. Vielma. Small and strong formulations for unions of convex sets from
  the cayley embedding. Mathematical Programming, Mar 2018. ISSN 1436-
  4646. doi: 10.1007/s10107-018-1258-4. URL https://doi.org/10.1007/
  s10107-018-1258-4.
J. P. Vielma, I. Dunning, J. Huchette, and M. Lubin. Extended formula-
  tions in mixed integer conic quadratic programming. Mathematical Program-
  ming Computation, 9(3):369–418, Sep 2017. ISSN 1867-2957. doi: 10.1007/
  s12532-016-0113-y. URL https://doi.org/10.1007/s12532-016-0113-y.

S. Vigerske. MINLPLIB2 library. www.gamsworld.org/minlp/minlplib2/html/
  accessed 2016-05-13, 2018.
J. Witzig, T. Berthold, and S. Heinz. Experiments with conflict analysis in mixed
   integer programming. In International Conference on AI and OR Techniques
   in Constraint Programming for Combinatorial Optimization Problems, pages
   211–220. Springer, 2017.
S. Zhang. Lecture 4: The dual cone and dual problem. University Lecture, 2014.
   URL http://www.isye.umn.edu/courses/ie8534/pdf/Lecture-4.pdf.




                                       47
