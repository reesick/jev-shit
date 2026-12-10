(function () {
  var dot = document.getElementById('dot');
  var status = document.getElementById('status');
  var detail = document.getElementById('detail');
  document.getElementById('opts').addEventListener('click', function (e) {
    e.preventDefault();
    chrome.runtime.openOptionsPage();
  });
  chrome.runtime.sendMessage({ type: 'jev:health' }, function (res) {
    void chrome.runtime.lastError;
    if (res && res.ok && res.data.model_ready) {
      dot.className = 'dot ok';
      status.textContent = 'JEV server is running';
      detail.textContent = res.serverUrl;
    } else if (res && res.ok) {
      dot.className = 'dot bad';
      status.textContent = 'Server is up, but the JEV model is not loaded';
      detail.textContent = 'Run the experiment once, then restart the server.';
    } else {
      dot.className = 'dot bad';
      status.textContent = 'Cannot reach the JEV server';
      detail.textContent = (res && res.serverUrl ? res.serverUrl + '. ' : '') + 'Start it with: uv run jev-lab';
    }
  });
})();
