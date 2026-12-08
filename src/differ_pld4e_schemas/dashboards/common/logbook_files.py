"""
The names of the files a logbook dashboard writes, and which existing files a
save may overwrite.
"""

from __future__ import annotations

import re

DRAFT_SUFFIX = '.draft.json'


class UnsafeLogbookFile(ValueError):
    """The logbook file a save would overwrite is not one this dashboard makes."""


# Keys of a logbook the converter always writes, besides those of the fields.
LOGBOOK_KEYS = frozenset(
    {
        'm_def',
        'datetime',
        'pvd_system',
        'name',
        'samples',
        'targets',
        'steps',
        'load_recipe',
    }
)


class NotALogbook(ValueError):
    """The archive read into the form is not a logbook of this dashboard."""


def is_logbook_file(name, systems) -> bool:
    """
    Whether `name` is a logbook file name as made by `run_file_stem`:
    `{system}_{yyyy-mm-dd}_{hhmm}[_{name}].archive.json`. Sample files
    (`..._{hh}_{mm}_S{nn}`) and hand-made `.archive.yaml` logbooks do not match.
    """
    if not isinstance(name, str) or not systems:
        return False
    alternatives = '|'.join(re.escape(system) for system in systems)
    return bool(
        re.fullmatch(
            rf'(?:{alternatives})_\d{{4}}-\d{{2}}-\d{{2}}_\d{{4}}(?:_[\w.-]+)?'
            r'\.archive\.json',
            name,
        )
    )


def run_file_stem(data: dict) -> str:
    """`{system}_{date}_{hhmm}[_{name}]`, the start of the run's file names."""
    run = data.get('run') or {}
    stem = f'{run["system"]}_{run["date"]}_{run["time"].replace(":", "")}'
    if run.get('name'):
        stem += f'_{run["name"]}'
    return re.sub(r'[^\w.-]', '_', stem)
