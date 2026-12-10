const test = require('node:test');
const assert = require('node:assert/strict');
const S = require('../content/shared.js');
const SEL = require('../content/selectors.js');

// A tiny document: selector -> element (or undefined), with optional visibility.
function fakeDoc(map) {
  return {
    querySelector(sel) {
      if (sel === 'THROW') throw new Error('bad selector');
      return map[sel];
    }
  };
}
const visible = { getClientRects: () => [1] };
const hidden = { getClientRects: () => [] };

test('the primary ChatGPT selector is tried first', () => {
  assert.equal(SEL.composer[0], '#prompt-textarea');
});

test('findComposer returns the first visible match in selector order', () => {
  const a = { ...visible, id: 'a' };
  const b = { ...visible, id: 'b' };
  const doc = fakeDoc({ [SEL.composer[0]]: a, [SEL.composer[1]]: b });
  assert.equal(S.findComposer(doc, SEL.composer), a);
});

test('findComposer falls back past hidden or missing elements', () => {
  const real = { ...visible, id: 'real' };
  const doc = fakeDoc({ [SEL.composer[0]]: hidden, [SEL.composer[2]]: real });
  assert.equal(S.findComposer(doc, SEL.composer), real);
});

test('findComposer survives a throwing selector and returns null when nothing matches', () => {
  assert.equal(S.findComposer(fakeDoc({}), ['THROW', '#nope']), null);
});

test('every selector is a non-empty string', () => {
  for (const group of Object.values(SEL)) for (const s of group) assert.ok(typeof s === 'string' && s.length > 0);
});
