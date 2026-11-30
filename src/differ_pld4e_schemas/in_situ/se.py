"""
SE: spectroscopic ellipsometry exports of CompleteEASE (read by woollam.py),
and the method settings they carry.
"""

from __future__ import annotations

import math
from typing import TYPE_CHECKING

import numpy as np
from nomad.datamodel.data import ArchiveSection
from nomad.datamodel.metainfo.plot import PlotlyFigure, PlotSection
from nomad.metainfo import Quantity, Section, SubSection

from differ_pld4e_schemas import m_package
from differ_pld4e_schemas.in_situ.common import (
    SERIES_COLORS,
    InSituTechnique,
    _file_name,
    _files,
    _technique_exports,
    decode_export,
)
from differ_pld4e_schemas.woollam import read_woollam_dat

if TYPE_CHECKING:
    from nomad.datamodel.datamodel import EntryArchive
    from structlog.stdlib import BoundLogger

__all__ = [
    'm_package',
    'SE',
    'SEData',
    'SESettings',
    'setting_number',
    'SE_METHOD_KEYS',
]


def _angle_series(name, values, angles):
    """One (name, values) per angle of incidence; just `name` for one angle."""
    if len(angles) == 1:
        return [(name, values[0])]
    return [
        (f'{name}, {angle:g}°', row) for angle, row in zip(angles, values, strict=True)
    ]


def _se_setting(type_, key, meaning=None, unit=None):
    meaning = meaning or 'its meaning is not documented in the export'
    unit_note = ' The export gives no unit.' if unit is None and type_ is float else ''
    return Quantity(
        type=type_,
        unit=unit,
        description=f'{key} in the VASEmethod line: {meaning}.{unit_note}',
    )


def setting_number(text: str, type_: type) -> float | int:
    """`text` as a finite number of `type_` (an int also from e.g. '2.0');
    a ValueError says why it is not one."""
    if not text:
        raise ValueError('has no value')
    try:
        number = float(text)
    except ValueError:
        raise ValueError('is not a number') from None
    if not math.isfinite(number):
        raise ValueError('is not a finite number')
    if type_ is int:
        if not number.is_integer():
            raise ValueError('is not a whole number')
        return int(number)
    return number


# The keys of the VASEmethod[...] line and the SESettings quantity each is
# read into, as that type. CompleteEASE and AcqTime go to
# data_software_version and count_time of SEData, named after NXellipsometry.
SE_METHOD_KEYS = {
    'EllipsometerType': ('ellipsometer_type', int),
    'FixedPol': ('fixed_polarizer_angle', float),
    'ZoneAve': ('zone_averaging', int),
    'OffsetMode': ('offset_mode', int),
    'Offset1': ('offset_1', float),
    'Offset2': ('offset_2', float),
    'Offset3': ('offset_3', float),
    'WinRet1': ('window_retardance_1', float),
    'WinRet2': ('window_retardance_2', float),
    'WinDisp1': ('window_dispersion_1', float),
    'WinDisp2': ('window_dispersion_2', float),
    'WinDisp1_2': ('window_dispersion_1_2', float),
    'WinDisp2_2': ('window_dispersion_2_2', float),
    'RotDisp1': ('rotator_dispersion_1', float),
    'RotDisp2': ('rotator_dispersion_2', float),
    'RotDisp1_2': ('rotator_dispersion_1_2', float),
    'RotDisp2_2': ('rotator_dispersion_2_2', float),
}
_SE_DATA_KEYS = ('CompleteEASE', 'AcqTime')
_ENABLED = {'': True, '1': True, 'true': True, '0': False, 'false': False}


