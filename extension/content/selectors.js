/* All DOM selectors live here so a ChatGPT markup change is a one-file fix.
 * ASSUMPTIONS (not verified against the live site, which needs a login):
 *   - the composer is #prompt-textarea, a ProseMirror contenteditable div
 *   - older/alternate builds use a plain <textarea> inside the composer form
 * Fallbacks are tried in order; the first visible match wins. */
(function (root, factory) {
  if (typeof module === 'object' && module.exports) module.exports = factory();
  else root.JEVSelectors = factory();
})(typeof self !== 'undefined' ? self : this, function () {
  return {
    composer: [
      '#prompt-textarea',
      'div.ProseMirror[contenteditable="true"]',
      'form textarea',
      'textarea[data-id="root"]',
      'div[contenteditable="true"][role="textbox"]',
      'textarea[placeholder]'
    ],
    // Only used to place the JEV button; a miss is harmless.
    composerForm: ['form[data-type="unified-composer"]', 'form']
  };
});
