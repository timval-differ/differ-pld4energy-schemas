"""
In-situ diagnostics. A measurement is a native NOMAD `Measurement` of one
sample, so NOMAD's search knows the techniques used as methods.
"""

from __future__ import annotations

import codecs
import math
import posixpath
import re
from copy import deepcopy
from typing import TYPE_CHECKING

import numpy as np
from laeds_tools.parsers.sp0_reader import parse_sp0_bytes
from laeds_tools.schema_packages.schema_package import LaedsSpectrum, Sp0Settings
from nomad.datamodel.data import ArchiveSection, EntryData
from nomad.datamodel.metainfo.annotations import ELNAnnotation, ELNComponentEnum
from nomad.datamodel.metainfo.basesections import (
    ActivityStep,
    BaseSection,
    CompositeSystemReference,
    Measurement,
    Process,
)
from nomad.datamodel.metainfo.plot import PlotlyFigure, PlotSection
from nomad.datamodel.results import ELN, Results
from nomad.metainfo import Datetime, MEnum, Quantity, Reference, Section, SubSection
from nomad.units import ureg
from pint.errors import PintError

from differ_pld4e_schemas import m_package
from differ_pld4e_schemas.sample import Sample
from differ_pld4e_schemas.woollam import read_woollam_dat

if TYPE_CHECKING:
    from nomad.datamodel.datamodel import EntryArchive
    from structlog.stdlib import BoundLogger

