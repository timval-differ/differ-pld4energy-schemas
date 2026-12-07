from pathlib import Path

import pytest
from helpers import ENTRY_CREATE_TIME
from helpers.nomad_harness import assert_no_errors, process_copy, warnings
from nomad.datamodel import EntryArchive, EntryMetadata
from structlog.testing import CapturingLogger

import differ_pld4e_schemas.schema_packages.schema_package  # noqa: F401
from differ_pld4e_schemas.gas import BackgroundGas
from differ_pld4e_schemas.pld_deposition import (
    SAPLDHeatingStep,
    SAPLDLogbook,
    SAPLDStep,
)
from differ_pld4e_schemas.recipes import RecipeLoader
from differ_pld4e_schemas.sample import Layer, Sample, SampleInRun, SubstrateType
from differ_pld4e_schemas.sps_deposition import (
    CARRIERS,
    FIXED_STAGE,
    SelectedSputterTarget,
    SPSCoolDownStep,
    SPSHeatingStep,
    SPSLogbook,
    SPSPreSputteringStep,
    SPSSputteringStep,
    SPSStep,
    SputterPlasma,
)
from differ_pld4e_schemas.target import PLDTarget, SputterTarget

INCH = 0.0254
TA = SputterTarget(material='Ta', diameter=2 * INCH)
TI = SputterTarget(material='Ti', diameter=2 * INCH)
SI = SubstrateType(material='Si', size='4"')
START = '2026-10-22T09:20:00+02:00'
SPS_STEPS = (SPSPreSputteringStep, SPSHeatingStep, SPSSputteringStep, SPSCoolDownStep)


def _normalize(data):
    archive = EntryArchive(
        data=data, metadata=EntryMetadata(entry_create_time=ENTRY_CREATE_TIME)
    )
    logger = CapturingLogger()
    data.normalize(archive, logger)
    return archive, [(call[0], call[1][0]) for call in logger.calls]


def _offered_steps(logbook):
    steps = logbook.m_def.all_sub_sections['steps'].sub_section
    return {steps, *steps.all_inheriting_sections}


# Targets


def test_sputter_target_entry_is_named_after_material():
    target = SputterTarget(material='NiTi', diameter=4 * INCH)
    archive, _ = _normalize(target)
    assert target.name == 'NiTi'
    assert archive.metadata.entry_name == 'NiTi'
    assert target.in_stock is True
    assert target.diameter.to('inch').magnitude == pytest.approx(4)


def test_sputter_and_pld_targets_are_separate_databases():
    assert not isinstance(TA, PLDTarget)
    assert not isinstance(PLDTarget(), SputterTarget)


def test_selected_target_copies_material_and_diameter():
    selected = SelectedSputterTarget(target_number=1, target=TA)
    _normalize(SPSLogbook(targets=[selected]))
    assert selected.material == 'Ta'
    assert selected.diameter.to('inch').magnitude == pytest.approx(2)


def test_target_that_does_not_fit_its_position_is_reported():
    logbook = SPSLogbook(targets=[SelectedSputterTarget(target_number=3, target=TA)])
    _, records = _normalize(logbook)
    assert ('warning', 'Target 3 takes 4" targets, but Ta is 2".') in records


def test_target_number_outside_the_positions_is_reported():
    logbook = SPSLogbook(targets=[SelectedSputterTarget(target_number=4, target=TA)])
    _, records = _normalize(logbook)
    assert any('not a position' in message for _, message in records)


def test_duplicate_targets_and_numbers_are_reported():
    logbook = SPSLogbook(
        targets=[
            SelectedSputterTarget(target_number=1, target=TA),
            SelectedSputterTarget(target_number=1, target=TA),
        ]
    )
    _, records = _normalize(logbook)
    assert any(level == 'error' and 'more than once' in m for level, m in records)
    assert any('used twice' in message for _, message in records)


def test_step_takes_its_target_number_from_the_target_details():
    logbook = SPSLogbook(
        targets=[
            SelectedSputterTarget(target_number=1, target=TA),
            SelectedSputterTarget(target_number=2, target=TI),
        ],
        steps=[SPSSputteringStep(target=TI), SPSHeatingStep()],
    )
    _normalize(logbook)
    assert logbook.steps[0].target_number == 2  # noqa: PLR2004


