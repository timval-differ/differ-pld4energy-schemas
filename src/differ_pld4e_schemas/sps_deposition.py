"""
Logbook of a run in the SPS sputter system. Like the PLD logbooks, a run starts
from its samples (`SampleRun`), takes its targets from the target database
(`SputterTarget`) and lists its process steps: pre-sputtering, heating,
sputtering and cool-down, repeated as needed for multilayers. The SPS shares
its chamber with the PLDs, so its in-situ measurements are the same.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from nomad.datamodel.data import ArchiveSection, EntryData
from nomad.datamodel.metainfo.annotations import ELNAnnotation, ELNComponentEnum
from nomad.datamodel.metainfo.basesections import SystemComponent
from nomad.datamodel.metainfo.plot import PlotSection
from nomad.metainfo import MEnum, Quantity, Reference, Section, SubSection
from nomad_material_processing.vapor_deposition.pvd.general import (
    PVDEvaporationSource,
    PVDSource,
    SourcePower,
)
from nomad_material_processing.vapor_deposition.pvd.sputtering import (
    SputterDeposition,
)

from differ_pld4e_schemas import m_package
from differ_pld4e_schemas.base_sections import RunDetails
from differ_pld4e_schemas.logbook import Logbook, display_order, summary_quantity
from differ_pld4e_schemas.process_steps import (
    CoolDownStep,
    GasProcessStep,
    HeatingStep,
)
from differ_pld4e_schemas.sample import (
    Sample,
    SampleInRun,
    SampleRun,
    resolved,
)
from differ_pld4e_schemas.stages import HeaterStagePosition
from differ_pld4e_schemas.target import SputterTarget
from differ_pld4e_schemas.tsst.sections import TSSTLogs

if TYPE_CHECKING:
    from nomad.datamodel.datamodel import EntryArchive
    from structlog.stdlib import BoundLogger

__all__ = [
    'SPSLogbook',
    'SPSPreSputteringStep',
    'SPSSputteringStep',
    'm_package',
]

SPS = 'SPS'
INCH = 0.0254
# Target positions of the SPS and the diameter (m) of the targets they take.
TARGET_POSITIONS = {1: 2 * INCH, 2: 2 * INCH, 3: 4 * INCH}
# A target whose diameter differs more than this (m) does not fit its position.
DIAMETER_TOLERANCE = 1e-3
FIXED_STAGE = 'Fixed stage'
CARRIERS = ('4" carrier SPS', '1 cm² sub plate', FIXED_STAGE)
DC = 'DC'
RF = 'RF'
DC_RF = 'DC+RF'
PLASMA_TYPES = (DC, RF, DC_RF)
SHUTTER = ('open', 'closed')


def _power_ramp(description: str):
    return Quantity(
        type=float,
        unit='W / s',
        description=f'{description} In the lab it is noted per 5 min: '
        '10 W/5 min is 2 W/min.',
        a_eln=ELNAnnotation(component=ELNComponentEnum.NumberEditQuantity),
        a_display={'unit': 'W / minute'},
    )


def _duration(description: str):
    return Quantity(
        type=float,
        unit='s',
        description=description,
        a_eln=ELNAnnotation(component=ELNComponentEnum.NumberEditQuantity),
        a_display={'unit': 'minute'},
    )


def _diameter_text(diameter) -> str:
    return f'{diameter.to("inch").magnitude:g}"'


class SelectedSputterTarget(ArchiveSection):
    """A target from the sputter target database that is loaded in the system."""

    m_def = Section(label_quantity='material')
    target_number = Quantity(
        type=int,
        description='Target position for this run: 1 and 2 take 2" targets, 3 a 4" '
        'target.',
        a_eln=ELNAnnotation(component=ELNComponentEnum.NumberEditQuantity),
    )
    target = Quantity(
        type=Reference(SputterTarget.m_def),
        a_eln=ELNAnnotation(component=ELNComponentEnum.ReferenceEditQuantity),
    )
    material = Quantity(
        type=str, description='Read-only: copied from the target entry on save.'
    )
    diameter = Quantity(
        type=float,
        unit='m',
        description='Read-only: copied from the target entry on save.',
    )


class SputterPlasma(ArchiveSection):
    """
    The plasma of a sputter step. The voltage is read for DC, the load
    capacitance (CL) for RF.
    """

    m_def = Section(label_quantity='plasma_type')
    plasma_type = Quantity(
        type=MEnum(*PLASMA_TYPES),
        description='Direct current (DC), radio frequency (RF) or both.',
        a_eln=ELNAnnotation(component=ELNComponentEnum.RadioEnumEditQuantity),
    )
    voltage = Quantity(
        type=float,
        unit='V',
        description='Voltage U (DC).',
        a_eln=ELNAnnotation(component=ELNComponentEnum.NumberEditQuantity),
    )
    load_capacitance = Quantity(
        type=float,
        unit='F',
        description='Load capacitance CL of the matching network (RF).',
        a_eln=ELNAnnotation(component=ELNComponentEnum.NumberEditQuantity),
        a_display={'unit': 'nF'},
    )
    current = Quantity(
        type=float,
        unit='A',
        description='Current I.',
        a_eln=ELNAnnotation(component=ELNComponentEnum.NumberEditQuantity),
        a_display={'unit': 'mA'},
    )
    dc_bias = Quantity(
        type=float,
        unit='V',
        description='DC bias.',
        a_eln=ELNAnnotation(
            component=ELNComponentEnum.NumberEditQuantity, label='DC bias'
        ),
    )
    power = Quantity(
        type=float,
        unit='W',
        a_eln=ELNAnnotation(component=ELNComponentEnum.NumberEditQuantity),
    )


class SputterTargetedStep(GasProcessStep):
    """
    A step that sputters one of the targets loaded in the system. Its native
    `sources` (the target and the plasma power) are filled on normalization.
    """

    m_def = Section()
    target = Quantity(
        type=Reference(SputterTarget.m_def),
        description='One of the targets selected in the target details.',
        a_eln=ELNAnnotation(component=ELNComponentEnum.ReferenceEditQuantity),
    )
    target_number = Quantity(
        type=int,
        description='Read-only: taken from the target details on save.',
    )
    plasma = SubSection(section_def=SputterPlasma)

    def normalize(self, archive: EntryArchive, logger: BoundLogger) -> None:
        super().normalize(archive, logger)
        self.fill_sources()

    def fill_sources(self) -> None:
        """
        The native sources. Called again by the logbook, which may set the
        target after the step is normalized.
        """
        self.sources = [self._source()] if self.target is not None else []

    def _source(self) -> PVDSource:
        name, material = resolved(self.target, 'name', 'material')
        power = self.plasma.power if self.plasma is not None else None
        return PVDSource(
            name=self.m_def.label,
            material=[SystemComponent(name=name or material, system=self.target)],
            vapor_source=PVDEvaporationSource(
                power=SourcePower(set_value=[power.to('W').magnitude], set_time=[0])
            )
            if power is not None
            else None,
        )


class PreSputteringStep(SputterTargetedStep):
    """Cleaning the target with the shutter closed before sputtering."""

    m_def = Section(label='Pre-sputtering step')
    ramp_up_rate = _power_ramp('Rate at which the power is ramped up.')
    pre_sputter_time = _duration('Time the target is pre-sputtered.')


class SputteringStep(SputterTargetedStep):
    """Grows one film, from the step's target, on its samples (see `samples`)."""

    m_def = Section(label='Sputtering step')
    heater_stage_position = SubSection(section_def=HeaterStagePosition)
    heater_rotation = Quantity(
        type=float,
        unit='rpm',
        description='Rotation of the heater.',
        a_eln=ELNAnnotation(component=ELNComponentEnum.NumberEditQuantity),
    )
    shutter = Quantity(
        type=MEnum(*SHUTTER),
        a_eln=ELNAnnotation(component=ELNComponentEnum.RadioEnumEditQuantity),
    )
    sputter_time = _duration('Time the samples are sputtered on.')
    ramp_down_rate = _power_ramp('Rate at which the power is ramped down.')
    film_thickness = Quantity(
        type=float,
        unit='m',
        description='Intended thickness of the film grown in this step.',
        a_eln=ELNAnnotation(component=ELNComponentEnum.NumberEditQuantity),
        a_display={'unit': 'nm'},
    )
    samples = Quantity(
        type=Reference(Sample.m_def),
        shape=['*'],
        description='The samples deposited on.',
        a_eln=ELNAnnotation(component=ELNComponentEnum.ReferenceEditQuantity),
    )

    def normalize(self, archive: EntryArchive, logger: BoundLogger) -> None:
        self.creates_new_thin_film = True
        super().normalize(archive, logger)


