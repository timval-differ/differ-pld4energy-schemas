"""
The *System logfiles* section of a logbook's form, shared by the PLD and
sputter logbooks: the logfiles of a run as the system's software exports them,
stored with the logbook (`Logbook.system_logfiles`).
"""

from __future__ import annotations

from .fields import field

# The logfiles the SPS software exports.
TXT = '.txt'


def logfiles_section(
    software: str,
    accept: str | None = TXT,
    files: str = f'{TXT} files',
    note: str = '',
    chart: dict | None = None,
) -> dict:
    """
    The logfiles of a run, as exported from the system's `software`: `files`
    says what they are, `accept` the file type the page offers (None: any, e.g.
    files without an extension), `note` how they are read, and `chart` the plot
    the page draws of them (if any).
    """
    return {
        'key': 'logfiles',
        'title': 'System logfiles',
        'kind': 'object',
        'intro': (
            f'The logfiles of the run, exported from the {software} software as '
            f'{files}. Optional, and can be added later.' + (f' {note}' if note else '')
        ),
        'fields': [
            field(
                'system_logfiles',
                f'{software} logfiles' + (f' ({accept})' if accept else ''),
                'files',
                **({'accept': accept} if accept else {}),
                **({'chart': chart} if chart else {}),
            ),
        ],
    }
