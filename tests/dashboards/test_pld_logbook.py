import copy
import re
from datetime import UTC, date, datetime

import pytest
from fastapi.testclient import TestClient
from helpers.pld_forms import (
    ANNEALING,
    DEPOSITION,
    EXISTING,
    EXPECTED_PULSES,
    EXPECTED_T1,
    FILES_FOR_ONE_NEW_SAMPLE,
    FORM,
    HTTP_BAD_REQUEST,
    HTTP_OK,
    MIC_SETTINGS,
    OTHER_TARGET,
    PULSES,
    RHEED_SETTINGS,
    SAMPLE_FILE,
    SI_WAFER,
    SPEC,
    TARGET,
    _logbook,
    _sections,
    annealing_form,
    form,
    messages,
    sa_form,
)
from helpers.schema import enum_values
from helpers.scripts import blocked_dialog_calls
from nomad.datamodel import EntryArchive, EntryMetadata
from structlog.testing import CapturingLogger

from differ_pld4e_schemas import pld_deposition
from differ_pld4e_schemas.dashboards import pld_logbook_dashboard_entry_point
from differ_pld4e_schemas.dashboards.common import in_situ_form
from differ_pld4e_schemas.dashboards.common.archive import (
    SKIPPED_KINDS,
    quantity_of,
    to_form_value,
)
from differ_pld4e_schemas.dashboards.common.in_situ_form import in_situ_fields
from differ_pld4e_schemas.dashboards.common.rules import (
    SKIPPED_TIME,
    step_time_warnings,
)
from differ_pld4e_schemas.dashboards.pld_logbook import laser_fields as laser_module
from differ_pld4e_schemas.dashboards.pld_logbook import spec as spec_module
from differ_pld4e_schemas.dashboards.pld_logbook import stage_fields, step_fields
from differ_pld4e_schemas.dashboards.pld_logbook.convert import (
    archive_to_form,
    draft_path,
    form_to_files,
    recipe_to_form,
)
from differ_pld4e_schemas.dashboards.pld_logbook.rules import (
    compute,
    section_requirement,
    validate,
    validate_draft,
)
from differ_pld4e_schemas.dashboards.pld_logbook.systems import LOGBOOK_SECTIONS
from differ_pld4e_schemas.gas import GASES
from differ_pld4e_schemas.in_situ import RHEED_GUN_MAX_VOLTAGE_KV, RHEEDVideo
from differ_pld4e_schemas.laser import LaserCalibration, LaserParameters
from differ_pld4e_schemas.pld_deposition import (
    LAPLDDepositionStep,
    LAPLDLogbook,
    SAPLDLogbook,
)
from differ_pld4e_schemas.sample import SampleInRun
from differ_pld4e_schemas.stages import PolarHeaterScan

# Spec


def test_entry_point_loads_app():
    assert pld_logbook_dashboard_entry_point.external_url is None
    assert pld_logbook_dashboard_entry_point.load() is not None


def test_spec_choices_match_schema():
    def schema_options(section, name):
        return enum_values(section, name)

    assert set(laser_module.LASER_MODES) == schema_options(
        LaserParameters, 'laser_mode'
    )
    assert set(laser_module.MASK_SIZES) == schema_options(LaserParameters, 'mask_size')
    assert '5x18' in laser_module.MASK_SIZES
    assert set(laser_module.MAGNIFICATIONS) == schema_options(
        LaserParameters, 'magnification'
    )
    for system, section in LOGBOOK_SECTIONS.items():
        assert set(spec_module.CARRIERS[system]) == schema_options(
            section, 'substrate_carrier'
        )


def test_spec_archive_paths_exist_in_schema():
    for variant in _sections()['steps']['variants'].values():
        for field in variant['fields']:
            if field['archive'] is None or 'gas' in field:
                continue
            resolved = []
            for system, class_name in variant['sections'].items():
                try:
                    quantity_of(getattr(pld_deposition, class_name), field['archive'])
                    resolved.append(system)
                except KeyError:
                    pass
            if '/run/system' in str(field.get('visible_if')):
                assert resolved, field['key']
            else:
                assert len(resolved) == len(variant['sections']), field['key']


@pytest.mark.parametrize(
    'section_key, section_cls',
    [
        ('laser', LaserCalibration),
        ('samples', SampleInRun),
        ('run', SAPLDLogbook),
        ('chamber', LAPLDLogbook),
    ],
)
def test_spec_section_archive_paths_exist_in_schema(section_key, section_cls):
    for field in _sections()[section_key]['fields']:
        if field['archive'] is None or field['kind'] in SKIPPED_KINDS:
            continue
        if field['kind'] == 'rows':
            assert field['archive'] in section_cls.m_def.all_sub_sections
            continue
        quantity_of(section_cls, field['archive'])


def test_exported_data_files_have_charts():
    fields = {f['key']: f for f in in_situ_fields()}
    rheed = fields['rheed_roi_intensity_export_files']['chart']
    assert rheed['delimiter'] is None
    assert rheed['plots'][0]['columns'] is None
    mic = fields['mic_export_files']['chart']
    assert mic['delimiter'] == ';'
    # The columns are named as in the header of an EZ-Curve export.
    columns = [c for plot in mic['plots'] for c in plot['columns']]
    assert 'Sagittal Stress x Thickness' in columns
    la_eds = fields['la_eds_sp0_files']['chart']
    assert la_eds['format'] == 'sp0'
    assert la_eds['x_unit'] == 'keV'
    assert fields['rheed_pattern_export_files'].get('chart') is None


def test_spec_qualified_names_are_stable():
    assert SPEC['logbook_sections']['LA-PLD'] == (
        'differ_pld4e_schemas.schema_packages.schema_package.LAPLDLogbook'
    )
    assert SPEC['reference_sections']['sample'] == (
        'differ_pld4e_schemas.schema_packages.schema_package.Sample'
    )


def test_dashboard_cannot_create_targets():
    # New PLD targets are added by super-users in NOMAD, not in the dashboard.
    assert 'target_entry' not in SPEC['client']


def test_run_comes_first_then_samples_then_system():
    keys = [s['key'] for s in SPEC['sections']]
    assert keys[:3] == ['run', 'samples', 'chamber']


# Validation


def test_complete_form_is_valid():
    assert validate(FORM, SPEC) == []


def test_empty_form_lists_missing_sections():
    errors = messages(validate({}, SPEC))
    assert errors['run.system'] == 'Required.'
    assert errors['samples'] == 'Add at least one sample.'
    assert 'targets' not in errors
    assert 'chamber.particle_reduction_plate' not in errors


