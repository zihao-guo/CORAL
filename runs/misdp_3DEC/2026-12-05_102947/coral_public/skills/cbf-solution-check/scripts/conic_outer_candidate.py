#!/usr/bin/env python3
"""Propose and exactly verify a rational PSD-ray dual certificate."""
import argparse
from fractions import Fraction
import json
import math
from pathlib import Path
import sys
import time

import numpy as np
from scipy.optimize import linprog
from scipy.sparse import coo_matrix, vstack

from check_dual_exact import bounds_from_scalar_cones, check, read_cbf, strengthen_from_psd_diagonals
from linear_dual_candidate import finite_float


def make_scale(model, rowmultipliers, factors, bounds):
    """Scale nonnegative dual multipliers so every unbounded residual is safe."""
    varcones, _, dims, objective, _, sense, rows, _, hentries, _ = model
    c = [(1 if sense == 'MIN' else -1) * value for value in objective]
    needed = [i for i, (lo, hi) in enumerate(bounds) if lo is None or hi is None]
    g = {i: Fraction(0) for i in needed}
    for lam, row in zip(rowmultipliers, rows):
        for i in needed:
            if i in row:
                g[i] += lam * row[i]
    for block, j, r, col, value in hentries:
        if j in g:
            g[j] += value * (1 if r == col else 2) * sum(
                weight*vector[r]*vector[col] for vector, weight in factors[block])
    lower, upper = Fraction(0), Fraction(1)

    def intersect_le(a, b):
        nonlocal lower, upper
        if a > 0:
            upper = min(upper, b/a)
        elif a < 0:
            lower = max(lower, b/a)
        elif b < 0:
            raise ValueError('no nonnegative multiplier scale gives a finite bound')

    for i in needed:
        lo, hi = bounds[i]
        # residual = c - scale*g; missing upper requires residual >= 0,
        # missing lower requires residual <= 0.
        if hi is None:
            intersect_le(g[i], c[i])
        if lo is None:
            intersect_le(-g[i], -c[i])
    if lower > upper or upper < 0 or lower > 1:
        raise ValueError('no nonnegative multiplier scale gives a finite bound')
    return min(Fraction(1), upper)


