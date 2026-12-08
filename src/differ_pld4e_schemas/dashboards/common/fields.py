"""
Building blocks of a form definition.

Field keys:
    key          key in the form data of the containing section or list item
    label        label shown in the form
    kind         text | textarea | number | integer | select | bool | date |
                 time | timestamp (a date and time as KSA 400 shows it) |
                 reference | target_choice | sample_choice |
                 sample_mask (the samples a step covers, by sample choice) |
                 step_choice (several process steps, by uid) | rows |
                 files (a list of uploaded file paths) | computed
    unit         pint unit the user enters the value in (converted to the
                 schema's SI unit when the archive is built)
    unit_label   how the unit is shown, if different from `unit`
    scale        factor from the entered value to `unit`, for units pint cannot
                 express, e.g. 0.2 for W/5 min entered as W/minute
    archive      dotted path of the quantity in the archive section, relative to
                 the section the containing object maps to; None if the value is
                 handled by the converter itself
    required     whether the value must be filled in while the field is visible
    required_if  condition: only required while it holds
    visible_if   condition, see `values.evaluate`
    options      choices of a select, or `options_by` for choices that depend on
                 another field
    columns      fields of each row of a `rows` field (a repeating sub-section)
    reference    for a `reference`: the kind of entry (target, sample, substrate)
    ref_copy     for a `reference`: {form key: entry field} copied from the chosen
                 entry by the browser, e.g. the material of a target
    database     for a `reference`: True if it must be chosen from the target
                 and substrate database (the spec's `database_upload_id`)
    prefill      False: not taken over by a prefilled step (e.g. its times)
    group        heading the field is shown under
    help         short explanation shown under the field
    min, max     limits of a number
    chart        for `files` of exported data: how the page reads and plots
                 them, see FILE_CHARTS in common/in_situ_form.py
    accept       for `files`: the file types offered, as for <input accept>
    technique    for `files`: the in-situ technique the files belong to
    placeholder  example text shown in an empty input
    default      value of a new form or list item
    compute      for `computed`: the name of the computed value
    item_label   for `rows`: what one row is called
    row_start    for `rows`: a field that starts a new line in the row
    gas          the gas a field of the gas block belongs to

KNOWN_KINDS and FIELD_KEYS list these, and tests/dashboards/test_spec_contract.py
checks the form definitions against them, so that a misspelt key (e.g.
`visble_if`) fails a test instead of being ignored by the page and the server.
"""

from __future__ import annotations

KNOWN_KINDS = frozenset(
    {
        'text',
        'textarea',
        'number',
        'integer',
        'select',
        'bool',
        'date',
        'time',
        'timestamp',
        'reference',
        'target_choice',
        'sample_choice',
        'sample_mask',
        'step_choice',
        'rows',
        'files',
        'computed',
    }
)

FIELD_KEYS = frozenset(
    {
        'key',
        'label',
        'kind',
        'unit',
        'unit_label',
        'scale',
        'archive',
        'required',
        'required_if',
        'visible_if',
        'options',
        'options_by',
        'columns',
        'reference',
        'ref_copy',
        'database',
        'prefill',
        'group',
        'help',
        'min',
        'max',
        'chart',
        'accept',
        'technique',
        'placeholder',
        'default',
        'compute',
        'item_label',
        'row_start',
        'gas',
    }
)


def field(key, label, kind='text', **kwargs):
    kwargs.setdefault(
        'required', kind not in ('textarea', 'bool', 'computed', 'rows', 'files')
    )
    kwargs.setdefault('archive', key)
    return {'key': key, 'label': label, 'kind': kind, **kwargs}


def number(key, label, unit=None, **kwargs):
    return field(key, label, 'number', unit=unit, **kwargs)


def comments(**kwargs):
    kwargs.setdefault('archive', 'description')
    return field('comments', 'Comments', 'textarea', **kwargs)


def sample_mask(**kwargs):
    """
    The samples a film step covers, as sample choices: a sample under a sample
    mask is unticked and gets no film from the step.
    """
    return field(
        'samples',
        'Samples covered',
        'sample_mask',
        archive=None,
        help='Untick the samples shielded by a sample mask: only the ticked '
        'samples get the film of this step.',
        **kwargs,
    )


def step_comments():
    """Comments of a process step: `comment` of the native step."""
    return comments(archive='comment')


def select(key, label, options, default=None, **kwargs):
    return field(
        key,
        label,
        'select',
        options=list(options),
        default=default or options[0],
        **kwargs,
    )