def test_la_only_field_required_for_la():
    errors = messages(validate(form(chamber__particle_reduction_plate=None), SPEC))
    assert errors['chamber.particle_reduction_plate'] == 'Required.'


def test_la_fields_hidden_for_sa():
    errors = messages(validate(sa_form(), SPEC))
    assert errors == {}


def test_carrier_options_depend_on_system():
    data = form(run__system='SA-PLD')
    errors = messages(validate(data, SPEC))
    assert errors['chamber.substrate_carrier'] == 'Choose one of the options.'


def test_polar_scan_fields_required_only_for_polar():
    errors = messages(validate(form(steps__1__radius_stop=None), SPEC))
    assert errors['steps.1.radius_stop'] == 'Required.'
    cartesian = form(steps__1__heater_scan_type='Cartesian scan')
    errors = messages(validate(cartesian, SPEC))
    assert 'steps.1.radius_stop' not in errors
    for key in ('width_x', 'height_z', 'spot_width', 'z_offset', 'scan_speed_z'):
        assert errors[f'steps.1.cartesian_{key}'] == 'Required.'


def test_sa_has_the_same_heater_scan():
    errors = messages(validate(sa_form(steps__1__radius_stop=None), SPEC))
    assert errors['steps.1.radius_stop'] == 'Required.'
    cartesian = sa_form(steps__1__heater_scan_type='Cartesian scan')
    errors = messages(validate(cartesian, SPEC))
    assert errors['steps.1.cartesian_width_x'] == 'Required.'


def test_sa_deposition_without_heater_scan():
    data = sa_form(steps__1__heater_scan_type='None')
    for key in ('radius_start', 'radius_stop', 'pulse_spacing', 'number_of_scans'):
        data['steps'][1].pop(key, None)
    assert validate(data, SPEC) == []
    step = _logbook(data)['steps'][1]
    assert step['heater_scan_type'] == 'None'
    assert 'heater_scan_axis' not in step
    assert 'polar_scan' not in step
    assert 'cartesian_scan' not in step
    archive = EntryArchive.m_from_dict({'data': _logbook(data)})
    assert archive.data.steps[1].heater_scan_type == 'None'


def test_la_deposition_has_no_none_heater_scan():
    errors = messages(validate(form(steps__1__heater_scan_type='None'), SPEC))
    assert errors['steps.1.heater_scan_type'] == 'Choose one of the options.'


def test_target_stage_has_z_widths_and_speeds():
    errors = messages(validate(form(steps__1__start_z_position=None), SPEC))
    assert errors['steps.1.start_z_position'] == 'Required.'
    keys = {f['key'] for f in stage_fields.target_stage_fields()}
    assert 'scan_area' not in keys
    assert {
        'target_select',
        'target_area',
        'spot_width',
        'spot_height',
        'scan_speed_x',
        'scan_speed_y',
        'scan_width_x',
        'scan_width_y',
        'target_size',
    } <= keys


def test_gas_fields_required_when_gas_is_ticked():
    errors = messages(validate(form(steps__1__gas_O2_flow_readout=None), SPEC))
    assert errors['steps.1.gas_O2_flow_readout'] == 'Required.'
    errors = messages(validate(form(steps__1__gas_Ar=True), SPEC))
    assert errors['steps.1.gas_Ar_flow_setpoint'] == 'Required.'
    assert 'steps.1.gas_Ar_valve_position' not in errors


def test_one_valve_position_for_all_gases():
    errors = messages(validate(form(steps__1__valve_position=None), SPEC))
    assert errors['steps.1.valve_position'] == 'Required.'
    no_gas = form(steps__1__gas_O2=False, steps__1__valve_position=None)
    assert 'steps.1.valve_position' not in messages(validate(no_gas, SPEC))


def test_uhv_needs_only_the_pressure():
    data = form(steps__1__atmosphere='UHV', steps__1__gas_O2_flow_readout=None)
    data['steps'][1].pop('valve_position')
    assert validate(data, SPEC) == []
    deposition = _logbook(data)['steps'][1]
    assert deposition['atmosphere'] == 'UHV'
    assert deposition['background_gases'] == []
    assert 'valve_position' not in deposition


def test_heating_records_heater_output_in_pid_mode():
    errors = messages(validate(sa_form(steps__0__heater_output=None), SPEC))
    assert errors['steps.0.heater_output'] == 'Required.'
    # In power mode the output is the power setpoint; the LA-PLD reads out
    # its power supply instead.
    power = sa_form(
        steps__0__heater_output=None, steps__0__heating_mode='Laser heating (power)'
    )
    assert 'steps.0.heater_output' not in messages(validate(power, SPEC))
    la = messages(validate(form(steps__0__heater_output=None), SPEC))
    assert 'steps.0.heater_output' not in la


def test_manual_transmission_required_when_manual():
    errors = messages(validate(form(laser__transmission_window_1_manual=True), SPEC))
    assert errors['laser.transmission_window_1'] == 'Required.'


def test_step_target_must_be_selected():
    errors = messages(validate(form(steps__1__target=OTHER_TARGET), SPEC))
    assert 'targets selected' in errors['steps.1.target']


def test_duplicate_targets_and_numbers():
    data = form()
    data['targets'].append({'uid': 't2', 'target': TARGET, 'target_number': '2'})
    errors = messages(validate(data, SPEC))
    assert errors['targets.1.target'] == 'Target is used more than once.'
    assert errors['targets.1.target_number'] == 'Target number is used more than once.'


def test_invalid_numbers_and_time():
    errors = messages(validate(form(steps__1__number_of_laser_pulses=2.5), SPEC))
    assert errors['steps.1.number_of_laser_pulses'] == 'Enter a whole number.'
    errors = messages(validate(form(chamber__base_pressure='abc'), SPEC))
    assert errors['chamber.base_pressure'] == 'Enter a number.'
    errors = messages(validate(form(run__time='25:00'), SPEC))
    assert errors['run.time'] == 'Enter a time (hh:mm).'


def test_computed_transmission():
    assert compute('transmission_window_1', FORM['laser'], FORM) == pytest.approx(
        EXPECTED_T1
    )


# Laser and targets follow the process steps


def test_annealing_only_run_needs_no_laser_or_targets():
    data = annealing_form()
    sections = _sections()
    assert section_requirement(sections['laser'], SPEC, data) == 'none'
    assert section_requirement(sections['targets'], SPEC, data) == 'none'
    assert validate(data, SPEC) == []
    logbook = _logbook(data)
    assert 'laser_details' not in logbook
    assert 'targets' not in logbook
    assert logbook['steps'][0]['m_def'].endswith('.SAPLDAnnealingStep')
    assert logbook['steps'][0]['dwell_time'] == pytest.approx(1800)


