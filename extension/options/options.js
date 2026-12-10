(function () {
  var S = window.JEVShared;
  var url = document.getElementById('url');
  var laya = document.getElementById('laya');
  var msg = document.getElementById('msg');
  function say(text, cls) { msg.textContent = text; msg.className = cls || ''; }

  chrome.storage.local.get({ serverUrl: S.DEFAULT_SERVER, useLaya: false }, function (s) {
    url.value = s.serverUrl;
    laya.checked = !!s.useLaya;
  });

  document.getElementById('save').addEventListener('click', function () {
    var v = S.validateServerUrl(url.value);
    if (!v.ok) { say(v.error, 'err'); return; }
    var pattern = v.url + '/*';
    // Must run inside this click handler: chrome.permissions.request needs a user gesture.
    chrome.permissions.contains({ origins: [pattern] }, function (has) {
      function store() {
        chrome.storage.local.set({ serverUrl: v.url, useLaya: laya.checked }, function () {
          url.value = v.url;
          say('Saved. The extension will use ' + v.url + '.', 'good');
        });
      }
      if (has) return store();
      chrome.permissions.request({ origins: [pattern] }, function (granted) {
        if (granted) store();
        else say('Chrome needs your permission to contact ' + v.url + '. Nothing was saved.', 'err');
      });
    });
  });
})();
