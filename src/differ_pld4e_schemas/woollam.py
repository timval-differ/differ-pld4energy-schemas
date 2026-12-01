"""
Reads the text exports (.dat) of J.A. Woollam's CompleteEASE ellipsometry
software. Kept free of NOMAD so that it can be replaced by an ellipsometry
reader such as pynxtools-ellips: in_situ.SE maps the result onto quantities
named after the NXellipsometry application definition.

An export has a title line, the acquisition method
(`VASEmethod[key=value, ...]`), the unit of the wavelengths and then one row
per point, separated by tabs:

- Psi/Delta rows: wavelength, angle of incidence, Psi, Delta, and the errors
  of Psi and Delta (in degrees). CompleteEASE 6 starts these rows with `E`,
  CompleteEASE 4 does not.
- `dPolE` rows: wavelength, angle, the measured depolarization (%) and a
  weight.
- `uR` rows: wavelength, angle, a value and a weight.

The rows of each kind are either grouped (all Psi/Delta rows first) or
interleaved per wavelength, for one or several angles of incidence. Fields
after the expected ones are ignored.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

__all__ = ['WoollamExport', 'is_woollam_export', 'read_woollam_dat']

METHOD_PREFIX = 'VASEmethod['
# A byte order mark that decoding left at the start of a line.
BOM = chr(0xFEFF)
# How many lines a title may take before the acquisition method.
_HEADER_LINES = 5
# The unit of the wavelengths, as CompleteEASE writes it, in nm.
_WAVELENGTH_UNITS = {'nm': 1.0, 'angstroms': 0.1, 'angstrom': 0.1, 'um': 1000.0}
PSI_DELTA = 'E'
DEPOLARIZATION = 'dPolE'
U_R = 'uR'
_PSI_DELTA_COLUMNS = ('wavelength', 'angle', 'psi', 'delta', 'psi_error', 'delta_error')
_EXTRA_COLUMNS = ('wavelength', 'angle', 'value', 'weight')


@dataclass
class WoollamExport:
    """
    The data of one export. The arrays are indexed [angle, wavelength], in the
    order of `angles` (ascending) and `wavelength` (as in the file, for the
    first angle).
    """

    title: str
    method: dict[str, str]
    wavelength: np.ndarray  # nm
    angles: np.ndarray  # degree
    psi: np.ndarray  # degree
    delta: np.ndarray  # degree
    psi_errors: np.ndarray  # degree
    delta_errors: np.ndarray  # degree
    depolarization: np.ndarray | None = None  # %; NaN where the file has none
    u_r: np.ndarray | None = None  # NaN where the file has none
    other_rows: list[str] = field(default_factory=list)  # kinds not read
    # What was read only in part, or not at all, besides Psi and Delta.
    problems: list[str] = field(default_factory=list)


def _method_line(lines: list[str]) -> int | None:
    for index, line in enumerate(lines[:_HEADER_LINES]):
        if line.lstrip(BOM).strip().startswith(METHOD_PREFIX):
            return index
    return None


def is_woollam_export(lines: list[str]) -> bool:
    """Whether the lines start like a CompleteEASE export."""
    return _method_line(lines) is not None


def _method_items(line: str) -> list[tuple[str, str]]:
    body = line.strip()[len(METHOD_PREFIX) :].rstrip(']')
    items = []
    for item in body.split(','):
        key, _, value = item.partition('=')
        if key.strip():
            items.append((key.strip(), value.strip()))
    return items


def parse_method(line: str) -> dict[str, str]:
    """`VASEmethod[A=1, B=x, Enabled]` as {'A': '1', 'B': 'x', 'Enabled': ''};
    of a key given twice, the first value."""
    method: dict[str, str] = {}
    for key, value in _method_items(line):
        method.setdefault(key, value)
    return method


def _repeated_keys(line: str) -> list[str]:
    keys = [key for key, _ in _method_items(line)]
    return sorted({key for key in keys if keys.count(key) > 1})


def _number(text: str) -> float:
    """A finite number, or NaN."""
    try:
        value = float(text)
    except ValueError:
        return math.nan
    return value if math.isfinite(value) else math.nan


def _rows(lines: list[str], first_line: int) -> dict[str, list[tuple[int, list[str]]]]:
    """The (line number, fields) of each kind of row; the untagged Psi/Delta
    rows of CompleteEASE 4 under `E`."""
    rows: dict[str, list[tuple[int, list[str]]]] = {}
    for number, line in enumerate(lines, first_line + 1):
        fields = [part.strip() for part in line.split('\t')]
        if not fields[0]:
            continue
        kind = PSI_DELTA if not math.isnan(_number(fields[0])) else fields[0]
        if fields[0] == kind:
            fields = fields[1:]
        rows.setdefault(kind, []).append((number, fields))
    return rows


def _numbers(rows: list[tuple[int, list[str]]], names: tuple[str, ...]) -> pd.DataFrame:
    """The first len(names) fields of the rows as finite numbers."""
    table = []
    for number, fields in rows:
        values = [_number(text) for text in fields[: len(names)]]
        if len(values) < len(names) or any(math.isnan(v) for v in values):
            raise ValueError(f'line {number}: expected {len(names)} numbers')
        table.append(values)
    return pd.DataFrame(table, columns=list(names))


def _check_axes(psi_delta: pd.DataFrame, rows: list[tuple[int, list[str]]]) -> None:
    """Refuse a wavelength that is not positive or an angle of incidence not
    between 0 and 90 degree: the spectra could not be placed."""
    lines = [number for number, _ in rows]
    for row, (wavelength, angle) in enumerate(
        psi_delta[['wavelength', 'angle']].to_numpy()
    ):
        if wavelength <= 0:
            raise ValueError(
                f'line {lines[row]}: wavelength {wavelength:g} is not positive'
            )
        if not 0 < angle < 90:  # noqa: PLR2004
            raise ValueError(
                f'line {lines[row]}: angle of incidence {angle:g} degree is not '
                'between 0 and 90'
            )


def _out_of_range(
    psi_delta: pd.DataFrame, rows: list[tuple[int, list[str]]]
) -> list[str]:
    """Psi values outside 0 to 90 degree and negative errors: they cannot be
    right, but are kept as exported."""
    lines = np.array([number for number, _ in rows])
    problems = []
    for bad, what in (
        (~psi_delta['psi'].between(0, 90), 'Psi outside 0 to 90 degree'),
        (psi_delta['psi_error'] < 0, 'negative errors of Psi'),
        (psi_delta['delta_error'] < 0, 'negative errors of Delta'),
    ):
        count = int(bad.sum())
        if count:
            rows_have = '1 row has' if count == 1 else f'{count} rows have'
            problems.append(
                f'{rows_have} {what} (first on line '
                f'{lines[bad.to_numpy()][0]}); kept as exported'
            )
    return problems


def _psi_delta_grid(
    psi_delta: pd.DataFrame,
) -> tuple[np.ndarray, np.ndarray, pd.DataFrame]:
    """
    The angles, the wavelengths (as at the first angle) and the Psi/Delta rows
    by (angle, wavelength). ValueError unless every angle has the same
    wavelengths, each once.
    """
    angles = np.unique(psi_delta['angle'].to_numpy())
    first = psi_delta[psi_delta['angle'] == angles[0]]['wavelength'].to_numpy()
    for angle in angles[1:]:
        others = psi_delta[psi_delta['angle'] == angle]['wavelength'].to_numpy()
        if not np.array_equal(np.sort(others), np.sort(first)):
            raise ValueError(
                f'the angles {angles[0]:g} and {angle:g} degree do not have the '
                'same wavelengths'
            )
    table = psi_delta.set_index(['angle', 'wavelength'])
    if table.index.duplicated().any():
        angle, wavelength = table.index[table.index.duplicated()][0]
        raise ValueError(
            f'the wavelength {wavelength:g} appears twice at {angle:g} degree'
        )
    return angles, first, table


def read_woollam_dat(lines: list[str]) -> WoollamExport:
    """
    The data of a CompleteEASE export from its lines. Raises ValueError for a
    file that is not one, or whose Psi and Delta cannot be read; dPolE and uR
    rows that cannot be read are reported in `problems`.
    """
    method_index = _method_line(lines)
    if method_index is None:
        raise ValueError(f'not a CompleteEASE export (no {METHOD_PREFIX}...] line)')
    unit = lines[method_index + 1].strip() if method_index + 1 < len(lines) else ''
    scale = _WAVELENGTH_UNITS.get(unit.lower())
    if scale is None:
        raise ValueError(
            f'line {method_index + 2}: spectral unit {unit!r} is not supported '
            '(nm, Angstroms or um)'
        )

    first_line = method_index + 2
    rows = _rows(lines[first_line:], first_line)
    if PSI_DELTA not in rows:
        raise ValueError('no Psi/Delta rows')
    psi_delta = _numbers(rows[PSI_DELTA], _PSI_DELTA_COLUMNS)
    _check_axes(psi_delta, rows[PSI_DELTA])

    angles, first, table = _psi_delta_grid(psi_delta)
    index = pd.MultiIndex.from_product([angles, first], names=['angle', 'wavelength'])
    shape = (len(angles), len(first))
    method_line = lines[method_index].lstrip(BOM)
    problems = [
        f'{key} is given twice in the VASEmethod line; the first value is used'
        for key in _repeated_keys(method_line)
    ]
    problems += _out_of_range(psi_delta, rows[PSI_DELTA])

    def grid(values: pd.Series) -> np.ndarray:
        return values.reindex(index).to_numpy(dtype=float).reshape(shape)

    def extra(kind: str) -> np.ndarray | None:
        if kind not in rows:
            return None
        try:
            values = _numbers(rows[kind], _EXTRA_COLUMNS)
        except ValueError as error:
            problems.append(f'{kind} rows not read: {error}')
            return None
        values = values.set_index(['angle', 'wavelength'])['value']
        if values.index.duplicated().any():
            problems.append(f'{kind} rows not read: a wavelength appears twice')
            return None
        result = grid(values)
        missing = int(np.isnan(result).sum())
        outside = int((~values.index.isin(index)).sum())
        if missing or outside:
            problems.append(
                f'{kind} rows do not match the Psi/Delta points: {missing} '
                f'missing, {outside} at other angles or wavelengths (not read)'
            )
        return result

    return WoollamExport(
        title=lines[0].lstrip(BOM).strip() if method_index > 0 else '',
        method=parse_method(method_line),
        wavelength=first * scale,
        angles=angles,
        psi=grid(table['psi']),
        delta=grid(table['delta']),
        psi_errors=grid(table['psi_error']),
        delta_errors=grid(table['delta_error']),
        depolarization=extra(DEPOLARIZATION),
        u_r=extra(U_R),
        other_rows=sorted(set(rows) - {PSI_DELTA, DEPOLARIZATION, U_R}),
        problems=problems,
    )
