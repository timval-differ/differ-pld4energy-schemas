"""
The target and heater stage fields of the PLD logbook form: positions and
scans, as in the "Manual movement" and "Define scan pattern" dialogs of the
system software.
"""

from __future__ import annotations

from differ_pld4e_schemas.pld_deposition import (
    CARTESIAN_SCAN,
    LA_PLD,
    NO_SCAN,
    POLAR_SCAN,
    SA_PLD,
)
from differ_pld4e_schemas.stages import (
    HEATER_SIZES,
    SCAN_AREAS,
    SCAN_AXES,
    TARGET_SIZES,
)

from ..common.fields import field, number, select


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
                'map': {SA_PLD: [NO_SCAN, *scans], LA_PLD: scans},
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
