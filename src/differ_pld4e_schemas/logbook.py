"""
What the PLD and SPS logbooks share besides their samples (`SampleRun`) and
operator (`RunDetails`): the base pressure, the recipe loader, the in-situ
measurements and system logfiles, and the save logic around them, around the
targets and around the deposition summary. Each logbook names its own steps
(`film_step`, `targeted_step`), summary (`summary_section`) and target details
(the class attributes below).
"""

from __future__ import annotations

from collections.abc import Collection
from typing import TYPE_CHECKING, Any, ClassVar

from nomad.datamodel.data import ArchiveSection
from nomad.datamodel.metainfo.annotations import ELNAnnotation, ELNComponentEnum
from nomad.metainfo import Quantity, SubSection

from differ_pld4e_schemas import m_package
from differ_pld4e_schemas.database import check_database_reference
from differ_pld4e_schemas.in_situ import InSituTechniques, in_situ_figures
from differ_pld4e_schemas.recipes import RecipeLoader, apply_recipe
from differ_pld4e_schemas.references import reference_key, reference_text, upload_id_of
from differ_pld4e_schemas.sample import _resolvable, resolved
from differ_pld4e_schemas.workflow import logbook_tasks

if TYPE_CHECKING:
    from nomad.datamodel.datamodel import EntryArchive
    from structlog.stdlib import BoundLogger

__all__ = ['Logbook', 'display_order', 'm_package', 'summary_quantity']

# What NOMAD shows first of every logbook: the run (from `RunDetails` and the
# native process).
_RUN = (
    'operator_name',
    'operator_email',
    'name',
    'datetime',
    'lab_id',
    'description',
    'method',
    'location',
    'end_time',
    'pvd_system',
)


def display_order(details: list[str], sub_sections: list[str]) -> dict:
    """
    The `a_display` of a logbook section: the run, its system `details`, the
    samples and steps, then its other `sub_sections`. Without it the ELN would
    show the fields of `Logbook`, the first base, before the run.
    """
    return {
        'order': [
            *_RUN,
            *details,
            'samples',
            'steps',
            'instruments',
            'figures',
            *sub_sections,
        ]
    }


def summary_quantity(type_, description, unit=None, display_unit=None) -> Quantity:
    """A read-only quantity of a deposition summary, filled on save."""
    return Quantity(
        type=type_,
        unit=unit,
        description=f'Read-only: {description}',
        a_display={'unit': display_unit} if display_unit else None,
    )


