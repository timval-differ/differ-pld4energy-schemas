"""
The samples a run starts from: form section, computed IDs and names, and the
conversion to and from archive files. Independent of the system, so any run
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

import re
from datetime import datetime
from typing import Any

from differ_pld4e_schemas.sample import (
    EXISTING_SAMPLE,
    EXTERNAL_SAMPLE,
    MADE_HERE,
    NEW_SAMPLE,
    SAMPLE_ORIGINS,
    Layer,
    Sample,
    SampleInRun,
    assign_sample_numbers,
    made_here,
    origin_or_default,
    sample_id,
    sample_name,
    sample_uuid_for,
)

from .archive import (
    file_name_for,
    fill,
    is_mainfile_reference,
    mainfile_reference,
    normalize_reference,
    quantity_of,
    read,
    to_archive_value,
)
from .fields import comments, field, number
from .values import lookup, parse_date, parse_time, to_number


def origin_is(*origins) -> dict:
    return {'key': 'origin', 'in': list(origins)}


# Values the browser copies from a chosen entry, as {form key: entry field}.
SUBSTRATE_COPY = {'substrate_material': 'material'}
THICKNESS = number('thickness', 'Thickness', 'nm')


def sample_section() -> dict:
    """The form section listing the samples of a run."""
    return {
        'key': 'samples',
        'title': 'Samples',
        'kind': 'list',
        'item_label': 'Sample',
        'min_items': 1,
        'count_control': True,
        'intro': (
            'List the samples you make or process in this run. A sample is a '
            'substrate with the films grown on it. New and external samples get '
            'a sample ID from the system, date and time of the run.'
        ),
        'unique': ['sample_id', 'sample'],
        'fields': [
            field(
                'origin',
                'Sample',
                'select',
                options=list(SAMPLE_ORIGINS),
                default=NEW_SAMPLE,
            ),
            field(
                'sample',
                'Existing sample',
                'reference',
                reference='sample',
                archive=None,
                visible_if=origin_is(EXISTING_SAMPLE),
            ),
            field(
                'substrate',
                'Substrate',
                'reference',
                reference='substrate',
                ref_copy=SUBSTRATE_COPY,
                database=True,
                # Written by the converter, with what is copied from the entry.
                archive=None,
                visible_if=origin_is(*MADE_HERE),
                # An external sample may be on a substrate not in the database.
                required_if=origin_is(NEW_SAMPLE),
            ),
            field(
                'substrate_details',
                'Substrate details',
                placeholder='e.g. MgO (001) 5x5 mm',
                visible_if={
                    'all': [
                        origin_is(EXTERNAL_SAMPLE),
                        {'key': 'substrate', 'equals': False},
                    ]
                },
            ),
            field(
                'prior_films',
                'Films already on the sample',
                'rows',
                item_label='film',
                archive='prior_layers',
                visible_if=origin_is(EXTERNAL_SAMPLE),
                help='From the substrate up. The films grown in this run come from '
                'the deposition steps.',
                columns=[
                    field('material', 'Material', placeholder='e.g. SrRuO3'),
                    number('thickness', 'Thickness', 'nm', required=False),
                ],
            ),
            field(
                'substrate_batch_number',
                'Substrate batch number',
                required=False,
                visible_if=origin_is(*MADE_HERE),
            ),
            field(
                'sample_id',
                'Sample ID',
                'computed',
                compute='sample_id',
                archive=None,
            ),
            field(
                'name',
                'Sample name',
                'computed',
                compute='sample_name',
                archive=None,
                help='Changes once the (desired) film thickness is entered in the '
                'Process steps section.',
            ),
            comments(archive='comments'),
        ],
    }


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
    return sample_name(_substrate_material(item), layers)


def _substrate_material(item: dict):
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


def _file_name(reference: str) -> str:
    return reference.split('/mainfile/', 1)[1].split('#', 1)[0]


def is_sample_id(value, systems) -> bool:
    """Whether `value` has the form of a sample ID made by one of `systems`."""
    if not isinstance(value, str) or not systems:
        return False
    alternatives = '|'.join(re.escape(system) for system in systems)
    return bool(
        re.fullmatch(
            rf'(?:{alternatives})_\d{{4}}-\d{{2}}-\d{{2}}_\d{{2}}:\d{{2}}_S\d{{2,}}',
            value,
        )
    )


def own_sample_file(reference, sample_id, systems) -> str | None:
    """
    The file of a sample saved before, if `reference` points to the file this
    sample's ID gives. The reference comes from the browser, so a save may only
    overwrite that file, never another file of the upload. The ID may be of any
    of the dashboard's `systems`: it is kept when the run's system is changed
    after the sample was saved.
    """
    if not is_mainfile_reference(reference) or not is_sample_id(sample_id, systems):
        return None
    file_name = _file_name(reference)
    return file_name if file_name == file_name_for(sample_id) else None


# Keys of a Sample file that come from the form only (see `_sample_file`);
# the others, e.g. tags or a lab ID added in NOMAD, are kept on save.
SAMPLE_KEYS = frozenset(
    {
        'm_def',
        'datetime',
        'system',
        'made_in',
        'name',
        'sample_id',
        'sample_uuid',
        'origin',
        'substrate',
        'substrate_details',
        'substrate_material',
        'substrate_batch_number',
        'layers',
        'description',
        # Copied from the substrate by the Sample normalizer, so not kept from
        # an earlier version when the substrate changed.
        'substrate_size',
    }
)


def _sample_file(
    entry: dict, item: dict, system: str, start_text: str, file_name: str | None
) -> dict:
    data = {
        'm_def': Sample.m_def.qualified_name(),
        'datetime': start_text,
        'system': system,
    }
    for key in (
        'name',
        'sample_id',
        'sample_uuid',
        'origin',
        'substrate',
        'substrate_details',
        'substrate_material',
        'substrate_batch_number',
    ):
        if entry.get(key) is not None:
            data[key] = entry[key]
    # The Sample entry has the whole stack: the films it came with first.
    layers = [*entry.get('prior_layers', []), *entry.get('layers', [])]
    if layers:
        data['layers'] = layers
    if entry.get('comments'):
        data['description'] = entry['comments']
    # The entry of a sample is made by its first save; later saves of the run
    # update its own file (`file_name`, checked by `own_sample_file`), but never
    # touch samples of other runs.
    overwrite = file_name is not None
    if file_name is None:
        file_name = file_name_for(entry['sample_id'])
    reference = mainfile_reference(file_name)
    return {
        'file_name': file_name,
        'kind': 'sample',
        'uid': item.get('uid'),
        'reference': reference,
        'overwrite': overwrite,
        'archive': {'data': data},
    }


def _layers_to_archive(films: list) -> list:
    layers = []
    for film in films:
        layer = {
            key: film[key]
            for key in ('target', 'material')
            if film.get(key) not in (None, '')
        }
        if to_number(film.get('thickness')) is not None:
            layer['thickness'] = to_archive_value(
                film['thickness'], THICKNESS, quantity_of(Layer, 'thickness')
            )
        elif to_number(film.get('pulses')) is not None:
            layer['number_of_pulses'] = int(to_number(film['pulses']))
        if layer:
            layers.append(layer)
    return layers


def _substrate_to_archive(item: dict, entry: dict) -> None:
    if not made_here(item.get('origin')):
        return
    if item.get('substrate'):
        entry['substrate'] = item['substrate']
    material = _substrate_material(item)
    if material:
        entry['substrate_material'] = material


def _sample_in_run(item: dict, data: dict, fields: list, films: list) -> dict:
    """The run's `SampleInRun` of a form sample, with the `films` grown on it."""
    entry: dict[str, Any] = {}
    fill(entry, SampleInRun, fields, item, data)
    entry['origin'] = origin_or_default(entry.get('origin'))
    _substrate_to_archive(item, entry)
    layers = _layers_to_archive(films)
    if layers:
        entry['layers'] = layers
    for key, value in (
        ('sample_id', compute_sample_id(item, data)),
        ('name', compute_sample_name(item, data, films)),
    ):
        if value:
            entry[key] = value
    return entry