class SESettings(ArchiveSection):
    """
    The acquisition and calibration settings of a CompleteEASE export: its
    VASEmethod[...] line, one quantity per key (named in each description).
    The export documents neither the meaning nor the unit of most of them.
    Keys not known here, and values that are not numbers, are kept as text in
    `other_settings`. The CompleteEASE version and the acquisition time are in
    the data's `data_software_version` and `count_time`.
    """

    m_def = Section(label='SE settings')
    ellipsometer_type = _se_setting(int, 'EllipsometerType', 'the type code')
    fixed_polarizer_angle = _se_setting(
        float,
        'FixedPol',
        'the fixed polarizer angle, taken to be in degrees (the export gives no unit)',
        'degree',
    )
    zone_averaging = _se_setting(int, 'ZoneAve', 'zone averaging')
    offset_mode = _se_setting(int, 'OffsetMode')
    offset_1 = _se_setting(float, 'Offset1')
    offset_2 = _se_setting(float, 'Offset2')
    offset_3 = _se_setting(float, 'Offset3')
    window_retardance_1 = _se_setting(float, 'WinRet1', 'a window retardance')
    window_retardance_2 = _se_setting(float, 'WinRet2', 'a window retardance')
    window_dispersion_1 = _se_setting(float, 'WinDisp1')
    window_dispersion_2 = _se_setting(float, 'WinDisp2')
    window_dispersion_1_2 = _se_setting(float, 'WinDisp1_2')
    window_dispersion_2_2 = _se_setting(float, 'WinDisp2_2')
    rotator_dispersion_1 = _se_setting(float, 'RotDisp1')
    rotator_dispersion_2 = _se_setting(float, 'RotDisp2')
    rotator_dispersion_1_2 = _se_setting(float, 'RotDisp1_2')
    rotator_dispersion_2_2 = _se_setting(float, 'RotDisp2_2')
    enabled = Quantity(
        type=bool,
        description='"Enabled" in the VASEmethod line (bare, or =1/=0); the '
        'export does not say what it enables. Not set when the line has none.',
    )
    other_settings = Quantity(
        type=str,
        shape=['*'],
        description='Settings of the line not known here, or whose value is not '
        'a number, as key=value.',
    )

    @classmethod
    def from_method(cls, method: dict[str, str], warn=None) -> SESettings | None:
        """The settings of a parsed VASEmethod line, or None if it has none; a
        value that cannot be read is reported with `warn` and kept as text in
        `other_settings`."""
        settings = cls()
        other = []
        for key, value in method.items():
            if key in _SE_DATA_KEYS:
                continue
            if key == 'Enabled' and value.lower() in _ENABLED:
                settings.enabled = _ENABLED[value.lower()]
                continue
            known = SE_METHOD_KEYS.get(key)
            if known is None:
                if key == 'Enabled' and warn is not None:
                    warn(f'Enabled {value!r} is not 0 or 1; kept as text')
                other.append(f'{key}={value}' if value else key)
                continue
            name, type_ = known
            try:
                setattr(settings, name, setting_number(value, type_))
            except ValueError as why:
                if warn is not None:
                    warn(f'{key} {value!r} {why}; kept as text')
                other.append(f'{key}={value}')
        if other:
            settings.other_settings = other
        return settings if settings.m_to_dict() else None


