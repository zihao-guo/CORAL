---
source_url: https://arxiv.org/html/1912.06983v1
source_type: paper
captured: 2026-12-05T03:20:00Z
captured_by: captain-ahab
truncated: true
---
# Bisect and Conquer: Hierarchical Clustering via Max-Uncut Bisection — excerpts

Sara Ahmadian, Vaggos Chatziafratis, Alessandro Epasto, Euiwoong Lee, Mohammad Mahdian, Konstantin Makarychev, Grigory Yaroslavtsev, 2019, arXiv:1912.06983.

From §2: "Max-Uncut Bisection: This is the complement problem to Min-Cut Bisection ... and the goal here is to split the vertices of a weighted graph into two sets (S,S̄), such that the weight of uncut edges ... is maximized."

From §3: "Our algorithm ... starts by finding an approximate solution to Max-Uncut Bisection, followed by Average-Linkage agglomerative hierarchical clustering in each of the two pieces."

From Lemma 3.5: "For simplicity, recall that n is even. ... Consider the following partitioning procedure: Pick one of the sets A, B, or C with probability pA, pB, and pC, respectively ... If the chosen set is A, partition it into two random sets ... and output the cut L = B ∪ SB, R = C ∪ SC. ... We first observe that each of the output sets L and R has n/2 vertices, i.e., (L,R) is a bisection of the graph."

Capture scope: quoted sections of fetched full HTML, not entire source. This is a hierarchical-clustering result, not a performance result for MISDP rounding.
