"""
Declarative definition of the PLD logbook form.

The same definition drives the browser form (rendering, live validation and
conditional fields) and the server (validation and conversion to an archive), so
both always agree on what is required. Field keys are described in
`dashboards.common.fields`.

Section keys, besides those of the fields:
    requirement  {'from_steps': aspect}: how much of the section is needed
                 follows the process steps, see `rules.section_requirement`
    count_control  the list offers a "how many" input (samples)

Step variant keys:
    laser        'required' | 'optional' | 'none': whether the step needs the
                 laser (and so the laser details and targets). An optional step
                 gets a "Laser used" toggle in front of its laser fields.
    prefill_from variant whose values a new step of this variant starts with,
                 taken from the last such step (e.g. deposition after
                 pre-ablation)
"""

from __future__ import annotations

# Importing the schema package fixes the package name that qualified section
# names (the m_def written into archive files) are built from.
import differ_pld4e_schemas.schema_packages.schema_package  # noqa: F401
from differ_pld4e_schemas.database import database_upload_id
from differ_pld4e_schemas.in_situ import (
    MIC_DECIMATION_METHODS,
    MIC_DERIVATION_METHODS,
    MIC_FILTER_METHODS,
    MIC_FILTERS,
    MIC_WAFER_MATERIALS,
    RHEED_COMPRESSIONS,
    RHEED_GUN_MAX_FILAMENT_CURRENT_A,
    RHEED_GUN_MAX_VOLTAGE_KV,
    RHEED_IMAGE_MODES,
    RHEED_IMAGE_TYPES,
    RHEED_TRACKING,
    InSituTechniquesEntry,
)
from differ_pld4e_schemas.laser import (
    LASER_CALIBRATION_INSTRUCTIONS,
    LASER_MODES,
    MAGNIFICATIONS,
    MASK_SIZES,
)
from differ_pld4e_schemas.pld_deposition import (
    CARRIERS,
    CARTESIAN_SCAN,
    LASER_OUTPUT_LIMITATION,
    NO_SCAN,
    POLAR_SCAN,
    TARGET_NUMBERS,
    THICKNESS_IN_NM,
    THICKNESS_IN_PULSES,
    THICKNESS_UNITS,
    LAPLDLogbook,
    SAPLDLogbook,
)
from differ_pld4e_schemas.process_steps import (
    HEATING_MODES,
    LASER_HEATING_PID,
    LASER_HEATING_POWER,
)
from differ_pld4e_schemas.sample import Sample, SubstrateType
from differ_pld4e_schemas.stages import (
    HEATER_SIZES,
    SCAN_AREAS,
    SCAN_AXES,
    TARGET_SIZES,
)
from differ_pld4e_schemas.target import PLDTarget
from differ_pld4e_schemas.time_zone import lab_time_zone_name

from ..common.fields import comments, field, number, sample_mask, step_comments
from ..common.samples import sample_section
from ..common.steps import (
    gas_fields,
    heater_output,
    pressure,
    temperature,
    time_fields,
)
from ..common.values import TIMESTAMP_EXAMPLE
from .rules import FILM_STEPS, MASK_SYSTEMS

DRAFT_DIR = 'pld_drafts'
SYSTEMS = ('SA-PLD', 'LA-PLD')
LOGBOOK_SECTIONS = {'SA-PLD': SAPLDLogbook, 'LA-PLD': LAPLDLogbook}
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


IN_SITU_TECHNIQUES = {
    'rheed': (
        'RHEED (KSA 400)',
        [
            ('pattern_native_files', 'Pattern captures, native (.img)', '.img'),
            ('pattern_export_files', 'Pattern captures, exported (.png)', '.png'),
            ('roi_intensity_native_files', 'ROI intensity maps, native (.kdt)', '.kdt'),
            (
                'roi_intensity_export_files',
                'ROI intensity maps, exported (.txt)',
                '.txt',
            ),
        ],
    ),
    'mic': (
        'MIC (EZ-Curve)',
        [
            ('native_files', 'Native files (.ezc)', '.ezc'),
            ('export_files', 'Exported files (.csv)', '.csv'),
        ],
    ),
    'se': (
        'SE (CompleteEASE)',
        [
            ('native_files', 'Native files (.SE, .iSE)', '.SE,.iSE'),
            ('export_files', 'Exported data (.dat)', '.dat'),
        ],
    ),
    'la_eds': ('LA-EDS (RSX1000)', [('sp0_files', 'Spectra (.sp0)', '.sp0')]),
    'oes': ('OES', [('files', 'Data files', '')]),
    'shg': ('SHG', [('files', 'Data files', '')]),
}