def test_run_without_steps_is_valid():
    data = annealing_form()
    data['steps'] = []
    assert validate(data, SPEC) == []


def test_laser_and_targets_required_with_deposition():
    data = form(laser={'transmission_window_1_manual': False}, targets=[])
    errors = messages(validate(data, SPEC))
    assert errors['laser.energy_before_chamber'] == 'Required.'
    assert errors['targets'] == 'Add at least one target.'


def test_optional_laser_step():
    spec = copy.deepcopy(SPEC)
    steps = next(s for s in spec['sections'] if s['key'] == 'steps')
    steps['variants']['laser_anneal'] = step_fields.variant(
        'Laser annealing',
        {'SA-PLD': 'SAPLDAnnealingStep', 'LA-PLD': 'LAPLDAnnealingStep'},
        [*laser_module.laser_fields(), step_fields.pressure('Pressure')],
        laser='optional',
        laser_keys={f['key'] for f in laser_module.laser_fields()},
    )
    sections = {s['key']: s for s in spec['sections']}
    data = annealing_form()
    data['steps'] = [
        {
            'uid': 'l1',
            'type': 'laser_anneal',
            'start_time': '09:30',
            'end_time': '09:40',
            'pressure': 1,
        }
    ]
    assert section_requirement(sections['laser'], spec, data) == 'optional'
    assert validate(data, spec) == []
    data['steps'][0]['laser_used'] = True
    assert section_requirement(sections['laser'], spec, data) == 'required'
    errors = messages(validate(data, spec))
    assert errors['steps.0.laser_frequency'] == 'Required.'
    assert errors['laser.energy_before_chamber'] == 'Required.'


# Samples


def test_sample_id_and_name():
    data = form()
    data['samples'] += [
        {'uid': 'old', 'origin': 'Existing sample', 'sample': EXISTING},
        {'uid': 'ext', 'origin': 'External sample', 'substrate_details': 'FTO'},
    ]
    assert compute('sample_id', data['samples'][0], data) == (
        'LA-PLD_2026-10-22_09:15_S01'
    )
    # Existing samples keep their own ID and do not take a number.
    assert compute('sample_id', data['samples'][2], data) == (
        'LA-PLD_2026-10-22_09:15_S02'
    )
    assert compute('sample_name', data['samples'][0], data) == 'Si_SrTiO3-20nm'
    assert compute('sample_name', data['samples'][2], data) == 'FTO'


def test_sample_needs_a_substrate():
    errors = messages(validate(form(samples__0__substrate=None), SPEC))
    assert errors['samples.0.substrate'] == 'Required.'


def test_deposition_step_records_the_film_thickness():
    errors = messages(validate(form(steps__1__film_thickness=None), SPEC))
    assert errors['steps.1.film_thickness'] == 'Required.'
    assert _logbook()['steps'][1]['film_thickness'] == pytest.approx(2e-8)


def test_film_thickness_as_number_of_pulses():
    data = form(
        steps__1__film_thickness_unit='pulses',
        steps__1__film_thickness=None,
        steps__1__film_thickness_pulses=PULSES,
    )
    assert validate(data, SPEC) == []
    assert compute('sample_name', data['samples'][0], data) == 'Si_SrTiO3-1500p'
    files = form_to_files(data, SPEC)['files']
    assert files[0]['archive']['data']['layers'][0]['number_of_pulses'] == PULSES
    assert 'thickness' not in files[0]['archive']['data']['layers'][0]
    step = files[-1]['archive']['data']['steps'][1]
    assert step['film_thickness_unit'] == 'pulses'
    assert step['film_thickness_pulses'] == PULSES
    assert 'film_thickness' not in step
    errors = messages(validate(form(steps__1__film_thickness_unit='pulses'), SPEC))
    assert errors['steps.1.film_thickness_pulses'] == 'Required.'


def test_valve_position_is_0_to_1000():
    assert validate(form(steps__1__valve_position=850), SPEC) == []
    errors = messages(validate(form(steps__1__valve_position=1001), SPEC))
    assert errors['steps.1.valve_position'] == 'Must be at most 1000.'


def test_sa_heating_mode_sets_the_setpoint_units():
    errors = messages(validate(sa_form(steps__1__heating_mode=None), SPEC))
    assert errors['steps.1.heating_mode'] == 'Required.'
    assert _logbook(sa_form())['steps'][1]['heating_mode'] == 'Laser heating (PID)'
    power = sa_form(
        steps__0__heating_mode='Laser heating (power)', steps__0__ramp_rate=None
    )
    errors = messages(validate(power, SPEC))
    assert errors['steps.0.power_setpoint'] == 'Required.'
    assert errors['steps.0.power_ramp_rate'] == 'Required.'
    assert 'steps.0.temperature_setpoint' not in errors
    assert 'steps.0.ramp_rate' not in errors
    annealing = _logbook(annealing_form())['steps'][0]
    assert annealing['heating_mode'] == 'Laser heating (power)'
    assert annealing['power_setpoint'] == pytest.approx(40)
    assert 'temperature_setpoint' not in annealing


def test_ramp_rate_only_when_the_ramp_is_on():
    errors = messages(validate(form(steps__0__ramp_rate=None), SPEC))
    assert errors['steps.0.ramp_rate'] == 'Required.'
    off = form(steps__0__ramp_rate=None, steps__0__ramp_on=False)
    assert 'steps.0.ramp_rate' not in messages(validate(off, SPEC))


def test_annealing_and_cool_down_have_a_ramp_rate_without_switch():
    variants = _sections()['steps']['variants']
    for key in ('annealing', 'cool_down'):
        keys = [f['key'] for f in variants[key]['fields']]
        assert 'ramp_rate' in keys
        assert 'power_ramp_rate' in keys
        assert 'ramp_on' not in keys
    assert 'ramp_on' in [f['key'] for f in variants['heating']['fields']]
    data = annealing_form()
    data['steps'] = [{**ANNEALING, 'power_ramp_rate': None}]
    errors = messages(validate(data, SPEC))
    assert errors['steps.0.power_ramp_rate'] == 'Required.'
    annealing = _logbook(annealing_form())['steps'][0]
    assert annealing['power_ramp_rate'] == pytest.approx(5)


def test_switches_are_recorded():
    step = _logbook()['steps'][1]
    assert step['fix_output'] is False
    assert step['drift_compensation'] is True


def test_laser_output_limitation_only_for_sa_pld():
    variants = _sections()['steps']['variants']
    for key in ('heating', 'annealing', 'deposition', 'cool_down'):
        field = next(
            f for f in variants[key]['fields'] if f['key'] == 'laser_output_limitation'
        )
        assert field['default'] == '50'
    sa = _logbook(sa_form())['steps'][1]
    assert sa['laser_output_limitation'] == pytest.approx(50)
    assert 'supply_voltage' not in sa
    assert 'laser_output_limitation' not in _logbook()['steps'][1]


