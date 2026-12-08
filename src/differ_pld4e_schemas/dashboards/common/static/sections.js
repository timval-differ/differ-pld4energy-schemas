/*
 * The sections of the form: an object section, a list of items and the process
 * steps.
 */

import {GUI} from './config.js';
import {app, client, madeHere, sampleId, sampleName, sectionRequirement} from './state.js';
import {askConfirm, newSubstrateDialog, newTargetDialog, recipeDialog} from './dialogs.js';
import {awaitingTechniques, renderFields} from './fields.js';
import {changed, newItem, section} from './form.js';
import {databaseUpload, loadReferences, refName} from './lookups.js';
import {displayValue} from './report.js';
import {el} from './dom.js';
import {render} from './view.js';
import {requirementNote} from './nav.js';

export function itemTitle(path) {
  const [key, index] = path.split('.');
  const item = app.form[key][Number(index)];
  const s = section(key);
  if (!item) return '';
  if (key === 'steps') return `${Number(index) + 1}. ${s.variants[item.type].label}`;
  if (key === 'targets') {
    return `${s.item_label} ${Number(index) + 1}` + (item.target ? `: ${refName('target', item.target)}` : '');
  }
  if (key === 'samples') {
    const name = sampleId(item, app.form) || sampleName(item, app.form);
    return `${s.item_label} ${Number(index) + 1}` + (name ? `: ${name}` : '');
  }
  if (key === 'in_situ') {
    const field = s.fields.find((f) => f.kind === 'sample_choice');
    const sample = field && displayValue(field, item);
    return `${s.item_label} ${Number(index) + 1}` + (sample ? `: ${sample}` : '');
  }
  return `${s.item_label} ${Number(index) + 1}`;
}

function sectionHeader(s, intro) {
  const level = sectionRequirement(s, app.form);
  return [
    el('h1', {}, s.title),
    intro ? el('p', {class: 'section-intro'}, intro) : null,
    level === 'required' ? null : el('div', {class: 'info requirement-' + level}, requirementNote(level)),
  ];
}

export function renderObject(container, s) {
  const card = el('div', {class: 'card'}, sectionHeader(s));
  if (s.intro) card.append(el('div', {class: 'info'}, s.intro));
  if (s.key === 'run' && app.form.recipe) {
    card.append(el('div', {class: 'info'}, 'The process steps were loaded from a recipe.'));
  }
  renderFields(card, s.fields, app.form[s.key], s.key);
  container.append(card);
}

function moveItem(list, index, offset) {
  const target = index + offset;
  if (target < 0 || target >= list.length) return;
  [list[index], list[target]] = [list[target], list[index]];
  changed();
  render();
}

function removeItem(list, index) {
  list.splice(index, 1);
  changed();
  render();
}

function itemCard(s, list, index, bodyFill, options = {}) {
  const item = list[index];
  const path = `${s.key}.${index}`;
  const collapsed = options.collapsible && app.collapsed.has(item.uid);
  const body = el('div', {class: 'item-body'});
  const header = el('div', {class: 'item-header'},
    el('h2', {'data-item-title': path}, itemTitle(path)),
    el('span', {class: 'badge', 'data-item-errors': path}),
    options.movable ? el('button', {type: 'button', class: 'btn btn-text btn-icon', title: 'Move up', disabled: index === 0, onclick: (e) => { e.stopPropagation(); moveItem(list, index, -1); }}, '↑') : null,
    options.movable ? el('button', {type: 'button', class: 'btn btn-text btn-icon', title: 'Move down', disabled: index === list.length - 1, onclick: (e) => { e.stopPropagation(); moveItem(list, index, 1); }}, '↓') : null,
    el('button', {type: 'button', class: 'btn btn-text btn-danger', onclick: (e) => { e.stopPropagation(); removeItem(list, index); }}, 'Remove'));
  const card = el('div', {class: 'item-card' + (collapsed ? ' collapsed' : '')}, header, body);
  if (options.collapsible) {
    header.style.cursor = 'pointer';
    header.title = 'Show or hide';
    header.addEventListener('click', () => {
      card.classList.toggle('collapsed');
      if (card.classList.contains('collapsed')) app.collapsed.add(item.uid);
      else app.collapsed.delete(item.uid);
    });
  }
  bodyFill(body, item, path);
  return card;
}

