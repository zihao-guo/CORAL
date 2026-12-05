#!/usr/bin/env python3
"""Estimate a numerical PSD-margin repair along one continuous variable."""
import argparse
import math

import numpy as np

from check_cbf import cone_error, read_model, read_solution


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('model')
    parser.add_argument('solution')
    parser.add_argument('variable', type=int, help='zero-based CBF scalar variable index')
    parser.add_argument('--direction', type=int, choices=(-1, 1), default=1)
    parser.add_argument('--target', type=float, default=1e-9)
    parser.add_argument('--max-step', type=float, default=1e9)
    args = parser.parse_args()
    if (args.variable < 0 or not math.isfinite(args.target) or not math.isfinite(args.max_step)
            or args.target <= 0 or args.max_step <= 0):
        parser.error('variable must be nonnegative; target and max-step must be positive')
    values, reported = read_solution(args.solution)
    base = read_model(args.model, values)
    if args.variable >= len(base[0]) or args.variable in base[2]:
        parser.error('variable must be an existing continuous CBF variable')
    probe = dict(values)
    probe[args.variable] = probe.get(args.variable, 0.) + args.direction
    unit = read_model(args.model, probe)
    blocks = base[5]
    derivatives = [b-a for a, b in zip(blocks, unit[5])]
    for i, derivative in enumerate(derivatives):
        eig = float(np.linalg.eigvalsh(derivative)[0])
        scale = max(1., float(np.linalg.norm(derivative, ord=np.inf)))
        print(f'block {i} directional derivative min_eigenvalue={eig:.12g}, scale={scale:.12g}')
        if eig < -1e-12 * scale:
            raise SystemExit('direction is not numerically PSD-monotone')

    def margin(step):
        return min(float(np.linalg.eigvalsh(b + step*d)[0]) for b, d in zip(blocks, derivatives))

    lo, hi = 0., min(1., args.max_step)
    while margin(hi) < args.target and hi < args.max_step:
        hi = min(2*hi, args.max_step)
    if margin(hi) < args.target:
        raise SystemExit('target PSD margin was not reached within max-step')
    for _ in range(50):
        mid = (lo + hi) / 2
        if margin(mid) >= args.target:
            hi = mid
        else:
            lo = mid
    repaired = dict(values)
    repaired[args.variable] = values.get(args.variable, 0.) + args.direction * hi
    x, cones, ints, rows, rowcones, newblocks, objective = read_model(args.model, repaired)
    integererr = max((abs(x[i]-round(x[i])) for i in ints), default=0.)
    print(f'original objective={reported:.15g}, step={hi:.12g}, direction={args.direction}, '
          f'adjusted objective={objective:.15g}')
    print(f'adjusted min PSD eigenvalue={min(float(np.linalg.eigvalsh(b)[0]) for b in newblocks):.12g}, '
          f'variable cone violation={cone_error(x, cones):.3g}, row violation={cone_error(rows, rowcones):.3g}, '
          f'integrality violation={integererr:.3g}')
    print('Diagnostic only: check all residuals and tolerances; this is not a formal certificate.')


if __name__ == '__main__':
    main()
