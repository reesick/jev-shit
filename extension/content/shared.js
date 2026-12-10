/* Pure helpers shared by the content script, the service worker and the Node tests.
 * No DOM access except through the element objects passed in. */
(function (root, factory) {
  if (typeof module === 'object' && module.exports) module.exports = factory();
  else root.JEVShared = factory();
})(typeof self !== 'undefined' ? self : this, function () {
  var START = '--- JEV DECISION LAYER';
  var END = '--- END JEV DECISION LAYER ---';
  var MAX_PROMPT_CHARS = 6000; // keep in sync with prompt_api.MAX_PROMPT_CHARS
  var DEFAULT_SERVER = 'http://127.0.0.1:8000';

  function normalize(text) {
    return String(text == null ? '' : text)
      .replace(/\r\n?/g, '\n')
      .replace(/ /g, ' ')
      .replace(/\n{3,}/g, '\n\n');
  }

  function hasBlock(text) {
    return String(text).indexOf(START) !== -1;
  }

  /** The user's own text with any previously inserted JEV block removed. */
  function stripBlock(text) {
    var t = normalize(text);
    var i = t.indexOf(START);
    if (i !== -1) t = t.slice(0, i);
    return t.replace(/\s+$/, '');
  }

  /** User text, a blank line, then the block. Re-running replaces the old block. */
  function appendBlock(userText, block) {
    var base = stripBlock(userText);
    return (base ? base + '\n\n' : '') + String(block).replace(/\s+$/, '');
  }

  function truncatePrompt(text, max) {
    var limit = max || MAX_PROMPT_CHARS;
    var t = stripBlock(text);
    return t.length > limit ? { text: t.slice(0, limit), truncated: true } : { text: t, truncated: false };
  }

  /** Accept only http://127.0.0.1[:port] or http://localhost[:port]; return a normalised origin. */
  function validateServerUrl(input) {
    var u;
    try {
      u = new URL(String(input).trim());
    } catch (e) {
      return { ok: false, error: 'Not a valid URL.' };
    }
    if (u.protocol !== 'http:') return { ok: false, error: 'Use http:// (the server runs on this computer).' };
    if (u.hostname !== '127.0.0.1' && u.hostname !== 'localhost')
      return { ok: false, error: 'Only 127.0.0.1 or localhost is allowed, so your prompt never leaves this computer.' };
    if (u.username || u.password) return { ok: false, error: 'Remove the username and password.' };
    if ((u.pathname !== '/' && u.pathname !== '') || u.search || u.hash)
      return { ok: false, error: 'Give only the address and port, for example http://127.0.0.1:8000.' };
    return { ok: true, url: u.origin };
  }

  function isVisible(el) {
    if (!el) return false;
    if (typeof el.getClientRects === 'function') return el.getClientRects().length > 0;
    return true;
  }

  /** First visible element matching one of the selectors, or null. */
  function findComposer(doc, selectors) {
    for (var i = 0; i < selectors.length; i++) {
      var el;
      try {
        el = doc.querySelector(selectors[i]);
      } catch (e) {
        el = null;
      }
      if (el && isVisible(el)) return el;
    }
    return null;
  }

  function isTextField(el) {
    var n = el && el.tagName ? String(el.tagName).toUpperCase() : '';
    return n === 'TEXTAREA' || n === 'INPUT';
  }

  /** Current text of a textarea or contenteditable composer. */
  function readComposer(el) {
    if (!el) return '';
    var raw = isTextField(el) ? el.value : el.innerText != null ? el.innerText : el.textContent;
    return normalize(raw).replace(/\s+$/, '');
  }

  function describeError(code, detail) {
    if (code === 'network')
      return 'Cannot reach the JEV server. Start it with "uv run jev-lab" and check the address in the extension options.';
    if (code === 'timeout') return 'The JEV server took too long to answer.';
    if (code === 'bad_url') return detail || 'The server address in the options is not allowed.';
    return detail || 'Something went wrong.';
  }

  return {
    START: START,
    END: END,
    MAX_PROMPT_CHARS: MAX_PROMPT_CHARS,
    DEFAULT_SERVER: DEFAULT_SERVER,
    normalize: normalize,
    hasBlock: hasBlock,
    stripBlock: stripBlock,
    appendBlock: appendBlock,
    truncatePrompt: truncatePrompt,
    validateServerUrl: validateServerUrl,
    findComposer: findComposer,
    readComposer: readComposer,
    isTextField: isTextField,
    describeError: describeError
  };
});
