// Tests of building the page (static/dom.js). Run with `npm test`.
import assert from 'node:assert/strict';
import {test} from 'node:test';

import {setChildren} from '../../src/differ_pld4e_schemas/dashboards/common/static/dom.js';

test('setChildren skips empty slots, which replaceChildren would show as "null"', () => {
  const given = [];
  const node = {replaceChildren: (...children) => given.push(children)};
  setChildren(node, 'summary', null, undefined, false, 0, '', ['links', null, 'more']);
  assert.deepEqual(given, [['summary', 0, '', 'links', 'more']]);
});