def test_la_pld_records_the_main_heater_power_supply():
    step = _logbook()['steps'][1]
    assert step['supply_voltage'] == pytest.approx(20)
    assert step['supply_current'] == pytest.approx(5)
    assert step['actual_voltage'] == pytest.approx(19.8)
    assert step['actual_current'] == pytest.approx(4.9)
    assert 'heating_mode' not in step
    errors = messages(validate(form(steps__1__actual_current=None), SPEC))
    assert errors['steps.1.actual_current'] == 'Required.'


def test_films_come_from_the_deposition_steps():
    second = dict(DEPOSITION, uid='step3', target=OTHER_TARGET, film_thickness=5)
    data = form()
    data['targets'].append(
        {'uid': 't2', 'target': OTHER_TARGET, 'target_number': '3', 'material': 'YSZ'}
    )
    data['steps'].append(second)
    data['samples'].append(
        {
            'uid': 'sub2',
            'origin': 'New sample',
            'substrate': SI_WAFER,
            'substrate_material': 'Si',
        }
    )
    # LA-PLD: each deposition step grows its film on the step's sample.
    assert compute('sample_name', data['samples'][0], data) == 'Si_SrTiO3-20nm_YSZ-5nm'
    assert compute('sample_name', data['samples'][1], data) == 'Si'
    # SA-PLD: a deposition covers the samples ticked in its sample mask.
    data['run']['system'] = 'SA-PLD'
    for step in data['steps'][1:]:
        step['samples'] = ['new:sub1', 'new:sub2']
    assert compute('sample_name', data['samples'][1], data) == 'Si_SrTiO3-20nm_YSZ-5nm'
    data['steps'][2]['samples'] = ['new:sub1']
    assert compute('sample_name', data['samples'][0], data) == 'Si_SrTiO3-20nm_YSZ-5nm'
    assert compute('sample_name', data['samples'][1], data) == 'Si_SrTiO3-20nm'


def test_external_sample_can_come_with_films():
    data = form(
        samples__0__origin='External sample',
        samples__0__substrate=None,
        samples__0__substrate_details='MgO',
    )
    data['samples'][0]['prior_films'] = [{'material': 'SrRuO3', 'thickness': 10}]
    assert validate(data, SPEC) == []
    item = data['samples'][0]
    assert compute('sample_name', item, data) == 'MgO_SrRuO3-10nm_SrTiO3-20nm'
    files = form_to_files(data, SPEC)['files']
    sample, logbook = files[0]['archive']['data'], files[-1]['archive']['data']
    # The Sample entry has the whole stack, the logbook keeps both apart.
    assert [layer['material'] for layer in sample['layers']] == ['SrRuO3', 'SrTiO3']
    assert logbook['samples'][0]['prior_layers'] == [
        {'material': 'SrRuO3', 'thickness': pytest.approx(1e-8)}
    ]
    assert [layer['material'] for layer in logbook['samples'][0]['layers']] == [
        'SrTiO3'
    ]
    loaded = archive_to_form(logbook, SPEC)
    assert loaded['samples'][0]['prior_films'] == [
        {'material': 'SrRuO3', 'thickness': 10}
    ]
    data['samples'][0]['prior_films'].append({'thickness': 3})
    errors = messages(validate(data, SPEC))
    assert errors['samples.0.prior_films.1.material'] == 'Required.'


def test_only_external_samples_list_films_they_came_with():
    data = form()
    data['samples'][0]['prior_films'] = [{'material': 'SrRuO3', 'thickness': 10}]
    assert compute('sample_name', data['samples'][0], data) == 'Si_SrTiO3-20nm'
    assert 'prior_layers' not in _logbook(data)['samples'][0]


def test_samples_have_no_film_list_of_their_own():
    fields = {f['key'] for f in _sections()['samples']['fields']}
    assert 'layers' not in fields
    assert 'prior_films' in fields


def test_external_sample_substrate_is_from_the_database_or_described():
    data = form(samples__0__origin='External sample', samples__0__substrate=None)
    errors = messages(validate(data, SPEC))
    assert 'samples.0.substrate' not in errors
    assert errors['samples.0.substrate_details'] == 'Required.'
    data = form(samples__0__origin='External sample')
    assert validate(data, SPEC) == []


def test_substrates_and_targets_come_from_the_databases():
    fields = {f['key']: f for f in _sections()['samples']['fields']}
    assert fields['substrate']['kind'] == 'reference'
    assert fields['substrate']['reference'] == 'substrate'
    assert fields['substrate']['ref_copy'] == {'substrate_material': 'material'}
    target = {f['key']: f for f in _sections()['targets']['fields']}['target']
    assert target['ref_copy'] == {'material': 'material'}
    assert SPEC['reference_sections']['substrate'].endswith('.SubstrateType')


def test_target_number_is_one_of_the_positions():
    fields = {f['key']: f for f in _sections()['targets']['fields']}
    assert fields['target_number']['options'] == ['1', '2', '3', '4', '5']
    errors = messages(validate(form(targets__0__target_number='6'), SPEC))
    assert errors['targets.0.target_number'] == 'Choose one of the options.'
    assert _logbook()['targets'][0]['target_number'] == 2  # noqa: PLR2004


def test_existing_sample_is_chosen():
    data = form(samples__0__origin='Existing sample')
    errors = messages(validate(data, SPEC))
    assert errors['samples.0.sample'] == 'Required.'
    assert 'samples.0.substrate' not in errors


def test_the_same_existing_sample_twice():
    data = form()
    data['samples'] = [
        {'uid': 'a', 'origin': 'Existing sample', 'sample': EXISTING},
        {'uid': 'b', 'origin': 'Existing sample', 'sample': EXISTING},
    ]
    data['steps'][1]['sample'] = EXISTING
    errors = messages(validate(data, SPEC))
    assert errors['samples.1.sample'] == 'Existing sample is used more than once.'


def test_la_deposition_sample_must_be_in_the_run():
    errors = messages(validate(form(steps__1__sample='new:other'), SPEC))
    assert errors['steps.1.sample'] == 'Choose one of the samples under Samples.'


# In-situ data may follow later


def test_in_situ_technique_without_files_is_valid():
    data = form(in_situ__0__rheed_pattern_export_files=[])
    assert validate(data, SPEC) == []
    rheed = _logbook(data)['in_situ_measurements'][0]['rheed']
    assert len(rheed) == 1
    assert not any(key.endswith('_files') for key in rheed[0])


