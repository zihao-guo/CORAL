#!/usr/bin/env python3
"""Exercise exact dual-certificate verification on analytic CBF examples."""
import json
import importlib.util
import itertools
import math
from pathlib import Path
from fractions import Fraction
import random
import subprocess
import sys
import tempfile

checker = Path(__file__).with_name('check_dual_exact.py')


def sdp_model(maximize=False):
    # M(x) = [[x,1],[1,1]] >= 0 iff x >= 1.
    return f'''VER
1

OBJSENSE
{'MAX' if maximize else 'MIN'}

VAR
1 1
F 1

CON
0 0

PSDCON
1
2

OBJACOORD
1
0 {-1 if maximize else 1}

HCOORD
1
0 0 0 0 1

DCOORD
2
0 1 0 1
0 1 1 1
'''


def offdiag_model():
    # M(x) = [[1,x],[x,1]]; diagonal-only propagation finds no bound on x.
    return '''VER
1

OBJSENSE
MIN

VAR
1 1
F 1

CON
0 0

PSDCON
1
2

OBJACOORD
1
0 1

HCOORD
1
0 0 1 0 1

DCOORD
2
0 0 0 1
0 1 1 1
'''


def diagonal_upper_model():
    # M(x) = [[1-x,0],[0,1]], so min -x >= -1.
    return '''VER
1

OBJSENSE
MIN

VAR
1 1
F 1

CON
0 0

PSDCON
1
2

OBJACOORD
1
0 -1

HCOORD
1
0 0 0 0 -1

DCOORD
2
0 0 0 1
0 1 1 1
'''


def affine_diagonal_model():
    # The only PSD diagonal is 2x-3, so x >= 3/2.
    return '''VER
1

OBJSENSE
MIN

VAR
1 1
F 1

CON
0 0

PSDCON
1
1

OBJACOORD
1
0 1

HCOORD
1
0 0 0 0 2

DCOORD
1
0 0 0 -3
'''


def multivariable_diagonal_model():
    # x+y+1 >= 0 alone does not bound free x or y individually.
    return '''VER
1

OBJSENSE
MIN

VAR
2 1
F 2

CON
0 0

PSDCON
1
1

OBJACOORD
1
0 1

HCOORD
2
0 0 0 0 1
0 1 0 0 1

DCOORD
1
0 0 0 1
'''


def linear_model(maximize=False, cone='L+'):
    # 1 <= x <= 2, encoded entirely in scalar affine rows.
    return f'''VER
1

OBJSENSE
{'MAX' if maximize else 'MIN'}

VAR
1 1
F 1

CON
2 1
{cone} 2

PSDCON
0

OBJACOORD
1
0 1

ACOORD
2
0 0 {1 if cone == 'L+' else -1}
1 0 {-1 if cone == 'L+' else 1}

BCOORD
2
0 {-1 if cone == 'L+' else 1}
1 {2 if cone == 'L+' else -2}
'''


def equality_model(maximize=False, cone='L='):
    return f'''VER
1

OBJSENSE
{'MAX' if maximize else 'MIN'}

VAR
1 1
F 1

CON
1 1
{cone} 1

PSDCON
0

OBJACOORD
1
0 1

ACOORD
1
0 0 1

BCOORD
1
0 -1
'''