# The SPS gets its own step classes so that the GUI only offers sputter steps
# (and never a PLD step) when a step is added.


class SPSStep(GasProcessStep):
    """A process step of the SPS system."""

    m_def = Section(label='SPS step')


class SPSPreSputteringStep(PreSputteringStep, SPSStep):
    m_def = Section(label='Pre-sputtering step')


class SPSHeatingStep(HeatingStep, SPSStep):
    m_def = Section(label='Heating step')


class SPSSputteringStep(SputteringStep, SPSStep):
    m_def = Section(label='Sputtering step')


class SPSCoolDownStep(CoolDownStep, SPSStep):
    m_def = Section(label='Cool-down step')


class SputterSummary(ArchiveSection):
    """
    Read-only copy of the main parameters of one sputtering step, made on save
    for the SPS runs search app (see `Logbook._summarize_film_steps`).
    """

    m_def = Section(label_quantity='step_name')
    step_name = summary_quantity(str, 'name of the sputtering step.')
    target_material = summary_quantity(str, 'material of the target of the step.')
    target_number = summary_quantity(int, 'target position of the step.')
    plasma_type = summary_quantity(str, 'DC, RF or DC+RF.')
    power = summary_quantity(float, 'plasma power.', 'W')
    voltage = summary_quantity(float, 'plasma voltage (DC).', 'V')
    current = summary_quantity(float, 'plasma current.', 'A', 'mA')
    dc_bias = summary_quantity(float, 'DC bias.', 'V')
    pressure = summary_quantity(float, 'chamber pressure of the step.', 'Pa', 'mbar')
    atmosphere = summary_quantity(str, 'background gas or UHV.')
    gases = summary_quantity(str, 'background gases of the step, e.g. Ar+O2.')
    sputter_time = summary_quantity(float, 'sputter time.', 's', 'minute')
    heater_rotation = summary_quantity(float, 'rotation of the heater.', 'rpm')
    film_thickness = summary_quantity(float, 'intended film thickness.', 'm', 'nm')

    @classmethod
    def of(cls, step: SputteringStep, target_material: str | None):
        plasma = step.plasma
        return cls(
            step_name=step.name or step.m_def.label,
            target_material=target_material,
            target_number=step.target_number,
            plasma_type=plasma.plasma_type if plasma else None,
            power=plasma.power if plasma else None,
            voltage=plasma.voltage if plasma else None,
            current=plasma.current if plasma else None,
            dc_bias=plasma.dc_bias if plasma else None,
            pressure=step.pressure,
            atmosphere=step.atmosphere,
            gases=step.gas_mixture(),
            sputter_time=step.sputter_time,
            heater_rotation=step.heater_rotation,
            film_thickness=step.film_thickness,
        )


