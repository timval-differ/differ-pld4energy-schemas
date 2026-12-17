"""
The entries are native NOMAD sections, so NOMAD's search finds them: these tests
run NOMAD's full normalization and check what ends up in `results`.
"""

from datetime import UTC, datetime

import pytest
from helpers import ENTRY_CREATE_TIME
from nomad.client import normalize_all
from nomad.datamodel import EntryArchive, EntryMetadata
from nomad.metainfo.elasticsearch_extension import entry_type
from structlog.testing import CapturingLogger

import differ_pld4e_schemas.schema_packages.schema_package  # noqa: F401
from differ_pld4e_schemas.composition import apply_formula, parse_formula
from differ_pld4e_schemas.gas import BackgroundGas
from differ_pld4e_schemas.in_situ import (
    RHEED,
    InSituTechniques,
    InSituTechniquesEntry,
    MeasuredSample,
)
from differ_pld4e_schemas.laser import LaserParameters
from differ_pld4e_schemas.pld_deposition import (
    LAPLDDepositionStep,
    LAPLDLogbook,
    PLDLogbook,
    SAPLDCoolDownStep,
    SAPLDDepositionStep,
    SAPLDHeatingStep,
    SAPLDLogbook,
    SelectedTarget,
)
from differ_pld4e_schemas.sample import Layer, Sample, SampleInRun, SubstrateType
from differ_pld4e_schemas.sps_deposition import (
    SelectedSputterTarget,
    SPSLogbook,
    SPSSputteringStep,
    SputterPlasma,
)
from differ_pld4e_schemas.target import PLDTarget, SputterTarget

# 09:15 on the lab clock (Europe/Amsterdam, +01:00 in November).
START = datetime(2026, 11, 5, 8, 15, tzinfo=UTC)
PULSES = 3000
SUBSTRATE_TEMPERATURE = 973.0
PRESSURE = 10.0
FLUENCE = 15000.0  # J/m^2, i.e. 1.5 J/cm^2
POWER = 100.0


def normalized(data):
    archive = EntryArchive(
        data=data, metadata=EntryMetadata(entry_create_time=ENTRY_CREATE_TIME)
    )
    normalize_all(archive)
    return archive


def elements(archive):
    material = archive.results.material if archive.results else None
    return sorted(material.elements) if material and material.elements else []


@pytest.fixture
def ysz():
    target = PLDTarget(
        material='8YSZ', chemical_formula='(Y2O3)0.08(ZrO2)0.92', radius=0.0125
    )
    normalized(target)
    return target


@pytest.fixture
def sto():
    substrate = SubstrateType(
        material='SrTiO3', chemical_formula='SrTiO3', size='10x10 mm'
    )
    normalized(substrate)
    return substrate


@pytest.mark.parametrize(
    'text, valid',
    [
        ('SrTiO3', True),
        ('(Y2O3)0.08(ZrO2)0.92', True),
        ('La0.7Sr0.3MnO3', True),
        ('8YSZ', False),  # read as Y, S and an unknown Z
        ('STO', False),
        ('', False),
        (None, False),
    ],
)
def test_lab_names_are_not_formulas(text, valid):
    assert (parse_formula(text) is not None) is valid


def test_target_is_found_by_elements_and_formula(ysz):
    archive = normalized(ysz)
    assert elements(archive) == ['O', 'Y', 'Zr']
    assert archive.results.material.chemical_formula_hill == 'O52Y4Zr23'
    assert archive.metadata.entry_name == '8YSZ'


def test_target_with_a_lab_name_as_formula_gets_no_elements():
    target = PLDTarget(material='YSZ', chemical_formula='8YSZ', radius=0.0125)
    archive = normalized(target)
    assert elements(archive) == []
    assert not target.elemental_composition


def test_target_without_a_formula_is_asked_for_one():
    target = PLDTarget(material='YSZ', radius=0.0125)
    archive = EntryArchive(data=target)
    logger = CapturingLogger()
    apply_formula(target, archive, logger)
    assert [call.method_name for call in logger.calls] == ['warning']
    assert logger.calls[0].args[0].startswith('Enter the chemical formula')
    assert elements(archive) == []


def test_substrate_is_found_by_elements(sto):
    archive = normalized(sto)
    assert elements(archive) == ['O', 'Sr', 'Ti']
    assert archive.results.material.chemical_formula_reduced == 'O3SrTi'