def test_in_situ_measurement_needs_sample_and_steps():
    errors = messages(
        validate(form(in_situ__0__sample=None, in_situ__0__steps=[]), SPEC)
    )
    assert errors['in_situ.0.sample'] == 'Required.'
    assert errors['in_situ.0.steps'] == 'Required.'
    errors = messages(validate(form(in_situ__0__steps=['gone']), SPEC))
    assert errors['in_situ.0.steps'] == 'Choose steps listed under Process steps.'


def test_run_without_in_situ_measurements_is_valid():
    assert validate(form(in_situ=[]), SPEC) == []
    assert 'in_situ_measurements' not in _logbook(form(in_situ=[]))


def test_in_situ_measurement_archive():
    measurement = _logbook()['in_situ_measurements'][0]
    assert measurement['samples'] == [
        {'reference': f'../upload/archive/mainfile/{SAMPLE_FILE}#data'}
    ]
    assert measurement['process_steps'] == ['#/data/steps/1']
    assert measurement['rheed'][0]['pattern_export_files'] == [
        'pld_files/run1/in_situ_1/pattern1.png',
        'pld_files/run1/in_situ_1/pattern2.png',
    ]


def test_in_situ_settings_archive():
    measurement = _logbook()['in_situ_measurements'][0]
    camera = measurement['rheed'][0]['camera_settings']
    assert camera['image_type'] == 'Single image'
    assert camera['exposure_time'] == pytest.approx(0.05)  # s
    assert camera['frames_averaged'] == 4  # noqa: PLR2004
    # On the lab clock (Europe/Amsterdam, summer time).
    assert camera['data_recorded'] == '2026-09-21T11:59:09.213000+02:00'
    gun = measurement['rheed'][0]['gun_settings']
    assert gun['voltage'] == pytest.approx(25e3)  # V
    assert gun['filament_current'] == pytest.approx(1.5)
    video = measurement['rheed'][0]['video']
    assert video['file_name'] == 'growth.avi'
    assert video['location'] == r'\\lab-nas\rheed\2026\growth.avi'
    assert video['file_size'] == pytest.approx(2.5e9)  # byte
    assert video['frame_rate'] == pytest.approx(30)  # Hz
    assert video['duration'] == pytest.approx(600)  # s
    mic = measurement['mic'][0]['settings']
    assert mic['wafer_thickness'] == pytest.approx(500e-6)  # m
    assert mic['wafer_diameter'] == pytest.approx(50.8e-3)
    assert mic['biaxial_modulus'] == pytest.approx(180.5e9)  # Pa
    assert mic['initial_bow'] == pytest.approx(-1.2e-6)
    assert mic['derivation_method'] == 'Savitzky-Golay'
    assert mic['decimation_points'] == 100  # noqa: PLR2004


def test_in_situ_settings_round_trip():
    measurement = archive_to_form(_logbook(), SPEC)['in_situ'][0]
    for key, value in {**RHEED_SETTINGS, **MIC_SETTINGS}.items():
        assert measurement[key] == pytest.approx(value), key


def test_rheed_video_is_optional():
    # Not every run is recorded on video.
    video_keys = {f'rheed_{name}' for name in RHEEDVideo.m_def.all_quantities}
    data = form()
    data['in_situ'][0] = {
        key: value for key, value in data['in_situ'][0].items() if key not in video_keys
    }
    assert not [key for key in messages(validate(data, SPEC)) if 'rheed' in key]
    rheed = _logbook(data)['in_situ_measurements'][0]['rheed'][0]
    assert 'video' not in rheed
    # A video described only in part keeps what was filled in.
    data['in_situ'][0]['rheed_file_name'] = 'growth.imm'
    assert not [key for key in messages(validate(data, SPEC)) if 'rheed' in key]
    rheed = _logbook(data)['in_situ_measurements'][0]['rheed'][0]
    assert rheed['video'] == {'file_name': 'growth.imm'}


def test_in_situ_settings_are_required_while_the_technique_is_ticked():
    errors = messages(
        validate(
            form(in_situ__0__rheed_voltage=None, in_situ__0__mic_filter=None), SPEC
        )
    )
    assert errors['in_situ.0.rheed_voltage'] == 'Required.'
    assert errors['in_situ.0.mic_filter'] == 'Required.'
    data = form()
    data['in_situ'][0] = {
        key: value
        for key, value in data['in_situ'][0].items()
        if not key.startswith('mic')
    }
    assert validate(data, SPEC) == []
    assert 'mic' not in _logbook(data)['in_situ_measurements'][0]


@pytest.mark.parametrize(
    ('key', 'value', 'message'),
    [
        ('rheed_voltage', 30.5, 'Must be at most 30.'),
        ('rheed_voltage', -1, 'Must be at least 0.'),
        ('rheed_filament_current', 1.8, 'Must be at most 1.7.'),
        ('mic_polynomial_order', 0, 'Must be at least 1.'),
        ('rheed_width', 10.5, 'Enter a whole number.'),
        ('rheed_tracking', 'Maybe', 'Choose one of the options.'),
    ],
)
def test_in_situ_settings_limits(key, value, message):
    errors = messages(validate(form(**{f'in_situ__0__{key}': value}), SPEC))
    assert errors[f'in_situ.0.{key}'] == message


@pytest.mark.parametrize(
    'value',
    [
        'Tue Sep 21 11:59:09.213 2026',  # Sep 21 2026 is a Monday
        'Mon Sep 31 11:59:09.213 2026',
        'Mon Sep 21 24:00:00 2026',
        '2026-09-21 11:59:09',
        'Mon Sep 21 11:59 2026',
    ],
)
def test_in_situ_data_recorded_as_ksa_shows_it(value):
    errors = messages(validate(form(in_situ__0__rheed_data_recorded=value), SPEC))
    assert errors['in_situ.0.rheed_data_recorded'] == (
        'Enter the date and time as KSA 400 shows it, e.g. '
        'Mon Sep 21 11:59:09.213 2026.'
    )


def test_in_situ_data_recorded_without_milliseconds():
    data = form(in_situ__0__rheed_data_recorded=' Mon Sep 21 11:59:09 2026')
    assert validate(data, SPEC) == []
    camera = _logbook(data)['in_situ_measurements'][0]['rheed'][0]['camera_settings']
    assert camera['data_recorded'] == '2026-09-21T11:59:09+02:00'


def test_in_situ_steps_follow_reordered_steps():
    data = form()
    data['steps'].reverse()
    assert _logbook(data)['in_situ_measurements'][0]['process_steps'] == [
        '#/data/steps/0'
    ]