class SPSLogbook(
    TSSTLogs,
    Logbook,
    SampleRun,
    RunDetails,
    SputterDeposition,
    PlotSection,
    EntryData,
):
    """
    Electronic lab notebook of one run in the SPS sputter system. A run starts
    with the samples it makes or processes (`samples`). Use `description` for
    comments.
    """

    # `TSSTLogs` comes first, as in `PLDLogbook`: its reading of the system
    # logs replaces the logbook's (none).

    m_def = Section(
        label='SPS Logbook',
        a_display=display_order(
            [
                'substrate_carrier',
                'mask_used',
                'mask_type',
                'base_pressure',
                'system_logfiles',
            ],
            [
                'targets',
                'load_recipe',
                'in_situ_measurements',
                'system_logs',
                'deposition_summary',
            ],
        ),
    )
    target_positions = TARGET_POSITIONS
    target_copies = ('material', 'diameter')
    pvd_system = Quantity(
        type=str,
        default=SPS,
        description='Read-only: fixed by the logbook type.',
    )
    substrate_carrier = Quantity(
        type=MEnum(*CARRIERS),
        a_eln=ELNAnnotation(component=ELNComponentEnum.EnumEditQuantity),
    )
    mask_used = Quantity(
        type=bool,
        description='Whether a mask is used on the fixed stage.',
        a_eln=ELNAnnotation(component=ELNComponentEnum.BoolEditQuantity),
    )
    mask_type = Quantity(
        type=str,
        description='The mask used on the fixed stage.',
        a_eln=ELNAnnotation(component=ELNComponentEnum.StringEditQuantity),
    )
    # Declared here: the native `samples` of the process would win over
    # those of `SampleRun`.
    samples = SubSection(section_def=SampleInRun, repeats=True)
    targets = SubSection(section_def=SelectedSputterTarget, repeats=True)
    steps = SubSection(section_def=SPSStep, repeats=True)
    deposition_summary = SubSection(
        section_def=SputterSummary,
        repeats=True,
        description='Read-only: the main parameters of each sputtering step, '
        'remade on save, for the SPS runs search app.',
    )

    def film_step(self) -> type[SputteringStep]:
        return SputteringStep

    def summary_section(self) -> type[SputterSummary]:
        return SputterSummary

    def targeted_step(self) -> type[SputterTargetedStep]:
        return SputterTargetedStep

    def normalize(self, archive: EntryArchive, logger: BoundLogger) -> None:
        if self.mask_used and self.substrate_carrier != FIXED_STAGE:
            logger.warning('A mask is only used with the fixed stage.')
        super().normalize(archive, logger)

    def check_target_position(self, selected, logger: BoundLogger) -> None:
        number, diameter = selected.target_number, selected.diameter
        if (
            diameter is not None
            and abs(diameter.to('m').magnitude - TARGET_POSITIONS[number])
            > DIAMETER_TOLERANCE
        ):
            logger.warning(
                f'Target {number} takes {TARGET_POSITIONS[number] / INCH:g}" '
                f'targets, but {selected.material or "the target"} is '
                f'{_diameter_text(diameter)}.'
            )