class Logbook(ArchiveSection):
    """
    The part every logbook has. A logbook lists it first among its bases, so
    that its `normalize` runs the shared save logic around those of the native
    process and of `SampleRun`.
    """

    # Set by each logbook. (Steps are named by methods: a section class in the
    # class body would be taken for an inner section definition.)
    # The target numbers (positions) of the system.
    target_positions: ClassVar[Collection[int]]
    # Quantities copied from the target entry into the target details on save.
    target_copies: ClassVar[tuple[str, ...]] = ('material',)

    base_pressure = Quantity(
        type=float,
        unit='Pa',
        description='Pressure of the main chamber before the run (base pressure).',
        a_eln=ELNAnnotation(component=ELNComponentEnum.NumberEditQuantity),
        a_display={'unit': 'mbar'},
    )
    load_recipe = SubSection(section_def=RecipeLoader)
    in_situ_measurements = SubSection(
        section_def=InSituTechniques,
        repeats=True,
        description='In-situ measurements of the run, each on one sample during '
        'one or more process steps.',
    )
    system_logfiles = Quantity(
        type=str,
        shape=['*'],
        description='Logfiles of the run exported from the system software. '
        'TSST logs (any file name) are read into `system_logs`, '
        'cropped to the run (its start to its end time, or else to the end of its '
        'last step); the files are kept whole.',
        a_browser={'adaptor': 'RawFileAdaptor'},
        a_eln=ELNAnnotation(component=ELNComponentEnum.FileEditQuantity),
    )

    def normalize(self, archive: EntryArchive, logger: BoundLogger) -> None:
        upload_id = upload_id_of(archive)
        self.default_datetime(archive, logger)
        # Store the system: NOMAD does not show a default as a value.
        pvd_system = self.m_def.all_quantities['pvd_system']
        if not self.m_is_set(pvd_system) and pvd_system.default is not None:
            self.pvd_system = pvd_system.default
        self.default_name(self.pvd_system)
        self._normalize_targets(archive, logger, upload_id)
        self._normalize_samples(archive, logger, self.pvd_system, self.datetime)
        apply_recipe(self, self.film_step(), logger)
        self._normalize_step_targets(logger, upload_id)
        super().normalize(archive, logger)
        # Replaces the tasks of the native process (which made the workflow):
        # it links the steps only when all their times are known.
        archive.workflow2.tasks = logbook_tasks(
            getattr(self, 'steps', None) or [], self.in_situ_measurements
        )
        self.read_system_logs(archive, logger)
        # The figures of the in-situ measurements (normalized before the
        # logbook) and of the system logs, so that they show on the entry's
        # overview.
        self.figures = [
            *in_situ_figures(self.in_situ_measurements),
            *self.system_log_figures(),
        ]
        self._summarize_film_steps(upload_id)

    def read_system_logs(self, archive: EntryArchive, logger: BoundLogger) -> None:
        """Reads the system logfiles, for a system whose logs can be read."""

    def system_log_figures(self) -> list:
        """The figures of the system logs read."""
        return []

    def film_step(self) -> type[Any]:
        """The steps that grow a film on their samples (linked by a recipe)."""
        raise NotImplementedError

    def summary_section(self) -> type[Any]:
        """
        The section of `deposition_summary`, which each logbook declares: its
        `of(step, target_material)` copies the main parameters of one film step.
        """
        raise NotImplementedError

    def targeted_step(self) -> type[Any]:
        """The steps that use one of the targets of the target details."""
        raise NotImplementedError

    def check_target_position(self, selected, logger: BoundLogger) -> None:
        """Further checks of a target at one of the system's positions."""

    def _normalize_targets(
        self, archive: EntryArchive, logger: BoundLogger, upload_id=None
    ) -> None:
        seen_targets, seen_numbers = set(), set()
        for selected in self.targets or []:
            target = selected.target
            if target is None:
                # Nothing is copied from a target that is no longer selected.
                for name in self.target_copies:
                    setattr(selected, name, None)
            else:
                check_database_reference(target, archive, logger, 'target')
                key = reference_key(target, upload_id)
                name, *values = resolved(target, 'name', *self.target_copies)
                copies = dict(zip(self.target_copies, values, strict=True))
                if key in seen_targets:
                    label = name or copies.get('material') or reference_text(target)
                    logger.error(f'Target {label} is selected more than once.')
                seen_targets.add(key)
                if _resolvable(target):
                    for copied, value in copies.items():
                        setattr(selected, copied, value)
                else:
                    # The copies made before are kept, so the record is not lost.
                    logger.error(
                        f'The target {reference_text(target)} cannot be read: '
                        'check that its entry exists and that you can see it.'
                    )
            number = selected.target_number
            if number is None:
                continue
            positions = self.target_positions
            if number not in positions:
                logger.warning(
                    f'Target number {number} is not a position in the system '
                    f'({min(positions)} to {max(positions)}).'
                )
            else:
                self.check_target_position(selected, logger)
            if number in seen_numbers:
                logger.warning(f'Target number {number} is used twice.')
            seen_numbers.add(number)

    def _summarize_film_steps(self, upload_id=None) -> None:
        """
        Remakes `deposition_summary` from the film steps. NOMAD's search only
        finds quantities of the declared step type, not those of the film step,
        so the search apps filter on this copy.
        """
        # The copy in the target details is kept when a target cannot be read.
        copied = {
            reference_key(t.target, upload_id): t.material
            for t in self.targets or []
            if t.target is not None
        }
        summary = self.summary_section()
        self.deposition_summary = [
            summary.of(
                step,
                resolved(step.target, 'material')[0]
                or copied.get(reference_key(step.target, upload_id)),
            )
            for step in getattr(self, 'steps', None) or []
            if isinstance(step, self.film_step())
        ]

    def _normalize_step_targets(self, logger: BoundLogger, upload_id=None) -> None:
        selected = [t for t in self.targets or [] if t.target is not None]
        for step in getattr(self, 'steps', None) or []:
            if not isinstance(step, self.targeted_step()):
                continue
            if step.target is None and len(selected) == 1:
                step.target = selected[0].target
            if step.target is None:
                step.target_number = None
                continue
            key = reference_key(step.target, upload_id)
            match = next(
                (t for t in selected if reference_key(t.target, upload_id) == key),
                None,
            )
            if match is None:
                logger.warning(
                    f'Step "{step.name or step.m_def.label}" uses a target that is '
                    'not selected in the target details.'
                )
            step.target_number = match.target_number if match else None
            step.fill_sources()