def test_system_logfiles():
    logbook = _logbook()
    assert logbook['system_logfiles'] == ['pld_files/run1/logfiles/tsst.txt']
    assert archive_to_form(logbook, SPEC)['logfiles'] == FORM['logfiles']
    assert validate(form(logfiles={}), SPEC) == []


# Drafts


def test_draft_needs_system_date_and_time():
    errors = messages(validate_draft({'run': {'system': 'SA-PLD'}}, SPEC))
    assert set(errors) == {'run.date', 'run.time'}
    assert validate_draft(FORM, SPEC) == []


def test_draft_path_is_stable():
    assert draft_path(FORM) == 'pld_drafts/LA-PLD_2026-10-22_0915_STO_on_Si.draft.json'
    assert draft_path(form(samples=[], steps=[])) == draft_path(FORM)


# Conversion


def _files(data=None):
    return form_to_files(data or FORM, SPEC)


def test_files_are_samples_then_logbook():
    result = _files()
    assert [f['kind'] for f in result['files']] == ['sample', 'logbook']
    assert result['files'][0]['file_name'] == SAMPLE_FILE
    assert result['files'][0]['overwrite'] is False
    assert result['logbook_file'] == 'LA-PLD_2026-10-22_0915_STO_on_Si.archive.json'


def test_logbook_archive_has_si_values():
    logbook = _logbook()
    assert logbook['pvd_system'] == 'LA-PLD'
    assert logbook['datetime'] == '2026-10-22T09:15:00+02:00'
    assert logbook['operator_name'] == 'Ada Lovelace'
    assert logbook['base_pressure'] == pytest.approx(1e-6)
    assert logbook['laser_details']['energy_before_chamber'] == pytest.approx(0.5)
    deposition = logbook['steps'][1]
    assert deposition['substrate_temperature'] == pytest.approx(973.15)
    assert deposition['laser']['spot_size'] == pytest.approx(2e-6)
    assert deposition['laser']['laser_fluence'] == pytest.approx(15000)
    assert deposition['laser']['mask_size'] == '5x18'
    assert deposition['polar_scan']['radius_stop'] == pytest.approx(0.04)
    assert deposition['target_stage']['start_z_position'] == pytest.approx(0.005)
    assert deposition['target_stage']['scan_speed_x'] == pytest.approx(0.002)
    assert 'cartesian_scan' not in deposition
    assert deposition['valve_position'] == pytest.approx(30)
    assert deposition['valve_position_fixed'] is True
    assert deposition['background_gases'] == [
        {'gas': 'O2', 'flow_setpoint': 5, 'flow_readout': 4.9}
    ]
    assert deposition['samples'] == [f'../upload/archive/mainfile/{SAMPLE_FILE}#data']
    assert logbook['steps'][0]['ramp_on'] is True
    assert logbook['steps'][0]['actual_voltage'] == pytest.approx(19.8)
    assert 'heater_output' not in logbook['steps'][0]


def test_sa_deposition_covers_the_samples_of_its_mask():
    data = sa_form()
    data['samples'].append(
        {'uid': 'old', 'origin': 'Existing sample', 'sample': EXISTING}
    )
    new = '../upload/archive/mainfile/SA-PLD_2026-10-22_09_15_S01.archive.json#data'
    data['steps'][1]['samples'] = ['new:sub1', EXISTING]
    assert _logbook(data)['steps'][1]['samples'] == [new, EXISTING]
    # A sample under a sample mask is not deposited on and gets no film.
    data['steps'][1]['samples'] = [EXISTING]
    assert validate(data, SPEC) == []
    assert _logbook(data)['steps'][1]['samples'] == [EXISTING]
    assert compute('sample_name', data['samples'][0], data) == 'Si'
    assert 'samples' not in _logbook(data)['steps'][0]


def test_sa_sample_mask_is_checked():
    errors = messages(validate(sa_form(steps__1__samples=['new:gone']), SPEC))
    assert errors == {'steps.1.samples': 'Choose samples listed under Samples.'}
    errors = messages(validate(sa_form(steps__1__samples=[]), SPEC))
    assert errors == {'steps.1.samples': 'Required.'}
    # LA-PLD steps name their one sample instead.
    assert 'steps.1.samples' not in messages(validate(form(), SPEC))


def test_sa_sample_mask_round_trip():
    data = sa_form()
    data['samples'].append(dict(data['samples'][0], uid='sub2'))
    data['steps'][1]['samples'] = ['new:sub2']
    loaded = archive_to_form(_logbook(data), SPEC)
    assert loaded['steps'][1]['samples'] == [f'new:{loaded["samples"][1]["uid"]}']
    assert 'samples' not in loaded['steps'][0]
    assert validate(loaded, SPEC) == []
    # A recipe's steps are linked to the samples of the run they are added to.
    recipe = recipe_to_form(_logbook(data), SPEC)
    assert 'samples' not in recipe['steps'][1]


def test_logbook_archive_loads_with_schema():
    # Processing by NOMAD (all normalizers) is tested in test_processing.py.
    data = _logbook()
    archive = EntryArchive.m_from_dict({'data': data})
    archive.metadata = EntryMetadata()
    logbook = archive.data
    assert isinstance(logbook, LAPLDLogbook)
    assert isinstance(logbook.steps[1], LAPLDDepositionStep)
    assert isinstance(logbook.steps[1].polar_scan, PolarHeaterScan)
    assert logbook.steps[1].laser.number_of_laser_pulses == EXPECTED_PULSES
    logbook.laser_details.normalize(archive, CapturingLogger())
    assert logbook.laser_details.transmission_window_1 == pytest.approx(EXPECTED_T1)
    measurement = logbook.in_situ_measurements[0]
    assert measurement.la_eds[0].sp0_files[0].endswith('spectrum.sp0')
    assert measurement.process_steps[0].m_proxy_resolve() is logbook.steps[1]
    assert logbook.samples[0].layers[0].thickness.to('nm').magnitude == (
        pytest.approx(20)
    )


def test_sample_archive():
    files = _files()['files']
    sample = files[0]['archive']['data']
    assert sample['m_def'].endswith('.Sample')
    assert sample['system'] == 'LA-PLD'
    assert sample['sample_id'] == 'LA-PLD_2026-10-22_09:15_S01'
    assert sample['name'] == 'Si_SrTiO3-20nm'
    assert sample['substrate'] == SI_WAFER
    assert sample['substrate_material'] == 'Si'
    assert sample['layers'] == [
        {'target': TARGET, 'material': 'SrTiO3', 'thickness': pytest.approx(2e-8)}
    ]
    logbook = files[-1]['archive']['data']
    assert logbook['samples'][0]['sample_uuid'] == sample['sample_uuid']


