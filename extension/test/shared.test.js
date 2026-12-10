const test = require('node:test');
const assert = require('node:assert/strict');
const S = require('../content/shared.js');
const C = require('./cases.js');

test('validateServerUrl accepts only local http origins', () => {
  for (const [input, ok, url] of C.serverUrls) {
    const r = S.validateServerUrl(input);
    assert.equal(r.ok, ok, `input ${JSON.stringify(input)}`);
    if (ok) assert.equal(r.url, url);
    else assert.ok(r.error && r.error.length > 5);
  }
});

test('stripBlock removes a previously inserted block and normalises newlines', () => {
  for (const [input, want] of C.strip) assert.equal(S.stripBlock(input), want, JSON.stringify(input));
});

test('appendBlock puts the block after the user text and never stacks two blocks', () => {
  assert.equal(S.appendBlock(C.append[0][0], C.BLOCK), C.append[0][1]);
  assert.equal(S.appendBlock(C.append[1][0], C.BLOCK), C.append[1][1]);
  assert.equal(S.appendBlock(C.append[2][0], C.BLOCK), C.append[2][1]);
  const twice = S.appendBlock(S.appendBlock('q', C.BLOCK), C.BLOCK);
  assert.equal(twice.split(S.START).length - 1, 1);
});

test('hasBlock detects the marker', () => {
  assert.equal(S.hasBlock('x ' + C.BLOCK), true);
  assert.equal(S.hasBlock('plain'), false);
});

test('truncatePrompt cuts at the limit and strips an old block first', () => {
  const long = 'a'.repeat(S.MAX_PROMPT_CHARS + 50);
  const r = S.truncatePrompt(long);
  assert.equal(r.text.length, S.MAX_PROMPT_CHARS);
  assert.equal(r.truncated, true);
  const ok = S.truncatePrompt('hi\n\n' + C.BLOCK);
  assert.deepEqual(ok, { text: 'hi', truncated: false });
});

test('readComposer reads textarea.value and contenteditable innerText', () => {
  assert.equal(S.readComposer({ tagName: 'TEXTAREA', value: 'a\r\nb  ' }), 'a\nb');
  assert.equal(S.readComposer({ tagName: 'DIV', innerText: 'x\n\n\n\ny\n' }), 'x\n\ny');
  assert.equal(S.readComposer({ tagName: 'DIV', textContent: 'fallback' }), 'fallback');
  assert.equal(S.readComposer(null), '');
});

test('describeError gives a usable message for each failure kind', () => {
  assert.match(S.describeError('network'), /uv run jev-lab/);
  assert.match(S.describeError('timeout'), /too long/);
  assert.equal(S.describeError('http', 'Prompt too big'), 'Prompt too big');
});