def _mic_plot(title, column, unit):
    return {
        'title': title,
        'y_title': f'{title} ({unit})',
        'columns': [f'Sagittal {column}', f'Tangential {column}'],
        'names': ['Sagittal', 'Tangential'],
    }


# Exported data files the page plots when they are added, and puts in the PDF
# report. A text export (`format` 'columns') has its columns separated by
# `delimiter` (None: white space), the first being the x axis; an Iridium .sp0
# spectrum (`format` 'sp0') is read as energy and counts, as in in_situ.LAEDS;
# a CompleteEASE export (`format` 'woollam') as the wavelength and a Psi and a
# Delta column per angle of incidence, as in in_situ.SE.
# `x_title` and `x_unit` describe the x axis. A plot shows the `columns` named
# in the file's header, or all others if None, or those whose name starts with
# `prefix` (named after the rest of their name, e.g. the angle).
_TIME_AXIS = {'x_title': 'Time (s)', 'x_unit': 's'}
FILE_CHARTS = {
    'rheed_roi_intensity_export_files': {
        'format': 'columns',
        **_TIME_AXIS,
        'delimiter': None,
        'plots': [
            {
                'title': 'ROI intensity',
                'y_title': 'Intensity (a.u.)',
                'columns': None,
                'name': 'ROI {n}',
            }
        ],
    },
    'mic_export_files': {
        'format': 'columns',
        **_TIME_AXIS,
        'delimiter': ';',
        'plots': [
            _mic_plot('Stress x thickness', 'Stress x Thickness', 'GPa·nm'),
            _mic_plot('Curvature', 'Curvature', '1/km'),
        ],
    },
    'se_export_files': {
        'format': 'woollam',
        'x_title': 'Wavelength (nm)',
        'x_unit': 'nm',
        'plots': [
            {'title': 'SE Psi', 'y_title': 'Psi (°)', 'prefix': 'Psi', 'name': 'Psi'},
            {
                'title': 'SE Delta',
                'y_title': 'Delta (°)',
                'prefix': 'Delta',
                'name': 'Delta',
            },
        ],
    },
    'la_eds_sp0_files': {
        'format': 'sp0',
        'x_title': 'Energy (keV)',
        'x_unit': 'keV',
        'plots': [
            {
                'title': 'LA-EDS spectrum',
                'y_title': 'Intensity (counts)',
                'columns': None,
                'name': 'Counts',
            }
        ],
    },
}


def _settings(technique, section, settings):
    """
    Settings fields of a technique, stored in its `section` sub-section: each
    (name, label, kind, options or unit[, dict of other field keys]).
    """
    fields = []
    for name, label, kind, choices_or_unit, *rest in settings:
        other_keys = rest[0] if rest else {}
        kwargs = {'archive': f'{technique}.{section}.{name}', **other_keys}
        if kind == 'select':
            kwargs['options'] = list(choices_or_unit)
        elif kind == 'number':
            kwargs['unit'] = choices_or_unit
        fields.append(field(f'{technique}_{name}', label, kind, **kwargs))
    return fields