def test_substrate_batch_number_is_optional():
    assert validate(FORM, SPEC) == []
    assert 'substrate_batch_number' not in _files()['files'][0]['archive']['data']
    data = form(samples__0__substrate_batch_number='B-2026-17')
    files = _files(data)['files']
    assert files[0]['archive']['data']['substrate_batch_number'] == 'B-2026-17'
    logbook = files[-1]['archive']['data']
    assert logbook['samples'][0]['substrate_batch_number'] == 'B-2026-17'
    loaded = archive_to_form(logbook, SPEC)
    assert loaded['samples'][0]['substrate_batch_number'] == 'B-2026-17'


def test_saved_samples_are_updated_but_existing_never():
    reference = f'../upload/archive/mainfile/{SAMPLE_FILE}#data'
    data = form(
        samples__0__ref=reference,
        samples__0__sample_id='LA-PLD_2026-10-22_09:15_S01',
        run__time='10:00',
    )
    data['samples'].append(
        {'uid': 'old', 'origin': 'Existing sample', 'sample': EXISTING}
    )
    files = form_to_files(data, SPEC)['files']
    assert [f['kind'] for f in files] == ['sample', 'logbook']
    assert files[0]['file_name'] == SAMPLE_FILE
    assert files[0]['overwrite'] is True
    # Once its entry exists, a sample keeps its ID when the run time changes.
    assert files[0]['archive']['data']['sample_id'] == 'LA-PLD_2026-10-22_09:15_S01'
    assert files[-1]['archive']['data']['samples'][1]['reference'] == EXISTING


def test_round_trip():
    loaded = archive_to_form(_logbook(), SPEC)
    assert loaded['run'] == FORM['run']
    assert loaded['chamber']['base_pressure'] == pytest.approx(1e-8)
    step = loaded['steps'][1]
    assert step['type'] == 'deposition'
    assert step['substrate_temperature'] == pytest.approx(700)
    assert step['gas_O2'] is True
    assert step['gas_O2_flow_readout'] == pytest.approx(4.9)
    assert step['valve_position'] == pytest.approx(30)
    assert step['sample'] == f'new:{loaded["samples"][0]["uid"]}'
    assert compute('sample_name', loaded['samples'][0], loaded) == 'Si_SrTiO3-20nm'
    assert loaded['steps'][1]['film_thickness'] == pytest.approx(20)
    assert loaded['samples'][0]['substrate'] == SI_WAFER
    assert loaded['samples'][0]['substrate_material'] == 'Si'
    assert loaded['targets'][0]['target_number'] == '2'
    measurement = loaded['in_situ'][0]
    assert measurement['rheed'] is True
    assert measurement['sample'] == f'new:{loaded["samples"][0]["uid"]}'
    assert measurement['steps'] == [step['uid']]
    assert (
        measurement['rheed_pattern_export_files']
        == (FORM['in_situ'][0]['rheed_pattern_export_files'])
    )
    assert 'archive_index' not in step
    assert validate(loaded, SPEC) == []


def test_recipe_drops_samples_and_times():
    recipe = recipe_to_form(_logbook(), SPEC)
    assert recipe['system'] == 'LA-PLD'
    assert [s['type'] for s in recipe['steps']] == ['heating', 'deposition']
    assert 'sample' not in recipe['steps'][1]
    for step in recipe['steps']:
        assert 'start_time' not in step
        assert 'end_time' not in step


def test_step_times_are_optional():
    data = form(steps__0__start_time=None, steps__1__end_time=None)
    assert validate(data, SPEC) == []
    heating, deposition = _logbook(data)['steps']
    assert 'start_time' not in heating
    assert 'duration' not in heating
    assert 'end_time' not in deposition
    assert 'duration' not in deposition
    errors = messages(validate(form(steps__1__end_time='25:00'), SPEC))
    assert errors['steps.1.end_time'] == 'Enter a time (hh:mm).'


def test_step_times_are_saved_with_the_run_date_and_offset():
    heating, deposition = _logbook()['steps']
    assert heating['start_time'] == '2026-10-22T09:20:00+02:00'
    assert heating['end_time'] == '2026-10-22T10:05:00+02:00'
    assert heating['duration'] == pytest.approx(45 * 60)
    assert deposition['start_time'] == '2026-10-22T10:10:00+02:00'


def test_step_times_move_on_to_the_next_day_after_midnight():
    data = form(
        steps__0__start_time='23:30',
        steps__0__end_time='23:55',
        steps__1__start_time='00:05',
        steps__1__end_time='00:35',
    )
    assert validate(data, SPEC) == []
    heating, deposition = _logbook(data)['steps']
    assert heating['end_time'] == '2026-10-22T23:55:00+02:00'
    assert deposition['start_time'] == '2026-10-23T00:05:00+02:00'
    assert deposition['duration'] == pytest.approx(30 * 60)


def test_step_starting_just_before_the_run_start_stays_on_the_run_date():
    data = form(steps__0__start_time='09:10')
    assert validate(data, SPEC) == []
    assert _logbook(data)['steps'][0]['start_time'] == '2026-10-22T09:10:00+02:00'


def test_end_before_start_is_reported():
    errors = messages(validate(form(steps__1__end_time='10:00'), SPEC))
    assert errors['steps.1.end_time'] == 'The end time is before the start time.'


def test_steps_in_order_give_no_warning():
    assert step_time_warnings(FORM) == []
    # A gap between steps is fine, and so is a step without times.
    assert step_time_warnings(form(steps__1__start_time='11:00')) == []
    assert step_time_warnings(form(steps__0__end_time=None)) == []


def test_step_starting_before_the_previous_ends_is_a_warning():
    data = form(steps__1__start_time='09:50', steps__1__end_time='10:30')
    assert validate(data, SPEC) == []
    warnings = messages(step_time_warnings(data))
    assert warnings == {'steps.1.start_time': 'Starts before the previous step ends.'}


def test_step_times_read_back_in_the_run_time_zone():
    logbook = _logbook()
    # NOMAD may give the times back in UTC.
    logbook['steps'][0]['start_time'] = '2026-10-22T07:20:00+00:00'
    step = archive_to_form(logbook, SPEC)['steps'][0]
    assert step['start_time'] == '09:20'
    assert step['end_time'] == '10:05'


def test_step_times_are_not_prefilled():
    variants = _sections()['steps']['variants']
    for key in ('start_time', 'end_time'):
        field = next(f for f in variants['deposition']['fields'] if f['key'] == key)
        assert field['prefill'] is False


def test_non_logbook_archive_is_rejected():
    with pytest.raises(ValueError):
        archive_to_form({'m_def': 'something.Else'}, SPEC)


