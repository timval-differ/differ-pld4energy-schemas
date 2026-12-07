"""
The process steps of the PLD logbook form: the step variants of each system
and their fields (laser, stages, scans, temperature control, film thickness).
Part of the form definition, see `spec`.
"""

from __future__ import annotations

from differ_pld4e_schemas.laser import (
    LASER_MODES,
    MAGNIFICATIONS,
    MASK_SIZES,
)
from differ_pld4e_schemas.pld_deposition import (
    CARTESIAN_SCAN,
    LASER_OUTPUT_LIMITATION,
    NO_SCAN,
    POLAR_SCAN,
    THICKNESS_IN_NM,
    THICKNESS_IN_PULSES,
    THICKNESS_UNITS,
)
from differ_pld4e_schemas.process_steps import (
    HEATING_MODES,
    LASER_HEATING_PID,
    LASER_HEATING_POWER,
)
from differ_pld4e_schemas.stages import (
    HEATER_SIZES,
    SCAN_AREAS,
    SCAN_AXES,
    TARGET_SIZES,
)

from ..common.fields import field, number, sample_mask, step_comments
from ..common.steps import (
    gas_fields,
    heater_output,
    pressure,
    temperature,
    time_fields,
)

LASER_LEVELS = ('none', 'optional', 'required')

SA = {'key': '/run/system', 'equals': 'SA-PLD'}
LA = {'key': '/run/system', 'equals': 'LA-PLD'}
LASER_STEPS = {'from_steps': 'laser'}


def laser_fields():
    group = 'Laser'
    return [
        field(
            'laser_mode',
            'Laser mode',
            'select',
            options=list(LASER_MODES),
            archive='laser.laser_mode',
            group=group,
        ),
        number(
            'laser_voltage',
            'Laser voltage',
            'kV',
            archive='laser.laser_voltage',
            group=group,
        ),
        field(
            'magnification',
            'Magnification',
            'select',
            options=list(MAGNIFICATIONS),
            archive='laser.magnification',
            group=group,
        ),
        field(
            'mask_size',
            'Mask size',
            'select',
            options=list(MASK_SIZES),
            archive='laser.mask_size',
            group=group,
        ),
        number(
            'spot_size',
            'Spot size',
            'mm^2',
            unit_label='mm²',
            archive='laser.spot_size',
            group=group,
        ),
        number(
            'laser_fluence',
            'Laser fluence',
            'J/cm^2',
            unit_label='J/cm²',
            archive='laser.laser_fluence',
            group=group,
        ),
        number(
            'laser_energy',
            'Laser energy',
            'mJ',
            archive='laser.laser_energy',
            group=group,
        ),
        number(
            'attenuator_position',
            'Attenuator position',
            unit_label='%',
            archive='laser.attenuator_position',
            group=group,
        ),
        number(
            'laser_frequency',
            'Laser frequency',
            'Hz',
            archive='laser.laser_frequency',
            group=group,
        ),
        field(
            'number_of_laser_pulses',
            'Number of laser pulses',
            'integer',
            min=1,
            archive='laser.number_of_laser_pulses',
            group=group,
        ),
    ]


def select(key, label, options, default=None, **kwargs):
    return field(
        key,
        label,
        'select',
        options=list(options),
        default=default or options[0],
        **kwargs,
    )


# Position and scan fields follow the "Manual movement" and "Define scan
# pattern" dialogs of the system software.


def target_stage_fields():
    group = 'Target stage'

    def stage(key, label, unit, **kwargs):
        return number(
            key, label, unit, archive=f'target_stage.{key}', group=group, **kwargs
        )

    return [
        stage('start_x_position', 'Target x', 'mm'),
        stage('start_y_position', 'Target y', 'mm'),
        stage('start_z_position', 'Target z', 'mm'),
        stage('target_select', 'Target select', 'degree', unit_label='deg.'),
        select(
            'target_scan_axis',
            'Scan axis',
            SCAN_AXES,
            archive='target_stage.scan_axis',
            group=group,
        ),
        select(
            'target_area',
            'Area',
            SCAN_AREAS,
            default='Square filled',
            archive='target_stage.area',
            group=group,
        ),
        *[
            stage(key, label, unit)
            for key, label, unit in (
                ('scan_width_x', 'Width X', 'mm'),
                ('scan_width_y', 'Height Y', 'mm'),
                ('spot_width', 'Spot width', 'mm'),
                ('spot_height', 'Spot height', 'mm'),
                ('x_offset', 'Offset X', 'mm'),
                ('y_offset', 'Offset Y', 'mm'),
                ('scan_speed_x', 'Scan speed X', 'mm/s'),
                ('scan_speed_y', 'Scan speed Y', 'mm/s'),
            )
        ],
        select(
            'target_size',
            'Target size',
            TARGET_SIZES,
            archive='target_stage.target_size',
            group=group,
        ),
    ]


def heater_stage_fields():
    group = 'Heater stage position'
    return [
        number(
            key,
            f'Heater {key}',
            unit,
            unit_label=label,
            archive=f'heater_stage_position.{key}',
            group=group,
        )
        for key, unit, label in (
            ('x', 'mm', None),
            ('y', 'mm', None),
            ('z', 'mm', None),
            ('tilt', 'degree', 'deg.'),
            ('spin', 'degree', 'deg.'),
        )
    ]


