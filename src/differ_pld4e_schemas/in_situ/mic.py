"""
MIC: curvature data exported by the EZ-Curve software, and its settings.
"""

from __future__ import annotations

import re
from typing import TYPE_CHECKING

import numpy as np
from nomad.datamodel.data import ArchiveSection
from nomad.datamodel.metainfo.plot import PlotlyFigure, PlotSection
from nomad.metainfo import MEnum, Quantity, Section, SubSection
from nomad.units import ureg
from pint.errors import PintError

from differ_pld4e_schemas import m_package
from differ_pld4e_schemas.in_situ.common import (
    OTHER,
    ExportedData,
    InSituTechnique,
    _file_name,
    _files,
    _setting,
    _technique_exports,
    block_mean,
    block_size,
    decode_export,
    line_figure,
    read_columns,
)

if TYPE_CHECKING:
    from nomad.datamodel.datamodel import EntryArchive
    from structlog.stdlib import BoundLogger

__all__ = [
    'CurvatureData',
    'MIC',
    'MICSettings',
    'MIC_COLUMNS',
    'MIC_DECIMATION_METHODS',
    'MIC_DERIVATION_METHODS',
    'MIC_FILTERS',
    'MIC_FILTER_METHODS',
    'MIC_WAFER_MATERIALS',
    'm_package',
    'split_header',
    'to_unit',
]


MIC_WAFER_MATERIALS = (OTHER,)
MIC_DERIVATION_METHODS = ('Savitzky-Golay', OTHER)
MIC_FILTER_METHODS = ('Simple', OTHER)
MIC_FILTERS = ('No filter', OTHER)
MIC_DECIMATION_METHODS = ('None', OTHER)

# Columns of an EZ-Curve export, by their name without the unit.
MIC_COLUMNS = {
    'time': 'time',
    'sagittal curvature': 'sagittal_curvature',
    'tangential curvature': 'tangential_curvature',
    'sagittal stress x thickness': 'sagittal_stress_thickness',
    'tangential stress x thickness': 'tangential_stress_thickness',
    'sagittal derivative': 'sagittal_stress_thickness_rate',
    'tangential derivative': 'tangential_stress_thickness_rate',
    'sagittal bow': 'sagittal_bow',
    'tangential bow': 'tangential_bow',
}


def split_header(name: str) -> tuple[str, str | None]:
    """'Sagittal Bow (µm)' -> ('Sagittal Bow', 'µm'); without a unit, None."""
    match = re.fullmatch(r'\s*(.*?)\s*\(([^)]*)\)\s*', name)
    if match:
        return match.group(1), match.group(2).strip() or None
    return name.strip(), None


def to_unit(values, unit_text: str, target, column: str):
    """
    `values` given in `unit_text` (as an export writes it, e.g. 'GPa.nm',
    'GPa·nm' or 'µm'), in unit `target`.
    """
    text = unit_text.replace('µ', 'u').replace('μ', 'u').replace('·', '*')
    # A dot between two unit symbols multiplies them (EZ-Curve: 'GPa.nm').
    text = re.sub(r'(?<=[A-Za-z])\.(?=[A-Za-z])', '*', text)
    try:
        return ureg.Quantity(np.asarray(values, dtype=float), text).to(target).magnitude
    except (PintError, ValueError, AttributeError, TypeError) as error:
        raise ValueError(
            f'column {column!r}: {unit_text!r} is not a unit of {target:~}'
        ) from error


def _series(unit=None, description=None):
    return Quantity(type=float, shape=['*'], unit=unit, description=description)