def generate(path, maxdim, timelimit, maxcuts, bits, feastol):
    model = read_cbf(path)
    varcones, rowcones, dims, objective, offset, sense, rows, rhs, hentries, dentries = model
    nvars = len(varcones)
    if nvars <= 0 or any(n > maxdim for n in dims):
        raise ValueError('empty model or PSD block exceeds maxdim')
    bounds = strengthen_from_psd_diagonals(bounds_from_scalar_cones(varcones, rowcones, rows, rhs),
                                           dims, hentries, dentries)
    numeric_bounds = [(None if lo is None else finite_float(lo), None if hi is None else finite_float(hi))
                      for lo, hi in bounds]
    ubrows, eqrows, ub_rhs, eq_rhs = [], [], [], []
    for i, (cone, constant) in enumerate(zip(rowcones, rhs)):
        if cone == 'L+':
            ubrows.append((i, -1)); ub_rhs.append(finite_float(constant))
        elif cone == 'L-':
            ubrows.append((i, 1)); ub_rhs.append(-finite_float(constant))
        elif cone == 'L=':
            eqrows.append((i, 1)); eq_rhs.append(-finite_float(constant))

    def scalar_matrix(indices):
        ri, ci, vals = [], [], []
        for target, (source, factor) in enumerate(indices):
            for j, coefficient in rows[source].items():
                ri.append(target); ci.append(j); vals.append(factor*finite_float(coefficient))
        return coo_matrix((vals, (ri, ci)), shape=(len(indices), nvars)).tocsr()

    scalar_ub = scalar_matrix(ubrows)
    scalar_eq = scalar_matrix(eqrows)
    # Store each lower-triangular entry once.  SCIP normalizes upper-triangle
    # coordinates to the same entry; duplicates were rejected by read_cbf.
    tri = [np.tril_indices(n) for n in dims]
    hrow = [[] for _ in dims]
    hcol = [[] for _ in dims]
    hval = [[] for _ in dims]
    constants = [np.zeros(n*(n+1)//2) for n in dims]
    for b, j, r, c, value in hentries:
        r, c = max(r, c), min(r, c)
        hrow[b].append(r*(r+1)//2+c); hcol[b].append(j); hval[b].append(finite_float(value))
    for b, r, c, value in dentries:
        r, c = max(r, c), min(r, c)
        constants[b][r*(r+1)//2+c] += finite_float(value)
    hmat = [coo_matrix((hval[b], (hrow[b], hcol[b])),
                       shape=(dims[b]*(dims[b]+1)//2, nvars)).tocsr() for b in range(len(dims))]
    sign = 1 if sense == 'MIN' else -1
    objective_np = np.array([sign*finite_float(value) for value in objective])
    cuts = []  # (block, exact rational vector, numerical coefficients, numerical constant)
    last_result = None
    last_used = 0
    started = time.monotonic()
    seeded = False

    def add_ray(block, exact_vector):
        v = np.array([finite_float(value) for value in exact_vector])
        r, c = tri[block]
        weights = v[r]*v[c]*np.where(r == c, 1., 2.)
        coefficients = np.asarray(weights @ hmat[block]).reshape(-1)
        constant = float(weights @ constants[block])
        cuts.append((block, exact_vector, coefficients, constant))

    def seed_coordinate_rays():
        # Every fixed vector v gives a globally valid PSD ray inequality.
        # Try sparse diagonals and +/- pairs with variable coefficients to
        # bound some initially unbounded scalar relaxations; this may fail.
        for block, n in enumerate(dims):
            for r in range(n):
                pos = r*(r+1)//2+r
                if hmat[block].indptr[pos+1] > hmat[block].indptr[pos]:
                    vector = [Fraction(0)]*n
                    vector[r] = Fraction(1)
                    add_ray(block, vector)
                    if len(cuts) >= maxcuts:
                        return
            for r in range(1, n):
                for c in range(r):
                    pos = r*(r+1)//2+c
                    if hmat[block].indptr[pos+1] == hmat[block].indptr[pos]:
                        continue
                    for sign in (1, -1):
                        vector = [Fraction(0)]*n
                        vector[r], vector[c] = Fraction(1), Fraction(sign)
                        add_ray(block, vector)
                        if len(cuts) >= maxcuts:
                            return

    while True:
        remaining = timelimit - (time.monotonic()-started)
        if remaining <= 0:
            break
        if cuts:
            cut_matrix = coo_matrix(np.stack([-cut[2] for cut in cuts])).tocsr()
            aub = vstack((scalar_ub, cut_matrix), format='csr')
            bub = np.array(ub_rhs + [cut[3] for cut in cuts])
        else:
            aub, bub = scalar_ub, np.array(ub_rhs)
        result = linprog(objective_np, A_ub=aub if aub.shape[0] else None,
                         b_ub=bub if aub.shape[0] else None,
                         A_eq=scalar_eq if eqrows else None,
                         b_eq=np.array(eq_rhs) if eqrows else None,
                         bounds=numeric_bounds, method='highs', options={'time_limit': remaining})
        if not result.success:
            if last_result is None and result.status == 3 and not seeded and maxcuts > 0:
                seeded = True
                seed_coordinate_rays()
                if cuts:
                    continue
            if last_result is None:
                raise ValueError(f'outer relaxation did not solve: {result.message}')
            break
        last_result, last_used = result, len(cuts)
        worst = None
        for b, n in enumerate(dims):
            flat = constants[b] + hmat[b].dot(result.x)
            matrix = np.zeros((n, n))
            matrix[tri[b]] = flat
            matrix[(tri[b][1], tri[b][0])] = flat
            eigenvalues, eigenvectors = np.linalg.eigh(matrix)
            if worst is None or eigenvalues[0] < worst[0]:
                worst = (float(eigenvalues[0]), b, eigenvectors[:, 0])
        if worst is None or worst[0] >= -feastol or len(cuts) >= maxcuts:
            break
        _, block, vector = worst
        denom = 1 << bits
        nums = np.rint(vector*denom).astype(np.int64)
        if not np.any(nums):
            raise ValueError('rounded PSD ray vanished')
        exact_vector = [Fraction(int(value), denom) for value in nums]
        add_ray(block, exact_vector)
    if last_result is None:
        raise ValueError('time limit expired before a usable outer solve')

    rowmultipliers = [Fraction(0) for _ in rows]
    marginals = last_result.ineqlin.marginals if ubrows or last_used else []
    for (i, factor), value in zip(ubrows, marginals[:len(ubrows)]):
        value = float(value)
        if not math.isfinite(value):
            raise ValueError('nonfinite scalar LP multiplier')
        value = min(0., value)
        rowmultipliers[i] = Fraction.from_float(value if factor == 1 else -value)
    if eqrows:
        for (i, _), value in zip(eqrows, last_result.eqlin.marginals):
            value = float(value)
            if not math.isfinite(value):
                raise ValueError('nonfinite equality LP multiplier')
            rowmultipliers[i] = Fraction.from_float(value)
    factors = [[] for _ in dims]
    for cut, value in zip(cuts[:last_used], marginals[len(ubrows):]):
        value = float(value)
        if not math.isfinite(value):
            raise ValueError('nonfinite PSD-ray LP multiplier')
        value = min(0., value)
        weight = Fraction.from_float(-value)
        if weight:
            factors[cut[0]].append((cut[1], weight))
    scale = make_scale(model, rowmultipliers, factors, bounds)
    certificate = {
        'psd_factors': [{'vectors': [[str(x) for x in vector] for vector, _ in block],
                         'weights': [str(scale*weight) for _, weight in block]} for block in factors],
        'rows': [str(scale*value) for value in rowmultipliers],
    }
    checked_sense, exact_bound = check(path, certificate, maxdim)
    if checked_sense != sense:
        raise ValueError('objective sense changed while verifying certificate')
    return certificate, sense, exact_bound, last_result.fun + sign*finite_float(offset), last_used, scale


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('model', type=Path)
    parser.add_argument('certificate', type=Path)
    parser.add_argument('--time-limit', type=float, default=30.)
    parser.add_argument('--max-cuts', type=int, default=30)
    parser.add_argument('--maxdim', type=int, default=256)
    parser.add_argument('--ray-bits', type=int, default=24)
    parser.add_argument('--separation-tol', type=float, default=1e-7)
    args = parser.parse_args()
    if (not math.isfinite(args.time_limit) or args.time_limit <= 0 or args.max_cuts < 0
            or args.maxdim <= 0 or not 1 <= args.ray_bits <= 52
            or not math.isfinite(args.separation_tol) or args.separation_tol <= 0):
        parser.error('invalid numerical or size limit')
    if args.model.resolve() == args.certificate.resolve():
        parser.error('certificate output must not overwrite the CBF model')
    try:
        certificate, sense, bound, numeric, cuts, scale = generate(
            args.model, args.maxdim, args.time_limit, args.max_cuts, args.ray_bits, args.separation_tol)
        args.certificate.write_text(json.dumps(certificate, indent=2) + '\n')
    except (ValueError, OSError, OverflowError) as exc:
        print(f'certificate generation failed: {exc}', file=sys.stderr)
        return 2
    print(f'EXACT {"LOWER" if sense == "MIN" else "UPPER"} BOUND: {bound}')
    print(f'numerical normalized outer-LP objective: {numeric:.15g}; cuts used: {cuts}; multiplier scale: {scale}')
    print(f'exact-decimal certificate written to {args.certificate}')
    print('This certifies a source-model relaxation bound, not SCIP\'s tree bound or its rounded internal model.')
    return 0


if __name__ == '__main__':
    sys.exit(main())
