"""
The samples a run starts from: their computed IDs and names and the choices
of them in the steps. The form section is in `sample_spec`, the conversion to
and from archive files in `sample_files`. Independent of the system, so any run
dashboard can use it; it only expects the run's system, date and time under
`/run/system`, `/run/date` and `/run/time`. The films of a sample are not part
of this section: the dashboard derives them from its process steps and passes
them in as {'target', 'material', 'thickness' (nm), 'pulses'}; a film has its
thickness in nm or as a number of pulses.

Form data of one sample::

    {
        'uid': ..., 'origin': 'New sample',
        'substrate': ...,           # reference to a Substrate type entry
        'substrate_material': ...,  # copied from it by the browser
        'substrate_details': ...,
        'comments': ...,
        'sample': ...,       # reference, for an existing sample
        'ref': ...,          # reference to the Sample entry made for this sample
        'sample_id': ...,    # stored once the Sample entry exists
        'sample_uuid': ...,
    }
"""

from __future__ import annotations

from datetime import datetime

from differ_pld4e_schemas.sample import (
    EXTERNAL_SAMPLE,
    assign_sample_numbers,
    made_here,
    sample_id,
    sample_name,
)

from .values import lookup, parse_date, parse_time, to_number


def run_start(root: dict) -> datetime | None:
    """Start of the run on the lab's clock, from `/run/date` and `/run/time`."""
    day = parse_date(lookup('/run/date', {}, root))
    clock = parse_time(lookup('/run/time', {}, root))
    if day is None or clock is None:
        return None
    return datetime.combine(day, clock)


def _stored_sample_id(item: dict):
    """The ID a sample keeps: that of its saved entry (see compute_sample_id)."""
    return item.get('sample_id') if item.get('ref') else None


def sample_number(item: dict, root: dict) -> int | None:
    """
    The S-number of a new or external sample not saved yet: after the highest
    number of the run's saved samples, in list order (`assign_sample_numbers`,
    as the logbook normalizer numbers them).
    """
    samples = root.get('samples') or []
    numbers = assign_sample_numbers(
        (made_here(other.get('origin')), _stored_sample_id(other)) for other in samples
    )
    for other, assigned in zip(samples, numbers, strict=True):
        if other is item or (item.get('uid') and other.get('uid') == item['uid']):
            return assigned
    return None


def compute_sample_id(item: dict, root: dict):
    # An existing sample keeps its ID, and so does a sample whose entry exists.
    if not made_here(item.get('origin')) or item.get('ref'):
        return item.get('sample_id')
    return sample_id(
        lookup('/run/system', item, root), run_start(root), sample_number(item, root)
    )


def prior_films(item: dict) -> list:
    """Films an external sample already has when it comes into the run."""
    if item.get('origin') != EXTERNAL_SAMPLE:
        return []
    return list(item.get('prior_films') or [])


def compute_sample_name(item: dict, root: dict, films: list):
    """From the substrate, the films it came with and those grown in this run."""
    if not made_here(item.get('origin')):
        return item.get('name')
    layers = [
        (
            film.get('material'),
            to_number(film.get('thickness')),
            to_number(film.get('pulses')),
        )
        for film in [*prior_films(item), *films]
    ]
    return sample_name(substrate_material(item), layers)


def substrate_material(item: dict):
    if item.get('substrate'):
        return item.get('substrate_material')
    if item.get('origin') == EXTERNAL_SAMPLE:
        return item.get('substrate_details')
    return None


def sample_choices(root: dict) -> list:
    """Values a step can use to name one sample of the run."""
    choices = []
    for item in root.get('samples') or []:
        if made_here(item.get('origin')):
            choices.append(f'new:{item.get("uid")}')
        elif item.get('sample'):
            choices.append(item['sample'])
    return choices