class CurvatureData(ExportedData):
    """
    The curvature data of one exported file of EZ-Curve (.csv): columns
    separated by semicolons, under a header that names each column and its unit.
    """

    m_def = Section(label='Curvature data')
    sagittal_curvature = _series('1/km')
    tangential_curvature = _series('1/km')
    sagittal_stress_thickness = _series('GPa*nm', 'Sagittal stress x thickness.')
    tangential_stress_thickness = _series('GPa*nm', 'Tangential stress x thickness.')
    sagittal_stress_thickness_rate = _series(
        'GPa*nm/s', 'Derivative of the sagittal stress x thickness.'
    )
    tangential_stress_thickness_rate = _series(
        'GPa*nm/s', 'Derivative of the tangential stress x thickness.'
    )
    sagittal_bow = _series('um', 'Sagittal bow.')
    tangential_bow = _series('um', 'Tangential bow.')

    @classmethod
    def read(cls, path: str, lines, warn=None) -> CurvatureData:
        """
        The columns are converted from the unit in their header to the unit of
        the quantity; a column without a unit is taken to be in that unit
        (with a call of `warn`), one in a unit that does not fit is refused.
        """
        header, columns = read_columns(lines, ';')
        if header is None or len(header) != len(columns):
            raise ValueError('no header naming each column')
        size = block_size(columns.shape[1])
        columns = block_mean(columns, size)
        data = cls(file=path, averaged_samples=size)
        for name, values in zip(header, columns, strict=True):
            column, unit = split_header(name)
            key = MIC_COLUMNS.get(column.lower())
            if key is None:
                continue
            target = data.m_def.all_quantities[key].unit
            if unit is None:
                if warn is not None:
                    warn(f'column {name!r} gives no unit; read as {target:~}')
                setattr(data, key, values)
            else:
                setattr(data, key, to_unit(values, unit, target, name))
        if data.time is None:
            raise ValueError('no time column')
        return data

    def figures(self) -> list[PlotlyFigure]:
        time = self.time.to('s').magnitude
        name = _file_name(self.file)
        figures = []
        for title, key, unit in (
            ('Stress x thickness', 'stress_thickness', 'GPa*nm'),
            ('Curvature', 'curvature', '1/km'),
        ):
            series = [
                (side.capitalize(), getattr(self, f'{side}_{key}').to(unit).magnitude)
                for side in ('sagittal', 'tangential')
                if getattr(self, f'{side}_{key}') is not None
            ]
            if series:
                y_title = f'{title} ({unit.replace("*", "·")})'
                figures.append(
                    line_figure(f'MIC {title.lower()}: {name}', time, series, y_title)
                )
        return figures


class MICSettings(ArchiveSection):
    """
    The settings of the EZ-Curve software: the wafer parameters, and how the
    measurement is derived, filtered and decimated.
    """

    m_def = Section(label='MIC settings')
    # Wafer parameters
    wafer_thickness = _setting(float, unit='m', display_unit='µm')
    wafer_diameter = _setting(float, unit='m', display_unit='mm')
    wafer_material = _setting(MEnum(*MIC_WAFER_MATERIALS))
    biaxial_modulus = _setting(
        float, 'Biaxial modulus of the wafer.', unit='Pa', display_unit='GPa'
    )
    initial_bow = _setting(float, unit='m', display_unit='µm')
    # Derivation parameters
    process_noise_variance = _setting(int, '"Proc. n. variance" in EZ-Curve.')
    derivation_method = _setting(MEnum(*MIC_DERIVATION_METHODS))
    polynomial_order = _setting(int, 'At least 1.')
    window_length = _setting(int)
    # Measurement filtering
    filter_points = _setting(int, 'Number of points of the measurement filter.')
    filter_method = _setting(MEnum(*MIC_FILTER_METHODS))
    filter = _setting(MEnum(*MIC_FILTERS))
    # Decimation
    decimation_points = _setting(int, 'Number of points of the decimation.')
    decimation_method = _setting(MEnum(*MIC_DECIMATION_METHODS))


class MIC(InSituTechnique, PlotSection):
    """
    Magnification inferred curvature, from the EZ-Curve software. The exported
    files (.csv) are read into `curvature_data` and plotted.
    """

    m_def = Section(label='MIC')
    settings = SubSection(section_def=MICSettings)
    native_files = _files('Native EZ-Curve files (.ezc).')
    export_files = _files('Exported curvature data (.csv).')
    curvature_data = SubSection(
        section_def=CurvatureData,
        repeats=True,
        description='Read-only: read from the exported curvature data.',
    )

    def normalize(self, archive: EntryArchive, logger: BoundLogger) -> None:
        super().normalize(archive, logger)
        if archive.m_context is None:
            return

        def read(path, data):
            return CurvatureData.read(
                path,
                decode_export(data),
                lambda message: logger.warning(f'MIC: {path}: {message}'),
            )

        self.curvature_data = _technique_exports(
            self, archive, logger, self.export_files, read
        )
        self.figures = [f for d in self.curvature_data for f in d.figures()]