# The settings of a technique, entered by hand: (group, fields) per heading
# they are shown under, after the technique's data files and comments.
TECHNIQUE_SETTINGS = {
    'rheed': [
        (
            'RHEED camera: general',
            _settings(
                'rheed',
                'camera_settings',
                [('image_type', 'Image type', 'select', RHEED_IMAGE_TYPES)],
            ),
        ),
        (
            'RHEED camera: acquisition settings',
            _settings(
                'rheed',
                'camera_settings',
                [
                    ('exposure_time', 'Exposure time', 'number', 'ms'),
                    ('frames_averaged', 'Average (frames)', 'integer', None),
                    (
                        'background_subtraction',
                        'Background subtraction',
                        'number',
                        None,
                    ),
                    ('tracking', 'Tracking', 'select', RHEED_TRACKING),
                    ('delay', 'Delay', 'number', 's'),
                ],
            ),
        ),
        (
            'RHEED camera: image properties',
            _settings(
                'rheed',
                'camera_settings',
                [
                    ('width', 'Width (pixels)', 'integer', None),
                    ('height', 'Height (pixels)', 'integer', None),
                    ('mode', 'Mode', 'select', RHEED_IMAGE_MODES),
                    ('bit_depth', 'Bit depth', 'integer', None),
                    ('compression', 'Compression', 'select', RHEED_COMPRESSIONS),
                ],
            ),
        ),
        (
            'RHEED camera: time',
            _settings(
                'rheed',
                'camera_settings',
                [
                    (
                        'data_recorded',
                        'Data recorded',
                        'timestamp',
                        None,
                        {
                            'placeholder': TIMESTAMP_EXAMPLE,
                            'help': 'As KSA 400 shows it, on the lab clock.',
                        },
                    ),
                    ('elapsed_time', 'Elapsed time', 'number', 's'),
                ],
            ),
        ),
        (
            'RHEED gun',
            _settings(
                'rheed',
                'gun_settings',
                [
                    (
                        'voltage',
                        'Voltage',
                        'number',
                        'kV',
                        {'min': 0, 'max': RHEED_GUN_MAX_VOLTAGE_KV},
                    ),
                    (
                        'filament_current',
                        'Filament current',
                        'number',
                        'A',
                        {'min': 0, 'max': RHEED_GUN_MAX_FILAMENT_CURRENT_A},
                    ),
                ],
            ),
        ),
    ],
    'mic': [
        (
            'MIC: wafer parameters',
            _settings(
                'mic',
                'settings',
                [
                    (
                        'wafer_thickness',
                        'Thickness',
                        'number',
                        'um',
                        {'unit_label': 'µm'},
                    ),
                    ('wafer_diameter', 'Diameter', 'number', 'mm'),
                    ('wafer_material', 'Wafer material', 'select', MIC_WAFER_MATERIALS),
                    ('biaxial_modulus', 'Biaxial modulus', 'number', 'GPa'),
                    (
                        'initial_bow',
                        'Initial bow',
                        'number',
                        'um',
                        {'unit_label': 'µm'},
                    ),
                ],
            ),
        ),
        (
            'MIC: derivation parameters',
            _settings(
                'mic',
                'settings',
                [
                    ('process_noise_variance', 'Proc. n. variance', 'integer', None),
                    ('derivation_method', 'Method', 'select', MIC_DERIVATION_METHODS),
                    (
                        'polynomial_order',
                        'Polynomial order',
                        'integer',
                        None,
                        {'min': 1},
                    ),
                    ('window_length', 'Window length', 'integer', None),
                ],
            ),
        ),
        (
            'MIC: measurement filtering',
            _settings(
                'mic',
                'settings',
                [
                    ('filter_points', 'Number of points', 'integer', None),
                    ('filter_method', 'Method', 'select', MIC_FILTER_METHODS),
                    ('filter', 'Filter', 'select', MIC_FILTERS),
                ],
            ),
        ),
        (
            'MIC: decimation',
            _settings(
                'mic',
                'settings',
                [
                    ('decimation_points', 'Number of points', 'integer', None),
                    ('decimation_method', 'Method', 'select', MIC_DECIMATION_METHODS),
                ],
            ),
        ),
    ],
}


