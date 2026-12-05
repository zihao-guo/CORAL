#!/usr/bin/env python3
"""Exercise the independent checker on the repository's 2x2 CBF example."""
from pathlib import Path
import subprocess
import sys
import tempfile

checker = Path(__file__).with_name('check_cbf.py')
model = Path('instances/example_small_cbf.cbf').resolve()
if not model.exists():
    raise SystemExit('run from the SCIP-SDP workspace root')

tests = [
    ('feasible', '-7', 'x_0 1\nx_1 1\nx_2 6\n', 0),
    ('indefinite', '-8', 'x_1 1\nx_2 6\n', 1),
    ('nonintegral', '-6.5', 'x_0 1\nx_1 1\nx_2 5.5\n', 1),
    ('linear', '-9', 'x_2 9\n', 1),
    ('wrong-objective', '-8', 'x_0 1\nx_1 1\nx_2 6\n', 1),
    ('unknown-variable', '-7', 'unknown 1\n', 2),
    ('duplicate-variable', '-7', 'x_0 1\nx_0 2\n', 2),
    ('duplicate-objective-line', '-7', 'objective value: -7\nx_0 1\nx_1 1\nx_2 6\n', 2),
    ('ambiguous-solution-number', '-7', 'x_0 1_0\n', 2),
]
with tempfile.TemporaryDirectory() as directory:
    directory = Path(directory)
    for name, obj, entries, expected in tests:
        solution = directory / (name + '.sol')
        solution.write_text(f'solution status: unknown\nobjective value: {obj}\n{entries}')
        result = subprocess.run([sys.executable, str(checker), str(model), str(solution)],
                                text=True, capture_output=True)
        if result.returncode != expected:
            raise AssertionError(f'{name}: expected {expected}, got {result.returncode}\n{result.stdout}\n{result.stderr}')
        print(f'{name}: ok')

    original = model.read_text()
    solution = directory / 'feasible.sol'
    solution.write_text('solution status: unknown\nobjective value: -7\nx_0 1\nx_1 1\nx_2 6\n')
    mutations = [
        ('duplicate-objective', 'OBJACOORD\n3\n0 1.000000', 'OBJACOORD\n4\n0 1.000000\n0 1.000000'),
        ('duplicate-linear', 'ACOORD\n12\n0 0 1.000000', 'ACOORD\n13\n0 0 1.000000\n0 0 1.000000'),
        ('duplicate-constant', 'BCOORD\n8\n0 -1.000000', 'BCOORD\n9\n0 -1.000000\n0 -1.000000'),
        ('duplicate-psd-coef', 'HCOORD\n5\n0 0 0 0 1.000000', 'HCOORD\n6\n0 0 0 0 1.000000\n0 0 0 0 1.000000'),
        ('duplicate-psd-const', 'DCOORD\n1\n1 1 1 2.100000', 'DCOORD\n2\n1 1 1 2.100000\n1 1 1 2.100000'),
        ('slash-decimal', 'OBJACOORD\n3\n0 1.000000', 'OBJACOORD\n3\n0 1/2'),
        ('extra-field', 'OBJACOORD\n3\n0 1.000000', 'OBJACOORD\n3\n0 1.000000 2'),
        ('underflow', 'OBJACOORD\n3\n0 1.000000', 'OBJACOORD\n3\n0 1e-999'),
        ('duplicate-integer', 'INT\n3\n0\n1\n2', 'INT\n4\n0\n1\n2\n2'),
    ]
    for name, before, after in mutations:
        assert before in original, name
        altered = directory / (name + '.cbf')
        altered.write_text(original.replace(before, after, 1))
        result = subprocess.run([sys.executable, str(checker), str(altered), str(solution)],
                                text=True, capture_output=True)
        if result.returncode != 2:
            raise AssertionError(f'{name}: expected rejection, got {result.returncode}\n{result.stdout}\n{result.stderr}')
        print(f'{name}: ok')
