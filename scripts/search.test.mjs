import assert from 'node:assert/strict';
import fs from 'node:fs';
import test from 'node:test';
import vm from 'node:vm';

test('project search handles demonstration cards and resets the directory', () => {
  const cards = [
    { dataset: { search: 'Time Warp Studio IDE' }, textContent: 'Time Warp Studio' },
    { dataset: {}, textContent: 'Project Brassyn video demonstration' },
  ];
  const sections = cards.map((card) => ({ querySelectorAll: () => [card] }));
  const results = {};
  let onInput;
  const query = { value: '', addEventListener: (_, fn) => (onInput = fn) };
  const document = {
    getElementById: (id) => (id === 'search' ? query : results),
    querySelectorAll: () => sections,
  };
  vm.runInNewContext(fs.readFileSync(new URL('../assets/search.js', import.meta.url), 'utf8'), {
    document,
  });

  query.value = '  BRASSYN ';
  onInput();
  assert.equal(cards[0].hidden, true);
  assert.equal(cards[1].hidden, false);
  assert.equal(sections[0].hidden, true);
  assert.equal(results.textContent, '1 matching project across the site.');

  query.value = '';
  onInput();
  assert.ok(cards.every((card) => !card.hidden));
  assert.ok(sections.every((section) => !section.hidden));
  assert.equal(results.textContent, '');
});
