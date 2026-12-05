#!/usr/bin/env python3
"""Generate and exactly verify a CBF bound using only scalar constraints."""
import argparse
from fractions import Fraction
import json
import math
from pathlib import Path
import sys

import numpy as np
from scipy.optimize import linprog
from scipy.sparse import coo_matrix

from check_dual_exact import bounds_from_scalar_cones, check, read_cbf, strengthen_from_psd_diagonals


def finite_float(value):
    result = float(value)
    if not math.isfinite(result):
        raise ValueError('model value exceeds numerical LP range')
    return result


def generate(model, maxdim, timelimit):
    varcones, rowcones, dims, objective, offset, sense, rows, rhs, hentries, dentries = read_cbf(model)
    nvars = len(varcones)
    if any(n > maxdim for n in dims):
        raise ValueError('PSD block exceeds maxdim')
    varbounds = bounds_from_scalar_cones(varcones, rowcones, rows, rhs)
    varbounds = strengthen_from_psd_diagonals(varbounds, dims, hentries, dentries)
    bounds = [(None if lo is None else finite_float(lo), None if hi is None else finite_float(hi))
              for lo, hi in varbounds]
    ubrows, eqrows = [], []
    ub_rhs, eq_rhs = [], []
    for i, (cone, constant) in enumerate(zip(rowcones, rhs)):
        if cone == 'L+':
            ubrows.append((i, -1))
            ub_rhs.append(finite_float(constant))
        elif cone == 'L-':
            ubrows.append((i, 1))
            ub_rhs.append(-finite_float(constant))
        elif cone == 'L=':
            eqrows.append((i, 1))
            eq_rhs.append(-finite_float(constant))

    def sparse(indices):
        ri, ci, vals = [], [], []
        for target, (source, factor) in enumerate(indices):
            for j, coefficient in rows[source].items():
                ri.append(target)
                ci.append(j)
                vals.append(factor * finite_float(coefficient))
        return coo_matrix((vals, (ri, ci)), shape=(len(indices), nvars)).tocsr()

    sign = 1 if sense == 'MIN' else -1
    obj = np.array([sign*finite_float(x) for x in objective])
    result = linprog(obj, A_ub=sparse(ubrows) if ubrows else None,
                     b_ub=np.array(ub_rhs) if ubrows else None,
                     A_eq=sparse(eqrows) if eqrows else None,
                     b_eq=np.array(eq_rhs) if eqrows else None,
                     bounds=bounds, method='highs', options={'time_limit': timelimit})
    if not result.success:
        raise ValueError(f'linear relaxation did not solve optimally: {result.message}')

    multipliers = [Fraction(0) for _ in rows]
    if ubrows:
        for (i, factor), value in zip(ubrows, result.ineqlin.marginals):
            value = float(value)
            if not math.isfinite(value):
                raise ValueError('LP returned a nonfinite inequality multiplier')
            # HiGHS multipliers are nonpositive for <= rows.  Convert their
            # sign to the original CBF cone and clamp any numerical sign noise.
            value = min(0., value)
            multipliers[i] = Fraction.from_float(value if factor == 1 else -value)
    if eqrows:
        for (i, _), value in zip(eqrows, result.eqlin.marginals):
            value = float(value)
            if not math.isfinite(value):
                raise ValueError('LP returned a nonfinite equality multiplier')
            multipliers[i] = Fraction.from_float(value)
    certificate = {
        'psd': [[['0' for _ in range(n)] for _ in range(n)] for n in dims],
        'rows': [str(value) for value in multipliers],
    }
    checked_sense, exact_bound = check(model, certificate, maxdim)
    if checked_sense != sense:
        raise ValueError('objective sense changed while verifying certificate')
    return certificate, sense, exact_bound, result.fun + sign*finite_float(offset)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('model', type=Path)
    parser.add_argument('certificate', type=Path)
    parser.add_argument('--maxdim', type=int, default=256)
    parser.add_argument('--time-limit', type=float, default=30.)
    args = parser.parse_args()
    if args.maxdim <= 0 or not math.isfinite(args.time_limit) or args.time_limit <= 0:
        parser.error('maxdim and time-limit must be positive')
    if args.model.resolve() == args.certificate.resolve():
        parser.error('certificate output must not overwrite the CBF model')
    try:
        certificate, sense, bound, numeric = generate(args.model, args.maxdim, args.time_limit)
        args.certificate.write_text(json.dumps(certificate, indent=2) + '\n')
    except (ValueError, OSError, OverflowError) as exc:
        print(f'certificate generation failed: {exc}', file=sys.stderr)
        return 2
    print(f'EXACT {"LOWER" if sense == "MIN" else "UPPER"} BOUND: {bound}')
    print(f'numerical normalized LP objective: {numeric:.15g}')
    print(f'verified exact-decimal certificate written to {args.certificate}')
    print('PSD multipliers are zero; this is a scalar-relaxation bound, not a SCIP tree certificate.')
    return 0


if __name__ == '__main__':
    sys.exit(main())
