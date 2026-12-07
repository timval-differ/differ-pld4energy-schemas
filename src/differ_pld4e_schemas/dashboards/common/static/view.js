// @ts-check
/*
 * The page around the fields: problems and navigation, the start page, and the
 * sections, lists and steps of the form.
 */

import {GUI} from './config.js';
import {el} from './dom.js';
import {renderFileCharts} from './charts.js';
import {displayName, parsePending} from './files.js';
import {formatNumber} from './util.js';
import {
  askConfirm, logbookItem, newLogbook, newSubstrateDialog, newTargetDialog, openLogbook, openLogbookDialog,
  recipeDialog,
} from './dialogs.js';
import {findDrafts, openNomadDraft} from './drafts.js';
import {
  awaitingData, awaitingTechniques, CHOICE_KINDS, choiceOptions, fileThumbnail, fillSelect, releaseImages,
  removeFile, renderFields, renderSampleMask, renderStepChoices,
} from './fields.js';
import {changed, errorsFor, newItem, section, syncMasks} from './form.js';
import {databaseCard, databaseUpload, loadReferences, refName, searchEntries} from './lookups.js';
import {displayValue} from './report.js';
import {renderSave, updateSaveState} from './save.js';
import {
  app, client, compute, evaluate, fileSources, madeHere, sampleId, sampleName, sectionRequirement,
  showBanner, stepTimeWarnings,
} from './state.js';

function sectionShown(path) {
  return app.shown.has(path.split('.')[0]);
}

export function refresh() {
  releaseImages();
  const root = app.form;
  const byPath = new Map();
  for (const error of app.errors) if (!byPath.has(error.path)) byPath.set(error.path, error.message);
  // Warnings show at once, without waiting for the field to be touched.
  const warnings = new Map(stepTimeWarnings(root).map((w) => [w.path, w.message]));
  const grids = new Set();
  for (const r of app.rendered) {
    const visible = evaluate(r.field.visible_if, r.local, root);
    r.wrap.hidden = !visible;
    grids.add(r.grid);
    const kind = r.field.kind;
    const value = r.local[r.field.key];
    if (CHOICE_KINDS.includes(kind) && document.activeElement !== r.input) {
      fillSelect(r.input, choiceOptions(r.field, r.local), value, r.field);
    }
    if (kind === 'computed') {
      const computed = compute(r.field.compute, r.local, root);
      r.input.textContent = computed === null ? '–'
        : (typeof computed === 'number' ? `${formatNumber(computed)} ${r.field.unit_label || ''}` : computed);
    }
    if (kind === 'files') {
      r.fileList.replaceChildren(...(value || []).map((name, index) => el('div', {class: 'file-row'},
        fileThumbnail(name),
        el('span', {class: 'file-name'}, displayName(name)),
        el('span', {class: 'file-pending'}, parsePending(name) ? 'uploaded on save' : ''),
        el('button', {
          type: 'button', class: 'btn btn-text btn-icon btn-danger', title: 'Remove file',
          onclick: () => removeFile(r.local, r.field.key, r.path, index),
        }, '✕'))));
      if (!(value || []).length) r.fileList.append(el('span', {class: 'muted'}, 'No files added'));
      if (r.charts && visible) renderFileCharts(r, value, fileSources());
    }
    if (kind === 'step_choice') renderStepChoices(r);
    if (kind === 'sample_mask') renderSampleMask(r);
    if (r.field.required && r.field.required_if) {
      const label = r.wrap.querySelector('label');
      if (label) label.classList.toggle('required', evaluate(r.field.required_if, r.local, root));
    }
    if (r.field.reference) {
      const found = app.refs[r.field.reference].find((t) => t.ref === value);
      r.helper.textContent = found ? found.info : (r.field.help || '');
    }
    if (r.path.startsWith('in_situ.') && kind === 'bool') {
      r.helper.textContent = value && awaitingData(r.field.key, r.local)
        ? 'Awaiting data: add the files now or later, by opening the saved logbook.' : '';
    }
    const message = visible ? byPath.get(r.path) : null;
    const show = message && (app.touched.has(r.path) || sectionShown(r.path));
    const warning = !show && visible ? warnings.get(r.path) : null;
    r.wrap.classList.toggle('invalid', Boolean(show));
    r.wrap.classList.toggle('warning', Boolean(warning));
    r.error.textContent = show ? message : (warning || '');
  }
  for (const grid of grids) {
    if (grid.fieldset) grid.fieldset.hidden = [...grid.children].every((c) => c.hidden);
  }
  for (const box of /** @type {NodeListOf<HTMLElement>} */ (document.querySelectorAll('[data-list-errors]'))) {
    const key = box.getAttribute('data-list-errors');
    const messages = app.errors.filter((e) => e.path === key).map((e) => e.message);
    box.hidden = !messages.length || !sectionShown(key);
    box.textContent = messages.join(' ');
  }
  for (const badge of document.querySelectorAll('[data-item-errors]')) {
    const count = errorsFor(badge.getAttribute('data-item-errors')).length;
    badge.textContent = count ? `${count} to do` : 'complete';
    badge.className = 'badge ' + (count ? 'todo' : 'done');
  }
  for (const title of document.querySelectorAll('[data-item-title]')) {
    title.textContent = itemTitle(title.getAttribute('data-item-title'));
  }
  renderNav();
  renderChips();
  if (app.current === 'save') updateSaveState();
}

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

