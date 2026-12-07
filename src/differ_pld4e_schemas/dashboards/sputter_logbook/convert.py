"""
Conversion between the sputter logbook form data and NOMAD archive files, see
`dashboards.common.convert`. Besides the common sections, the form has the
in-situ measurements and the system logfiles, as in the PLD logbook (see
`dashboards.common.in_situ`).
"""

from __future__ import annotations

from differ_pld4e_schemas import sps_deposition

from ..common.archive import fill, read
from ..common.convert import LogbookConverter, sections_of
from ..common.in_situ import in_situ_to_archive, in_situ_to_form
from .rules import RULES
from .spec import DRAFT_DIR, LOGBOOK_SECTIONS

__all__ = ['archive_to_form', 'draft_path', 'form_to_files', 'recipe_to_form']


class SputterConverter(LogbookConverter):
    extra_logbook_keys = frozenset({'in_situ_measurements'})

    def extra_to_archive(
        self, data: dict, spec: dict, logbook: dict, references: dict
    ) -> None:
        sections = sections_of(spec)
        in_situ = in_situ_to_archive(data, sections, references)
        if in_situ:
            logbook['in_situ_measurements'] = in_situ
        fill(
            logbook,
            self.logbook_sections[data['run']['system']],
            sections['logfiles']['fields'],
            data.get('logfiles') or {},
            data,
        )

    def extra_to_form(
        self, data: dict, spec: dict, form: dict, by_reference: dict
    ) -> None:
        sections = sections_of(spec)
        form['in_situ'] = in_situ_to_form(data, sections, form, by_reference)
        form['logfiles'] = read(
            data,
            self.logbook_sections[form['run']['system']],
            sections['logfiles']['fields'],
        )


CONVERTER = SputterConverter(LOGBOOK_SECTIONS, sps_deposition, RULES, DRAFT_DIR)
archive_to_form = CONVERTER.archive_to_form
draft_path = CONVERTER.draft_path
form_to_files = CONVERTER.form_to_files
recipe_to_form = CONVERTER.recipe_to_form