def samples_to_archive(  # noqa: PLR0913
    data: dict, fields: list, start_text: str, films_of, systems=None, *, made_in=None
):
    """
    The `samples` of the run's archive, the Sample files to write, a map from
    the form's sample choices to references and warnings ({'path', 'message'}).
    `films_of(item)` gives the films grown on a sample in this run; `systems`
    are those of the dashboard (by default only the run's system); `made_in`
    is the logbook file, recorded on the Sample entries it makes.
    """
    system: str = (data.get('run') or {})['system']
    systems = systems or [system]
    samples, files, references, warnings = [], [], {}, []
    for index, item in enumerate(data.get('samples') or []):
        entry = _sample_in_run(item, data, fields, films_of(item))
        if made_here(entry['origin']):
            # Kept once saved; else derived from the ID, as the normalizer does.
            # An existing sample's UUID comes from its entry (normalizer).
            uuid_ = item.get('sample_uuid') or sample_uuid_for(entry.get('sample_id'))
            if uuid_:
                entry['sample_uuid'] = uuid_
            reference = item.get('ref')
            own_file = own_sample_file(reference, entry.get('sample_id'), systems)
            if entry.get('sample_id') and (not reference or own_file):
                file = _sample_file(entry, item, system, start_text, own_file)
                if made_in:
                    file['archive']['data']['made_in'] = made_in
                files.append(file)
                reference = file['reference']
            elif reference and is_mainfile_reference(reference):
                # Linked as before, but its entry is left as it is.
                warnings.append(
                    {
                        'path': f'samples.{index}',
                        'message': 'The Sample entry was not updated: its file '
                        'does not match its sample ID.',
                    }
                )
            choice = f'new:{item.get("uid")}'
        else:
            reference = choice = item.get('sample')
        if reference:
            # The native link of a run to its samples; its lab ID is the
            # sample ID, as on the Sample entry.
            entry['reference'] = reference
            if entry.get('sample_id'):
                entry['lab_id'] = entry['sample_id']
            references[choice] = reference
        samples.append(entry)
    return samples, files, references, warnings


def samples_to_form(data: dict, fields: list, new_uid):
    """Form samples from an archive, and a map from references to choices."""
    samples, by_reference = [], {}
    for entry in data.get('samples') or []:
        item = read(entry, SampleInRun, fields)
        item.update(
            uid=new_uid(),
            sample_uuid=entry.get('sample_uuid'),
            sample_id=entry.get('sample_id'),
            name=entry.get('name'),
        )
        if entry.get('substrate'):
            item['substrate'] = normalize_reference(entry['substrate'])
            item['substrate_material'] = entry.get('substrate_material')
        item['origin'] = origin_or_default(item.get('origin'))
        reference = normalize_reference(entry.get('reference'))
        if made_here(item['origin']):
            item['ref'] = entry.get('reference')
            choice = f'new:{item["uid"]}'
        else:
            item['sample'] = reference
            choice = reference
        if reference:
            by_reference[reference] = choice
        samples.append(item)
    return samples, by_reference
