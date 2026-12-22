# wagtail-draftail-tables

Adds tables to Wagtail's rich text editor (Draftail).

Editors insert a table, fill its cells, and choose which headers it has: none,
first row, first column, or both. A new table has none. Each cell is a small
Draftail editor with a subset of your inline features (bold, italic, links…).

The table editor works like a spreadsheet:

- Drag or Shift+click to select a range of cells. Delete clears it.
- Right-click (or Shift+F10) to insert or delete rows and columns. Shift+
  right-click opens the menu of the browser.
- Tab and Shift+Tab go to the next and previous cell. Tab in the last cell adds
  a row. Enter goes down. Alt+Enter and Shift+Enter start a new line.
- A block of cells pasted from a spreadsheet fills the table and grows it. It
  keeps the formatting and links that cells accept.

There is no undo for changes to rows, columns or ranges: use Cancel.

The field stores real HTML:

```html
<table><thead><tr><th scope="col">A</th><th scope="col">B</th></tr></thead><tbody><tr><th scope="row">1</th><td><i>x</i></td></tr></tbody></table>
```

The only attribute is `scope`, which the package writes itself.

## Settings

Needs Wagtail 7.3 or later, and `wagtail_draftail_tables` in `INSTALLED_APPS`.
Use the package widget, and add the `table` feature, in
`WAGTAILADMIN_RICH_TEXT_EDITORS`:

```python
WAGTAILADMIN_RICH_TEXT_EDITORS = {
    'default': {
        'WIDGET': 'wagtail_draftail_tables.widgets.TableDraftailRichTextArea',
        'OPTIONS': {
            'features': ['bold', 'italic', 'link', 'table'],
            # Optional. The features that a cell can use.
            'table_cell_features': ['bold', 'italic', 'link'],
        },
    },
}
```

Without `table_cell_features`, a cell gets those of Wagtail's own inline styles,
`link` and `document-link` that the field itself has. To give cells a feature of
your project or of another package, list it in `table_cell_features`.

## The preview, and your features

The main editor shows each table as a read-only preview. It draws:

- inline styles from the `style` object of each feature, as Draftail does;
- links, documents and other entities with the icon of their entity type;
- **decorators that you register for it.**

Wagtail does not give plugins access to its registry of decorators. So push the
object that you give to Wagtail to the preview too:

```js
const decorator = { type: 'my-decorator', strategy: findMatches, component: Match };
window.draftail.registerPlugin(decorator, 'decorators');
window.draftailTablesPreviewDecorators = window.draftailTablesPreviewDecorators || [];
window.draftailTablesPreviewDecorators.push(decorator);
```

The array is the whole API. It does not matter if your script loads before or
after the script of this package, and the two extra lines do nothing when the
package is not installed.

The preview applies a decorator only when the cell editor has its `type`. It
follows Draft.js: decorators come first, in the order of the editor, then
entities, and a range that is already taken is skipped. The `component` gets
`children`, `decoratedText`, `contentState`, `entityKey`, `blockKey`,
`offsetKey`, `start`, `end` and your `props`, but no editor: there is no
`getEditorState`.

## How it works

Wagtail's HTML parser cannot read a subtree. The widget swaps each top-level
`<table>` for one placeholder before parsing, and the `table` feature turns it
into an atomic block. On save, the widget writes the placeholder back as HTML.
That is why the package ships its own widget: with the stock widget, the
`table` feature does nothing useful.

## Scope

In version 1:

- Cells hold inline content only: no paragraphs, lists or headings. Several
  paragraphs in a stored cell become lines separated by `<br/>`, and a list
  loses its structure.
- Not supported: caption, alignment, borders, widths, classes or other
  attributes, merged cells, `tfoot` (its rows become body rows), nested tables.
  They are dropped the next time the field is saved from the editor.
- Cell features must exist in the Wagtail feature registry. Their editor
  plugins are loaded even if the field does not list them.
- A table in a `StreamField` rich text block is not tested.

## Tests

`tests/` holds the Python tests, the browser tests (Cypress), and a small
Wagtail project for both: SQLite, one page type with a rich text field, and a
few features of its own. The project runs in Docker, under the compose project
name `wagtail-draftail-tables-tests`, and needs no file outside this folder. Run
these from the folder that holds `wagtail_draftail_tables/`.

```shell
# Python tests
docker compose -f wagtail_draftail_tables/tests/docker-compose.yaml run --rm --build web django-admin test wagtail_draftail_tables
# Browser tests, which start the test site first
docker compose -f wagtail_draftail_tables/tests/docker-compose.yaml run --rm cypress
# One spec only
docker compose -f wagtail_draftail_tables/tests/docker-compose.yaml run --rm cypress --spec e2e/table.cy.js
# Stop the test site
docker compose -f wagtail_draftail_tables/tests/docker-compose.yaml down
```

The Python tests set their own editors, so the test runner of the host project
runs them too. That runner does not load the test project.

The test site keeps its database in the container. After a change to Python code
or to the models, run `down` so that the next run starts from the new code.
Screenshots go to `tests/screenshots/`. Cypress runs as user 1000:1000; change
`user` in `tests/docker-compose.yaml` if yours differs.