tests = [
    ('psd-min', sdp_model(), {'psd': [[['1', '-1'], ['-1', '1']]], 'rows': []}, 0, 'LOWER BOUND: 1'),
    ('psd-min-factored', sdp_model(), {'psd_factors': [{'vectors': [['1', '-1']], 'weights': ['1']}], 'rows': []}, 0, 'LOWER BOUND: 1'),
    ('psd-negative-factor', sdp_model(), {'psd_factors': [{'vectors': [['1', '-1']], 'weights': ['-1']}], 'rows': []}, 2, 'weight must be nonnegative'),
    ('psd-bad-factor-size', sdp_model(), {'psd_factors': [{'vectors': [['1']], 'weights': ['1']}], 'rows': []}, 2, 'vector dimension mismatch'),
    ('psd-max', sdp_model(True), {'psd': [[['1', '-1'], ['-1', '1']]], 'rows': []}, 0, 'UPPER BOUND: -1'),
    ('indefinite', sdp_model(), {'psd': [[['1', '-1'], ['-1', '9/10']]], 'rows': []}, 2, 'not symmetric positive semidefinite'),
    ('zero-pivot', sdp_model(), {'psd': [[['0', '1'], ['1', '1']]], 'rows': []}, 2, 'not symmetric positive semidefinite'),
    ('nonsymmetric', sdp_model(), {'psd': [[['1', '-1'], ['0', '1']]], 'rows': []}, 2, 'not symmetric positive semidefinite'),
    ('float-rejected', sdp_model(), {'psd': [[[1.0, '-1'], ['-1', '1']]], 'rows': []}, 2, 'not JSON floats'),
    ('linear-lower', linear_model(), {'psd': [], 'rows': ['0', '0']}, 0, 'LOWER BOUND: 1'),
    ('linear-upper', linear_model(True), {'psd': [], 'rows': ['0', '0']}, 0, 'UPPER BOUND: 2'),
    ('linear-multiplier', linear_model(), {'psd': [], 'rows': ['1', '0']}, 0, 'LOWER BOUND: 1'),
    ('linear-minus', linear_model(True, 'L-'), {'psd': [], 'rows': ['0', '-1']}, 0, 'UPPER BOUND: 2'),
    ('bad-sign', linear_model(), {'psd': [], 'rows': ['-1', '0']}, 2, 'invalid multiplier sign'),
    ('equality-min', equality_model(), {'psd': [], 'rows': ['1']}, 0, 'LOWER BOUND: 1'),
    ('equality-max', equality_model(True), {'psd': [], 'rows': ['-1']}, 0, 'UPPER BOUND: 1'),
    ('free-row-multiplier', equality_model(cone='F'), {'psd': [], 'rows': ['1']}, 2, 'invalid multiplier sign'),
    ('psd-diagonal-lower', sdp_model(), {'psd': [[['0', '0'], ['0', '0']]], 'rows': []}, 0, 'LOWER BOUND: 0'),
    ('psd-diagonal-upper', diagonal_upper_model(), {'psd': [[['0', '0'], ['0', '0']]], 'rows': []}, 0, 'LOWER BOUND: -1'),
    ('psd-diagonal-offset', affine_diagonal_model(), {'psd': [[['0']]], 'rows': []}, 0, 'LOWER BOUND: 3/2'),
    ('psd-diagonal-multivar', multivariable_diagonal_model(), {'psd': [[['0']]], 'rows': []}, 2, 'no finite lower bound'),
    ('unbounded-residual', offdiag_model(), {'psd': [[['0', '0'], ['0', '0']]], 'rows': []}, 2, 'no finite lower bound'),
    ('slash-objective', linear_model().replace('OBJACOORD\n1\n0 1', 'OBJACOORD\n1\n0 -1/2'),
     {'psd': [], 'rows': ['0', '0']}, 2, 'not a supported decimal literal'),
    ('underscore-bound', linear_model().replace('BCOORD\n2\n0 -1', 'BCOORD\n2\n0 -1_0'),
     {'psd': [], 'rows': ['0', '0']}, 2, 'not a supported decimal literal'),
    ('slash-sdp', sdp_model().replace('0 0 0 0 1', '0 0 0 0 1/2'),
     {'psd': [[['1', '-1'], ['-1', '1']]], 'rows': []}, 2, 'not a supported decimal literal'),
    ('scientific-objective', linear_model().replace('OBJACOORD\n1\n0 1', 'OBJACOORD\n1\n0 1e0'),
     {'psd': [], 'rows': ['0', '0']}, 0, 'LOWER BOUND: 1'),
    ('underscore-index', linear_model().replace('OBJACOORD\n1\n0 1', 'OBJACOORD\n1\n0_0 1'),
     {'psd': [], 'rows': ['0', '0']}, 2, 'not a supported decimal integer'),
    ('leading-zero-index', linear_model().replace('OBJACOORD\n1\n0 1', 'OBJACOORD\n1\n00 1'),
     {'psd': [], 'rows': ['0', '0']}, 2, 'not a supported decimal integer'),
    ('duplicate-objective', linear_model().replace('OBJACOORD\n1\n0 1', 'OBJACOORD\n2\n0 1\n0 1'),
     {'psd': [], 'rows': ['0', '0']}, 2, 'duplicate objective coordinate'),
    ('duplicate-constant', linear_model().replace('BCOORD\n2\n0 -1\n1 2', 'BCOORD\n3\n0 -1\n0 -2\n1 2'),
     {'psd': [], 'rows': ['0', '0']}, 2, 'duplicate linear constant'),
    ('duplicate-linear', linear_model().replace('ACOORD\n2\n0 0 1', 'ACOORD\n3\n0 0 1\n0 0 1'),
     {'psd': [], 'rows': ['0', '0']}, 2, 'duplicate linear coordinate'),
    ('duplicate-psd-transpose', sdp_model().replace('DCOORD\n2\n0 1 0 1', 'DCOORD\n3\n0 1 0 1\n0 0 1 1'),
     {'psd': [[['1', '-1'], ['-1', '1']]], 'rows': []}, 2, 'duplicate PSD constant coordinate'),
    ('duplicate-psd-coefficient', sdp_model().replace('HCOORD\n1\n0 0 0 0 1', 'HCOORD\n2\n0 0 0 0 1\n0 0 0 0 1'),
     {'psd': [[['1', '-1'], ['-1', '1']]], 'rows': []}, 2, 'duplicate PSD coefficient coordinate'),
    ('extra-coordinate-field', linear_model().replace('OBJACOORD\n1\n0 1', 'OBJACOORD\n1\n0 1 2'),
     {'psd': [], 'rows': ['0', '0']}, 2, 'expected 2 fields'),
    ('duplicate-integer-index', sdp_model().replace('CON\n0 0', 'INT\n2\n0\n0\n\nCON\n0 0'),
     {'psd': [[['1', '-1'], ['-1', '1']]], 'rows': []}, 2, 'invalid integer index'),
    ('zero-sized-cone-group', linear_model().replace('CON\n2 1\nL+ 2', 'CON\n2 2\nL+ 0\nL+ 2'),
     {'psd': [], 'rows': ['0', '0']}, 2, 'unsupported CON cone'),
    ('source-decimal-rounding', linear_model().replace('OBJACOORD\n1\n0 1', 'OBJACOORD\n1\n0 1.0000000000000001'),
     {'psd': [], 'rows': ['0', '0']}, 0, 'LOWER BOUND: 10000000000000001/10000000000000000'),
    ('source-small-constant', linear_model().replace('BCOORD\n2\n0 -1', 'BCOORD\n2\n0 -1e-12'),
     {'psd': [], 'rows': ['0', '0']}, 0, 'LOWER BOUND: 1/1000000000000'),
]

