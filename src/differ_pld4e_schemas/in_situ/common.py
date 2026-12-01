"""
What every in-situ technique shares: the base section, reading exported text
files (columns, encodings, long series) into figures, and the quantities of
settings entered by hand.
"""

from __future__ import annotations

import codecs
import re
from typing import TYPE_CHECKING

import numpy as np
from nomad.datamodel.data import ArchiveSection
from nomad.datamodel.metainfo.annotations import ELNAnnotation, ELNComponentEnum
from nomad.datamodel.metainfo.plot import PlotlyFigure
from nomad.metainfo import Datetime, MEnum, Quantity, Section

from differ_pld4e_schemas import m_package

if TYPE_CHECKING:
    from nomad.datamodel.datamodel import EntryArchive
    from structlog.stdlib import BoundLogger

__all__ = [
    'AWAITING_DATA',
    'block_mean',
    'block_size',
    'DATA_COMPLETE',
    'decode_export',
    'ExportedData',
    'InSituTechnique',
    'line_figure',
    'MAX_POINTS',
    'm_package',
    'OTHER',
    'read_columns',
    'SERIES_COLORS',
    'UNREADABLE_DATA',
]


AWAITING_DATA = 'awaiting data'
DATA_COMPLETE = 'complete'
UNREADABLE_DATA = 'unreadable data'


def _files(description):
    # A list: e.g. several RHEED images of one measurement.
    return Quantity(
        type=str,
        shape=['*'],
        description=description,
        a_browser={'adaptor': 'RawFileAdaptor'},
        a_eln=ELNAnnotation(component=ELNComponentEnum.FileEditQuantity),
    )


class InSituTechnique(ArchiveSection):
    """
    Base for one in-situ diagnostic. Data files are often collected from other
    computers after the run, so a technique may be saved without them; it then
    shows as awaiting data until a file is added.
    """

    m_def = Section()
    comments = Quantity(
        type=str,
        a_eln=ELNAnnotation(component=ELNComponentEnum.RichTextEditQuantity),
    )
    data_status = Quantity(
        type=MEnum(AWAITING_DATA, DATA_COMPLETE, UNREADABLE_DATA),
        description='Read-only: whether a data file has been added, and whether '
        'the files that are read could be read.',
    )

    def file_quantities(self) -> list:
        # Every list of data files is named `files` or `..._files`.
        return [
            quantity
            for name, quantity in self.m_def.all_quantities.items()
            if name == 'files' or name.endswith('_files')
        ]

    def normalize(self, archive: EntryArchive, logger: BoundLogger) -> None:
        super().normalize(archive, logger)
        if any(self.m_get(quantity) for quantity in self.file_quantities()):
            self.data_status = DATA_COMPLETE
        else:
            self.data_status = AWAITING_DATA
            logger.warning(f'{self.m_def.label}: no data file has been added yet.')


MAX_POINTS = 5000
_DECIMAL_COMMA = re.compile(r'[-+]?\d+,\d+(?:[eE][-+]?\d+)?')
_DECIMAL_POINT = re.compile(r'[-+]?\d*\.\d+(?:[eE][-+]?\d+)?')
# Lines end as in the page (charts.js): not at the other breaks of splitlines().
_LINE_END = re.compile(r'\r\n|\r|\n')


def read_columns(lines, delimiter=None) -> tuple[list[str] | None, np.ndarray]:
    """
    The header (if any) and the data columns of an exported text file: one row
    per line, columns separated by `delimiter` (white space if None). A line
    that is not numbers before the data is the header; blank lines are skipped.
    Returns the header names and an array of one row per column.
    """
    header: list[str] | None = None
    rows: list[list[float]] = []
    lines = list(lines)
    # A decimal comma, as some Windows exports write it ('1,5' is 1.5): only in
    # a file whose numbers have no decimal point, where a comma cannot be a
    # thousands separator, and whose columns are not separated by commas.
    commas = delimiter != ',' and not any(
        _DECIMAL_POINT.fullmatch(part.strip())
        for line in lines
        for part in line.strip().split(delimiter)
    )
    for number, line in enumerate(lines, 1):
        parts = [part.strip() for part in line.strip().split(delimiter)]
        if not line.strip():
            continue
        if commas:
            parts = [
                part.replace(',', '.') if _DECIMAL_COMMA.fullmatch(part) else part
                for part in parts
            ]
        try:
            values = [float(part) for part in parts]
        except ValueError:
            if rows:
                raise ValueError(f'line {number} is not numbers') from None
            header = parts
            continue
        if rows and len(values) != len(rows[0]):
            raise ValueError(
                f'line {number} has {len(values)} columns instead of {len(rows[0])}'
            )
        rows.append(values)
    if not rows or len(rows[0]) < 2:  # noqa: PLR2004
        raise ValueError('no columns of data found')
    return header, np.array(rows).T