def test_only_target_is_used_by_default():
    logbook = SPSLogbook(
        targets=[SelectedSputterTarget(target_number=1, target=TA)],
        steps=[SPSPreSputteringStep()],
    )
    _normalize(logbook)
    assert logbook.steps[0].target is TA
    assert logbook.steps[0].target_number == 1


# System details and steps


def test_logbook_stores_its_system():
    logbook = SPSLogbook()
    _normalize(logbook)
    assert logbook.pvd_system == 'SPS'
    assert logbook.datetime is not None


def test_mask_only_with_the_fixed_stage():
    assert FIXED_STAGE in CARRIERS
    _, records = _normalize(SPSLogbook(substrate_carrier=FIXED_STAGE, mask_used=True))
    assert not any('mask' in message for _, message in records)
    _, records = _normalize(SPSLogbook(substrate_carrier=CARRIERS[0], mask_used=True))
    assert any('mask' in message for _, message in records)


def test_sps_logbook_offers_only_sps_steps():
    offered = _offered_steps(SPSLogbook)
    assert {step.m_def for step in SPS_STEPS} <= offered
    assert SAPLDHeatingStep.m_def not in offered
    assert not any(issubclass(s.section_cls, SAPLDStep) for s in offered)


@pytest.mark.parametrize('step', SPS_STEPS)
def test_steps_are_sps_steps_with_gases(step):
    assert issubclass(step, SPSStep)
    assert 'background_gases' in step.m_def.all_sub_sections
    assert 'pressure' in step.m_def.all_quantities


def test_sputter_steps_record_the_plasma():
    for step in (SPSPreSputteringStep, SPSSputteringStep):
        assert step.m_def.all_sub_sections['plasma'].sub_section == (
            SputterPlasma.m_def
        )
    plasma = SputterPlasma(plasma_type='DC+RF', load_capacitance=1.2e-9, current=0.2)
    assert plasma.load_capacitance.to('nF').magnitude == pytest.approx(1.2)
    assert plasma.current.to('mA').magnitude == pytest.approx(200)


def test_power_ramps_are_rates():
    step = SPSPreSputteringStep(ramp_up_rate=2 / 60)
    assert step.ramp_up_rate.to('W/minute').magnitude == pytest.approx(2)
    assert 'ramp_down_rate' in SPSSputteringStep.m_def.all_quantities


def test_sputtering_step_times_are_in_minutes():
    for step, name in (
        (SPSPreSputteringStep, 'pre_sputter_time'),
        (SPSSputteringStep, 'sputter_time'),
    ):
        quantity = step.m_def.all_quantities[name]
        assert quantity.m_annotations['eln'].defaultDisplayUnit == 'minute'


# Deposition summary (for the SPS runs search app)


def test_deposition_summary_has_one_entry_per_sputtering_step():
    logbook = SPSLogbook(
        targets=[
            SelectedSputterTarget(target_number=1, target=TA),
            SelectedSputterTarget(target_number=2, target=TI),
        ],
        steps=[
            SPSPreSputteringStep(target=TA, plasma=SputterPlasma(power=50.0)),
            SPSHeatingStep(),
            SPSSputteringStep(
                name='buffer',
                target=TA,
                plasma=SputterPlasma(
                    plasma_type='DC', power=100.0, voltage=350.0, current=0.3
                ),
                pressure=0.5,
                background_gases=[BackgroundGas(gas='O2'), BackgroundGas(gas='Ar')],
                sputter_time=600.0,
                heater_rotation=10.0,
                film_thickness=2e-8,
            ),
            SPSSputteringStep(target=TI, atmosphere='UHV'),
        ],
    )
    _normalize(logbook)
    first, second = logbook.deposition_summary
    assert first.step_name == 'buffer'
    assert first.target_material == 'Ta'
    assert first.target_number == 1
    assert first.plasma_type == 'DC'
    assert first.power.to('W').magnitude == pytest.approx(100)
    assert first.voltage.to('V').magnitude == pytest.approx(350)
    assert first.current.to('mA').magnitude == pytest.approx(300)
    assert first.pressure.to('Pa').magnitude == pytest.approx(0.5)
    assert first.gases == 'Ar+O2'
    assert first.sputter_time.to('minute').magnitude == pytest.approx(10)
    assert first.heater_rotation.to('rpm').magnitude == pytest.approx(10)
    assert first.film_thickness.to('nm').magnitude == pytest.approx(20)
    # A step without a name is named by its type; UHV has no background gas.
    assert second.step_name == 'Sputtering step'
    assert second.target_material == 'Ti'
    assert second.target_number == logbook.targets[1].target_number
    assert second.atmosphere == 'UHV'
    assert second.gases is None
    assert second.power is None


