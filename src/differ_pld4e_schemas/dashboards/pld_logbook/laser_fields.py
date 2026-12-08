"""The laser fields of the PLD logbook form, and how much a step needs them."""

from __future__ import annotations

from differ_pld4e_schemas.laser import LASER_MODES, MAGNIFICATIONS, MASK_SIZES

from ..common.fields import field, number

LASER_LEVELS = ('none', 'optional', 'required')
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
