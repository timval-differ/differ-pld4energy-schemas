"""
Reusing the process steps of an earlier run (a recipe) in a logbook: the
`load_recipe` sub-section of the PLD and SPS logbooks.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from nomad.datamodel.data import ArchiveSection
from nomad.datamodel.metainfo.annotations import ELNAnnotation, ELNComponentEnum
from nomad.datamodel.metainfo.basesections import Process
from nomad.metainfo import Quantity, Reference, Section

from differ_pld4e_schemas import m_package
from differ_pld4e_schemas.process_steps import RUN_SPECIFIC
from differ_pld4e_schemas.references import copy_section
from differ_pld4e_schemas.sample import Sample, _resolvable

if TYPE_CHECKING:
    from structlog.stdlib import BoundLogger

__all__ = ['RecipeLoader', 'apply_recipe', 'm_package']


class RecipeLoader(ArchiveSection):
    """
    Reproduce the process steps of an earlier run on the samples of this run.
    Select the recipe (and optionally one sample), tick `apply_recipe` and save:
    the steps of the recipe are appended to the steps of this logbook and its
    film-growing steps (deposition, sputtering) are linked to the samples.
    Laser details, samples and in-situ data of the recipe are not copied.
    """

    m_def = Section(label='Load recipe')
    recipe = Quantity(
        type=Reference(Process.m_def),
        description="""
        An earlier logbook of the same system (an SA-PLD recipe can only be
        applied to an SA-PLD logbook, an SPS recipe to an SPS logbook, and so
        on).
        """,
        a_eln=ELNAnnotation(component=ELNComponentEnum.ReferenceEditQuantity),
    )
    sample = Quantity(
        type=Reference(Sample.m_def),
        description="""
        Sample the copied film-growing steps are linked to. If empty, all
        samples of this logbook are used.
        """,
        a_eln=ELNAnnotation(component=ELNComponentEnum.ReferenceEditQuantity),
    )
    apply_recipe = Quantity(
        type=bool,
        default=False,
        description="""
        Tick and save to copy the recipe steps. It is unticked again after the
        copy, so a later save does not copy the steps a second time.
        """,
        a_eln=ELNAnnotation(component=ELNComponentEnum.BoolEditQuantity),
    )
    applied_recipe = Quantity(
        type=str,
        description='Read-only: name of the last recipe that was applied.',
    )


def _recipe_problem(logbook, recipe) -> str | None:
    """Why `recipe` cannot be applied to `logbook`, if it cannot."""
    if recipe is None:
        return 'Select a recipe before applying it.'
    if not _resolvable(recipe):
        return 'The recipe cannot be read: check that its entry exists.'
    if not isinstance(recipe, type(logbook)):
        return f'The recipe is from {recipe.m_def.name}, not from {logbook.m_def.name}.'
    return None


def apply_recipe(logbook, film_step: type[Any], logger: BoundLogger) -> None:
    """
    Append the steps of the recipe selected in `logbook.load_recipe`, if
    `apply_recipe` is ticked, and its targets when the logbook has none yet.
    The copied steps of class `film_step` grow a film on the samples.
    """
    loader = logbook.load_recipe
    if loader is None or not loader.apply_recipe:
        return
    loader.apply_recipe = False
    if 'steps' not in logbook.m_def.all_sub_sections:
        return
    recipe = loader.recipe
    problem = _recipe_problem(logbook, recipe)
    if problem:
        logger.error(problem)
        return
    if loader.sample is not None:
        samples = [loader.sample]
    else:
        samples = [item.reference for item in logbook.samples or [] if item.reference]
    sub_sections = logbook.m_def.all_sub_sections
    if not logbook.targets:
        for selected in recipe.targets or []:
            logbook.m_add_sub_section(sub_sections['targets'], copy_section(selected))
    for step in recipe.steps or []:
        # Not what happened in that run: its times, comments and read-outs.
        copied = copy_section(step, RUN_SPECIFIC)
        # A duration from the run's start and end time goes with them; one
        # entered without times (a planned duration) is part of the recipe.
        if step.start_time is not None and step.end_time is not None:
            copied.duration = None
        if isinstance(copied, film_step):
            copied.samples = samples or None
        logbook.m_add_sub_section(sub_sections['steps'], copied)
    loader.applied_recipe = recipe.name or recipe.lab_id or 'unnamed recipe'