def in_situ_fields():
    """
    The fields of one in-situ measurement: the sample and the process steps it
    was taken during, then the techniques used. Data files are optional: they
    are often collected from other computers after the run, and a technique
    without files is marked as awaiting data. A file field takes several files
    of its format, e.g. a series of RHEED images.
    """
    group = 'Sample and process steps'
    fields = [
        field('sample', 'Sample', 'sample_choice', archive=None, group=group),
        field(
            'steps',
            'Process steps',
            'step_choice',
            archive=None,
            help='The steps the measurement was taken during.',
            group=group,
        ),
    ]
    for technique, (label, files) in IN_SITU_TECHNIQUES.items():
        on = {'key': technique, 'equals': True}
        fields.append(
            field(technique, f'{label} used', 'bool', archive=None, group=label)
        )
        for name, file_label, accept in files:
            fields.append(
                field(
                    f'{technique}_{name}',
                    file_label,
                    'files',
                    accept=accept,
                    archive=f'{technique}.{name}',
                    visible_if=on,
                    group=label,
                    technique=technique,
                    chart=FILE_CHARTS.get(f'{technique}_{name}'),
                )
            )
        if technique == 'la_eds':
            fields += [
                number(
                    'la_eds_energy_offset',
                    'Energy offset E0',
                    'eV',
                    required=False,
                    archive='la_eds.energy_offset',
                    visible_if=on,
                    group=label,
                ),
                number(
                    'la_eds_energy_per_channel',
                    'Energy per channel',
                    'eV',
                    required=False,
                    archive='la_eds.energy_per_channel',
                    visible_if=on,
                    group=label,
                ),
            ]
        fields.append(
            field(
                f'{technique}_comments',
                'Comments',
                'textarea',
                archive=f'{technique}.comments',
                visible_if=on,
                group=label,
            )
        )
        for group, settings in TECHNIQUE_SETTINGS.get(technique, ()):
            fields += [
                dict(setting, visible_if=on, group=group) for setting in settings
            ]
    return fields


def client_settings() -> dict:
    """Texts and settings of the page (see `client()` in `static/state.js`)."""
    return {
        'title': 'PLD logbook',
        'intro': (
            'Log an SA-PLD or LA-PLD run step by step, starting from its samples. '
            'Only the fields that apply are shown, and a logbook is saved once it '
            'is complete.'
        ),
        'draft_key': 'pld-logbook-draft-v2',
        'draft_dir': DRAFT_DIR,
        'file_dir': 'pld_files',
        'upload_name': 'PLD logbooks',
        'film_steps': list(FILM_STEPS),
        'mask_systems': list(MASK_SYSTEMS),
        'system_notes': {
            'SA-PLD': 'In the SA-PLD a deposition covers the samples ticked under '
            'Samples covered: untick those shielded by a sample mask.',
        },
        'requirement_note': (
            'Not needed for these process steps: it is only logged when a step '
            'needs it (e.g. a pre-ablation or deposition step). What you enter here '
            'is not saved.'
        ),
        # No `target_entry`: maintainers add PLD targets in the database
        # upload in NOMAD, with all their details (shape, engraving, ...).
    }


