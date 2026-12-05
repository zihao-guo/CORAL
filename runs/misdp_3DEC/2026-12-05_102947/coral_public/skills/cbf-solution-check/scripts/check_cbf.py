#!/usr/bin/env python3
"""Numerical check of scalar and PSD constraints in a limited CBF subset."""
import argparse
import math
import re
import sys

import numpy as np

from check_dual_exact import cbf_int, fields_of, validate_cbf_decimal


def cbf_float(token):
    token = validate_cbf_decimal(token)
    value = float(token)
    mantissa = re.split('[eE]', token, maxsplit=1)[0]
    if not math.isfinite(value) or (value == 0 and any(ch in '123456789' for ch in mantissa)):
        raise ValueError('CBF coefficient is nonfinite or underflows to zero')
    return value


def nonempty_lines(path):
    with open(path) as stream:
        for line in stream:
            line = line.strip()
            if line and not line.startswith('#'):
                yield line


def read_solution(path):
    values = {}
    objective = None
    for line in nonempty_lines(path):
        if line.startswith('solution status:'):
            continue
        if line.startswith('objective value:'):
            if objective is not None:
                raise ValueError('duplicate solution objective')
            objective = cbf_float(line.split(':', 1)[1].strip())
            continue
        m = re.match(r'^x_(\d+)\s+(\S+)(?:\s|$)', line)
        if m is None:
            raise ValueError(f'unexpected solution line: {line}')
        idx, val = int(m.group(1)), cbf_float(m.group(2))
        if idx in values or not math.isfinite(val):
            raise ValueError(f'duplicate or nonfinite solution value: {line}')
        values[idx] = val
    if objective is None or not math.isfinite(objective):
        raise ValueError('missing or nonfinite solution objective')
    return values, objective


def read_model(path, values):
    lines = iter(nonempty_lines(path))
    nvars = None
    nrows = None
    x = None
    varcones = []
    rowcones = []
    ints = []
    rows = None
    blocks = None
    objective = 0.0
    sections = set()
    coordinates = {name: set() for name in ('OBJACOORD', 'ACOORD', 'BCOORD', 'HCOORD', 'DCOORD')}
    for section in lines:
        if section in sections:
            raise ValueError(f'repeated section {section}')
        sections.add(section)
        if section == 'VER':
            if next(lines) not in ('1', '2', '3'):
                raise ValueError('unsupported CBF version')
        elif section == 'OBJSENSE':
            if next(lines) not in ('MIN', 'MAX'):
                raise ValueError('unsupported objective sense')
        elif section in ('VAR', 'CON'):
            count, groups = map(cbf_int, fields_of(next(lines), 2))
            if count < 0 or groups < 0:
                raise ValueError('negative cone dimension')
            cones = []
            for _ in range(groups):
                kind, size = fields_of(next(lines), 2)
                size = cbf_int(size)
                if kind not in ('F', 'L+', 'L-', 'L=') or size <= 0:
                    raise ValueError(f'unsupported cone {kind} size {size}')
                cones.extend([kind] * size)
            if len(cones) != count:
                raise ValueError(f'{section} cone size mismatch')
            if section == 'VAR':
                nvars, varcones = count, cones
                if any(i >= nvars for i in values):
                    raise ValueError('solution contains an out-of-range variable')
                x = np.array([values.get(i, 0.0) for i in range(nvars)])
            else:
                nrows, rowcones = count, cones
                rows = np.zeros(count)
        elif section == 'INT':
            count = cbf_int(next(lines))
            if count < 0 or x is None:
                raise ValueError('invalid integer count or missing variables')
            ints = [cbf_int(next(lines)) for _ in range(count)]
            if len(set(ints)) != len(ints):
                raise ValueError('duplicate integer index')
        elif section == 'PSDCON':
            count = cbf_int(next(lines))
            if count < 0:
                raise ValueError('negative PSD block count')
            dimensions = [cbf_int(next(lines)) for _ in range(count)]
            if any(n <= 0 for n in dimensions):
                raise ValueError('nonpositive PSD block size')
            blocks = [np.zeros((n, n)) for n in dimensions]
        elif section == 'OBJBCOORD':
            objective += cbf_float(next(lines))
        elif section in ('OBJACOORD', 'ACOORD', 'BCOORD', 'HCOORD', 'DCOORD'):
            count = cbf_int(next(lines))
            if count < 0:
                raise ValueError('negative coordinate count')
            for _ in range(count):
                fields = fields_of(next(lines), {'OBJACOORD': 2, 'ACOORD': 3, 'BCOORD': 2,
                                                  'HCOORD': 5, 'DCOORD': 4}[section])
                if section == 'OBJACOORD':
                    j, value = cbf_int(fields[0]), cbf_float(fields[1])
                    if x is None or j < 0 or j >= nvars:
                        raise ValueError('invalid objective variable index')
                    key = (j,)
                    if key in coordinates[section]:
                        raise ValueError('duplicate objective coordinate')
                    coordinates[section].add(key)
                    objective += value * x[j]
                elif section == 'ACOORD':
                    i, j, value = cbf_int(fields[0]), cbf_int(fields[1]), cbf_float(fields[2])
                    if rows is None or x is None or not 0 <= i < nrows or not 0 <= j < nvars:
                        raise ValueError('invalid linear coordinate')
                    key = (i, j)
                    if key in coordinates[section]:
                        raise ValueError('duplicate linear coordinate')
                    coordinates[section].add(key)
                    rows[i] += value * x[j]
                elif section == 'BCOORD':
                    i, value = cbf_int(fields[0]), cbf_float(fields[1])
                    if rows is None or not 0 <= i < nrows:
                        raise ValueError('invalid linear constant coordinate')
                    key = (i,)
                    if key in coordinates[section]:
                        raise ValueError('duplicate linear constant')
                    coordinates[section].add(key)
                    rows[i] += value
                else:
                    if section == 'HCOORD':
                        b, j, r, c, value = cbf_int(fields[0]), cbf_int(fields[1]), cbf_int(fields[2]), cbf_int(fields[3]), cbf_float(fields[4])
                        if x is None or not 0 <= j < nvars:
                            raise ValueError('invalid PSD variable coordinate')
                        key = (b, j, min(r, c), max(r, c))
                        value *= x[j]
                    else:
                        b, r, c, value = cbf_int(fields[0]), cbf_int(fields[1]), cbf_int(fields[2]), cbf_float(fields[3])
                        key = (b, min(r, c), max(r, c))
                    if blocks is None or not 0 <= b < len(blocks) or not 0 <= r < len(blocks[b]) or not 0 <= c < len(blocks[b]):
                        raise ValueError('invalid PSD matrix coordinate')
                    if key in coordinates[section]:
                        raise ValueError('duplicate PSD coordinate')
                    coordinates[section].add(key)
                    blocks[b][r, c] += value
                    if r != c:
                        blocks[b][c, r] += value
        else:
            raise ValueError(f'unsupported CBF section {section}')
    if x is None or rows is None or blocks is None or 'VER' not in sections or 'OBJSENSE' not in sections:
        raise ValueError('VAR, CON, and PSDCON sections are required')
    if any(i < 0 or i >= nvars for i in ints):
        raise ValueError('invalid integer index')
    if not math.isfinite(objective) or not np.isfinite(rows).all() or any(not np.isfinite(b).all() for b in blocks):
        raise ValueError('nonfinite model reconstruction')
    return x, varcones, ints, rows, rowcones, blocks, objective


