"""
Settings entered by hand, and the choices of their dropdowns (shared with the
logbook dashboard).
"""

from __future__ import annotations

from nomad.datamodel.metainfo.annotations import ELNAnnotation, ELNComponentEnum
from nomad.metainfo import Datetime, MEnum, Quantity


def _setting(type_, description=None, unit=None, display_unit=None):
    """A setting entered by hand (in the logbook dashboard or NOMAD's editor)."""
    if isinstance(type_, MEnum):
        component = ELNComponentEnum.EnumEditQuantity
    elif type_ is Datetime:
        component = ELNComponentEnum.DateTimeEditQuantity
    elif type_ is str:
        component = ELNComponentEnum.StringEditQuantity
    else:
        component = ELNComponentEnum.NumberEditQuantity
    return Quantity(
        type=type_,
        unit=unit,
        description=description,
        a_eln=ELNAnnotation(component=component),
        # The unit shown and entered in NOMAD (and in the logbook dashboard).
        a_display={'unit': display_unit} if display_unit else None,
    )


# Choices of the settings dropdowns. 'other' stands in for the options not
# collected from the researchers yet.
OTHER = 'other'
RHEED_IMAGE_TYPES = ('Single image', OTHER)
RHEED_TRACKING = ('On', 'Off', OTHER)
RHEED_IMAGE_MODES = ('Grayscale', OTHER)
RHEED_COMPRESSIONS = ('None', OTHER)
# The limits of the RHEED gun's supply.
RHEED_GUN_MAX_VOLTAGE_KV = 30
RHEED_GUN_MAX_FILAMENT_CURRENT_A = 1.7
# Maximum and its unit, by gun setting; the minimum is 0.
RHEED_GUN_LIMITS = {
    'voltage': (RHEED_GUN_MAX_VOLTAGE_KV, 'kV'),
    'filament_current': (RHEED_GUN_MAX_FILAMENT_CURRENT_A, 'A'),
}
MIC_WAFER_MATERIALS = (OTHER,)
MIC_DERIVATION_METHODS = ('Savitzky-Golay', OTHER)
MIC_FILTER_METHODS = ('Simple', OTHER)
MIC_FILTERS = ('No filter', OTHER)
MIC_DECIMATION_METHODS = ('None', OTHER)
