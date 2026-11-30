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
from differ_pld4e_schemas.in_situ import InSituTechniquesEntry
from differ_pld4e_schemas.laser import LASER_CALIBRATION_INSTRUCTIONS
from differ_pld4e_schemas.pld_deposition import (
    CARRIERS,
    TARGET_NUMBERS,
    LAPLDLogbook,
    SAPLDLogbook,
)
from differ_pld4e_schemas.sample import Sample, SubstrateType
from differ_pld4e_schemas.target import PLDTarget
from differ_pld4e_schemas.time_zone import lab_time_zone_name

from ..common.fields import comments, field, number
from ..common.samples import sample_section
from .in_situ_spec import in_situ_fields
from .rules import FILM_STEPS, MASK_SYSTEMS
from .steps_spec import LA, LASER_STEPS, step_variants

DRAFT_DIR = 'pld_drafts'
SYSTEMS = ('SA-PLD', 'LA-PLD')
LOGBOOK_SECTIONS = {'SA-PLD': SAPLDLogbook, 'LA-PLD': LAPLDLogbook}


def client_settings() -> dict:
    """Texts and settings of the page (see `static/app.js`)."""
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
