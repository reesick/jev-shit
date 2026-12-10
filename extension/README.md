# JEV Decision Layer for ChatGPT (Chrome extension)

Type a prompt in ChatGPT, press the **JEV** button (or `Alt+Shift+J`), and the extension adds a block
below your prompt with a decision plan and supporting context from your own local JEV server.
The block is labelled as produced by **JEV, an open-source decision model (not an LLM)**, and ends with a
disclaimer that JEV worked from limited context and is advisory.

## Install (Chrome 120 or newer, or Edge)

1. Start the JEV server on your computer:
   `uv run jev-lab --no-browser` (listens on `http://127.0.0.1:8000`).
   For optional Laya domain routing: `uv run --extra laya jev-lab --no-browser`.
2. Open `chrome://extensions`, turn on **Developer mode**, click **Load unpacked**, and choose this `extension/` folder.
   (Or unzip `extension/dist/jev-extension.zip` somewhere and load that folder.)
3. Open chatgpt.com, type a prompt, press **JEV**. Review the preview, edit it if you like, then **Insert into prompt**.
   Nothing is sent to ChatGPT until you press ChatGPT's own send button.

The toolbar icon shows whether the server is reachable. **Options** lets you change the server address
(only `127.0.0.1` or `localhost`) and switch on Laya routing.

`Ctrl+Shift+J` is reserved by Chrome (DevTools console), so the shortcut is `Alt+Shift+J`. Change it at `chrome://extensions/shortcuts`.

## What is sent where

| Data | Goes to | Why |
|---|---|---|
| The text in the ChatGPT message box, when you press JEV | your own server at the address in Options (default `http://127.0.0.1:8000`) | to compute the decisions |
| Two settings (server address, Laya on/off) | Chrome's local extension storage | remember your choice |
| Anything else | nowhere | the extension does not read the conversation, call OpenAI, or contact the internet |

Prompt text is not logged by the server and obvious secrets (API keys, bearer tokens, passwords) are masked
before anything is echoed back.

## How it works

* `content/content.js` finds the composer, adds the button and preview panel (in a shadow root), and inserts the block.
* `background.js` (service worker) makes the request to the server. Content scripts on chatgpt.com cannot call
  localhost directly because of CORS and Private Network Access, so every call goes through here.
* The server (`src/jev_cot/lab/prompt_api.py`) splits the prompt into sub-questions, runs each through JEV's controller
  (no LLM), and returns decisions, retrieved context and the exact text to insert (`rendered`).
* `content/selectors.js` holds every DOM selector in one place.

## Tests

* `node --test extension/test/shared.test.js extension/test/selectors.test.js` : pure logic.
* `uv run python -m pytest tests/prompt` : endpoint, splitting, redaction, relevance.
* `JEV_TEST_E2E=1 uv run python -m pytest tests/prompt/test_extension_e2e.py` : loads the unpacked extension in Edge or
  Chrome against a mock composer (contenteditable and textarea) and the real server.
* `python extension/tools/pack.py` builds `extension/dist/jev-extension.zip`; `python extension/tools/make_icons.py` regenerates the icons.

## Known limits

* **Not tested against the real chatgpt.com** (needs a login). The selectors are assumptions: composer
  `#prompt-textarea` (a ProseMirror contenteditable), with fallbacks. If ChatGPT changes its markup, edit `content/selectors.js`.
* JEV only knows five small domains (education, healthcare, agriculture, finance, climate). Outside them it says so,
  returns no context, and its plan is only a generic suggestion.
* The decision plan is a controller trace, not an answer: it tells the LLM how to approach the question, and does not replace it.
