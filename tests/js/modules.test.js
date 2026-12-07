// Tests that the page's modules load. Run with `npm test`.
//
// The page's modules (state.js and those that import it) import each other in
// cycles, which is safe only while nothing but declarations runs when they
// load: top-level code that calls into another page module may run before that
// module is evaluated, depending on which module is loaded first. So each one
// is loaded as the first module, in a Node process of its own. app.js starts
// the page when loaded, which needs a browser: so its imports are run alone,
// in its order, which is the order the browser loads the modules in. Only
// `const`, `let` and `class` can fail this way; functions are hoisted.
import assert from 'node:assert/strict';
import {execFileSync} from 'node:child_process';
import {readdirSync, readFileSync} from 'node:fs';
import {test} from 'node:test';

const STATIC = new URL('../../src/differ_pld4e_schemas/dashboards/common/static/', import.meta.url);

const PAGE_MODULES = readdirSync(STATIC)
  .filter((name) => name.endsWith('.js') && name !== 'app.js')
  .filter((name) => name === 'state.js'
    || /from\s*['"]\.\/state\.js['"]/.test(readFileSync(new URL(name, STATIC), 'utf-8')));

/* Runs `code` as an ES module in a Node process of its own; throws with its stderr if it fails. */
function runModule(code) {
  execFileSync(process.execPath, ['--input-type=module', '-e', code], {
    stdio: ['ignore', 'pipe', 'pipe'],
    timeout: 20000,
  });
}

test('the page modules are found', () => {
  assert.ok(PAGE_MODULES.includes('state.js'));
  assert.ok(PAGE_MODULES.includes('view.js'));
});

for (const name of PAGE_MODULES) {
  test(`${name} loads as the first of the page modules`, () => {
    runModule(`await import(${JSON.stringify(new URL(name, STATIC).href)});`);
  });
}

test('the imports of app.js load in its order', () => {
  const source = readFileSync(new URL('app.js', STATIC), 'utf-8');
  const imports = source.match(/^import\s[\s\S]*?from\s*['"][^'"]+['"];?/gm);
  assert.ok(imports && imports.some((line) => /['"]\.\/state\.js['"]/.test(line)));
  // The same imports with absolute URLs, without the code of app.js that starts the page.
  const absolute = imports.map((line) => line.replace(
    /(['"])(\.\/[^'"]+)\1/,
    (_, quote, path) => JSON.stringify(new URL(path, STATIC).href),
  ));
  runModule(absolute.join('\n'));
});
