// Tests of the checks around saving a logbook (static/save.js), with a
// stand-in for fetch. Run with `npm test`.
import assert from 'node:assert/strict';
import {afterEach, describe, test} from 'node:test';

import {
  checkArchiveResult, checkSession, describeError,
} from '../../src/differ_pld4e_schemas/dashboards/common/static/save.js';
import {app} from '../../src/differ_pld4e_schemas/dashboards/common/static/state.js';

const realFetch = globalThis.fetch;
afterEach(() => { globalThis.fetch = realFetch; });

function answer(status, body) {
  globalThis.fetch = async () => new Response(body, {status});
}

describe('the answer of api/archive', () => {
  const files = [{file_name: 'a.archive.json'}];

  test('with the files of a logbook it is saved', () => {
    assert.doesNotThrow(() => checkArchiveResult({errors: [], logbook_file: 'a.archive.json', files}));
  });

  test('problems the server found stop the save, each named', () => {
    assert.throws(
      () => checkArchiveResult({errors: [{path: 'run.date', message: 'Required.'}], files: []}),
      /The server found problems: run\.date: Required\./,
    );
  });

  test('an answer without a logbook stops the save', () => {
    for (const result of [{errors: []}, {logbook_file: 'a.archive.json', files: []},
      {logbook_file: 'a.archive.json', files: 'x'}, {files}]) {
      assert.throws(() => checkArchiveResult(result), /no logbook to save/, JSON.stringify(result));
    }
  });
});

describe('the session, checked before anything is written', () => {
  test('a valid session passes', async () => {
    answer(200, '{"name": "A"}');
    await checkSession();
  });

  test('an expired session asks to log in again, and keeps the form', async () => {
    answer(401, '{"detail": "Not authenticated"}');
    await assert.rejects(checkSession('open the draft again'),
      /session has expired.*then open the draft again: the form is kept/);
  });

  test('other errors are passed on as they are', async () => {
    answer(500, '{"detail": "Internal error"}');
    await assert.rejects(checkSession(), {message: 'Internal error', status: 500});
  });
});

describe('problems shown on the save page', () => {
  test('a field is named with its section and its label', () => {
    app.spec = {sections: [{key: 'run', title: 'Run', kind: 'object', fields: [
      {key: 'date', label: 'Date'},
      {key: 'mode', label: 'Mode', group: 'Laser'},
    ]}]};
    assert.deepEqual(describeError({path: 'run.date', message: 'Required.'}),
      {where: 'Run › Date', message: 'Required.', section: 'run'});
    assert.deepEqual(describeError({path: 'run.mode', message: 'Required.'}),
      {where: 'Run › Laser › Mode', message: 'Required.', section: 'run'});
  });

  test('a path outside the form keeps only its message', () => {
    app.spec = {sections: []};
    assert.equal(describeError({path: 'logbook_file', message: 'Save it as a new file.'}),
      'Save it as a new file.');
  });
});
