"""
The format of a TSST log, without heavy imports: the parser's entry point reads
it when NOMAD loads its configuration.

TSST, the software of the PLD and SPS systems, logs every channel about once a
second to a comma-separated file without an extension::

    Date,Time,Temp: Main (setpoint),Pressure: Main,...
    29/11/2026,00:00:00.231,0.00000000000000,0.00000001930000,...

The date and time are on the lab clock. The header names the channels, without
units; which channels a log has depends on the system.
"""

from __future__ import annotations

import re

# The software, as the dashboard and messages name it.
TSST = 'TSST'
# The start of a TSST log: searched in the first bytes of a file by NOMAD.
TSST_HEADER_RE = r'^Date,Time,'
DATE_COLUMN = 'Date'
TIME_COLUMN = 'Time'
TSST_TIME_FORMAT = '%d/%m/%Y %H:%M:%S.%f'
# The last column of some logs (SPS): what the operator did, as free text
# written without quotes, so an event with commas spreads over more fields.
EVENT_COLUMN = 'Event'

# The files, as the dashboard describes them.
TSST_FILES = 'comma-separated (CSV) files, mostly without a file extension'

# TSST writes 'Abblation laser ...'; the quantities are spelled right.
SPELLING = {'abblation': 'ablation'}


def column_key(header: str) -> str:
    """
    The quantity name of a channel of the header, e.g.
    'Pressure: Main (setpoint)' -> 'pressure_main_setpoint'.
    """
    key = re.sub(r'[^0-9a-z]+', '_', header.lower()).strip('_')
    for wrong, right in SPELLING.items():
        key = key.replace(wrong, right)
    return key