class SEData(ArchiveSection):
    """
    The Psi and Delta spectra of one CompleteEASE export (.dat), read with
    woollam.read_woollam_dat. The quantities are named and shaped after the
    NXellipsometry application definition (data_collection, instrument and
    derived_parameters), so that an NXellipsometry reader can fill them in its
    place; arrays are indexed [angle of incidence, Psi/Delta, wavelength].
    """

    m_def = Section(label='SE data')
    file = Quantity(type=str, a_browser={'adaptor': 'RawFileAdaptor'})
    title = Quantity(type=str, description='The title line of the export.')
    data_type = Quantity(
        type=str,
        description='The kind of measured data (NXellipsometry data_type): Psi/Delta.',
    )
    data_software = Quantity(type=str, description='Software that wrote the export.')
    data_software_version = Quantity(type=str)
    settings = SubSection(
        section_def=SESettings,
        description='The acquisition and calibration settings of the export.',
    )
    count_time = Quantity(
        type=float,
        unit='s',
        description='Acquisition time of one measurement (AcqTime), taken to be '
        'in seconds (the export gives no unit).',
    )
    angle_of_incidence = Quantity(type=float, shape=['*'], unit='degree')
    wavelength_spectrum = Quantity(type=float, shape=['*'], unit='nm')
    measured_data = Quantity(
        type=np.float64,
        shape=['*', '*', '*'],
        unit='degree',
        description='Psi and Delta, as [angle of incidence, (Psi, Delta), wavelength].',
    )
    measured_data_errors = Quantity(
        type=np.float64,
        shape=['*', '*', '*'],
        unit='degree',
        description='The errors of Psi and Delta, shaped as measured_data.',
    )
    depolarization = Quantity(
        type=np.float64,
        shape=['*', '*', '*'],
        description='The measured depolarization (dPolE) in %, as [angle of '
        'incidence, 1, wavelength]: (1 - P^2) x 100 % with P the degree of '
        'polarization. Values below 0 are not physical: they come from noise '
        'where the signal is weak, and are kept as exported.',
    )
    u_r = Quantity(
        type=np.float64,
        shape=['*', '*'],
        description='The uR rows as exported, as [angle of incidence, '
        'wavelength]. Not part of NXellipsometry; their meaning in CompleteEASE '
        'is not confirmed (possibly a residual or weight used in fitting).',
    )

    @classmethod
    def read(cls, path: str, data: bytes, warn=None) -> SEData:
        """What is read but cannot be kept is reported with a call of `warn`."""
        export = read_woollam_dat(decode_export(data))
        method = export.method
        settings = SESettings.from_method(method, warn)
        count_time = None
        if 'AcqTime' in method:
            text = method['AcqTime']
            try:
                count_time = setting_number(text, float)
                if count_time <= 0 and warn is not None:
                    warn(f'AcqTime {text!r} is not positive; kept as exported')
            except ValueError as why:
                if warn is not None:
                    warn(f'AcqTime {text!r} {why}; kept as text')
                settings = settings or SESettings()
                settings.other_settings = [
                    *(settings.other_settings or []),
                    f'AcqTime={text}',
                ]
        if warn is not None:
            if export.other_rows:
                warn(f'rows of kind {", ".join(export.other_rows)} are not read')
            for problem in export.problems:
                warn(problem)
        section = cls(
            file=path,
            title=export.title or None,
            data_type='Psi/Delta',
            data_software='CompleteEASE',
            data_software_version=method.get('CompleteEASE') or None,
            settings=settings,
            count_time=count_time,
            angle_of_incidence=export.angles,
            wavelength_spectrum=export.wavelength,
        )
        section.measured_data = np.stack([export.psi, export.delta], axis=1)
        section.measured_data_errors = np.stack(
            [export.psi_errors, export.delta_errors], axis=1
        )
        if export.depolarization is not None:
            section.depolarization = export.depolarization[:, np.newaxis, :]
        if export.u_r is not None:
            section.u_r = export.u_r
        return section

    def figures(self) -> list[PlotlyFigure]:
        import plotly.graph_objects as go

        angles = self.angle_of_incidence.to('degree').magnitude
        wavelength = self.wavelength_spectrum.to('nm').magnitude
        data = self.measured_data.to('degree').magnitude
        figures = []
        for index, name in enumerate(('Psi', 'Delta')):
            figure = go.Figure()
            series = _angle_series(name, data[:, index, :], angles)
            for number, (label, values) in enumerate(series):
                figure.add_trace(
                    go.Scatter(
                        x=wavelength,
                        y=values,
                        name=label,
                        mode='lines',
                        line={
                            'width': 2,
                            'color': SERIES_COLORS[number % len(SERIES_COLORS)],
                        },
                    )
                )
            figure.update_layout(
                xaxis_title='Wavelength (nm)',
                yaxis_title=f'{name} (°)',
                hovermode='x unified',
                showlegend=len(series) > 1,
            )
            figures.append(
                PlotlyFigure(
                    label=f'SE {name}: {_file_name(self.file)}',
                    figure=figure.to_plotly_json(),
                )
            )
        return figures


class SE(InSituTechnique, PlotSection):
    """
    Spectroscopic ellipsometry (J.A. Woollam, CompleteEASE). The native files
    (.SE, .iSE) are kept as they are; the exported data (.dat) is read into
    `se_data` and plotted.
    """

    m_def = Section(label='SE')
    native_files = _files('Native CompleteEASE files (.SE, .iSE).')
    export_files = _files('Exported data (.dat).')
    se_data = SubSection(
        section_def=SEData,
        repeats=True,
        description='Read-only: read from the exported data.',
    )

    def normalize(self, archive: EntryArchive, logger: BoundLogger) -> None:
        super().normalize(archive, logger)
        if archive.m_context is None:
            return  # without the upload's files, keep what was read before

        def read(path, data):
            return SEData.read(
                path, data, lambda message: logger.warning(f'SE: {path}: {message}')
            )

        self.se_data = _technique_exports(
            self, archive, logger, self.export_files, read
        )
        self.figures = [f for d in self.se_data for f in d.figures()]
