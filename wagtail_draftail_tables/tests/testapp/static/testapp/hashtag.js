// A decorator that leaves the characters of entities alone, so that a link with
// a hashtag stays one link.
(function () {
  const { createElement } = window.React;

  function findHashtags(block, callback) {
    for (const match of block.getText().matchAll(/#\p{L}+/gu)) {
      const start = match.index;
      const end = start + match[0].length;
      let free = true;
      for (let i = start; i < end; i++) {
        if (block.getEntityAt(i) !== null) free = false;
      }
      if (free) callback(start, end);
    }
  }

  function Hashtag({ children }) {
    return createElement('span', { className: 'TestHashtag', style: { color: 'rgb(0, 100, 0)' } }, children);
  }

  const decorator = { type: 'hashtag', strategy: findHashtags, component: Hashtag };
  window.draftail.registerPlugin(decorator, 'decorators');
  window.draftailTablesPreviewDecorators = window.draftailTablesPreviewDecorators || [];
  window.draftailTablesPreviewDecorators.push(decorator);

  // Given to the preview only: no cell lists this type, so it must never show.
  window.draftailTablesPreviewDecorators.push({
    type: 'unlisted',
    strategy: (block, callback) => callback(0, block.getLength()),
    component: ({ children }) => createElement('span', { className: 'TestUnlisted' }, children),
  });
})();