__all__ = [
    'InSituTechniques',
    'InSituTechniquesEntry',
    'LAEDS',
    'LAEDSSpectrum',
    'MIC',
    'MICSettings',
    'OES',
    'RHEED',
    'RHEEDCameraSettings',
    'RHEEDGunSettings',
    'SE',
    'SEData',
    'SESettings',
    'SHG',
    'energy_axis',
    'in_situ_figures',
    'm_package',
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


def energy_axis(number_of_channels, energy_offset, energy_per_channel):
    """E = E0 + channel_number * energy_per_channel, for channels 0..n-1."""
    return energy_offset + np.arange(number_of_channels) * energy_per_channel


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


class ROIIntensity(ArchiveSection):
    """The intensity in one region of interest (ROI) over time."""

    m_def = Section(label='ROI intensity')
    roi = Quantity(
        type=int, description='Number of the ROI, in the order of the export.'
    )
    intensity = Quantity(
        type=float,
        shape=['*'],
        description='Intensity in the ROI as exported by KSA 400 (arbitrary units).',
    )


class ROIIntensityMap(ExportedData):
    """
    The ROI intensities of one exported file of KSA 400 (.txt): columns
    separated by white space, the time in s and then one column per ROI.
    """

    m_def = Section(label='ROI intensity map')
    rois = SubSection(section_def=ROIIntensity, repeats=True)

    @classmethod
    def read(cls, path: str, lines) -> ROIIntensityMap:
        _, columns = read_columns(lines)
        size = block_size(columns.shape[1])
        columns = block_mean(columns, size)
        return cls(
            file=path,
            averaged_samples=size,
            time=columns[0],
            rois=[
                ROIIntensity(roi=number, intensity=intensity)
                for number, intensity in enumerate(columns[1:], 1)
            ],
        )

    def figures(self) -> list[PlotlyFigure]:
        series = [(f'ROI {roi.roi}', roi.intensity) for roi in self.rois or []]
        return [
            line_figure(
                f'RHEED ROI intensity: {_file_name(self.file)}',
                self.time.to('s').magnitude,
                series,
                'Intensity (a.u.)',
            )
        ]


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
RHEED_IMAGE_TYPES = ('Single image', OTHER)
RHEED_TRACKING = ('On', 'Off', OTHER)
RHEED_IMAGE_MODES = ('Grayscale', OTHER)
RHEED_COMPRESSIONS = ('None', OTHER)
# The limits of the RHEED gun's supply.
RHEED_GUN_MAX_VOLTAGE_KV = 30
RHEED_GUN_MAX_FILAMENT_CURRENT_A = 1.7
MIC_WAFER_MATERIALS = (OTHER,)
MIC_DERIVATION_METHODS = ('Savitzky-Golay', OTHER)
MIC_FILTER_METHODS = ('Simple', OTHER)
MIC_FILTERS = ('No filter', OTHER)
MIC_DECIMATION_METHODS = ('None', OTHER)


class RHEEDCameraSettings(ArchiveSection):
    """The settings of the RHEED camera, as shown in the KSA 400 software."""

    m_def = Section(label='RHEED camera settings')
    image_type = _setting(MEnum(*RHEED_IMAGE_TYPES))
    exposure_time = _setting(float, unit='s', display_unit='ms')
    frames_averaged = _setting(int, 'Number of frames averaged ("Average").')
    background_subtraction = _setting(float)
    tracking = _setting(MEnum(*RHEED_TRACKING))
    delay = _setting(float, unit='s')
    width = _setting(int, 'Image width in pixels.')
    height = _setting(int, 'Image height in pixels.')
    mode = _setting(MEnum(*RHEED_IMAGE_MODES))
    bit_depth = _setting(int)
    compression = _setting(MEnum(*RHEED_COMPRESSIONS))
    data_recorded = _setting(
        Datetime, 'When the data was recorded ("Data recorded" in KSA 400).'
    )
    elapsed_time = _setting(float, unit='s')


class RHEEDGunSettings(ArchiveSection):
    """The settings of the RHEED electron gun."""

    m_def = Section(label='RHEED gun settings')
    voltage = _setting(
        float,
        f'Acceleration voltage, 0-{RHEED_GUN_MAX_VOLTAGE_KV} kV.',
        unit='V',
        display_unit='kV',
    )
    filament_current = _setting(
        float, f'0-{RHEED_GUN_MAX_FILAMENT_CURRENT_A} A.', unit='A'
    )

    def normalize(self, archive: EntryArchive, logger: BoundLogger) -> None:
        super().normalize(archive, logger)
        # The dashboard refuses these; a value typed in NOMAD's editor is kept,
        # with a warning, as the entry cannot be refused there.
        limits = (
            ('voltage', 'voltage', RHEED_GUN_MAX_VOLTAGE_KV, 'kV'),
            (
                'filament_current',
                'filament current',
                RHEED_GUN_MAX_FILAMENT_CURRENT_A,
                'A',
            ),
        )
        for name, label, maximum, unit in limits:
            value = self.m_get(name)
            if value is None:
                continue
            magnitude = value.to(unit).magnitude
            if not 0 <= magnitude <= maximum:
                logger.warning(
                    f'RHEED gun {label} {magnitude:g} {unit} is outside the '
                    f'range of the gun, 0-{maximum} {unit}.'
                )


class RHEED(InSituTechnique, PlotSection):
    """
    RHEED captures from the KSA 400 software. The exported ROI intensity maps
    (.txt) are read into `roi_intensities` and plotted.
    """

    m_def = Section(label='RHEED')
    camera_settings = SubSection(section_def=RHEEDCameraSettings)
    gun_settings = SubSection(section_def=RHEEDGunSettings)
    pattern_native_files = _files('Pattern captures, native KSA 400 format (.img).')
    pattern_export_files = _files('Pattern captures, exported images (.png).')
    roi_intensity_native_files = _files(
        'ROI intensity maps, native KSA 400 format (.kdt).'
    )
    roi_intensity_export_files = _files('ROI intensity maps, exported (.txt).')
    roi_intensities = SubSection(
        section_def=ROIIntensityMap,
        repeats=True,
        description='Read-only: read from the exported ROI intensity maps.',
    )

    def normalize(self, archive: EntryArchive, logger: BoundLogger) -> None:
        super().normalize(archive, logger)
        if archive.m_context is None:
            # Without the upload's files, keep what was read before.
            return
        self.roi_intensities = _technique_exports(
            self,
            archive,
            logger,
            self.roi_intensity_export_files,
            lambda path, data: ROIIntensityMap.read(path, decode_export(data)),
        )
        self.figures = [f for m in self.roi_intensities for f in m.figures()]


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


def spectrum_entry_file(path: str) -> str:
    """
    The ELN entry that laeds_tools' Sp0Parser writes next to an .sp0 file
    (`<name>.archive.json`); keep in step with Sp0Parser.parse. The path is
    normalized as NOMAD's mainfiles are, as the entry id is made from it.
    """
    return f'{posixpath.splitext(posixpath.normpath(path))[0]}.archive.json'


class LAEDSSpectrum(ArchiveSection):
    """
    One LA-EDS spectrum, read from an Iridium .sp0 file with laeds_tools. The
    file has no energy axis: E = CalZero + channel_number * CalGain.
    """

    m_def = Section(label='LA-EDS spectrum')
    file = Quantity(type=str, a_browser={'adaptor': 'RawFileAdaptor'})
    spectrum_entry = Quantity(
        type=Reference(LaedsSpectrum.m_def),
        description='The editable entry of this spectrum, made from the .sp0 file, '
        'where the run conditions are filled in.',
    )
    settings = SubSection(section_def=Sp0Settings)
    energy = Quantity(type=float, shape=['*'], unit='eV')
    intensity = Quantity(
        type=float, shape=['*'], description='Counts per channel, from the file.'
    )

    @classmethod
    def read(cls, path: str, data: bytes) -> LAEDSSpectrum:
        spectrum = parse_sp0_bytes(data, source=path)
        settings = Sp0Settings.from_spectrum(spectrum)
        if settings.calibration_gain is None:
            raise ValueError('no energy calibration (CalGain) in the header')
        zero = settings.calibration_zero
        return cls(
            file=path,
            settings=settings,
            energy=energy_axis(
                spectrum.number_of_channels,
                zero.to('eV').magnitude if zero is not None else 0,
                settings.calibration_gain.to('eV').magnitude,
            ),
            intensity=np.asarray(spectrum.counts, dtype=float),
        )


def _spectra_figure(spectra) -> PlotlyFigure:
    import plotly.graph_objects as go

    figure = go.Figure()
    for index, spectrum in enumerate(spectra):
        figure.add_trace(
            go.Scatter(
                x=spectrum.energy.to('keV').magnitude,
                y=spectrum.intensity,
                name=_file_name(spectrum.file),
                mode='lines',
                line={'width': 2, 'color': SERIES_COLORS[index % len(SERIES_COLORS)]},
            )
        )
    figure.update_layout(
        xaxis_title='Energy (keV)', yaxis_title='Intensity (counts)', showlegend=True
    )
    return PlotlyFigure(label='LA-EDS spectra', figure=figure.to_plotly_json())


class LAEDS(InSituTechnique, PlotSection):
    """
    Low-angle energy-dispersive spectrum (RSX1000, later RaySpec RSX2000).

    Each .sp0 file is read into `spectra`, with its energy axis from the
    calibration in the file. Without a file, a spectrum can be entered by hand:
    `intensity` with E = E0 + channel_number * energy_per_channel.
    """

    m_def = Section(label='LA-EDS')
    sp0_files = _files('Spectrum files (.sp0).')
    spectra = SubSection(
        section_def=LAEDSSpectrum,
        repeats=True,
        description='Read-only: read from the .sp0 files.',
    )
    energy_offset = Quantity(
        type=float,
        unit='eV',
        description='Energy of channel 0 (E0).',
        a_eln=ELNAnnotation(component=ELNComponentEnum.NumberEditQuantity),
    )
    energy_per_channel = Quantity(
        type=float,
        unit='eV',
        a_eln=ELNAnnotation(component=ELNComponentEnum.NumberEditQuantity),
    )
    number_of_channels = Quantity(
        type=int,
        a_eln=ELNAnnotation(component=ELNComponentEnum.NumberEditQuantity),
    )
    intensity = Quantity(type=float, shape=['*'])
    energy = Quantity(type=float, shape=['*'], unit='eV')

    def normalize(self, archive: EntryArchive, logger: BoundLogger) -> None:
        super().normalize(archive, logger)
        if archive.m_context is not None:
            # Without the upload's files, keep what was read before.
            self.spectra = _technique_exports(
                self, archive, logger, self.sp0_files, LAEDSSpectrum.read
            )
            # A reference by mainfile needs the upload (none e.g. in a local parse).
            upload_id = getattr(archive.m_context, 'upload_id', None) or getattr(
                archive.metadata, 'upload_id', None
            )
            for spectrum in self.spectra:
                entry_file = spectrum_entry_file(spectrum.file)
                # Only link an entry that exists: Sp0Parser makes it when the
                # file is processed, and a reprocess links it otherwise.
                if upload_id and archive.m_context.raw_path_exists(entry_file):
                    spectrum.spectrum_entry = (
                        f'../upload/archive/mainfile/{entry_file}#/data'
                    )
                self._check_calibration(spectrum, logger)
        if self.spectra:
            self.figures = [_spectra_figure(self.spectra)]
            return
        if self.intensity is None:
            if archive.m_context is not None:
                self.figures = []  # e.g. the files that were read are removed
            return
        channels = len(self.intensity)
        if self.number_of_channels is not None and self.number_of_channels != channels:
            # The intensity decides: a number entered or read before goes stale.
            logger.warning(
                f'LA-EDS number of channels {self.number_of_channels} does not match '
                f'the intensity ({channels} channels); {channels} is used.'
            )
        self.number_of_channels = channels
        if self.energy_per_channel is None:
            self.energy = None
            self.figures = []
            return
        offset = self.energy_offset.to('eV').magnitude if self.energy_offset else 0
        self.energy = energy_axis(
            self.number_of_channels,
            offset,
            self.energy_per_channel.to('eV').magnitude,
        )
        import plotly.graph_objects as go

        figure = go.Figure(
            go.Scatter(x=self.energy.to('eV').magnitude, y=self.intensity)
        )
        figure.update_layout(
            xaxis_title='Energy (eV)', yaxis_title='Intensity (counts)'
        )
        self.figures = [PlotlyFigure(label='Spectrum', figure=figure.to_plotly_json())]

    def _check_calibration(self, spectrum: LAEDSSpectrum, logger: BoundLogger) -> None:
        """Warn when E0 or the energy per channel entered by hand is not the
        calibration in the file, which is used."""
        settings = spectrum.settings
        for label, entered, in_file in (
            ('E0', self.energy_offset, settings.calibration_zero),
            ('energy per channel', self.energy_per_channel, settings.calibration_gain),
        ):
            if entered is None:
                continue
            file_value = in_file.to('eV').magnitude if in_file is not None else 0.0
            if not np.isclose(entered.to('eV').magnitude, file_value):
                logger.warning(
                    f'LA-EDS {label} {entered.to("eV").magnitude:g} eV differs from '
                    f'{file_value:g} eV in {_file_name(spectrum.file)}; the value '
                    'in the file is used.'
                )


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


class OES(InSituTechnique):
    """Optical emission spectroscopy. File format still to be specified."""

    m_def = Section(label='OES')
    files = _files('OES data files.')


class SHG(InSituTechnique):
    """Second harmonic generation. File format still to be specified."""

    m_def = Section(label='SHG')
    files = _files('SHG data files.')


IN_SITU = 'In-situ diagnostics'
TECHNIQUES = ('rheed', 'mic', 'se', 'la_eds', 'oes', 'shg')


class MeasuredSample(CompositeSystemReference):
    """The sample of an in-situ measurement."""

    m_def = Section()
    reference = Quantity(
        type=Reference(Sample.m_def),
        description='The sample that was measured.',
        a_eln=ELNAnnotation(
            component=ELNComponentEnum.ReferenceEditQuantity, label='Sample'
        ),
    )


class InSituTechniques(Measurement):
    """
    In-situ diagnostics of one sample (`samples`). In a logbook a measurement
    names the process steps it was taken during; on its own (see
    `InSituTechniquesEntry`) an older sample can be measured again, e.g. during
    post-processing. The techniques used are added to the entry's methods.
    """

    m_def = Section()
    method = Quantity(type=str, default=IN_SITU)
    samples = SubSection(section_def=MeasuredSample, repeats=True)
    process_steps = Quantity(
        type=Reference(ActivityStep.m_def),
        shape=['*'],
        description='The process steps of the run the measurement was taken during.',
        a_eln=ELNAnnotation(component=ELNComponentEnum.ReferenceEditQuantity),
    )
    process = Quantity(
        type=Reference(Process.m_def),
        description='Optional: the logbook (run) the measurement belongs to.',
        a_eln=ELNAnnotation(component=ELNComponentEnum.ReferenceEditQuantity),
    )
    rheed = SubSection(section_def=RHEED, repeats=True)
    mic = SubSection(section_def=MIC, repeats=True)
    se = SubSection(section_def=SE, repeats=True)
    la_eds = SubSection(section_def=LAEDS, repeats=True)
    oes = SubSection(section_def=OES, repeats=True)
    shg = SubSection(section_def=SHG, repeats=True)

    def techniques_used(self) -> list[str]:
        sub_sections = self.m_def.all_sub_sections
        return [
            sub_sections[key].sub_section.label
            for key in TECHNIQUES
            if self.m_get_sub_sections(sub_sections[key])
        ]

    def normalize(self, archive: EntryArchive, logger: BoundLogger) -> None:
        if archive.data is self:
            super().normalize(archive, logger)
        else:
            # In a logbook the entry's workflow is the run's, which the native
            # measurement would overwrite with its own.
            BaseSection.normalize(self, archive, logger)
            self._add_methods(archive, [self.method])
        self._add_methods(archive, self.techniques_used())

    def technique_figures(self, prefix: str = '') -> list[PlotlyFigure]:
        """
        Copies of the figures of the techniques (e.g. the RHEED ROI intensities),
        for the entry's overview, which only shows the figures of the entry.
        """
        sub_sections = self.m_def.all_sub_sections
        return [
            PlotlyFigure(label=prefix + figure.label, figure=deepcopy(figure.figure))
            for key in TECHNIQUES
            for technique in self.m_get_sub_sections(sub_sections[key])
            for figure in getattr(technique, 'figures', None) or []
        ]

    @staticmethod
    def _add_methods(archive: EntryArchive, methods: list[str]) -> None:
        if archive.results is None:
            archive.results = Results(eln=ELN())
        if archive.results.eln is None:
            archive.results.eln = ELN()
        known = list(archive.results.eln.methods or [])
        archive.results.eln.methods = known + [m for m in methods if m not in known]


def in_situ_figures(measurements) -> list[PlotlyFigure]:
    """
    Copies of the figures of a logbook's in-situ measurements, for the
    logbook's overview, prefixed with the measurement when there are several.
    """
    measurements = measurements or []
    return [
        figure
        for number, measurement in enumerate(measurements, 1)
        for figure in measurement.technique_figures(
            f'Measurement {number}: ' if len(measurements) > 1 else ''
        )
    ]


class InSituTechniquesEntry(InSituTechniques, PlotSection, EntryData):
    """Stand-alone in-situ measurement, for samples outside a new deposition run."""

    m_def = Section(label='PLD In-situ Techniques')

    def normalize(self, archive: EntryArchive, logger: BoundLogger) -> None:
        if not self.name:
            # NOMAD would otherwise take the entry name, which may not be set yet.
            self.name = ', '.join(self.techniques_used()) or IN_SITU
        super().normalize(archive, logger)
        # The techniques are normalized before the entry.
        self.figures = self.technique_figures()