def heater_scan_fields():
    """The SA-PLD may deposit without a heater scan (scan type None)."""
    group = 'Heater stage scan'
    scans = [POLAR_SCAN, CARTESIAN_SCAN]
    return [
        field(
            'heater_scan_type',
            'Scan type',
            'select',
            options_by={
                'key': '/run/system',
                'map': {'SA-PLD': [NO_SCAN, *scans], 'LA-PLD': scans},
                'empty_text': 'Choose the PVD system first',
            },
            default=POLAR_SCAN,
            group=group,
        ),
        select(
            'heater_scan_axis',
            'Scan axis',
            SCAN_AXES,
            visible_if={'key': 'heater_scan_type', 'in': scans},
            group=group,
        ),
        select('heater_size', 'Heater size', HEATER_SIZES, group=group),
    ]


def cartesian_scan_fields(visible_if):
    group = 'Cartesian scan'
    return [
        select(
            'cartesian_area',
            'Area',
            SCAN_AREAS,
            archive='cartesian_scan.area',
            visible_if=visible_if,
            group=group,
        ),
        *[
            number(
                f'cartesian_{key}',
                label,
                unit,
                archive=f'cartesian_scan.{key}',
                visible_if=visible_if,
                group=group,
            )
            for key, label, unit in (
                ('width_x', 'Width X', 'mm'),
                ('height_z', 'Height Z', 'mm'),
                ('spot_width', 'Spot width', 'mm'),
                ('spot_height', 'Spot height', 'mm'),
                ('x_offset', 'Offset X', 'mm'),
                ('z_offset', 'Offset Z', 'mm'),
                ('scan_speed_x', 'Scan speed X', 'mm/s'),
                ('scan_speed_z', 'Scan speed Z', 'mm/s'),
            )
        ],
    ]


def polar_scan_fields(visible_if):
    group = 'Polar scan'
    return [
        *[
            number(
                key,
                label,
                unit,
                archive=f'polar_scan.{key}',
                visible_if=visible_if,
                group=group,
            )
            for key, label, unit in (
                ('radius_start', 'Radius start', 'mm'),
                ('radius_stop', 'Radius stop', 'mm'),
                ('pulse_spacing', 'Pulse spacing', 'mm'),
                ('max_laser_frequency', 'Max laser frequency', 'Hz'),
            )
        ],
        field(
            'number_of_scans',
            'Number of scans',
            'integer',
            min=1,
            archive='polar_scan.number_of_scans',
            visible_if=visible_if,
            group=group,
        ),
    ]


def variant(label, sections, fields, laser='none', laser_keys=(), **kwargs):
    """
    A step variant. For an optional laser, the fields named in
    `laser_keys` only show (and are only required) once "Laser used" is
    ticked.
    """
    if laser not in LASER_LEVELS:
        raise ValueError(f'Unknown laser level {laser}')
    if laser == 'optional':
        used = {'key': 'laser_used', 'equals': True}
        fields = [
            field('laser_used', 'Laser used', 'bool', archive=None),
            *[
                dict(
                    f,
                    visible_if={'all': [used, f['visible_if']]}
                    if f.get('visible_if')
                    else used,
                )
                if f['key'] in laser_keys
                else f
                for f in fields
            ],
        ]
    return {
        'label': label,
        'sections': sections,
        'fields': [*time_fields(), *fields],
        'laser': laser,
        **kwargs,
    }


def _sections(name):
    return {'SA-PLD': f'SAPLD{name}', 'LA-PLD': f'LAPLD{name}'}


RAMP_SWITCH = 'switch'


