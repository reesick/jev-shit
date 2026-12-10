"""
End-to-end check of the Chrome extension: Edge/Chrome loads the unpacked extension, a mock page
imitates the ChatGPT composer, and the real JEV server answers.

Opt-in (slow, needs a Chromium browser): JEV_TEST_E2E=1. Real chatgpt.com is NOT exercised, since
that needs a login; the mock mirrors the selectors assumed in extension/content/selectors.js.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
EXT = ROOT / "extension"
BROWSERS = [
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
]
API_PORT, MOCK_PORT, CDP_PORT = 8012, 8099, 9333

pytestmark = pytest.mark.skipif(
    os.environ.get("JEV_TEST_E2E") != "1", reason="set JEV_TEST_E2E=1 to run the browser test"
)
websockets_sync = pytest.importorskip("websockets.sync.client")


def _browser() -> str:
    for b in BROWSERS:
        if Path(b).exists():
            return b
    pytest.skip("no Edge or Chrome found")


def _wait(url: str, timeout: float = 60) -> None:
    end = time.time() + timeout
    while time.time() < end:
        try:
            urllib.request.urlopen(url, timeout=2).read()
            return
        except Exception:
            time.sleep(0.5)
    raise TimeoutError(url)


class CDP:
    def __init__(self, ws_url: str) -> None:
        self.ws = websockets_sync.connect(ws_url, max_size=None)
        self.n = 0

    def send(self, method: str, **params):
        self.n += 1
        self.ws.send(json.dumps({"id": self.n, "method": method, "params": params}))
        while True:
            msg = json.loads(self.ws.recv(timeout=30))
            if msg.get("id") == self.n:
                if "error" in msg:
                    raise RuntimeError(msg["error"])
                return msg["result"]

    def js(self, expr: str):
        r = self.send("Runtime.evaluate", expression=expr, returnByValue=True, awaitPromise=True)
        return r["result"].get("value")

    def poll(self, expr: str, timeout: float = 30):
        end = time.time() + timeout
        while time.time() < end:
            v = self.js(expr)
            if v:
                return v
            time.sleep(0.4)
        raise TimeoutError(expr)


@pytest.fixture(scope="module")
def stack(tmp_path_factory):
    work = Path(os.environ.get("TMP", str(tmp_path_factory.mktemp("e2e")))) / "jev-ext-e2e"
    if work.exists():
        shutil.rmtree(work, ignore_errors=True)
    shutil.copytree(EXT, work, ignore=shutil.ignore_patterns("dist", "test", "tools"))
    manifest = json.loads((work / "manifest.json").read_text(encoding="utf-8"))
    manifest["content_scripts"][0]["matches"].append(f"http://127.0.0.1:{MOCK_PORT}/*")
    manifest["host_permissions"].append(f"http://127.0.0.1:{API_PORT}/*")
    (work / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    shared = work / "content" / "shared.js"
    shared.write_text(
        shared.read_text(encoding="utf-8").replace("127.0.0.1:8000", f"127.0.0.1:{API_PORT}"),
        encoding="utf-8",
    )
    procs: list[subprocess.Popen] = []
    env = os.environ | {"PYTHONIOENCODING": "utf-8"}
    api = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "jev_cot.lab.server:app", "--port", str(API_PORT)],
        cwd=ROOT,
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    procs.append(api)
    mock = subprocess.Popen(
        [sys.executable, "-m", "http.server", str(MOCK_PORT), "--bind", "127.0.0.1"],
        cwd=EXT / "test" / "mock",
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    procs.append(mock)
    profile = work.parent / "jev-e2e-profile"
    shutil.rmtree(profile, ignore_errors=True)
    browser = subprocess.Popen(
        [
            _browser(),
            "--headless=new",
            "--disable-gpu",
            f"--remote-debugging-port={CDP_PORT}",
            f"--user-data-dir={profile}",
            f"--load-extension={work}",
            f"--disable-extensions-except={work}",
            "--no-first-run",
            "--disable-features=DisableLoadExtensionCommandLineSwitch",
            "about:blank",
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    procs.append(browser)
    try:
        _wait(f"http://127.0.0.1:{API_PORT}/api/prompt/health", 120)
        _wait(f"http://127.0.0.1:{MOCK_PORT}/chat.html")
        _wait(f"http://127.0.0.1:{CDP_PORT}/json/version")
        yield
    finally:
        for p in reversed(procs):
            p.terminate()
        for p in procs:
            try:
                p.wait(timeout=10)
            except subprocess.TimeoutExpired:
                p.kill()


def _open(page: str) -> CDP:
    req = urllib.request.Request(
        f"http://127.0.0.1:{CDP_PORT}/json/new?http://127.0.0.1:{MOCK_PORT}/{page}", method="PUT"
    )
    target = json.loads(urllib.request.urlopen(req, timeout=10).read())
    cdp = CDP(target["webSocketDebuggerUrl"])
    cdp.send("Runtime.enable")
    return cdp


SHADOW = "document.getElementById('jev-extension-root').shadowRoot"


def _flow(cdp: CDP, set_text_js: str, read_js: str, prompt: str):
    cdp.poll("!!document.getElementById('jev-extension-root')", 30)  # content script injected
    cdp.js(set_text_js)
    cdp.js(f"{SHADOW}.querySelector('[data-jev=button]').click()")
    cdp.poll(f"!!{SHADOW}.querySelector('[data-jev=insert]')", 40)  # panel with decisions rendered
    panel = cdp.js(f"{SHADOW}.querySelector('.panel').innerText")
    cdp.js(f"{SHADOW}.querySelector('[data-jev=insert]').click()")
    cdp.poll(f"({read_js}).includes('END JEV DECISION LAYER')", 20)
    return panel, cdp.js(read_js)


def test_block_is_inserted_below_the_user_prompt_in_a_contenteditable(stack):
    prompt = "How do I calculate the EMI on a 5 lakh loan at 9% for 5 years?"
    cdp = _open("chat.html")
    try:
        panel, text = _flow(
            cdp,
            f"(()=>{{const e=document.getElementById('prompt-textarea');e.focus();"
            f"e.innerText={json.dumps(prompt)};"
            "e.dispatchEvent(new Event('input',{bubbles:true}))})()",
            "document.getElementById('prompt-textarea').innerText",
            prompt,
        )
    finally:
        cdp.ws.close()
    assert text.startswith(prompt)
    assert "--- JEV DECISION LAYER" in text and "open-source model, not an LLM" in text
    assert "Disclaimer:" in text and text.count("--- JEV DECISION LAYER") == 1
    assert "JEV" in panel and "Insert into prompt" in panel


def test_rerunning_replaces_the_old_block_instead_of_stacking(stack):
    cdp = _open("chat.html")
    try:
        _flow(
            cdp,
            "(()=>{const e=document.getElementById('prompt-textarea');"
            "e.focus();e.innerText='What is a SIP?'})()",
            "document.getElementById('prompt-textarea').innerText",
            "",
        )
        cdp.js(f"{SHADOW}.querySelector('[data-jev=button]').click()")
        cdp.poll(f"!!{SHADOW}.querySelector('[data-jev=insert]')", 40)
        cdp.js(f"{SHADOW}.querySelector('[data-jev=insert]').click()")
        time.sleep(1.0)
        text = cdp.js("document.getElementById('prompt-textarea').innerText")
    finally:
        cdp.ws.close()
    assert text.count("--- JEV DECISION LAYER") == 1 and text.startswith("What is a SIP?")


def test_plain_textarea_composer_is_supported(stack):
    cdp = _open("chat_textarea.html")
    try:
        _, text = _flow(
            cdp,
            "(()=>{const e=document.getElementById('plain');"
            "e.focus();e.value='What causes the greenhouse effect?'})()",
            "document.getElementById('plain').value",
            "",
        )
    finally:
        cdp.ws.close()
    assert (
        text.startswith("What causes the greenhouse effect?") and "END JEV DECISION LAYER" in text
    )
