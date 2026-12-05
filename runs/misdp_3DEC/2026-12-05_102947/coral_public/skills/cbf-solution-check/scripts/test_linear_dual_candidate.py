#!/usr/bin/env python3
"""Test exact correction of automatically generated scalar LP certificates."""
import importlib.util
from pathlib import Path
from fractions import Fraction
import tempfile

source = Path(__file__).with_name('linear_dual_candidate.py')
spec = importlib.util.spec_from_file_location('generator', source)
generator = importlib.util.module_from_spec(spec)
spec.loader.exec_module(generator)


def model(sense='MIN', coefficient='1', lower='1', with_psd=False):
    return f'''VER
1

OBJSENSE
{sense}

VAR
1 1
F 1

CON
2 1
L+ 2

PSDCON
{1 if with_psd else 0}
{2 if with_psd else ''}

OBJACOORD
1
0 {coefficient}

ACOORD
2
0 0 1
1 0 -1

BCOORD
2
0 -{lower}
1 2
''' + ('''\nHCOORD
1
0 0 0 0 1

DCOORD
2
0 1 0 1
0 1 1 1
''' if with_psd else '')


def two_variable_model(sense='MIN', equality=False, upper='1'):
    if equality:
        cone, acoords, bcoords = 'L= 1', ['0 0 3', '0 1 3'], ['0 -1']
    else:
        cone = 'L+ 5'
        acoords = ['0 0 1', '1 0 -1', '2 1 1', '3 1 -1',
                   f'4 0 {3 if sense == "MIN" else -3}', f'4 1 {3 if sense == "MIN" else -3}']
        bcoords = [f'1 {upper}', f'3 {upper}', f'4 {-1 if sense == "MIN" else 1}']
    rows = 1 if equality else 5
    return '\n\n'.join([
        'VER\n1', f'OBJSENSE\n{sense}', 'VAR\n2 1\nF 2', f'CON\n{rows} 1\n{cone}',
        'PSDCON\n0', 'OBJACOORD\n2\n0 1\n1 1',
        'ACOORD\n' + str(len(acoords)) + '\n' + '\n'.join(acoords),
        'BCOORD\n' + str(len(bcoords)) + '\n' + '\n'.join(bcoords),
    ]) + '\n'


cases = [
    ('minimum', model(), 'MIN', Fraction(1)),
    ('maximum', model('MAX'), 'MAX', Fraction(2)),
    ('source-rounding', model(coefficient='1.0000000000000001'), 'MIN', Fraction('1.0000000000000001')),
    ('source-underflow', model(lower='1e-400'), 'MIN', Fraction(1, 10**400)),
    ('psd-ignored-safely', model(lower='0', with_psd=True), 'MIN', Fraction(0)),
]
with tempfile.TemporaryDirectory() as directory:
    path = Path(directory) / 'model.cbf'
    for name, text, expected_sense, expected in cases:
        path.write_text(text)
        certificate, sense, bound, _ = generator.generate(path, 256, 10.)
        assert sense == expected_sense and bound == expected, (name, sense, bound)
        assert all(all(all(value == '0' for value in row) for row in block) for block in certificate['psd'])
        print(name, 'ok')

    path.write_text(two_variable_model())
    _, sense, bound, _ = generator.generate(path, 256, 10.)
    assert sense == 'MIN' and bound <= Fraction(1, 3) and Fraction(1, 3)-bound < Fraction(1, 10**12), bound
    print('inexact-multiplier-correction ok')

    path.write_text(two_variable_model(sense='MAX', upper='1000000000000000'))
    _, sense, bound, _ = generator.generate(path, 256, 10.)
    assert sense == 'MAX' and bound >= Fraction(1, 3), bound
    print('wide-bound-conservative-correction ok')

    path.write_text(two_variable_model(equality=True))
    try:
        generator.generate(path, 256, 10.)
    except ValueError as exc:
        assert 'no finite' in str(exc), exc
    else:
        raise AssertionError('rounded free-variable residual must not yield a certificate')
    print('unbounded-residual-rejection ok')