def test_sample_has_the_elements_of_substrate_and_films(ysz, sto):
    sample = Sample(
        sample_id='SA-PLD_2026-11-05_09:15_S01',
        substrate=sto,
        layers=[Layer(target=ysz, thickness=2e-8)],
    )
    archive = normalized(sample)
    assert elements(archive) == ['O', 'Sr', 'Ti', 'Y', 'Zr']
    assert sample.layers[0].name == '8YSZ'
    assert archive.metadata.entry_name == 'SA-PLD_2026-11-05_09:15_S01'


def test_pld_logbook_is_a_native_pulsed_laser_deposition(ysz, sto):
    logbook = SAPLDLogbook(
        datetime=START,
        targets=[SelectedTarget(target_number=1, target=ysz)],
        samples=[
            SampleInRun(origin='New sample', substrate=sto, layers=[Layer(target=ysz)])
        ],
        steps=[
            SAPLDHeatingStep(
                temperature_setpoint=SUBSTRATE_TEMPERATURE,
                pressure=PRESSURE,
                background_gases=[BackgroundGas(gas='O2', flow_setpoint=5)],
            ),
            # Its target is filled in by the logbook: the only target of the run.
            SAPLDDepositionStep(
                substrate_temperature=SUBSTRATE_TEMPERATURE,
                laser=LaserParameters(number_of_laser_pulses=PULSES),
            ),
        ],
        in_situ_measurements=[InSituTechniques(rheed=[RHEED()])],
    )
    archive = normalized(logbook)
    assert logbook.name == 'SA-PLD 2026-11-05 09:15'
    methods = archive.results.eln.methods
    assert {'Pulsed Laser Deposition', 'In-situ diagnostics', 'RHEED'} <= set(methods)
    # The films grown in the run.
    assert elements(archive) == ['O', 'Y', 'Zr']
    heating, deposition = logbook.steps
    assert heating.environment.pressure.set_value.magnitude[0] == PRESSURE
    assert heating.environment.gas_flow[0].gas.name == 'O2'
    assert heating.sample_parameters[0].substrate_temperature is not None
    assert deposition.creates_new_thin_film
    source = deposition.sources[0]
    assert source.material[0].system is ysz
    assert source.vapor_source.pulses == PULSES
    # The in-situ measurement does not take over the workflow of the run.
    assert archive.workflow2.name == logbook.name
    assert not archive.workflow2.inputs


@pytest.mark.parametrize(
    'logbook_cls, step_cls',
    [(SAPLDLogbook, SAPLDDepositionStep), (LAPLDLogbook, LAPLDDepositionStep)],
)
def test_deposition_parameters_are_searchable(logbook_cls, step_cls, ysz):
    """
    NOMAD offers as search quantities only the fields of the declared step
    type, not those of the deposition step; the deposition summary has them.
    The PLD runs app names them after `PLDLogbook`: a filter on
    `data.<path>#PLDLogbook` finds an entry whose section derives from it.
    """
    if not entry_type.mapping:
        entry_type.create_mapping(EntryArchive.m_def)
    entry_type.reload_quantities_dynamic()
    schema = logbook_cls.m_def.qualified_name()
    base = PLDLogbook.m_def.qualified_name()
    assert f'data.steps.laser.laser_fluence#{schema}' not in entry_type.quantities
    assert f'data.deposition_summary.laser_fluence#{base}' in entry_type.quantities

    logbook = logbook_cls(
        datetime=START,
        targets=[SelectedTarget(target_number=1, target=ysz)],
        steps=[
            step_cls(
                substrate_temperature=SUBSTRATE_TEMPERATURE,
                pressure=PRESSURE,
                laser=LaserParameters(
                    laser_fluence=FLUENCE, number_of_laser_pulses=PULSES
                ),
            )
        ],
    )
    archive = normalized(logbook)
    archive.metadata.apply_archive_metadata(archive)
    indexed = {
        q.id.split('#')[0]: q
        for q in archive.metadata.search_quantities
        if q.id.endswith('#' + schema)
    }
    assert indexed['data.deposition_summary.laser_fluence'].float_value == FLUENCE
    assert indexed['data.deposition_summary.number_of_laser_pulses'].int_value == (
        PULSES
    )
    assert indexed['data.deposition_summary.target_material'].str_value == '8YSZ'
    # What NOMAD matches a `#PLDLogbook` filter against (get_dynamic_filter).
    for path in ('data.deposition_summary.laser_fluence', 'data.targets.material'):
        assert base in indexed[path].segments['1']['definitions'], path


