// Plain JS, no build step: Wagtail exposes React, Draft.js and Draftail as globals.
(function () {
  const { Modifier, EditorState } = window.DraftJS;
  const { createElement } = window.React;
  const NBSP = '\u00a0';
  const NARROW_NBSP = '\u202f';
  const COMMAND = 'insert-nbsp';
  const TITLE = 'Espace insécable (Ctrl+Maj+Espace)';
  const NARROW_TITLE = 'Espace fine insécable';

  // replaceText replaces a selection and keeps the inline style at the cursor,
  // so a non-breaking space typed inside bold text stays bold.
  function insertSpace(editorState, character) {
    const selection = editorState.getSelection();
    const content = Modifier.replaceText(
      editorState.getCurrentContent(),
      selection,
      character,
      editorState.getCurrentInlineStyle(),
    );
    return EditorState.push(editorState, content, 'insert-characters');
  }

  // Draftail does not export its ToolbarButton, so this copies its markup and classes.
  // Acting on mousedown with preventDefault keeps the focus, and so the selection, in the editor.
  function makeButton({ name, title, character, icon }) {
    return function SpaceButton({ getEditorState, onChange }) {
      return createElement('button', {
        type: 'button',
        name,
        className: 'Draftail-ToolbarButton',
        'aria-label': title,
        'data-draftail-balloon': 'up',
        tabIndex: -1,
        onMouseDown(event) {
          event.preventDefault();
          onChange(insertSpace(getEditorState(), character));
        },
      }, createElement('svg', { className: `icon icon-${icon}` },
        createElement('use', { href: `#icon-${icon}` })));
    };
  }

  const NbspButton = makeButton({
    name: 'nbsp',
    title: TITLE,
    character: NBSP,
    icon: 'nbsp',
  });
  const NarrowNbspButton = makeButton({
    name: 'narrow-nbsp',
    title: NARROW_TITLE,
    character: NARROW_NBSP,
    icon: 'narrow-nbsp',
  });

  // Draft.js renders one decorator per character, so one component shows both
  // spaces. It tells them apart with `decoratedText`.
  function NbspDecorator({ children, decoratedText }) {
    if (decoratedText === NARROW_NBSP) {
      return createElement('span', {
        className: 'Draftail-nbsp Draftail-nbsp--narrow',
        title: NARROW_TITLE,
      }, children);
    }
    return createElement('span', {
      className: 'Draftail-nbsp',
      title: 'Espace insécable',
    }, children);
  }

  // A decorator takes its characters away from the entity decorators, so a space
  // marked inside a link would stop the whole link from being drawn as one.
  function findNbsp(block, callback) {
    const text = block.getText();
    for (let i = 0; i < text.length; i++) {
      const isSpace = text[i] === NBSP || text[i] === NARROW_NBSP;
      if (isSpace && block.getEntityAt(i) === null) callback(i, i + 1);
    }
  }

  // `inline` (not `block`) is the key that both the pinned and the floating toolbar draw.
  window.draftail.registerPlugin({ type: 'nbsp', inline: NbspButton }, 'controls');
  // Wagtail keeps one plugin per `type`, so the second button needs its own type.
  window.draftail.registerPlugin({ type: 'narrow-nbsp', inline: NarrowNbspButton }, 'controls');

  const nbspDecorator = { type: 'nbsp', strategy: findNbsp, component: NbspDecorator };
  window.draftail.registerPlugin(nbspDecorator, 'decorators');
  // The table previews of wagtail-draftail-tables cannot read Wagtail's plugins,
  // only this array. Without the package, nothing reads it.
  window.draftailTablesPreviewDecorators = window.draftailTablesPreviewDecorators || [];
  window.draftailTablesPreviewDecorators.push(nbspDecorator);

  window.draftail.registerPlugin({
    type: 'nbsp',
    // `code` is the physical key, so the shortcut works on any keyboard layout
    // (`key` changes with the layout and with Shift).
    keyBindingFn(event) {
      const code = event.code || (event.nativeEvent && event.nativeEvent.code);
      if (code === 'Space' && event.ctrlKey && event.shiftKey) return COMMAND;
      return undefined;
    },
    // The plugin methods come last, but the number of arguments before them
    // depends on the Draft.js version, so read them from the end.
    handleKeyCommand(command, editorState, ...rest) {
      if (command !== COMMAND) return 'not-handled';
      const { setEditorState } = rest[rest.length - 1];
      setEditorState(insertSpace(editorState, NBSP));
      return 'handled';
    },
  }, 'plugins');
})();