function renderChips() {
  const system = app.form.run.system;
  const chip = document.getElementById('system-chip');
  chip.hidden = !system;
  chip.textContent = system || '';
  const mode = document.getElementById('mode-chip');
  mode.hidden = !app.edit && !app.draft;
  mode.textContent = app.edit ? 'Saved logbook' : (app.draft ? 'Draft' : '');
  mode.title = app.edit ? `Editing ${app.edit.mainfile}; saving overwrites it.` : (app.draft ? app.draft.path : '');
  const home = app.current === 'home';
  chip.hidden = home || !system;
  mode.hidden = home || mode.hidden;
  document.getElementById('btn-draft-save').hidden = home;
  document.getElementById('btn-pdf').hidden = home;
  document.getElementById('btn-home').hidden = home;
}

export function navSections() {
  return [...app.spec.sections.map((s) => ({key: s.key, title: s.title})), {key: 'save', title: 'Review and save'}];
}

const REQUIREMENT_NOTES = {
  none: 'Not needed for these process steps: it is only logged when a step needs it. '
    + 'What you enter here is not saved.',
  optional: 'Optional for these process steps: fill it in if it applies.',
};

function requirementNote(level) {
  return level === 'none' && client().requirement_note ? client().requirement_note : REQUIREMENT_NOTES[level];
}

function renderNav() {
  const nav = document.getElementById('nav');
  const items = navSections().map((s, index) => {
    const level = s.key === 'save' ? 'required' : sectionRequirement(section(s.key), app.form);
    const count = s.key === 'save' ? app.errors.length : errorsFor(s.key).length;
    let state = s.key === 'save' ? (count ? '' : 'done') : (count ? 'todo' : 'done');
    if (level === 'none') state = 'skipped';
    return el('li', {}, el('button', {
      type: 'button', class: (s.key === app.current ? 'active' : '') + (level === 'none' ? ' not-needed' : ''),
      onclick: () => go(s.key),
      title: level === 'required' ? '' : requirementNote(level),
    }, el('span', {class: 'nav-index ' + state}, state === 'done' ? '✓' : (state === 'skipped' ? '–' : String(index + 1))),
    el('span', {class: 'nav-title'}, s.title,
      level === 'none' ? el('span', {class: 'nav-note'}, 'not needed') : null,
      level === 'optional' ? el('span', {class: 'nav-note'}, 'optional') : null),
    count && s.key !== 'save' ? el('span', {class: 'nav-count'}, String(count)) : null));
  });
  nav.replaceChildren(...items);
  const keys = navSections().map((s) => s.key);
  const position = keys.indexOf(app.current);
  /** @type {HTMLButtonElement} */ (document.getElementById('btn-prev')).disabled = position <= 0;
  const next = document.getElementById('btn-next');
  next.hidden = position >= keys.length - 1;
}


export function go(key, focusPath) {
  if (key !== app.current && (key === 'targets' || key === 'samples') && Date.now() - app.referencesLoadedAt > 30000) {
    app.referencesLoadedAt = Date.now();
    loadReferences();
  }
  app.current = key;
  window.history.replaceState(null, '', key === 'home' ? window.location.pathname : '#' + key);
  render();
  window.scrollTo(0, 0);
  if (focusPath) {
    const target = document.querySelector(`[data-path="${focusPath}"]`);
    if (target) {
      const item = target.closest('.item-card');
      if (item && item.classList.contains('collapsed')) {
        const header = /** @type {HTMLElement} */ (item.querySelector('.item-header'));
        header.click();
      }
      target.scrollIntoView({block: 'center'});
      const input = /** @type {HTMLElement | null} */ (target.querySelector('input, select, textarea'));
      if (input) input.focus();
    }
  }
}

