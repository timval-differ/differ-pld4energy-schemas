"""
The *System logfiles* section of a logbook's form, shared by the PLD and
sputter logbooks: the logfiles of a run as the systems' software (TSST)
exports them, stored with the logbook (`Logbook.system_logfiles`) and read
into its `system_logs` (`tsst.sections.TSSTLogs`).
"""

from __future__ import annotations

from differ_pld4e_schemas.tsst import TSST, TSST_FILES
from differ_pld4e_schemas.tsst.sections import CROP_NOTE

from .fields import field
from .tsst_chart import tsst_chart


def logfiles_section() -> dict:
    """
    The TSST logfiles of a run. Any file type is accepted, as TSST logs mostly
    have no extension; the page draws a thumbnail of each log.
    """
    return {
        'key': 'logfiles',
        'title': 'System logfiles',
        'kind': 'object',
        'intro': (
            f'The logfiles of the run, exported from the {TSST} software as '
            f'{TSST_FILES}. Optional, and can be added later. {CROP_NOTE}'
        ),
        'fields': [
            field(
                'system_logfiles',
                f'{TSST} logfiles',
                'files',
                chart=tsst_chart(),
            ),
        ],
    }
