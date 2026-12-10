/* Content script: a JEV button beside the composer, a preview panel, and robust insertion.
 * All UI lives in one shadow root so ChatGPT's CSS cannot touch it and ours cannot leak.
 * Server data is only ever written with textContent, never innerHTML. */
(function () {
  if (window.__jevInjected) return;
  window.__jevInjected = true;

  var S = window.JEVShared;
  var SEL = window.JEVSelectors;
  var host, root, button, panel, state = { busy: false, lastReq: 0, laya: null };

  var CSS = [
    ':host{all:initial}',
    '*{box-sizing:border-box;font-family:Inter,system-ui,-apple-system,"Segoe UI",sans-serif}',
    '.btn{position:fixed;z-index:2147483646;display:none;align-items:center;gap:6px;height:30px;padding:0 11px;border-radius:15px;',
    'border:1px solid rgba(52,211,153,.5);background:#0b1210;color:#34d399;font-size:12px;font-weight:700;letter-spacing:.04em;cursor:pointer;',
    'box-shadow:0 4px 16px rgba(0,0,0,.35)}',
    '.btn:hover{background:#10201b}.btn[disabled]{opacity:.6;cursor:progress}',
    '.dot{width:7px;height:7px;border-radius:50%;background:#34d399}',
    '.panel{position:fixed;z-index:2147483647;right:16px;bottom:96px;width:min(480px,calc(100vw - 32px));max-height:calc(100vh - 140px);',
    'overflow:auto;display:none;flex-direction:column;gap:12px;padding:16px;border-radius:16px;background:#0f1412;color:#e8efec;',
    'border:1px solid rgba(255,255,255,.12);box-shadow:0 18px 60px rgba(0,0,0,.55);font-size:13px;line-height:1.45}',
    '.panel.open{display:flex}',
    'h2{margin:0;font-size:14px;font-weight:700;display:flex;align-items:center;gap:8px}',
    '.tag{font-size:10px;font-weight:700;letter-spacing:.08em;padding:2px 7px;border-radius:99px;background:rgba(52,211,153,.14);color:#34d399}',
    '.sub{color:rgba(232,239,236,.55);font-size:12px}',
    '.dec{border:1px solid rgba(255,255,255,.09);border-radius:10px;padding:9px 11px;background:rgba(255,255,255,.03)}',
    '.dec .top{display:flex;gap:6px;flex-wrap:wrap;align-items:center}',
    '.chip{font:700 10.5px ui-monospace,Consolas,monospace;padding:2px 6px;border-radius:5px;background:rgba(56,189,248,.14);color:#7dd3fc}',
    '.conf{margin-left:auto;font:11px ui-monospace,Consolas,monospace;color:rgba(232,239,236,.6)}',
    '.dec p{margin:5px 0 0}.dec .why{color:rgba(232,239,236,.5);font-size:11.5px}',
    '.ctx{font-size:12px;color:rgba(232,239,236,.75);border-left:2px solid rgba(255,255,255,.15);padding-left:9px;margin:0}',
    '.ctx small{display:block;color:rgba(232,239,236,.4)}',
    '.warn{border:1px solid rgba(245,165,36,.35);background:rgba(245,165,36,.07);color:#fcd9a0;border-radius:10px;padding:9px 11px;font-size:12px}',
    '.err{border:1px solid rgba(244,63,94,.4);background:rgba(244,63,94,.08);color:#fecdd3;border-radius:10px;padding:9px 11px}',
    'textarea{width:100%;min-height:130px;resize:vertical;border-radius:10px;border:1px solid rgba(255,255,255,.14);background:#0a0e0c;',
    'color:#e8efec;padding:9px;font:12px/1.45 ui-monospace,Consolas,monospace}',
    '.row{display:flex;gap:8px;align-items:center;flex-wrap:wrap}.row .grow{flex:1}',
    '.act{height:32px;padding:0 14px;border-radius:9px;border:1px solid rgba(255,255,255,.16);background:transparent;color:#e8efec;font-weight:600;cursor:pointer}',
    '.act.primary{background:#34d399;border-color:#34d399;color:#04140d}.act:hover{filter:brightness(1.12)}',
    'label.chk{display:flex;gap:6px;align-items:center;font-size:12px;color:rgba(232,239,236,.7)}',
    '.spin{width:14px;height:14px;border-radius:50%;border:2px solid rgba(255,255,255,.2);border-top-color:#34d399;animation:s .8s linear infinite}',
    '@keyframes s{to{transform:rotate(360deg)}}',
    '@media (prefers-reduced-motion:reduce){.spin{animation:none}}'
  ].join('');

  function el(tag, cls, text) {
    var n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text != null) n.textContent = text;
    return n;
  }

  function composer() {
    return S.findComposer(document, SEL.composer);
  }

  /* ---------- placement ---------- */
  var raf = 0;
  function place() {
    raf = 0;
    var c = composer();
    if (!c) { button.style.display = 'none'; return; }
    var form = null;
    for (var i = 0; i < SEL.composerForm.length && !form; i++) form = c.closest(SEL.composerForm[i]);
    var r = (form || c).getBoundingClientRect();
    if (!r.width) { button.style.display = 'none'; return; }
    button.style.display = 'inline-flex';
    button.style.top = Math.max(8, r.top - 38) + 'px';
    button.style.left = Math.max(8, Math.min(window.innerWidth - 90, r.right - 84)) + 'px';
  }
  function schedulePlace() {
    if (!raf) raf = requestAnimationFrame(place);
  }

  /* ---------- insertion ---------- */
  function placeCaretAtEnd(node) {
    var sel = window.getSelection();
    var range = document.createRange();
    range.selectNodeContents(node);
    range.collapse(false);
    sel.removeAllRanges();
    sel.addRange(range);
  }
  function selectAll(node) {
    var sel = window.getSelection();
    var range = document.createRange();
    range.selectNodeContents(node);
    sel.removeAllRanges();
    sel.addRange(range);
  }
  function setNativeValue(node, value) {
    var proto = node.tagName === 'TEXTAREA' ? HTMLTextAreaElement.prototype : HTMLInputElement.prototype;
    Object.getOwnPropertyDescriptor(proto, 'value').set.call(node, value); // bypasses React's value tracking
    node.dispatchEvent(new Event('input', { bubbles: true }));
    node.dispatchEvent(new Event('change', { bubbles: true }));
  }
  function wait(ms) { return new Promise(function (r) { setTimeout(r, ms); }); }

  /** Put `block` after the user's own text. Resolves true when it is visible in the composer. */
  async function insert(block) {
    var c = composer();
    if (!c) return false;
    var user = S.readComposer(c);
    var finalText = S.appendBlock(user, block);
    if (S.isTextField(c)) {
      c.focus();
      setNativeValue(c, finalText);
      c.setSelectionRange(finalText.length, finalText.length);
      return S.hasBlock(S.readComposer(c));
    }
    c.focus();
    // Replace everything with user text + block so a re-run swaps the old block instead of stacking.
    var strategies = [
      function () { // 1. synthetic paste: ProseMirror turns text/plain into proper paragraphs
        selectAll(c);
        var dt = new DataTransfer();
        dt.setData('text/plain', finalText);
        c.dispatchEvent(new ClipboardEvent('paste', { clipboardData: dt, bubbles: true, cancelable: true }));
      },
      function () { // 2. execCommand: works on plain contenteditable and most editors
        selectAll(c);
        document.execCommand('insertText', false, finalText);
      },
      function () { // 3. last resort: rebuild paragraphs and tell the editor something changed
        while (c.firstChild) c.removeChild(c.firstChild);
        finalText.split('\n').forEach(function (line) {
          var p = document.createElement('p');
          if (line) p.textContent = line; else p.appendChild(document.createElement('br'));
          c.appendChild(p);
        });
        c.dispatchEvent(new InputEvent('input', { bubbles: true, inputType: 'insertText', data: null }));
      }
    ];
    for (var i = 0; i < strategies.length; i++) {
      try { strategies[i](); } catch (e) { /* try the next */ }
      await wait(60);
      var now = S.readComposer(c);
      if (S.hasBlock(now) && now.indexOf(S.END) !== -1) { placeCaretAtEnd(c); return true; }
    }
    return false;
  }

  /* ---------- panel ---------- */
  function closePanel() {
    panel.classList.remove('open');
    panel.textContent = '';
  }
  function head(title, tag) {
    var h = el('h2', null, title);
    if (tag) h.appendChild(el('span', 'tag', tag));
    return h;
  }
  function renderBusy() {
    panel.textContent = '';
    panel.appendChild(head('JEV is deciding'));
    var row = el('div', 'row');
    row.appendChild(el('div', 'spin'));
    row.appendChild(el('span', 'sub', 'Reading your prompt and consulting the local JEV server.'));
    panel.appendChild(row);
    panel.classList.add('open');
  }
  function renderError(msg) {
    panel.textContent = '';
    panel.appendChild(head('JEV'));
    panel.appendChild(el('div', 'err', msg));
    var row = el('div', 'row');
    var close = el('button', 'act', 'Close');
    close.addEventListener('click', closePanel);
    row.appendChild(close);
    panel.appendChild(row);
    panel.classList.add('open');
  }
  function renderResult(res, prompt) {
    var d = res.data;
    panel.textContent = '';
    panel.appendChild(head('JEV decision layer', 'OPEN-SOURCE MODEL, NOT AN LLM'));
    panel.appendChild(el('div', 'sub', 'Domain: ' + (d.domain || 'none matched') + '  |  ' + d.decisions.length +
      ' decision' + (d.decisions.length === 1 ? '' : 's') + '  |  ' + Math.round(d.meta.latency_ms) + ' ms' +
      (d.meta.laya_used ? '  |  Laya routing' : '')));
    if (res.truncated) panel.appendChild(el('div', 'warn', 'Your prompt is longer than ' + S.MAX_PROMPT_CHARS + ' characters. JEV analysed only the beginning; your full text stays in the box.'));
    if (d.meta.laya_note) panel.appendChild(el('div', 'warn', d.meta.laya_note));

    d.decisions.forEach(function (x, i) {
      var box = el('div', 'dec');
      var top = el('div', 'top');
      top.appendChild(el('b', null, (i + 1) + '.'));
      x.plan.forEach(function (a) { top.appendChild(el('span', 'chip', a)); });
      top.appendChild(el('span', 'conf', Math.round(x.confidence * 100) + '% sure'));
      box.appendChild(top);
      box.appendChild(el('p', null, x.label));
      if (!x.evidence_found) box.appendChild(el('p', 'why', 'No supporting evidence in the JEV knowledge base.'));
      box.appendChild(el('p', 'why', x.reason));
      panel.appendChild(box);
    });
    if (d.context.length) {
      panel.appendChild(el('div', 'sub', 'Context JEV retrieved'));
      d.context.forEach(function (c) {
        var p = el('p', 'ctx', c.text);
        p.appendChild(el('small', null, c.source));
        panel.appendChild(p);
      });
    }
    panel.appendChild(el('div', 'warn', d.disclaimer));

    var ta = el('textarea');
    ta.value = d.rendered;
    ta.setAttribute('aria-label', 'Text that will be added to your prompt');
    panel.appendChild(el('div', 'sub', 'This is exactly what will be added below your prompt. You can edit it.'));
    panel.appendChild(ta);

    var row = el('div', 'row');
    var lab = el('label', 'chk');
    var cb = el('input'); cb.type = 'checkbox'; cb.checked = !!res.useLaya;
    lab.appendChild(cb); lab.appendChild(document.createTextNode('Use Laya domain routing'));
    lab.addEventListener('change', function () { state.laya = cb.checked; run(); });
    row.appendChild(lab);
    row.appendChild(el('span', 'grow'));
    var cancel = el('button', 'act', 'Cancel');
    cancel.addEventListener('click', closePanel);
    var ins = el('button', 'act primary', 'Insert into prompt');
    ins.setAttribute('data-jev', 'insert');
    ins.addEventListener('click', async function () {
      ins.disabled = true;
      var ok = await insert(ta.value);
      if (ok) closePanel();
      else {
        ins.disabled = false;
        panel.insertBefore(el('div', 'err', 'Could not write into the ChatGPT box (its page may have changed). Copy the text above and paste it yourself.'), row);
      }
    });
    row.appendChild(cancel);
    row.appendChild(ins);
    panel.appendChild(row);
    panel.appendChild(el('div', 'sub', 'Your prompt was sent only to ' + res.serverUrl + ' (this computer).'));
    panel.classList.add('open');
    ins.focus();
  }

  /* ---------- run ---------- */
  async function run() {
    if (state.busy) return;
    var c = composer();
    if (!c) { renderError('Click into the ChatGPT message box first.'); return; }
    var text = S.stripBlock(S.readComposer(c));
    if (!text.trim()) { renderError('Type a prompt first, then press the JEV button.'); return; }
    state.busy = true;
    button.disabled = true;
    renderBusy();
    var req = ++state.lastReq;
    try {
      var res = await chrome.runtime.sendMessage({ type: 'jev:analyze', prompt: text, laya: state.laya });
      if (req !== state.lastReq) return;
      if (!res) renderError('The extension did not get an answer. Reload this tab and try again.');
      else if (!res.ok) renderError(res.error);
      else renderResult(res, text);
    } catch (e) {
      renderError('The extension was reloaded. Refresh this tab and try again.');
    } finally {
      state.busy = false;
      button.disabled = false;
    }
  }

  /* ---------- boot ---------- */
  function boot() {
    host = document.createElement('div');
    host.id = 'jev-extension-root';
    root = host.attachShadow({ mode: 'open' });
    var style = document.createElement('style');
    style.textContent = CSS;
    root.appendChild(style);
    button = el('button', 'btn');
    button.setAttribute('data-jev', 'button');
    button.setAttribute('aria-label', 'Add JEV decisions to this prompt');
    button.title = 'Add JEV decisions to this prompt (Alt+Shift+J)';
    button.appendChild(el('span', 'dot'));
    button.appendChild(document.createTextNode('JEV'));
    button.addEventListener('mousedown', function (e) { e.preventDefault(); }); // keep focus in the composer
    button.addEventListener('click', run);
    panel = el('div', 'panel');
    panel.setAttribute('role', 'dialog');
    panel.setAttribute('aria-label', 'JEV decision layer');
    root.appendChild(button);
    root.appendChild(panel);
    document.documentElement.appendChild(host);

    new MutationObserver(schedulePlace).observe(document.documentElement, { childList: true, subtree: true });
    window.addEventListener('resize', schedulePlace);
    window.addEventListener('scroll', schedulePlace, true);
    document.addEventListener('keydown', function (e) {
      if (e.key === 'Escape' && panel.classList.contains('open')) closePanel();
    });
    chrome.runtime.onMessage.addListener(function (msg) {
      if (msg && msg.type === 'jev:run') run();
    });
    place();
  }

  if (document.documentElement) boot();
})();