export function render() {
  if (app.form) syncMasks();
  app.rendered = [];
  const container = document.getElementById('section');
  container.replaceChildren();
  document.body.classList.toggle('home', app.current === 'home');
  if (app.current === 'home') renderHome(container);
  else if (app.current === 'save') renderSave(container);
  else {
    const s = section(app.current);
    if (s.kind === 'object') renderObject(container, s);
    else if (s.kind === 'list') renderList(container, s);
    else renderSteps(container, s);
  }
  refresh();
}

export function runLabel(form) {
  const run = (form && form.run) || {};
  const when = [run.date, run.time].filter(Boolean).join(' ');
  return [run.system || 'No system chosen yet', when, run.name].filter(Boolean).join(' · ');
}

/* Starting or opening another logbook replaces the one in the form. */
export async function confirmReplace() {
  if (app.saving) {
    showBanner('Wait until the save is finished.', 'error');
    return false;
  }
  return !app.started || askConfirm('Replace the logbook in the form?',
    `Replace the logbook you are working on (${runLabel(app.form)})? `
    + 'What is not saved as a draft or logbook is lost.', 'Replace');
}

function entryList(id, empty) {
  return el('ul', {class: 'pick-list home-list', id}, el('li', {class: 'muted'}, empty));
}

function fillEntryList(id, entries, empty, onPick) {
  const list = document.getElementById(id);
  if (!list) return; // the start page was left meanwhile
  list.replaceChildren(...(entries.length ? entries.map((e) => el('li', {}, el('button', {
    type: 'button', onclick: () => onPick(e),
  }, e.title, el('span', {class: 'sub'}, e.sub)))) : [el('li', {class: 'muted'}, empty)]));
}

function renderHome(container) {
  const intro = el('div', {class: 'card'},
    el('h1', {}, client().title),
    el('p', {class: 'section-intro'}, client().intro),
    el('div', {class: 'btn-row'},
      el('button', {type: 'button', class: 'btn btn-contained', onclick: () => newLogbook(false)}, 'New logbook'),
      app.started ? el('button', {type: 'button', class: 'btn btn-outlined', onclick: () => go('run')},
        'Continue current logbook') : null));
  if (app.started) {
    const where = app.edit ? `Saved logbook ${app.edit.mainfile}`
      : (app.draft ? `Draft ${app.draft.path}` : 'Not saved yet: kept in this browser only');
    intro.append(el('div', {class: 'info'}, el('strong', {}, 'Current logbook: '), runLabel(app.form), el('br'), where));
  }
  const drafts = el('div', {class: 'card'},
    el('h2', {}, 'Drafts'),
    el('p', {class: 'muted small'}, 'Unfinished runs kept in your uploads, to continue on any computer. '
      + 'They only count as logged once the logbook is saved.'),
    entryList('home-drafts', app.user ? 'Looking for drafts…' : 'Log in to NOMAD to see your drafts.'));
  const recent = el('div', {class: 'card'},
    el('h2', {}, 'Recent logbooks'),
    entryList('home-recent', app.user ? 'Loading…' : 'Log in to NOMAD to see your logbooks.'),
    el('div', {class: 'btn-row'},
      el('button', {type: 'button', class: 'btn btn-text', onclick: openLogbookDialog}, 'Find a logbook…')));
  container.append(intro, databaseCard(), el('div', {class: 'home-grid'}, drafts, recent));
  if (!app.user) return;
  findDrafts().then(
    (entries) => fillEntryList('home-drafts', entries, 'No drafts.', (e) => openNomadDraft(e.uploadId, e.path, e.stored)),
    (e) => fillEntryList('home-drafts', [], 'Could not look for drafts: ' + e.message),
  );
  searchEntries(Object.values(app.spec.logbook_sections), null, {owner: 'user', pageSize: 8}).then(
    (entries) => fillEntryList('home-recent', entries.map(logbookItem), 'No logbooks yet.', openLogbook),
    (e) => fillEntryList('home-recent', [], 'Could not load logbooks: ' + e.message),
  );
}

function sectionHeader(s, intro) {
  const level = sectionRequirement(s, app.form);
  return [
    el('h1', {}, s.title),
    intro ? el('p', {class: 'section-intro'}, intro) : null,
    level === 'required' ? null : el('div', {class: 'info requirement-' + level}, requirementNote(level)),
  ];
}

function renderObject(container, s) {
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

function renderList(container, s) {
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

function renderSteps(container, s) {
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