def temperature_control_fields(setpoint, setpoint_label, ramp=False, output=False):
    """
    The "Temperature control" panel of the system software. The SA-PLD heats
    with a laser, in PID mode (°C) or power mode (%); the LA-PLD has a main
    heater power supply and always works in °C. `ramp` adds the ramp rate,
    behind a "Ramp on" switch if it is `RAMP_SWITCH`; `output` the heater
    output once the setpoint is reached.
    """
    group = 'Temperature control'
    pid = {'all': [SA, {'key': 'heating_mode', 'equals': LASER_HEATING_PID}]}
    power = {'all': [SA, {'key': 'heating_mode', 'equals': LASER_HEATING_POWER}]}
    in_degc = {'any': [LA, pid]}
    if ramp == RAMP_SWITCH:
        ramp_on = {'key': 'ramp_on', 'equals': True}
        in_degc_ramp = {'all': [ramp_on, in_degc]}
        power_ramp = {'all': [ramp_on, power]}
    else:
        in_degc_ramp, power_ramp = in_degc, power
    percent = {'unit_label': '%', 'min': 0, 'max': 100, 'group': group}
    fields = [
        # No default: the operator chooses it.
        field(
            'heating_mode',
            'Heating mode',
            'select',
            options=list(HEATING_MODES),
            visible_if=SA,
            group=group,
        ),
        temperature(setpoint, setpoint_label, visible_if=in_degc, group=group),
        number(
            'power_setpoint',
            'Power setpoint',
            visible_if=power,
            **percent,
        ),
    ]
    if ramp == RAMP_SWITCH:
        fields.append(field('ramp_on', 'Ramp on', 'bool', group=group))
    if ramp:
        fields += [
            number(
                'ramp_rate',
                'Ramp rate',
                'K/minute',
                unit_label='°C/min',
                visible_if=in_degc_ramp,
                group=group,
            ),
            number(
                'power_ramp_rate',
                'Ramp rate',
                unit_label='%/min',
                visible_if=power_ramp,
                group=group,
            ),
        ]
    fields += [
        field('fix_output', 'Fix output', 'bool', group=group),
        field('drift_compensation', 'Drift compensation', 'bool', group=group),
    ]
    if output:
        fields.append(dict(heater_output(), visible_if=pid, group=group))
    fields.append(
        number(
            'laser_output_limitation',
            'Laser output limitation',
            default=f'{LASER_OUTPUT_LIMITATION:g}',
            visible_if=SA,
            help='Set with the knob on the laser output limitation unit.',
            **percent,
        )
    )
    fields += [
        number(key, label, unit, visible_if=LA, group='Main heater power supply')
        for key, label, unit in (
            ('supply_voltage', 'Voltage', 'V'),
            ('supply_current', 'Current', 'A'),
            ('actual_voltage', 'Actual voltage', 'V'),
            ('actual_current', 'Actual current', 'A'),
        )
    ]
    return fields


def ramp_step(pressure_label, ramp=True, output=False):
    """A heating or cool-down step."""
    return [
        *gas_fields(),
        *temperature_control_fields(
            'temperature_setpoint', 'Temperature setpoint', ramp=ramp, output=output
        ),
        pressure(pressure_label),
        step_comments(),
    ]


def film_thickness_fields():
    group = 'Film thickness'
    help_text = (
        'The film grown in this step; together with the target it makes up the '
        'sample name.'
    )
    return [
        select(
            'film_thickness_unit',
            'Thickness given in',
            THICKNESS_UNITS,
            default=THICKNESS_IN_NM,
            group=group,
        ),
        number(
            'film_thickness',
            'Film thickness',
            'nm',
            help=help_text,
            visible_if={'key': 'film_thickness_unit', 'equals': THICKNESS_IN_NM},
            group=group,
        ),
        field(
            'film_thickness_pulses',
            'Film thickness',
            'integer',
            unit_label='pulses',
            min=1,
            help=help_text,
            visible_if={'key': 'film_thickness_unit', 'equals': THICKNESS_IN_PULSES},
            group=group,
        ),
    ]


def step_variants():
    target = field('target', 'Target', 'target_choice')
    pre_ablation = [
        field(
            'laser_mode',
            'Laser mode',
            'select',
            options=list(LASER_MODES),
            archive='laser.laser_mode',
        ),
        number('laser_voltage', 'Laser voltage', 'kV', archive='laser.laser_voltage'),
        target,
        *target_stage_fields(),
        temperature('substrate_temperature', 'Substrate temperature'),
        pressure('Pre-ablation pressure'),
        *gas_fields(),
        *[f for f in laser_fields() if f['key'] not in ('laser_mode', 'laser_voltage')],
        step_comments(),
    ]
    polar = {'key': 'heater_scan_type', 'equals': POLAR_SCAN}
    cartesian = {'key': 'heater_scan_type', 'equals': CARTESIAN_SCAN}
    deposition = [
        field(
            'sample',
            'Sample',
            'sample_choice',
            archive=None,
            visible_if=LA,
        ),
        sample_mask(visible_if=SA),
        target,
        *film_thickness_fields(),
        *temperature_control_fields('substrate_temperature', 'Substrate temperature'),
        *heater_stage_fields(),
        *heater_scan_fields(),
        *polar_scan_fields(polar),
        *cartesian_scan_fields(cartesian),
        *target_stage_fields(),
        pressure('Deposition pressure'),
        *gas_fields(),
        *laser_fields(),
        step_comments(),
    ]

    annealing = [
        *gas_fields(),
        *temperature_control_fields(
            'temperature_setpoint', 'Temperature setpoint', ramp=True, output=True
        ),
        number('dwell_time', 'Dwell time', 'minute', unit_label='min'),
        pressure('Annealing pressure'),
        step_comments(),
    ]

    return {
        'pre_ablation': variant(
            'Pre-ablation step',
            _sections('PreAblationStep'),
            pre_ablation,
            laser='required',
        ),
        'heating': variant(
            'Heating step',
            _sections('HeatingStep'),
            ramp_step('Heating pressure', ramp=RAMP_SWITCH, output=True),
        ),
        'annealing': variant('Annealing step', _sections('AnnealingStep'), annealing),
        'deposition': variant(
            'Pulsed laser deposition step',
            _sections('DepositionStep'),
            deposition,
            laser='required',
            prefill_from='pre_ablation',
        ),
        'cool_down': variant(
            'Cool-down step',
            _sections('CoolDownStep'),
            ramp_step('Cool-down pressure'),
        ),
    }
