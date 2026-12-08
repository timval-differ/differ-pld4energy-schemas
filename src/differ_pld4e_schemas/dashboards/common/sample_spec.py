"""The Samples section of a logbook form (see `samples` for its data)."""

from __future__ import annotations

from differ_pld4e_schemas.sample import (
    EXISTING_SAMPLE,
    EXTERNAL_SAMPLE,
    MADE_HERE,
    NEW_SAMPLE,
    SAMPLE_ORIGINS,
)

from .fields import comments, field, number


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
