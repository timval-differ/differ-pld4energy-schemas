"""
LA-EDS: spectra read from Iridium .sp0 files with laeds_tools.
"""

from __future__ import annotations

import posixpath
from typing import TYPE_CHECKING

import numpy as np
from laeds_tools.parsers.sp0_reader import parse_sp0_bytes
from laeds_tools.schema_packages.schema_package import LaedsSpectrum, Sp0Settings
from nomad.datamodel.data import ArchiveSection
from nomad.datamodel.metainfo.annotations import ELNAnnotation, ELNComponentEnum
from nomad.datamodel.metainfo.plot import PlotlyFigure, PlotSection
from nomad.metainfo import Quantity, Reference, Section, SubSection

from differ_pld4e_schemas import m_package
from differ_pld4e_schemas.in_situ.common import (
    SERIES_COLORS,
    InSituTechnique,
    _file_name,
    _files,
    _technique_exports,
)

if TYPE_CHECKING:
    from nomad.datamodel.datamodel import EntryArchive
    from structlog.stdlib import BoundLogger

__all__ = [
    'energy_axis',
    'LAEDS',
    'LAEDSSpectrum',
    'm_package',
    'spectrum_entry_file',
]


def energy_axis(number_of_channels, energy_offset, energy_per_channel):
    """E = E0 + channel_number * energy_per_channel, for channels 0..n-1."""
    return energy_offset + np.arange(number_of_channels) * energy_per_channel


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
