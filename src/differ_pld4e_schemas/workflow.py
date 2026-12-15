"""
The workflow graph of a logbook: every process step, chained in the order
recorded, and the in-situ measurements taken during them.

NOMAD's deposition (`SampleDeposition.normalize`) chains the steps only when
each has a start time and a duration and none overlap; otherwise each step is a
loose task with its name only. A logbook records its steps in order, so they
are chained in that order whatever their times.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from nomad.datamodel.metainfo.workflow import Link, Task

from differ_pld4e_schemas.sample import _resolvable

if TYPE_CHECKING:
    from collections.abc import Iterable

    from nomad.datamodel.data import ArchiveSection
    from nomad.datamodel.metainfo.basesections import ActivityStep

    from differ_pld4e_schemas.in_situ import InSituTechniques

__all__ = ['logbook_tasks']


def _label(section: ArchiveSection, fallback: str | None = None) -> str:
    return section.name or fallback or section.m_def.label or section.m_def.name


def _link(section: ArchiveSection, fallback: str | None = None) -> Link:
    return Link(name=_label(section, fallback), section=section)


def _step_task(step: ActivityStep, previous: ActivityStep | None) -> Task:
    # Starts from NOMAD's task of the step, which for a vapour deposition step
    # links its source materials and the layers it grows where it can.
    task = step.to_task()
    task.name = _label(step)
    if previous is not None:
        task.inputs.append(_link(previous))
    task.outputs.append(_link(step))
    return task


def _measurement_task(measurement: InSituTechniques) -> Task:
    techniques = ', '.join(measurement.techniques_used()) or None
    # A step that cannot be read (e.g. deleted from another entry) is left out:
    # NOMAD reports the broken reference itself.
    steps = [s for s in measurement.process_steps or [] if _resolvable(s)]
    return Task(
        name=_label(measurement, techniques),
        inputs=[_link(step) for step in steps],
        outputs=[_link(measurement, techniques)],
    )


def logbook_tasks(
    steps: Iterable[ActivityStep], measurements: Iterable[InSituTechniques]
) -> list[Task]:
    """
    The tasks of a logbook's workflow: one per step, each taking the step before
    it as input, then one per in-situ measurement, taking the steps it was taken
    during as input.
    """
    tasks: list[Task] = []
    previous = None
    for step in steps:
        tasks.append(_step_task(step, previous))
        previous = step
    tasks.extend(_measurement_task(m) for m in measurements)
    return tasks
