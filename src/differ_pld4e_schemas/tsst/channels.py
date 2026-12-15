"""
The channels of a TSST log, grouped by part of the system. Each channel is a
quantity named by `column_key` of its header, stored in SI units. What the
reader needs to know of a channel is kept on its quantity, so that it is
written once: the unit TSST logs it in (`tsst_unit`) and how a block of samples
is averaged into one point (`reducer`).
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from nomad.datamodel.data import ArchiveSection
from nomad.metainfo import Quantity, Section

# Sections join the package of their module, shared by the plugin.
from differ_pld4e_schemas import m_package  # noqa: F401
from differ_pld4e_schemas.in_situ.common import block_max, block_mean

if TYPE_CHECKING:
    from collections.abc import Callable

    import numpy as np

_TSST_ANNOTATION = 'tsst'
# How a block of samples becomes one point: the mean, or for states (0/1) and
# counters the largest value, which a mean would turn into fractions (a valve
# open for one sample of a block still shows as open).
_REDUCERS: dict[str, Callable[[np.ndarray, int], np.ndarray]] = {
    'mean': block_mean,
    'max': block_max,
}


def _channel(
    unit: str | None = None, logged_in: str | None = None, reduce: str = 'mean'
) -> Quantity:
    """
    A channel stored in `unit`, logged by TSST in `logged_in` (default: `unit`)
    and averaged with the reducer named `reduce`.
    """
    return Quantity(
        type=float,
        shape=['*'],
        unit=unit,
        a_tsst={'unit': logged_in or unit, 'reduce': reduce},
    )


def _tsst(quantity: Quantity) -> dict:
    return quantity.m_annotations.get(_TSST_ANNOTATION, {})


def tsst_unit(quantity: Quantity) -> str | None:
    """The unit TSST logs a channel in; None for a number without a unit."""
    return _tsst(quantity).get('unit')


def reducer_name(quantity: Quantity) -> str:
    """The name of the reducer of a channel: 'mean' or 'max'."""
    return _tsst(quantity).get('reduce', 'mean')


def reducer(quantity: Quantity) -> Callable[[np.ndarray, int], np.ndarray]:
    """How a block of samples of a channel is averaged into one point."""
    return _REDUCERS[reducer_name(quantity)]


def _temperature():
    return _channel('K', 'degC')


def _pressure():
    return _channel('Pa', 'mbar')


def _gas_flow():
    # Standard cubic centimetres per minute (sccm).
    return _channel('m**3/s', 'cm**3/minute')


def _position():
    return _channel('m', 'mm')


def _angle():
    return _channel('degree')


def _state():
    """A state (0/1), a mode or a counter."""
    return _channel(reduce='max')


class ChannelGroup(ArchiveSection):
    """The channels of one part of the system."""

    m_def = Section()


class Heater(ChannelGroup):
    m_def = Section(label='Heater')
    temp_output_power = _channel('percent')
    temp_main_setpoint = _temperature()
    temp_main_reading = _temperature()
    pyro_control = _temperature()
    pyro_control_emissivity = _channel()


class Manipulator(ChannelGroup):
    """The positions of the manipulator axes, as TSST names them (H*, T*), and the
    shutter."""

    m_def = Section(label='Manipulator')
    hx = _position()
    hy = _position()
    hz = _position()
    ht = _angle()
    hs = _angle()
    tx = _position()
    ty = _position()
    tz = _position()
    ts = _angle()
    shutter = _angle()


class Pressures(ChannelGroup):
    m_def = Section(label='Pressures')
    pressure_main = _pressure()
    pressure_main_setpoint = _pressure()
    pressure_process = _pressure()
    pressure_loadlock_main = _pressure()
    pressure_rheed = _pressure()
    pressure_foreline = _pressure()
    pressure_loadlock_foreline = _pressure()


class GasFlows(ChannelGroup):
    m_def = Section(label='Gas flows')
    mfc_n2_setpoint = _gas_flow()
    mfc_n2_reading = _gas_flow()
    mfc_ar_setpoint = _gas_flow()
    mfc_ar_reading = _gas_flow()
    mfc_o2_setpoint = _gas_flow()
    mfc_o2_reading = _gas_flow()


class Pumps(ChannelGroup):
    m_def = Section(label='Pumps')
    turbo_main_speed = _channel('Hz')
    turbo_main_current = _channel('A')
    turbo_loadlock_speed = _channel('Hz')
    turbo_loadlock_current = _channel('A')
    turbo_rheed_speed = _channel('Hz')
    turbo_rheed_current = _channel('A')


class Laser(ChannelGroup):
    m_def = Section(label='Laser')
    ablation_laser_pulse_counter = _state()
    ablation_laser_repetition_rate = _channel('Hz')


class Valves(ChannelGroup):
    """Whether each valve is open (1) or closed (0)."""

    m_def = Section(label='Valves')
    gas_valve_1 = _state()
    gas_valve_2 = _state()
    gas_valve_3 = _state()
    gas_valve_4 = _state()
    gas_valve_5 = _state()
    gas_valve_6 = _state()
    gas_valve_7 = _state()
    transfer_valve = _state()


class Status(ChannelGroup):
    """The states of the system, as TSST logs them (1 for yes)."""

    m_def = Section(label='Status')
    ablation_laser_on = _state()
    in_position = _state()
    safe_to_operate = _state()
    pressure_main_mode = _state()
