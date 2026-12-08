/*
 * The page around the fields: problems shown on the page, rendering the current
 * section and the start page. The navigation is in nav.js, the sections, lists
 * and steps of the form in sections.js.
 */

import {CHOICE_KINDS, awaitingData, choiceOptions, fileThumbnail, fillSelect, releaseImages, removeFile, renderSampleMask, renderStepChoices} from './fields.js';
import {app, client, compute, evaluate, fileSources, stepTimeWarnings} from './state.js';
import {askConfirm, logbookItem, newLogbook, openLogbook, openLogbookDialog} from './dialogs.js';
import {databaseCard, searchEntries} from './lookups.js';
import {displayName, parsePending} from './files.js';
import {el} from './dom.js';
import {errorsFor, section, syncMasks} from './form.js';
import {findDrafts, openNomadDraft} from './drafts.js';
import {formatNumber} from './util.js';
import {go, renderChips, renderNav} from './nav.js';
import {itemTitle, renderList, renderObject, renderSteps} from './sections.js';
import {renderFileCharts} from './charts.js';
import {renderSave, updateSaveState} from './save.js';
import {showBanner} from './banner.js';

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
  for (const box of document.querySelectorAll('[data-list-errors]')) {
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