def cone_error(values, cones):
    errors = [max(0., -v) if k == 'L+' else max(0., v) if k == 'L-' else abs(v) if k == 'L=' else 0.
              for v, k in zip(values, cones)]
    return max(errors, default=0.)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('model')
    parser.add_argument('solution')
    parser.add_argument('--tol', type=float, default=1e-6)
    args = parser.parse_args()
    if args.tol <= 0 or not math.isfinite(args.tol):
        raise ValueError('tolerance must be finite and positive')
    values, reported = read_solution(args.solution)
    x, varcones, ints, rows, rowcones, blocks, objective = read_model(args.model, values)
    varerr = cone_error(x, varcones)
    rowerr = cone_error(rows, rowcones)
    interr = max((abs(x[i] - round(x[i])) for i in ints), default=0.)
    eigs = [float(np.linalg.eigvalsh(b)[0]) for b in blocks]
    scales = [max(1., float(np.linalg.norm(b, ord=np.inf))) for b in blocks]
    objerr = abs(reported - objective)
    print(f'objective reconstructed={objective:.15g} reported={reported:.15g} error={objerr:.3g}')
    print(f'maximum absolute violation: variable cones={varerr:.3g} rows={rowerr:.3g} integrality={interr:.3g}')
    for i, (eig, scale) in enumerate(zip(eigs, scales)):
        print(f'PSD block {i}: min_eigenvalue={eig:.12g} inf_norm_scale={scale:.12g} normalized={eig/scale:.3g}')
    valid = (varerr <= args.tol and rowerr <= args.tol and interr <= args.tol
             and objerr <= args.tol * max(1., abs(objective))
             and all(e >= -args.tol * s for e, s in zip(eigs, scales)))
    print('PASS (numerical, not a proof)' if valid else 'FAIL')
    return 0 if valid else 1


if __name__ == '__main__':
    try:
        sys.exit(main())
    except (ValueError, IndexError, StopIteration) as exc:
        print(f'check failed: {exc}', file=sys.stderr)
        sys.exit(2)