with tempfile.TemporaryDirectory() as temp:
    modelpath = Path(temp) / 'model.cbf'
    certpath = Path(temp) / 'certificate.json'
    for name, model, certificate, expected, message in tests:
        modelpath.write_text(model)
        certpath.write_text(json.dumps(certificate))
        result = subprocess.run([sys.executable, str(checker), str(modelpath), str(certpath)],
                                capture_output=True, text=True)
        assert result.returncode == expected and message in result.stdout + result.stderr, \
            (name, result.returncode, result.stdout, result.stderr)
        if expected == 0:
            assert 'not automatically a bound for SCIP' in result.stdout, (name, result.stdout)
        print(name, 'ok')

    modelpath.write_text(sdp_model())
    certpath.write_text('{"psd": [], "psd": [[["1", "-1"], ["-1", "1"]]], "rows": []}')
    result = subprocess.run([sys.executable, str(checker), str(modelpath), str(certpath)],
                            capture_output=True, text=True)
    assert result.returncode == 2 and 'duplicate certificate key' in result.stderr, (result.stdout, result.stderr)
    print('duplicate certificate key ok')

    # Deterministic arithmetic cross-check: sample feasible points from
    # generated 2x2 affine SDP models and verify weak duality independently.
    spec = importlib.util.spec_from_file_location('dualcheck', checker)
    dualcheck = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(dualcheck)
    rng = random.Random(24601)
    checked = 0
    for case in range(30):
        costs = [rng.randint(-3, 3) for _ in range(3)]
        offset = rng.randint(-2, 2)
        extra = [rng.randint(-2, 2) for _ in range(3)]
        extra_const = rng.randint(0, 3)
        matrices = [[rng.randint(-2, 2) for _ in range(3)] for _ in range(3)]
        diagonal = [rng.randint(1, 3), rng.randint(-1, 1), rng.randint(1, 3)]
        sense = 'MAX' if case % 2 else 'MIN'
        parts = [['VER', '1'], ['OBJSENSE', sense], ['VAR', '3 1', 'F 3'],
                 ['CON', '7 1', 'L+ 7'], ['PSDCON', '1', '2'],
                 ['OBJACOORD', '3', *(f'{i} {costs[i]}' for i in range(3))],
                 ['OBJBCOORD', str(offset)]]
        a = ['ACOORD', '9']
        for i in range(3):
            a += [f'{2*i} {i} 1', f'{2*i+1} {i} -1']
        a += [f'6 {i} {extra[i]}' for i in range(3)]
        parts.append(a)
        parts.append(['BCOORD', '4', '1 1', '3 1', '5 1', f'6 {extra_const}'])
        parts.append(['HCOORD', '9'] + [f'0 {i} {r} {c} {matrices[i][p]}'
                     for i in range(3) for p, (r, c) in enumerate(((0, 0), (1, 0), (1, 1)))])
        parts.append(['DCOORD', '3', f'0 0 0 {diagonal[0]}',
                      f'0 1 0 {diagonal[1]}', f'0 1 1 {diagonal[2]}'])
        modelpath.write_text('\n\n'.join('\n'.join(part) for part in parts) + '\n')
        v = [rng.randint(-2, 2), rng.randint(-2, 2)]
        certificate = {'psd': [[[v[i]*v[j] for j in range(2)] for i in range(2)]],
                       'rows': [rng.randint(0, 2) for _ in range(7)]}
        reported_sense, value = dualcheck.check(modelpath, certificate, 256)
        assert reported_sense == sense
        for point in itertools.product((Fraction(0), Fraction(1, 2), Fraction(1)), repeat=3):
            if sum(extra[i]*point[i] for i in range(3)) + extra_const < 0:
                continue
            entries = [Fraction(diagonal[p]) + sum(matrices[i][p]*point[i] for i in range(3))
                       for p in range(3)]
            if entries[0] < 0 or entries[2] < 0 or entries[0]*entries[2] < entries[1]**2:
                continue
            objective = offset + sum(costs[i]*point[i] for i in range(3))
            assert (value <= objective if sense == 'MIN' else value >= objective), (case, point, value, objective)
            checked += 1
    assert checked > 50, checked
    print('randomized weak-duality grid checks:', checked, 'feasible points')

    example = Path('instances/example_small_cbf.cbf')
    example_cert = checker.parent.parent / 'examples/example-small-dual.json'
    if example.is_file() and example_cert.is_file():
        result = subprocess.run([sys.executable, str(checker), str(example), str(example_cert)],
                                capture_output=True, text=True)
        assert result.returncode == 0 and 'LOWER BOUND: -44/5' in result.stdout, result.stdout + result.stderr
        # Independently check (x0,x1,x2)=(0,0,8) for this example and use the
        # integer-valued objective to round the exact -44/5 lower bound to -8.
        x0, x1, x2 = 0, 0, 8
        assert 1 <= x0+x1+x2 <= 8 and all(-10 <= v <= 10 for v in (x0, x1, x2))
        assert x0 >= 0 and x2 >= 0 and x0*x2-x1*x1 >= 0
        assert x2 >= 0 and x2*Fraction(21, 10)-x0*x0 >= 0
        assert x0-2*x1-x2 == -8 and math.ceil(Fraction(-44, 5)) == -8
        print('repository example exact integer optimum -8 ok')
