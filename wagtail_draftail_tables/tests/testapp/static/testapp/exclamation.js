// A decorator that takes its characters even inside an entity. Draft.js then
// does not draw that entity, and the table preview must do the same.
(function () {
  const { createElement } = window.React;

  function findMarks(block, callback) {
    for (const match of block.getText().matchAll(/¡/g)) callback(match.index, match.index + 1);
  }

  function Exclamation({ children }) {
    return createElement('span', { className: 'TestExclamation', style: { color: 'rgb(200, 0, 0)' } }, children);
  }

  const decorator = { type: 'exclamation', strategy: findMarks, component: Exclamation };
  window.draftail.registerPlugin(decorator, 'decorators');
  window.draftailTablesPreviewDecorators = window.draftailTablesPreviewDecorators || [];
  window.draftailTablesPreviewDecorators.push(decorator);
})();
