"""The process steps of the PLD logbook form (its step variants)."""

from __future__ import annotations

from differ_pld4e_schemas.laser import LASER_MODES
from differ_pld4e_schemas.pld_deposition import (
    CARTESIAN_SCAN,
    LA_PLD,
    LASER_OUTPUT_LIMITATION,
    POLAR_SCAN,
    SA_PLD,
    THICKNESS_IN_NM,
    THICKNESS_IN_PULSES,
    THICKNESS_UNITS,
)
from differ_pld4e_schemas.process_steps import (
    HEATING_MODES,
    LASER_HEATING_PID,
    LASER_HEATING_POWER,
)

from ..common.fields import field, number, sample_mask, select, step_comments
from ..common.steps import gas_fields, heater_output, pressure, temperature, time_fields
from .laser_fields import LASER_LEVELS, laser_fields
from .stage_fields import (
    cartesian_scan_fields,
    heater_scan_fields,
    heater_stage_fields,
    polar_scan_fields,
    target_stage_fields,
)
from .systems import LA, SA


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
    return {SA_PLD: f'SAPLD{name}', LA_PLD: f'LAPLD{name}'}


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
