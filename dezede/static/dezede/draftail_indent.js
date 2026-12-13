// Plain JS, no build step: Wagtail exposes React, Draft.js and Draftail as globals.
(function () {
  const { Modifier, EditorState } = window.DraftJS;
  const { createElement } = window.React;
  const PREFIX = 'indent-';
  const MAX_LEVEL = 11;
  // Wagtail leaves Draftail's `maxListNesting` at 4.
  const MAX_LIST_DEPTH = 4;
  const LIST_TYPES = ['unordered-list-item', 'ordered-list-item'];

  function levelOf(type) {
    if (type === 'unstyled') return 0;
    if (type.startsWith(PREFIX)) return Number(type.slice(PREFIX.length));
    return null;
  }

  // Returns the block with its new type or depth, or the same block when nothing applies.
  function shiftBlock(block, step) {
    const type = block.getType();
    if (LIST_TYPES.includes(type)) {
      const depth = Math.min(MAX_LIST_DEPTH, Math.max(0, block.getDepth() + step));
      return block.set('depth', depth);
    }
    const level = levelOf(type);
    if (level === null) return block;
    const next = Math.min(MAX_LEVEL, Math.max(0, level + step));
    return block.set('type', next === 0 ? 'unstyled' : PREFIX + next);
  }

  function shiftIndent(editorState, step) {
    const content = editorState.getCurrentContent();
    const selection = editorState.getSelection();
    const startKey = selection.getStartKey();
    const endKey = selection.getEndKey();
    let inRange = false;
    const blockMap = content.getBlockMap().map((block) => {
      const key = block.getKey();
      if (key === startKey) inRange = true;
      const result = inRange ? shiftBlock(block, step) : block;
      if (key === endKey) inRange = false;
      return result;
    });
    return EditorState.push(
      editorState,
      content.merge({ blockMap, selectionBefore: selection, selectionAfter: selection }),
      'adjust-depth',
    );
  }

  // Draftail does not export its ToolbarButton, so this copies its markup and classes.
  // Acting on mousedown with preventDefault keeps the focus, and so the selection, in the editor.
  function makeButton({ name, title, step, icon }) {
    return function IndentButton({ getEditorState, onChange }) {
      return createElement('button', {
        type: 'button',
        name,
        className: 'Draftail-ToolbarButton',
        'aria-label': title,
        'data-draftail-balloon': 'up',
        tabIndex: -1,
        onMouseDown(event) {
          event.preventDefault();
          onChange(shiftIndent(getEditorState(), step));
        },
      }, createElement('svg', { className: `icon icon-${icon}` },
        createElement('use', { href: `#icon-${icon}` })));
    };
  }

  // Wagtail keeps one plugin per `type`, so each button has its own type.
  // `inline` (not `block`) is the key that both the pinned and the floating toolbar draw.
  window.draftail.registerPlugin({
    type: 'indent-increase',
    inline: makeButton({
      name: 'indent-increase', title: 'Augmenter le retrait', step: 1, icon: 'indent',
    }),
  }, 'controls');
  window.draftail.registerPlugin({
    type: 'indent-decrease',
    inline: makeButton({
      name: 'indent-decrease', title: 'Diminuer le retrait', step: -1, icon: 'outdent',
    }),
  }, 'controls');
})();
