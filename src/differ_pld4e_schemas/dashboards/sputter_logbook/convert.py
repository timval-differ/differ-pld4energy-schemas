"""
Conversion between the sputter logbook form data and NOMAD archive files: the
sputter logbook has no sections of its own, so `dashboards.common.convert`
does it all.
"""

from __future__ import annotations

from differ_pld4e_schemas import sps_deposition

from ..common.convert import LogbookConverter
from .rules import RULES
from .spec import DRAFT_DIR, LOGBOOK_SECTIONS

__all__ = ['archive_to_form', 'draft_path', 'form_to_files', 'recipe_to_form']

CONVERTER = LogbookConverter(LOGBOOK_SECTIONS, sps_deposition, RULES, DRAFT_DIR)
archive_to_form = CONVERTER.archive_to_form
draft_path = CONVERTER.draft_path
form_to_files = CONVERTER.form_to_files
recipe_to_form = CONVERTER.recipe_to_form
