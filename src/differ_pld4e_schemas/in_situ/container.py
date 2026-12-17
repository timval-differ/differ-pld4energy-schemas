"""The in-situ measurement of one sample, with one section per technique."""

from __future__ import annotations

from copy import deepcopy
from typing import TYPE_CHECKING

from nomad.datamodel.data import EntryData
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
from nomad.metainfo import Quantity, Reference, Section, SubSection

# Sections join the package of their module, shared by the plugin.
from differ_pld4e_schemas import m_package  # noqa: F401
from differ_pld4e_schemas.sample import Sample

from .common import InSituTechnique, _files
from .laeds import LAEDS
from .mic import MIC
from .rheed import RHEED
from .se import SE

if TYPE_CHECKING:
    from nomad.datamodel.datamodel import EntryArchive
    from structlog.stdlib import BoundLogger


class OES(InSituTechnique):
    """
    Optical emission spectroscopy. Not installed on the systems yet: a
    placeholder for a possible later addition. The file format is specified
    when it is added.
    """

    m_def = Section(label='OES')
    files = _files('OES data files.')


class SHG(InSituTechnique):
    """
    Second harmonic generation. Not installed on the systems yet: a
    placeholder for a possible later addition. The file format is specified
    when it is added.
    """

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