/* "How many": adds or removes new samples at the end of the list. */
function countControl(s, list) {
  const count = list.filter(madeHere).length;
  const input = el('input', {type: 'number', min: 0, max: 99, value: count, class: 'count-input'});
  const apply = async () => {
    const wanted = Math.max(0, Math.min(99, Number(input.value) || 0));
    let made = list.filter(madeHere);
    while (made.length < wanted) {
      list.push(newItem(s));
      made = list.filter(madeHere);
    }
    const extra = made.slice(wanted);
    const filled = extra.filter((item) => item.substrate || (item.layers || []).length || item.comments);
    if (filled.length && !(await askConfirm('Remove samples?',
      `Remove ${extra.length} sample(s), of which ${filled.length} filled in?`, 'Remove'))) {
      input.value = made.length;
      return;
    }
    for (const item of extra) list.splice(list.indexOf(item), 1);
    changed();
    render();
  };
  return el('div', {class: 'count-row'},
    el('label', {}, `Number of new and external samples`), input,
    el('button', {type: 'button', class: 'btn btn-outlined', onclick: apply}, 'Set'));
}

export function renderList(container, s) {
  const intro = s.intro || (s.key === 'targets'
    ? 'Select the targets that are in the system and enter their target number for this run.' : '');
  const card = el('div', {class: 'card'}, sectionHeader(s, intro), el('div', {class: 'list-error', 'data-list-errors': s.key}));
  const list = app.form[s.key];
  if (s.count_control) card.append(countControl(s, list));
  if (s.key === 'in_situ' && awaitingTechniques(app.form).length) {
    card.append(el('div', {class: 'info'},
      `Awaiting data: ${awaitingTechniques(app.form).join(', ')}. The logbook can be saved without them.`));
  }
  list.forEach((item, index) => {
    card.append(itemCard(s, list, index, (body, it, path) => renderFields(body, s.fields, it, path)));
  });
  const actions = el('div', {class: 'btn-row'}, el('button', {
    type: 'button', class: 'btn btn-outlined',
    onclick: () => { list.push(newItem(s)); changed(); render(); },
  }, `+ Add ${s.item_label.toLowerCase()}`));
  // Only maintainers add targets and substrates, in the database upload.
  // Without a `target_entry` targets are only added in NOMAD itself.
  const database = databaseUpload();
  const usesDatabase = s.key === 'targets' || s.key === 'samples';
  if (app.maintainer && database) {
    if (s.key === 'samples') {
      actions.append(el('button', {type: 'button', class: 'btn btn-text', onclick: newSubstrateDialog}, 'New substrate in the database'));
    }
    if (client().target_entry && usesDatabase) {
      actions.append(el('button', {type: 'button', class: 'btn btn-text', onclick: newTargetDialog}, 'New target in the database'));
    }
  }
  if (database && usesDatabase) {
    actions.append(el('a', {class: 'btn btn-text', href: `${GUI}/projects/${database}`, target: '_blank', rel: 'noopener'},
      app.maintainer ? 'Edit the database in NOMAD' : 'View the database in NOMAD'));
  }
  actions.append(el('button', {type: 'button', class: 'btn btn-text', onclick: loadReferences}, 'Refresh lists'));
  card.append(actions);
  if (usesDatabase && !app.maintainer) {
    card.append(el('p', {class: 'muted small'}, 'Targets and substrates are chosen from the target and '
      + 'substrate database. Is one missing? Ask a maintainer to add it.'
      + (s.key === 'samples' ? ' An external sample on a substrate that is not in the database: '
        + 'leave the substrate empty and describe it under Substrate details.' : '')));
  }
  container.append(card);
}

export function renderSteps(container, s) {
  const card = el('div', {class: 'card'}, sectionHeader(s, s.intro),
    el('div', {class: 'list-error', 'data-list-errors': s.key}));
  const system = app.form.run.system;
  if (!system) {
    card.append(el('div', {class: 'info'}, 'Choose the PVD system under Run first: the fields of the steps depend on it.'));
  } else if ((client().system_notes || {})[system]) {
    card.append(el('div', {class: 'info'}, client().system_notes[system]));
  }
  const list = app.form.steps;
  list.forEach((item, index) => {
    card.append(itemCard(s, list, index,
      (body, it, path) => renderFields(body, s.variants[it.type].fields, it, path),
      {movable: true, collapsible: true}));
  });
  const actions = el('div', {class: 'btn-row'});
  for (const [key, variant] of Object.entries(s.variants)) {
    actions.append(el('button', {
      type: 'button', class: 'btn btn-outlined',
      onclick: () => { list.push(newItem(s, key, list)); changed(); render(); },
    }, `+ ${variant.label}`));
  }
  actions.append(el('button', {type: 'button', class: 'btn btn-text', onclick: recipeDialog},
    'Load steps from a recipe…'));
  card.append(actions);
  container.append(card);
}
