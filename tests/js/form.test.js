// Tests of upgrading drafts kept from an earlier form (static/form.js). Run with `npm test`.
import assert from 'node:assert/strict';
import {test} from 'node:test';

import {upgradeForm} from '../../src/differ_pld4e_schemas/dashboards/common/static/form.js';
import {app} from '../../src/differ_pld4e_schemas/dashboards/common/static/state.js';

const textarea = (key) => ({key, label: key, kind: 'textarea'});

function useSpec(sections) {
  app.spec = {sections};
}

const CHAMBER = {key: 'chamber', kind: 'object', fields: [textarea('comments')]};

test('the general comments of an older sputter draft move to the system details', () => {
  useSpec([CHAMBER]);
  const form = upgradeForm({chamber: {}, comments: {comments: 'Ta and Ti'}});
  assert.equal(form.chamber.comments, 'Ta and Ti');
  assert.equal('comments' in form, false);
});

test('a draft without system details gets them, with the comments', () => {
  useSpec([{key: 'chamber', kind: 'object', fields: [textarea('comments'), {key: 'mask_used', kind: 'bool'}]}]);
  const form = upgradeForm({chamber: null, comments: {comments: 'Ta and Ti'}});
  assert.deepEqual(form.chamber, {comments: 'Ta and Ti', mask_used: false});
});

test('comments already in the system details are kept', () => {
  useSpec([CHAMBER]);
  const form = upgradeForm({chamber: {comments: 'newer'}, comments: {comments: 'older'}});
  assert.equal(form.chamber.comments, 'newer');
  assert.equal('comments' in form, false);
});

test('a form with a general comments section keeps it', () => {
  useSpec([CHAMBER, {key: 'comments', kind: 'object', fields: [textarea('comments')]}]);
  const form = upgradeForm({chamber: {}, comments: {comments: 'stays'}});
  assert.deepEqual(form.comments, {comments: 'stays'});
  assert.equal(form.chamber.comments, undefined);
});
