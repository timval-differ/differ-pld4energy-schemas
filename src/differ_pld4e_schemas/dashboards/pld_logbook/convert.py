"""
Conversion between the PLD logbook form data and NOMAD archive files. The
parts every logbook has are in `dashboards.common.convert`; this adds the
laser details.
"""

from __future__ import annotations

from typing import Any

from differ_pld4e_schemas import pld_deposition
from differ_pld4e_schemas.laser import LaserCalibration

from ..common.archive import (
    SKIPPED_KINDS,
    fill,
    read,
)
from ..common.convert import LogbookConverter, sections_of
from ..common.logbook_files import run_file_stem
from ..common.rules import section_requirement
from .rules import RULES
from .spec import DRAFT_DIR
from .systems import LOGBOOK_SECTIONS

__all__ = [
    'SKIPPED_KINDS',
    'archive_to_form',
    'draft_path',
    'form_to_files',
    'recipe_to_form',
    'run_file_stem',
]


class PLDConverter(LogbookConverter):
    extra_logbook_keys = frozenset({'laser_details'})

    def extra_to_archive(
        self, data: dict, spec: dict, logbook: dict, references: dict
    ) -> None:
        sections = sections_of(spec)
        if section_requirement(sections['laser'], spec, data) != 'none':
            laser_details: dict[str, Any] = {}
            fill(
                laser_details,
                LaserCalibration,
                sections['laser']['fields'],
                data.get('laser') or {},
                data,
            )
            if laser_details:
                logbook['laser_details'] = laser_details

    def extra_to_form(
        self, data: dict, spec: dict, form: dict, by_reference: dict
    ) -> None:
        sections = sections_of(spec)
        laser = read(
            data.get('laser_details') or {},
            LaserCalibration,
            sections['laser']['fields'],
        )
        laser['transmission_window_1_manual'] = bool(
            laser.get('transmission_window_1_manual')
        )
        form['laser'] = laser


CONVERTER = PLDConverter(LOGBOOK_SECTIONS, pld_deposition, RULES, DRAFT_DIR)
archive_to_form = CONVERTER.archive_to_form
draft_path = CONVERTER.draft_path
form_to_files = CONVERTER.form_to_files
recipe_to_form = CONVERTER.recipe_to_form