def block_size(number_of_points: int, max_points: int = MAX_POINTS) -> int:
    """The number of samples averaged into one, to keep at most `max_points`."""
    return max(1, -(-number_of_points // max_points))


def block_mean(values: np.ndarray, size: int) -> np.ndarray:
    """The mean of each block of `size` samples (of the last axis)."""
    if size == 1:
        return values
    length = values.shape[-1]
    blocks = -(-length // size)
    padded = np.full((*values.shape[:-1], blocks * size), np.nan)
    padded[..., :length] = values
    return np.nanmean(padded.reshape(*values.shape[:-1], blocks, size), axis=-1)


# The categorical colors of the dashboard's charts, in fixed order per series.
SERIES_COLORS = (
    '#2a78d6',
    '#eb6834',
    '#1baf7a',
    '#eda100',
    '#e87ba4',
    '#008300',
    '#6250d6',
    '#e34948',
)


def line_figure(label, time, series, y_title) -> PlotlyFigure:
    """One line per (name, values) of `series` against the time in s."""
    import plotly.graph_objects as go

    figure = go.Figure()
    for index, (name, values) in enumerate(series):
        figure.add_trace(
            go.Scatter(
                x=time,
                y=values,
                name=name,
                mode='lines',
                line={'width': 2, 'color': SERIES_COLORS[index % len(SERIES_COLORS)]},
            )
        )
    figure.update_layout(
        xaxis_title='Time (s)',
        yaxis_title=y_title,
        hovermode='x unified',
        showlegend=True,
    )
    return PlotlyFigure(label=label, figure=figure.to_plotly_json())


def _file_name(path: str) -> str:
    return path.rsplit('/', maxsplit=1)[-1]


class ExportedData(ArchiveSection):
    """
    Data read from one exported file. Long series are averaged over blocks of
    `averaged_samples` samples, to at most 5000 points; the file keeps every
    sample.
    """

    m_def = Section()
    file = Quantity(type=str, a_browser={'adaptor': 'RawFileAdaptor'})
    averaged_samples = Quantity(
        type=int,
        description='Number of samples of the file averaged into each point.',
    )
    time = Quantity(type=float, shape=['*'], unit='s')


_BOMS = (
    (codecs.BOM_UTF8, 'utf-8-sig'),
    (codecs.BOM_UTF16_LE, 'utf-16'),
    (codecs.BOM_UTF16_BE, 'utf-16'),
)


def _lines(text: str) -> list[str]:
    lines = _LINE_END.split(text)
    return lines[:-1] if lines and lines[-1] == '' else lines


def decode_export(data: bytes) -> list[str]:
    """
    The lines of an exported file. Instrument software writes UTF-8 (with or
    without a byte order mark), UTF-16 with a byte order mark, or a Windows
    code page (the MIC export has 'µm' in it); NOMAD runs on Linux, where text
    files are read as UTF-8. Any of \n, \r\n and \r ends a line.
    """
    for bom, encoding in _BOMS:
        if data.startswith(bom):
            return _lines(data.decode(encoding))
    try:
        return _lines(data.decode('utf-8'))
    except UnicodeDecodeError:
        # Windows-1252 has 'µ' where Latin-1 has it, and more; Latin-1 takes any byte.
        try:
            return _lines(data.decode('cp1252'))
        except UnicodeDecodeError:
            return _lines(data.decode('latin-1'))


def _technique_exports(technique, archive, logger, files, reader) -> list:
    """Each file of `files` read with `reader(path, data)` from its bytes;
    unreadable ones are reported and skipped, and mark the technique's data as
    unreadable (its data read before is not kept, as it may be stale)."""
    exports = []
    for path in files or []:
        try:
            with archive.m_context.raw_file(path, 'rb') as binary:
                exports.append(reader(path, binary.read()))
        except (NotImplementedError, OSError, ValueError) as error:
            logger.warning(f'{technique.m_def.label}: could not read {path}: {error}')
            technique.data_status = UNREADABLE_DATA
    return exports


def _setting(type_, description=None, unit=None, display_unit=None):
    """A setting entered by hand (in the logbook dashboard or NOMAD's editor)."""
    if isinstance(type_, MEnum):
        component = ELNComponentEnum.EnumEditQuantity
    elif type_ is Datetime:
        component = ELNComponentEnum.DateTimeEditQuantity
    else:
        component = ELNComponentEnum.NumberEditQuantity
    eln = {'component': component}
    if display_unit:
        eln['defaultDisplayUnit'] = display_unit
    return Quantity(
        type=type_,
        unit=unit,
        description=description,
        a_eln=ELNAnnotation(**eln),
    )


# Choices of the settings dropdowns. 'other' stands in for the options not
# collected from the researchers yet.
OTHER = 'other'