def test_sputtering_parameters_are_searchable():
    """The same for the SPS: the SPS runs app filters on its summary."""
    if not entry_type.mapping:
        entry_type.create_mapping(EntryArchive.m_def)
    entry_type.reload_quantities_dynamic()
    schema = SPSLogbook.m_def.qualified_name()
    assert f'data.steps.plasma.power#{schema}' not in entry_type.quantities
    assert f'data.deposition_summary.power#{schema}' in entry_type.quantities

    ta = SputterTarget(material='Ta', chemical_formula='Ta', diameter=0.0508)
    logbook = SPSLogbook(
        datetime=START,
        targets=[SelectedSputterTarget(target_number=1, target=ta)],
        steps=[
            SPSSputteringStep(
                pressure=PRESSURE,
                plasma=SputterPlasma(plasma_type='RF', power=POWER),
            )
        ],
    )
    archive = normalized(logbook)
    archive.metadata.apply_archive_metadata(archive)
    indexed = {
        q.id.split('#')[0]: q
        for q in archive.metadata.search_quantities
        if q.id.endswith('#' + schema)
    }
    assert indexed['data.deposition_summary.power'].float_value == POWER
    assert indexed['data.deposition_summary.plasma_type'].str_value == 'RF'
    assert indexed['data.deposition_summary.target_material'].str_value == 'Ta'


def test_sps_logbook_is_a_native_sputter_deposition():
    ta = SputterTarget(material='Ta', chemical_formula='Ta', diameter=0.0508)
    logbook = SPSLogbook(
        datetime=START,
        steps=[SPSSputteringStep(target=ta, plasma=SputterPlasma(power=POWER))],
    )
    archive = normalized(logbook)
    assert 'Sputter Deposition' in archive.results.eln.methods
    source = logbook.steps[0].sources[0]
    assert source.material[0].name == 'Ta'
    assert source.vapor_source.power.set_value.magnitude[0] == POWER


def test_logbook_workflow_chains_steps_and_in_situ_measurements(ysz):
    """
    Every step is in the workflow, linked to the one before it, even without
    times (NOMAD links them only when all are timed); each in-situ measurement
    is a task fed by the steps it was taken during.
    """
    heating = SAPLDHeatingStep(temperature_setpoint=SUBSTRATE_TEMPERATURE)
    deposition = SAPLDDepositionStep(name='YSZ film', target=ysz)
    cool_down = SAPLDCoolDownStep()
    measurement = InSituTechniques(rheed=[RHEED()], process_steps=[heating, deposition])
    # Taken during no step, or during one that no longer exists.
    loose = InSituTechniques(name='MIC check', process_steps=['#/data/steps/9'])
    logbook = SAPLDLogbook(
        datetime=START,
        targets=[SelectedTarget(target_number=1, target=ysz)],
        steps=[heating, deposition, cool_down],
        in_situ_measurements=[measurement, loose],
    )
    tasks = normalized(logbook).workflow2.tasks
    assert [task.name for task in tasks] == [
        'Heating step',
        'YSZ film',
        'Cool-down step',
        'RHEED',
        'MIC check',
    ]
    first, second, third, rheed, mic = tasks
    assert not [link.section for link in first.inputs]
    assert heating in [link.section for link in first.outputs]
    assert heating in [link.section for link in second.inputs]
    assert deposition in [link.section for link in second.outputs]
    assert deposition in [link.section for link in third.inputs]
    assert [link.section for link in rheed.inputs] == [heating, deposition]
    assert [link.section for link in rheed.outputs] == [measurement]
    assert not mic.inputs
    assert [link.section for link in mic.outputs] == [loose]


def test_sps_logbook_workflow_chains_its_steps():
    ta = SputterTarget(material='Ta', chemical_formula='Ta', diameter=0.0508)
    # Untimed, so NOMAD would leave them unlinked.
    first, second = SPSSputteringStep(target=ta), SPSSputteringStep(target=ta)
    logbook = SPSLogbook(datetime=START, steps=[first, second])
    tasks = normalized(logbook).workflow2.tasks
    assert len(tasks) == len(logbook.steps)
    assert first.start_time is None
    assert not [link.section for link in tasks[0].inputs]
    assert first in [link.section for link in tasks[1].inputs]
    assert second in [link.section for link in tasks[1].outputs]


def test_in_situ_entry_lists_its_techniques_as_methods(sto):
    sample = Sample(sample_id='S1', substrate=sto)
    entry = InSituTechniquesEntry(
        samples=[MeasuredSample(reference=sample)],
        rheed=[RHEED(pattern_export_files=['a.png'])],
    )
    archive = normalized(entry)
    assert entry.name == 'RHEED'
    assert {'In-situ diagnostics', 'RHEED'} <= set(archive.results.eln.methods)
    assert [link.section for link in archive.workflow2.inputs] == [sample]