def form_spec() -> dict:
    """The complete form definition, as sent to the browser."""
    return {
        'client': client_settings(),
        'systems': list(SYSTEMS),
        'logbook_sections': {
            system: section.m_def.qualified_name()
            for system, section in LOGBOOK_SECTIONS.items()
        },
        # Targets and substrates are chosen from this upload only.
        'database_upload_id': database_upload_id(),
        # The lab's clock, on which run and step times are entered.
        'lab_time_zone': lab_time_zone_name(),
        'reference_sections': {
            'target': PLDTarget.m_def.qualified_name(),
            'sample': Sample.m_def.qualified_name(),
            'substrate': SubstrateType.m_def.qualified_name(),
            'in_situ': InSituTechniquesEntry.m_def.qualified_name(),
        },
        'sections': [
            {
                'key': 'run',
                'title': 'Run',
                'kind': 'object',
                'intro': (
                    'Who does the run, in which system and when. The system, date '
                    'and time make up the sample IDs.'
                ),
                'fields': [
                    field('operator_name', 'Name'),
                    field('operator_email', 'Email'),
                    field(
                        'system',
                        'PVD system',
                        'select',
                        options=list(SYSTEMS),
                        archive=None,
                    ),
                    field('date', 'Date', 'date', archive=None),
                    field('time', 'Start time', 'time', archive=None),
                    field(
                        'name',
                        'Run name',
                        placeholder='optional, e.g. SrTiO3 on Si',
                        required=False,
                    ),
                ],
            },
            sample_section(),
            {
                'key': 'chamber',
                'title': 'System details',
                'kind': 'object',
                'fields': [
                    field(
                        'substrate_carrier',
                        'Substrate carrier',
                        'select',
                        options_by={
                            'key': '/run/system',
                            'map': {k: list(v) for k, v in CARRIERS.items()},
                            'empty_text': 'Choose the PVD system first',
                        },
                    ),
                    number('base_pressure', 'Base pressure main chamber', 'mbar'),
                    field(
                        'particle_reduction_plate',
                        'Particle reduction plate',
                        'select',
                        options=['in use', 'not in use'],
                        visible_if=LA,
                    ),
                    comments(),
                ],
            },
            {
                'key': 'targets',
                'title': 'Targets',
                'kind': 'list',
                'item_label': 'Target',
                'min_items': 1,
                'requirement': LASER_STEPS,
                'intro': (
                    'Select the targets that are in the system and enter their '
                    'target number for this run. Is a target missing? Targets '
                    'are added to the target database by a maintainer.'
                ),
                'unique': ['target', 'target_number'],
                'fields': [
                    field(
                        'target',
                        'Target',
                        'reference',
                        reference='target',
                        # The material names the films of the samples.
                        ref_copy={'material': 'material'},
                        database=True,
                        archive=None,
                    ),
                    field(
                        'target_number',
                        'Target number',
                        'select',
                        options=[str(number) for number in TARGET_NUMBERS],
                    ),
                ],
            },
            {
                'key': 'laser',
                'title': 'Laser details',
                'kind': 'object',
                'intro': LASER_CALIBRATION_INSTRUCTIONS,
                'requirement': LASER_STEPS,
                'fields': [
                    number(
                        'energy_before_chamber', 'Laser energy before chamber', 'mJ'
                    ),
                    number('energy_after_chamber', 'Laser energy after chamber', 'mJ'),
                    number(
                        'transmission_window_2',
                        'Transmission 2nd window',
                        unit_label='%',
                        default=92,
                        min=0,
                        max=100,
                    ),
                    field(
                        'transmission_window_1_manual',
                        'Enter the 1st window transmission manually',
                        'bool',
                    ),
                    field(
                        'transmission_window_1_calculated',
                        'Transmission 1st window = E_after / (E_before × T2)',
                        'computed',
                        compute='transmission_window_1',
                        unit_label='%',
                        archive=None,
                        visible_if={
                            'key': 'transmission_window_1_manual',
                            'equals': False,
                        },
                    ),
                    number(
                        'transmission_window_1',
                        'Transmission 1st window',
                        unit_label='%',
                        min=0,
                        max=100,
                        visible_if={
                            'key': 'transmission_window_1_manual',
                            'equals': True,
                        },
                    ),
                    comments(archive='comments'),
                ],
            },
            {
                'key': 'steps',
                'title': 'Process steps',
                'kind': 'variant_list',
                'item_label': 'Step',
                'intro': (
                    'Add the steps in the order they were done. Steps can be added '
                    'more than once, e.g. for multilayers. A run without deposition, '
                    'e.g. annealing or only characterisation, needs no laser details '
                    'or targets.'
                ),
                'variants': step_variants(),
            },
            {
                'key': 'in_situ',
                'title': 'In-situ techniques',
                'kind': 'list',
                'item_label': 'Measurement',
                'min_items': 0,
                'intro': (
                    'Add a measurement, choose the sample and the process steps '
                    'it was taken during, then tick the techniques you used. Their '
                    'data files can be added now or later, e.g. once they are '
                    'collected from the other computers: open the saved logbook '
                    'and add them.'
                ),
                'fields': in_situ_fields(),
            },
            {
                'key': 'logfiles',
                'title': 'System logfiles',
                'kind': 'object',
                'intro': (
                    'The logfiles of the run, exported as .txt from the TSST '
                    'software. Optional, and can be added later.'
                ),
                'fields': [
                    field(
                        'system_logfiles',
                        'TSST logfiles (.txt)',
                        'files',
                        accept='.txt',
                    ),
                ],
            },
        ],
    }