def test_deposition_summary_is_remade_on_every_save():
    logbook = SPSLogbook(steps=[SPSSputteringStep(name='film')])
    _normalize(logbook)
    _normalize(logbook)
    assert [s.step_name for s in logbook.deposition_summary] == ['film']
    logbook.steps = [SPSPreSputteringStep()]
    _normalize(logbook)
    assert not logbook.deposition_summary


# Samples


def test_new_samples_get_sps_ids_and_names():
    logbook = SPSLogbook(
        datetime='2026-10-22T09:15:00+02:00',
        samples=[
            SampleInRun(
                origin='New sample',
                substrate=SI,
                layers=[
                    Layer(target=TA, thickness=5e-8),
                    Layer(target=TI, thickness=1e-8),
                ],
            ),
        ],
    )
    _normalize(logbook)
    sample = logbook.samples[0]
    assert sample.sample_id == 'SPS_2026-10-22_09:15_S01'
    assert sample.name == 'Si_Ta-50nm_Ti-10nm'


# Load recipe


def test_recipe_is_copied_onto_the_samples_of_the_run():
    old_sample, new_sample = Sample(sample_id='old'), Sample(sample_id='new')
    recipe = SPSLogbook(
        name='Ta-Ti multilayer',
        targets=[SelectedSputterTarget(target_number=1, target=TA)],
        steps=[
            SPSPreSputteringStep(target=TA, start_time=START, end_time=START),
            SPSSputteringStep(samples=[old_sample], target=TA, comment='run 1'),
        ],
    )
    logbook = SPSLogbook(
        samples=[SampleInRun(reference=new_sample)],
        load_recipe=RecipeLoader(recipe=recipe, apply_recipe=True),
    )
    _normalize(logbook)
    assert [type(step) for step in logbook.steps] == [
        SPSPreSputteringStep,
        SPSSputteringStep,
    ]
    assert logbook.steps[1].samples == [new_sample]
    assert recipe.steps[1].samples == [old_sample]
    # What happened in that run is not copied.
    assert logbook.steps[0].start_time is None
    assert logbook.steps[1].comment is None
    assert logbook.targets[0].target_number == 1
    assert logbook.steps[1].target_number == 1
    assert logbook.load_recipe.apply_recipe is False
    assert logbook.load_recipe.applied_recipe == 'Ta-Ti multilayer'


def test_recipe_loader_keeps_its_qualified_name():
    # Moved from pld_deposition to recipes: saved logbooks name it like this.
    assert RecipeLoader.m_def.qualified_name() == (
        'differ_pld4e_schemas.schema_packages.schema_package.RecipeLoader'
    )


def test_pld_recipe_is_rejected():
    logbook = SPSLogbook(
        load_recipe=RecipeLoader(
            recipe=SAPLDLogbook(steps=[SAPLDHeatingStep()]), apply_recipe=True
        )
    )
    _, records = _normalize(logbook)
    assert not logbook.steps
    assert any(level == 'error' for level, _ in records)


# Example entry


def test_example_logbook(tmp_path):
    example = Path(__file__).resolve().parent / 'data' / 'example_sps.archive.yaml'
    archive, logs, upload = process_copy(example, tmp_path)
    assert_no_errors(logs)
    assert warnings(logs) == []
    assert upload.created == ['SPS_2026-10-22_09_00_S01.archive.json']
    logbook = archive.data
    assert isinstance(logbook, SPSLogbook)
    assert logbook.name == 'Ta-Ti multilayer on Si'
    assert logbook.pvd_system == 'SPS'
    assert [type(step) for step in logbook.steps] == [
        SPSPreSputteringStep,
        SPSHeatingStep,
        SPSSputteringStep,
        SPSSputteringStep,
        SPSCoolDownStep,
    ]
    sputtering = logbook.steps[2]
    assert sputtering.plasma.current.to('mA').magnitude == pytest.approx(260)
    assert sputtering.sputter_time.to('minute').magnitude == pytest.approx(20)
    assert sputtering.film_thickness.to('nm').magnitude == pytest.approx(50)
    assert sputtering.heater_rotation.to('rpm').magnitude == pytest.approx(10)
    assert logbook.samples[0].name == 'Si_Ta-50nm_Ti-10nm'
