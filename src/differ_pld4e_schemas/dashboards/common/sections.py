"""
Form sections every logbook has in the same shape, and the frame of the form
definition (`logbook_spec`). What differs between the systems (texts, options,
which steps need targets) is passed in.
"""

from __future__ import annotations

from differ_pld4e_schemas.database import database_upload_id
from differ_pld4e_schemas.in_situ import InSituTechniquesEntry
from differ_pld4e_schemas.sample import Sample, SubstrateType
from differ_pld4e_schemas.time_zone import lab_time_zone_name

from .fields import field


def logbook_spec(
    client: dict, logbook_sections: dict, target_section, sections: list
) -> dict:
    """
    The complete form definition, as sent to the browser: `logbook_sections`
    maps each system to its logbook section, `target_section` is the section
    of the system's target entries.
    """
    return {
        'client': client,
        'systems': list(logbook_sections),
        'logbook_sections': {
            system: section.m_def.qualified_name()
            for system, section in logbook_sections.items()
        },
        # Targets and substrates are chosen from this upload only.
        'database_upload_id': database_upload_id(),
        # The lab's clock, on which run and step times are entered.
        'lab_time_zone': lab_time_zone_name(),
        'reference_sections': {
            'target': target_section.m_def.qualified_name(),
            'sample': Sample.m_def.qualified_name(),
            'substrate': SubstrateType.m_def.qualified_name(),
            'in_situ': InSituTechniquesEntry.m_def.qualified_name(),
        },
        'sections': sections,
    }


def run_section(
    intro: str, systems, name_example: str, default_system: str | None = None
) -> dict:
    """Who does the run, in which system and when."""
    default = {} if default_system is None else {'default': default_system}
    return {
        'key': 'run',
        'title': 'Run',
        'kind': 'object',
        'intro': intro,
        'fields': [
            field('operator_name', 'Name'),
            field('operator_email', 'Email'),
            field(
                'system',
                'PVD system',
                'select',
                options=list(systems),
                archive=None,
                **default,
            ),
            field('date', 'Date', 'date', archive=None),
            field('time', 'Start time', 'time', archive=None),
            field(
                'name',
                'Run name',
                placeholder=f'optional, e.g. {name_example}',
                required=False,
            ),
        ],
    }


def targets_section(intro: str, numbers, requirement: dict) -> dict:
    """
    The targets in the system, each with its position (`numbers`) for this run.
    `requirement` says which steps need them (see `rules.section_requirement`).
    """
    return {
        'key': 'targets',
        'title': 'Targets',
        'kind': 'list',
        'item_label': 'Target',
        'min_items': 1,
        'requirement': requirement,
        'unique': ['target', 'target_number'],
        'intro': intro,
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
                options=[str(number) for number in numbers],
            ),
        ],
    }