def test_sa_logbook_section():
    logbook = _logbook(sa_form())
    archive = EntryArchive.m_from_dict({'data': logbook})
    assert isinstance(archive.data, SAPLDLogbook)
    assert 'particle_reduction_plate' not in logbook


def test_every_gas_is_in_the_gas_block():
    keys = {f['key'] for f in step_fields.gas_fields()}
    assert {f'gas_{gas}' for gas in GASES} <= keys


# App


@pytest.fixture
def client():
    return TestClient(pld_logbook_dashboard_entry_point.load())


def test_app_serves_page_and_spec(client):
    assert 'PLD logbook' in client.get('/').text
    assert client.get('/static/app.js').status_code == HTTP_OK
    assert client.get('/api/spec').json()['systems'] == ['SA-PLD', 'LA-PLD']


def test_page_loads_current_assets(client):
    response = client.get('/')
    assert response.headers['cache-control'] == 'no-cache'
    assert re.search(r'static/app\.js\?v=[0-9a-f]{12}"', response.text)
    assert re.search(r'static/style\.css\?v=[0-9a-f]{12}"', response.text)


def test_page_offers_pdf_export(client):
    """
    The PDF is made in the browser and downloaded: NOMAD shows dashboards in a
    sandboxed frame, where window.print() and window.confirm() are ignored.
    """
    page = client.get('/').text
    assert 'id="btn-pdf"' in page
    # app.js is a module; the report (report.js) imports the PDF writer itself.
    assert re.search(
        r'<script type="module" src="static/app\.js\?v=[0-9a-f]{12}">', page
    )
    script = client.get('/static/report.js').text
    assert "import {makePdf} from './pdf.js';" in script
    assert 'export function makePdf(' in client.get('/static/pdf.js').text
    assert blocked_dialog_calls(script) == []


def test_page_and_server_report_the_same_script_version(client):
    page = client.get('/').text
    version = re.search(r'name="script-version" content="([0-9a-f]{12})"', page)
    assert version
    assert client.get('/api/spec').json()['script_version'] == version.group(1)


def test_app_refuses_incomplete_form(client):
    response = client.post('/api/archive', json={'form': {}}).json()
    assert response['files'] == []
    assert response['errors']


def test_app_builds_files(client):
    response = client.post('/api/archive', json={'form': FORM}).json()
    assert response['errors'] == []
    assert len(response['files']) == FILES_FOR_ONE_NEW_SAMPLE


def test_app_names_drafts(client):
    response = client.post('/api/draft-name', json={'form': FORM}).json()
    assert response == {'errors': [], 'path': draft_path(FORM)}
    response = client.post('/api/draft-name', json={'form': {'run': {}}}).json()
    assert response['path'] is None
    assert response['errors']


def test_app_reads_logbook(client):
    response = client.post(
        '/api/form-from-archive', json={'data': _logbook(), 'mode': 'recipe'}
    )
    assert response.json()['system'] == 'LA-PLD'
    response = client.post('/api/form-from-archive', json={'data': {'m_def': 'x.Y'}})
    assert response.status_code == HTTP_BAD_REQUEST


def test_in_situ_data_recorded_in_the_skipped_hour_is_refused():
    # The lab clock went from 02:00 to 03:00 on 2026-03-29.
    data = form(in_situ__0__rheed_data_recorded='Sun Mar 29 02:30:00.000 2026')
    errors = messages(validate(data, SPEC))
    assert errors['in_situ.0.rheed_data_recorded'] == SKIPPED_TIME
    data = form(in_situ__0__rheed_data_recorded='Sun Mar 29 03:30:00.000 2026')
    assert validate(data, SPEC) == []


@pytest.mark.parametrize(
    ('stored', 'shown'),
    [
        ('2026-09-21T11:59:09.213000+02:00', 'Mon Sep 21 11:59:09.213 2026'),
        ('2026-09-21T09:59:09.213Z', 'Mon Sep 21 11:59:09.213 2026'),
        # NOMAD stores UTC without an offset.
        ('2026-09-21T09:59:09.213000', 'Mon Sep 21 11:59:09.213 2026'),
        ('2026-12-01T10:00:00+00:00', 'Tue Dec 01 11:00:00.000 2026'),
        (datetime(2026, 9, 21, 9, 59, 9, tzinfo=UTC), 'Mon Sep 21 11:59:09.000 2026'),
        (date(2026, 9, 21), 'Mon Sep 21 00:00:00.000 2026'),
        # Not a date: kept, for validation to report.
        ('yesterday', 'yesterday'),
    ],
)
def test_in_situ_data_recorded_read_back(stored, shown):
    field = {'kind': 'timestamp'}
    assert to_form_value(stored, field, None) == shown


def test_in_situ_setting_dropdown_must_offer_the_schema_choices():
    # The dashboard keeps its own order of a dropdown's options; they must
    # still be the choices the schema accepts.
    with pytest.raises(ValueError, match='tracking: the options'):
        in_situ_form._setting_field(
            'rheed', 'camera_settings', 'tracking', 'Tracking', options=['On', 'Off']
        )


def test_in_situ_settings_take_kind_and_unit_from_the_schema():
    fields = {
        f['key']: f
        for _, settings in in_situ_form.technique_settings()['rheed']
        for f in settings
    }
    assert fields['rheed_width']['kind'] == 'integer'
    assert fields['rheed_data_recorded']['kind'] == 'timestamp'
    assert fields['rheed_exposure_time']['unit'] == 'ms'  # its display unit
    assert fields['rheed_delay']['unit'] == 's'
    assert fields['rheed_voltage']['max'] == RHEED_GUN_MAX_VOLTAGE_KV
    assert fields['rheed_location']['kind'] == 'text'
    assert fields['rheed_file_size']['unit'] == 'GB'
    assert fields['rheed_frame_rate']['unit'] == 'Hz'
    mic = {
        f['key']: f
        for _, settings in in_situ_form.technique_settings()['mic']
        for f in settings
    }
    assert mic['mic_wafer_thickness']['unit'] == 'um'
    assert mic['mic_wafer_thickness']['unit_label'] == 'µm'


@pytest.mark.parametrize(
    ('name', 'keys', 'message'),
    [
        ('tracking', {}, 'only a dropdown has options'),
        ('delay', {'options': ['1']}, 'only a dropdown has options'),
    ],
)
def test_in_situ_setting_options_only_for_dropdowns(name, keys, message):
    with pytest.raises(ValueError, match=message):
        in_situ_form._setting_field('rheed', 'camera_settings', name, 'Label', **keys)


def test_in_situ_setting_of_an_unknown_type_has_no_field():
    with pytest.raises(ValueError, match='No setting field for the type bool'):
        in_situ_form._setting_kind('bool')
