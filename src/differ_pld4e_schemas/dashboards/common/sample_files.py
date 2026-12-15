"""
The Sample files of a run: made from the Samples section of the form (see
`samples`), which files a save may overwrite, and reading them back.
"""

from __future__ import annotations

from typing import Any

from differ_pld4e_schemas.references import mainfile_reference
from differ_pld4e_schemas.sample import (
    Layer,
    Sample,
    SampleInRun,
    is_sample_id,
    made_here,
    origin_or_default,
    sample_uuid_for,
)

from .archive import (
    file_name_for,
    fill,
    is_mainfile_reference,
    normalize_reference,
    quantity_of,
    read,
    to_archive_value,
)
from .sample_spec import THICKNESS
from .samples import (
    compute_sample_id,
    compute_sample_name,
    substrate_material,
)
from .values import to_number


def _file_name(reference: str) -> str:
    return reference.split('/mainfile/', 1)[1].split('#', 1)[0]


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
    material = substrate_material(item)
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
