/* Service worker. Content scripts on chatgpt.com cannot call localhost (CORS and Private Network
 * Access), so every request to the JEV server goes through here. Prompt text is never stored or
 * logged. */
importScripts('content/shared.js');

var DEFAULTS = { serverUrl: JEVShared.DEFAULT_SERVER, useLaya: false };

async function settings() {
  var s = await chrome.storage.local.get(DEFAULTS);
  var v = JEVShared.validateServerUrl(s.serverUrl);
  return { serverUrl: v.ok ? v.url : DEFAULTS.serverUrl, useLaya: !!s.useLaya, urlError: v.ok ? null : v.error };
}

async function call(path, init, timeoutMs) {
  var s = await settings();
  var ctrl = new AbortController();
  var timer = setTimeout(function () { ctrl.abort(); }, timeoutMs || 30000);
  try {
    var res = await fetch(s.serverUrl + path, Object.assign({ signal: ctrl.signal, cache: 'no-store' }, init));
    var body = null;
    try { body = await res.json(); } catch (e) { /* not JSON */ }
    if (!res.ok) {
      var detail = body && typeof body.detail === 'string' ? body.detail : 'HTTP ' + res.status;
      return { ok: false, code: 'http', status: res.status, error: JEVShared.describeError('http', detail) };
    }
    return { ok: true, data: body, serverUrl: s.serverUrl, useLaya: s.useLaya };
  } catch (e) {
    var code = e && e.name === 'AbortError' ? 'timeout' : 'network';
    return { ok: false, code: code, error: JEVShared.describeError(code), serverUrl: s.serverUrl };
  } finally {
    clearTimeout(timer);
  }
}

chrome.runtime.onMessage.addListener(function (msg, sender, sendResponse) {
  if (!msg || typeof msg.type !== 'string') return false;
  if (msg.type === 'jev:analyze') {
    var t = JEVShared.truncatePrompt(msg.prompt || '');
    settings().then(function (s) {
      var laya = typeof msg.laya === 'boolean' ? msg.laya : s.useLaya;
      return call('/api/prompt/decisions', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ prompt: t.text, laya: laya })
      }, laya ? 60000 : 20000).then(function (r) {
        r.truncated = t.truncated;
        r.useLaya = laya;
        sendResponse(r);
      });
    });
    return true; // async response
  }
  if (msg.type === 'jev:health') {
    call('/api/prompt/health', { method: 'GET' }, 5000).then(sendResponse);
    return true;
  }
  if (msg.type === 'jev:settings') {
    settings().then(sendResponse);
    return true;
  }
  return false;
});

chrome.commands.onCommand.addListener(function (command) {
  if (command !== 'jev-run') return;
  chrome.tabs.query({ active: true, currentWindow: true }, function (tabs) {
    if (tabs[0] && tabs[0].id != null) chrome.tabs.sendMessage(tabs[0].id, { type: 'jev:run' }, function () {
      void chrome.runtime.lastError; // tab without the content script: ignore
    });
  });
});
