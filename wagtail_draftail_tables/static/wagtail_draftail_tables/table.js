// Plain JS, no build step: Wagtail exposes React, Draft.js and Draftail as globals.
//
// A table is one atomic block holding a TABLE entity. Its data is
// `{header: 'none' | 'row' | 'column' | 'both', rows: [[<raw contentstate>, …], …]}`:
// each cell is the raw Draft.js contentstate of a small Draftail editor.
(function () {
  const { createElement: h, useEffect, useMemo } = window.React;
  const { AtomicBlockUtils, convertFromRaw } = window.DraftJS;
  const { DraftUtils } = window.draftail;

  const HEADERS = ['none', 'row', 'column', 'both'];

  // The overlay must stay under Wagtail's modals (z-index 500), because the link
  // chooser of a cell opens as one. A native <dialog> would hide them: it sits in
  // the browser top layer. See table.css.
  //
  // Draftail saves its state 250 ms after the last change, so Save waits a little longer.
  const SAVE_DELAY = 350;

  const DEFAULT_LABELS = {
    title: 'Table',
    header: 'Headers',
    headerNone: 'No headers',
    headerRow: 'First row',
    headerColumn: 'First column',
    headerBoth: 'First row and first column',
    clear: 'Clear contents',
    deleteKey: 'Del',
    insertRowAbove: 'Insert a row above',
    insertRowsAbove: 'Insert {count} rows above',
    insertRowBelow: 'Insert a row below',
    insertRowsBelow: 'Insert {count} rows below',
    deleteRow: 'Delete row {first}',
    deleteRows: 'Delete rows {first} to {last}',
    insertColumnLeft: 'Insert a column on the left',
    insertColumnsLeft: 'Insert {count} columns on the left',
    insertColumnRight: 'Insert a column on the right',
    insertColumnsRight: 'Insert {count} columns on the right',
    deleteColumn: 'Delete column {first}',
    deleteColumns: 'Delete columns {first} to {last}',
    help: 'Tab / Shift+Tab: next / previous cell · Enter: cell below · '
      + 'Alt+Enter: new line in the cell · '
      + 'Right-click: insert or delete rows and columns',
    save: 'Confirm',
    cancel: 'Cancel',
    edit: 'Edit',
    delete: 'Delete',
  };

  function randomKey() {
    return Math.random().toString(36).slice(2, 7);
  }

  function rawBlock(text) {
    return {
      key: randomKey(),
      text: text,
      type: 'unstyled',
      depth: 0,
      inlineStyleRanges: [],
      entityRanges: [],
      data: {},
    };
  }

  function emptyCell() {
    return { blocks: [rawBlock('')], entityMap: {} };
  }

  function normalizeCell(raw) {
    return raw && raw.blocks && raw.blocks.length ? raw : emptyCell();
  }

  function normalizeData(data) {
    const header = data && HEADERS.includes(data.header) ? data.header : 'none';
    let rows = data && Array.isArray(data.rows) ? data.rows : [];
    const width = Math.max(1, ...rows.map((row) => row.length));
    rows = rows.map((row) => Array.from({ length: width }, (_, c) => normalizeCell(row[c])));
    if (!rows.length) {
      rows = [0, 1].map(() => [0, 1].map(emptyCell));
    }
    return { header: header, rows: rows };
  }

  function isHeaderCell(header, row, col) {
    return ((header === 'row' || header === 'both') && row === 0)
      || ((header === 'column' || header === 'both') && col === 0);
  }

  // Preview in the main editor.

  const STYLE_TAGS = {
    BOLD: 'strong',
    ITALIC: 'em',
    UNDERLINE: 'u',
    STRIKETHROUGH: 's',
    SUPERSCRIPT: 'sup',
    SUBSCRIPT: 'sub',
    CODE: 'code',
  };

  function renderRun(run, styleMap, key) {
    let node = run.text.split('\n').reduce((children, line, i) => {
      if (i) children.push(h('br', { key: `br${i}` }));
      children.push(line);
      return children;
    }, []);
    run.styles.forEach((style) => {
      // As in Draftail, the style object of a feature wins over the default.
      if (styleMap[style]) {
        node = h('span', { style: styleMap[style] }, node);
      } else if (STYLE_TAGS[style]) {
        node = h(STYLE_TAGS[style], null, node);
      }
    });
    return h('span', { key: key }, node);
  }

  // The icon that Draftail's own decorator of this entity shows. Wagtail picks
  // it from the data for links and documents, not from the options.
  function entityIcon(entity, cellOptions) {
    const type = entity.getType();
    const { url, id } = entity.getData();
    if (type === 'LINK') {
      if (!url) return 'warning';
      return !id && url.startsWith('mailto:') ? 'mail' : 'link';
    }
    if (type === 'DOCUMENT') return url ? 'doc-full' : 'warning';
    const options = (cellOptions.entityTypes || []).find((t) => t.type === type);
    return options && typeof options.icon === 'string' ? options.icon : null;
  }

  // The markup of Draftail's `TooltipEntity`, without what makes it act: a
  // preview must not open a tooltip or follow the link.
  function renderEntity(entity, children, cellOptions, key) {
    const icon = entityIcon(entity, cellOptions);
    if (!icon) return h('span', { key: key }, children);
    return h('a', { key: key, className: 'TooltipEntity' },
      h('svg', { className: `icon icon-${icon}`, 'aria-hidden': 'true' },
        h('use', { href: `#icon-${icon}` })),
      children,
    );
  }

  // The decorators of a cell editor that the project also gave to the preview,
  // in the order of the editor. Wagtail keeps its own registry private, so a
  // project pushes the same object to `window.draftailTablesPreviewDecorators`.
  // The array is read at render time, so scripts can load in any order.
  function previewDecorators(cellOptions) {
    const registered = window.draftailTablesPreviewDecorators || [];
    return (cellOptions.decorators || []).map((options) => {
      const found = registered.filter((d) => d.type === options.type).pop();
      return found && Object.assign({}, found, options);
    }).filter(Boolean);
  }

  // Who draws each character, as in a cell editor: project decorators first,
  // then entities, and each only on a range that nothing has taken yet. So an
  // entity that lost one character to a decorator is not drawn at all.
  function markCharacters(block, content, decorators) {
    const marks = Array(block.getLength()).fill(null);
    const take = (mark) => {
      for (let i = mark.start; i < mark.end; i++) {
        if (marks[i]) return;
      }
      marks.fill(mark, mark.start, mark.end);
    };
    decorators.forEach((decorator) => {
      decorator.strategy(block, (start, end) => take({ start, end, decorator }), content);
    });
    block.findEntityRanges(
      (character) => character.getEntity() !== null,
      (start, end) => take({ start, end, entityKey: block.getEntityAt(start) }),
    );
    return marks;
  }

  function renderBlock(block, content, cellOptions) {
    const text = block.getText();
    const styleMap = {};
    (cellOptions.inlineStyles || []).forEach(({ type, style }) => {
      if (style) styleMap[type] = style;
    });
    const marks = markCharacters(block, content, previewDecorators(cellOptions));

    // One group per mark, so that an entity with several styles stays one link.
    const groups = [];
    for (let i = 0; i < text.length; i++) {
      const styles = block.getInlineStyleAt(i).toArray();
      let group = groups[groups.length - 1];
      if (!group || group.mark !== marks[i]) {
        group = { mark: marks[i], runs: [] };
        groups.push(group);
      }
      const last = group.runs[group.runs.length - 1];
      if (last && last.styles.join() === styles.join()) {
        last.text += text[i];
      } else {
        group.runs.push({ text: text[i], styles: styles });
      }
    }
    return groups.map(({ mark, runs }, i) => {
      const children = runs.map((run, r) => renderRun(run, styleMap, r));
      if (!mark) return h('span', { key: i }, children);
      if (!mark.decorator) {
        return renderEntity(content.getEntity(mark.entityKey), children, cellOptions, i);
      }
      const { start, end, decorator } = mark;
      // The props that Draft.js gives to a decorator, without the editor.
      return h(decorator.component, Object.assign({}, decorator.props, {
        key: i,
        decoratedText: text.slice(start, end),
        contentState: content,
        entityKey: block.getEntityAt(start),
        blockKey: block.getKey(),
        offsetKey: `${block.getKey()}-${start}`,
        start: start,
        end: end,
      }), children);
    });
  }

  function CellPreview({ raw, cellOptions }) {
    const content = useMemo(() => convertFromRaw(normalizeCell(raw)), [raw]);
    const children = [];
    content.getBlocksAsArray().forEach((block, i) => {
      if (i) children.push(h('br', { key: `br${i}` }));
      children.push(h('span', { key: `b${i}` }, renderBlock(block, content, cellOptions)));
    });
    return children;
  }

  function TableBlock(props) {
    const { entity, entityType, onEditEntity, onRemoveEntity } = props.blockProps;
    const labels = Object.assign({}, DEFAULT_LABELS, entityType && entityType.labels);
    const cellOptions = (entityType && entityType.cellOptions) || {};
    const data = normalizeData(entity.getData());
    const rows = data.rows.map((row, r) => h('tr', { key: r }, row.map((raw, c) => h(
      isHeaderCell(data.header, r, c) ? 'th' : 'td',
      { key: c },
      h(CellPreview, { raw: raw, cellOptions: cellOptions }),
    ))));
    return h('div', { className: 'TableBlock' },
      h('div', { className: 'TableBlock__scroll' },
        h('table', { className: 'TableBlock__table' }, h('tbody', null, rows)),
      ),
      h('div', { className: 'TableBlock__actions' },
        h('button', {
          type: 'button',
          className: 'button button-small button-secondary',
          onClick: onEditEntity,
        }, labels.edit),
        h('button', {
          type: 'button',
          className: 'button button-small button-secondary no',
          onClick: onRemoveEntity,
        }, labels.delete),
      ),
    );
  }

  // Clipboard: a block of cells copied from a spreadsheet becomes a grid of raw
  // contentstates. The clipboard HTML is only ever parsed into an inert document.

  const LINK_PROTOCOLS = ['http:', 'https:', 'mailto:', 'tel:'];
  const BLOCK_TAGS = new Set([
    'P', 'DIV', 'LI', 'UL', 'OL', 'TABLE', 'TR', 'H1', 'H2', 'H3', 'H4', 'H5', 'H6',
  ]);
  const SKIPPED_TAGS = new Set(['SCRIPT', 'STYLE', 'TEMPLATE']);

  function safeUrl(href) {
    const url = (href || '').trim();
    try {
      return LINK_PROTOCOLS.includes(new URL(url).protocol) ? url : null;
    } catch (error) {
      return null;
    }
  }

  // Excel puts most formatting in CSS classes. A constructed stylesheet reads
  // them without applying anything to the page and ignores `@import`.
  function readStyleRules(doc) {
    const rules = [];
    doc.querySelectorAll('style').forEach((node) => {
      const sheet = new CSSStyleSheet();
      sheet.replaceSync(node.textContent);
      Array.from(sheet.cssRules).forEach((rule) => {
        if (!rule.selectorText) return;
        rule.selectorText.split(',').forEach((selector) => {
          const specificity = 100 * (selector.match(/#/g) || []).length
            + 10 * (selector.match(/[.[:]/g) || []).length
            + (/^\s*[a-z]/i.test(selector) ? 1 : 0);
          rules.push({ selector: selector.trim(), style: rule.style, specificity: specificity });
        });
      });
    });
    return rules.sort((a, b) => a.specificity - b.specificity);
  }

  function declarationsOf(element, rules) {
    const found = {};
    const read = (style) => {
      [
        ['weight', 'font-weight'],
        ['slant', 'font-style'],
        ['decoration', 'text-decoration-line'],
        ['shorthand', 'text-decoration'],
        ['align', 'vertical-align'],
        ['display', 'display'],
        ['space', 'white-space'],
      ].forEach(([name, property]) => {
        const value = style.getPropertyValue(property);
        if (value) found[name] = value;
      });
    };
    rules.forEach((rule) => {
      try {
        if (element.matches(rule.selector)) read(rule.style);
      } catch (error) {
        // A selector this browser does not know matches nothing.
      }
    });
    read(element.style);
    return found;
  }

  function inheritStyle(parent, element, rules) {
    const css = declarationsOf(element, rules);
    const tag = element.tagName;
    const style = Object.assign({}, parent);

    if (tag === 'B' || tag === 'STRONG') style.BOLD = true;
    if (css.weight) {
      style.BOLD = css.weight === 'bold' || css.weight === 'bolder' || +css.weight >= 600;
    }
    if (tag === 'I' || tag === 'EM') style.ITALIC = true;
    if (css.slant) style.ITALIC = css.slant !== 'normal';

    const decoration = `${css.decoration || ''} ${css.shorthand || ''}`;
    if (tag === 'U' || tag === 'INS' || decoration.includes('underline')) style.UNDERLINE = true;
    if (['S', 'STRIKE', 'DEL'].includes(tag) || decoration.includes('line-through')) {
      style.STRIKETHROUGH = true;
    }
    if (tag === 'SUP' || css.align === 'super') style.SUPERSCRIPT = true;
    if (tag === 'A') style.url = safeUrl(element.getAttribute('href'));
    if (css.space) style.pre = css.space.startsWith('pre');
    style.hidden = css.display === 'none';
    return style;
  }

  // Returns the lines of a cell, each a list of `{text, styles, url}`.
  function readCellLines(cell, rules) {
    let lines = [[]];
    const newLine = () => lines.push([]);
    const breakIfStarted = () => {
      if (lines[lines.length - 1].length) newLine();
    };

    function add(text, style) {
      const url = style.url || null;
      lines[lines.length - 1].push({
        text: text,
        // Spreadsheets underline links as decoration only.
        styles: Object.keys(STYLE_TAGS).filter((s) => style[s] && !(url && s === 'UNDERLINE')),
        url: url,
      });
    }

    function walk(node, style) {
      if (node.nodeType === Node.TEXT_NODE) {
        if (style.pre) {
          node.data.replace(/\r\n?/g, '\n').split('\n').forEach((part, i) => {
            if (i) newLine();
            if (part) add(part, style);
          });
        } else {
          // Not `\s`, which would also eat non-breaking spaces.
          const text = node.data.replace(/[ \t\r\n\f]+/g, ' ');
          if (text) add(text, style);
        }
        return;
      }
      if (node.nodeType !== Node.ELEMENT_NODE || SKIPPED_TAGS.has(node.tagName)) return;
      if (node.tagName === 'BR') {
        newLine();
        return;
      }
      const own = inheritStyle(style, node, rules);
      if (own.hidden) return;
      // Excel writes runs of spaces as non-breaking ones inside these spans.
      if ((node.getAttribute('style') || '').includes('mso-spacerun')) {
        add(node.textContent.replace(/\u00a0/g, ' '), own);
        return;
      }
      const isBlock = BLOCK_TAGS.has(node.tagName);
      if (isBlock) breakIfStarted();
      node.childNodes.forEach((child) => walk(child, own));
      if (isBlock) breakIfStarted();
    }

    const ancestors = [];
    for (let node = cell.parentElement; node && node.tagName !== 'BODY'; node = node.parentElement) {
      ancestors.unshift(node);
    }
    const base = ancestors.reduce((style, node) => inheritStyle(style, node, rules), {});
    const style = inheritStyle(base, cell, rules);
    cell.childNodes.forEach((child) => walk(child, style));

    lines = lines.map(trimLine);
    while (lines.length && !lines[lines.length - 1].length) lines.pop();
    while (lines.length && !lines[0].length) lines.shift();
    // An "empty" spreadsheet cell is often one non-breaking space.
    if (lines.map((line) => line.map((s) => s.text).join('')).join('\n') === '\u00a0') return [];
    return lines;
  }

  function trimLine(segments) {
    let afterSpace = true;
    const kept = [];
    segments.forEach((segment) => {
      let text = segment.text;
      if (afterSpace) text = text.replace(/^ +/, '');
      if (!text) return;
      afterSpace = text.endsWith(' ');
      kept.push(Object.assign({}, segment, { text: text }));
    });
    while (kept.length) {
      const last = kept[kept.length - 1];
      last.text = last.text.replace(/ +$/, '');
      if (last.text) break;
      kept.pop();
    }
    return kept;
  }

  // In code points, as contentstate offsets are.
  const lengthOf = (text) => Array.from(text).length;

  function linesToRaw(lines, features) {
    if (!lines.length) return emptyCell();
    const entityMap = {};
    let entityCount = 0;
    const blocks = lines.map((line) => {
      const block = rawBlock(line.map((segment) => segment.text).join(''));
      const openStyles = {};
      let openLink = null;
      let offset = 0;
      line.forEach((segment) => {
        const length = lengthOf(segment.text);
        segment.styles.filter((s) => features.styles.has(s)).forEach((style) => {
          const open = openStyles[style];
          if (open && open.offset + open.length === offset) {
            open.length += length;
          } else {
            openStyles[style] = { offset: offset, length: length, style: style };
            block.inlineStyleRanges.push(openStyles[style]);
          }
        });
        if (segment.url && features.link) {
          if (openLink && openLink.url === segment.url
              && openLink.range.offset + openLink.range.length === offset) {
            openLink.range.length += length;
          } else {
            entityMap[entityCount] = {
              type: 'LINK', mutability: 'MUTABLE', data: { url: segment.url },
            };
            openLink = {
              url: segment.url,
              range: { offset: offset, length: length, key: entityCount },
            };
            block.entityRanges.push(openLink.range);
            entityCount += 1;
          }
        }
        offset += length;
      });
      return block;
    });
    return { blocks: blocks, entityMap: entityMap };
  }

  // The grid of a clipboard that holds nothing but one table of several cells.
  function readHtmlGrid(source, features) {
    const doc = new DOMParser().parseFromString(source, 'text/html');
    const table = doc.querySelector('table');
    if (!table || table.querySelectorAll(':scope > * > tr > td, :scope > * > tr > th').length < 2) {
      return null;
    }
    const rest = doc.body.cloneNode(true);
    rest.querySelectorAll('table, style, script').forEach((node) => node.remove());
    if (rest.textContent.trim()) return null;

    const rules = readStyleRules(doc);
    const grid = [];
    Array.from(table.rows).forEach((tr, r) => {
      grid[r] = grid[r] || [];
      let c = 0;
      Array.from(tr.cells).forEach((cell) => {
        while (grid[r][c]) c += 1;
        const rowSpan = Math.min(cell.rowSpan || 1, table.rows.length - r);
        const colSpan = Math.min(cell.colSpan, 1000);
        // Cells cannot be merged here: the text goes in the first one.
        for (let i = 0; i < rowSpan; i++) {
          grid[r + i] = grid[r + i] || [];
          for (let j = 0; j < colSpan; j++) {
            grid[r + i][c + j] = i || j ? emptyCell() : linesToRaw(readCellLines(cell, rules), features);
          }
        }
        c += colSpan;
      });
    });
    return grid;
  }

  // Tab-separated text, where a cell with a line break, a tab or a quote is
  // quoted and its quotes are doubled.
  function parseTsv(text) {
    const source = text.replace(/\r\n?/g, '\n').replace(/\n$/, '');
    const field = /(?:"((?:[^"]|"")*)"(?=\t|\n|$)|([^\t\n]*))(\t|\n|$)/y;
    const rows = [[]];
    let match;
    do {
      match = field.exec(source);
      const quoted = match[1] !== undefined;
      rows[rows.length - 1].push(quoted ? match[1].replace(/""/g, '"') : match[2]);
      if (match[3] === '\n') rows.push([]);
    } while (match[3]);
    return rows;
  }

  // Returns null for a clipboard that the cell editor must paste as usual.
  function readClipboard(clipboard, features) {
    const source = clipboard.getData('text/html');
    let grid = source ? readHtmlGrid(source, features) : null;
    if (!grid) {
      const text = clipboard.getData('text/plain');
      if (!text.includes('\t')) return null;
      // A web page with a table among paragraphs is not a block of cells.
      if (source && /<table[\s>]/i.test(source)) return null;
      grid = parseTsv(text).map((row) => row.map((value) => linesToRaw(
        value === '' ? [] : value.split('\n').map((line) => [{ text: line, styles: [], url: null }]),
        features,
      )));
    }
    const width = Math.max(0, ...grid.map((row) => row.length));
    if (grid.length * width < 2) return null;
    return grid.map((row) => Array.from({ length: width }, (_, c) => row[c] || emptyCell()));
  }

  // Overlay editor.

  let overlayCount = 0;

  function el(tag, attrs, ...children) {
    const node = document.createElement(tag);
    Object.entries(attrs || {}).forEach(([name, value]) => {
      if (name === 'className') node.className = value;
      else node.setAttribute(name, value);
    });
    children.forEach((child) => {
      node.append(child);
    });
    return node;
  }

  function button(label, className, onClick) {
    const node = el('button', { type: 'button', className: `button button-small ${className}` }, label);
    node.addEventListener('click', onClick);
    return node;
  }

  function format(template, values) {
    return template.replace(/\{(\w+)\}/g, (match, name) => values[name]);
  }

  function columnName(index) {
    const letter = String.fromCharCode(65 + (index % 26));
    return index < 26 ? letter : columnName(Math.floor(index / 26) - 1) + letter;
  }

  // Wagtail starts a Draftail editor on its own for an input made like this one.
  function createCellInput(raw, id, cellOptions) {
    const input = el('input', {
      type: 'hidden',
      id: id,
      'data-draftail-input': '',
      'data-controller': 'w-init',
      'data-w-init-event-value': 'w-draftail:init',
      'data-w-init-detail-value': JSON.stringify(cellOptions),
    });
    input.value = JSON.stringify(raw);
    return input;
  }

  // Where the caret is in a cell: `start` and `end` of the text, and on its
  // `firstLine` or `lastLine` as displayed.
  function caretEdges(content) {
    const selection = window.getSelection();
    if (!selection.rangeCount || !selection.isCollapsed || !content.contains(selection.anchorNode)) {
      return {};
    }
    const caret = selection.getRangeAt(0);
    const blocks = content.querySelectorAll('[data-block="true"]');
    const textBetween = (block, fromStart) => {
      if (!block || !block.contains(caret.startContainer)) return null;
      const range = document.createRange();
      range.selectNodeContents(block);
      if (fromStart) range.setEnd(caret.startContainer, caret.startOffset);
      else range.setStart(caret.startContainer, caret.startOffset);
      return range.toString().replace(/\n$/, '');
    };

    const anchor = caret.startContainer.nodeType === Node.TEXT_NODE
      ? caret.startContainer.parentElement
      : caret.startContainer;
    // An empty line gives a collapsed range no box of its own.
    const box = caret.getClientRects()[0] || anchor.getBoundingClientRect();
    const middle = box.top + box.height / 2;
    const area = document.createRange();
    area.selectNodeContents(content);
    const text = area.getBoundingClientRect();
    const lineHeight = parseFloat(getComputedStyle(anchor).lineHeight) || box.height * 1.5;

    return {
      start: textBetween(blocks[0], true) === '',
      end: textBetween(blocks[blocks.length - 1], false) === '',
      firstLine: middle < text.top + lineHeight,
      lastLine: middle > text.bottom - lineHeight,
    };
  }

  function openTableEditor({ data, cellOptions, labels, onSave, onCancel }) {
    const model = normalizeData(data);
    const prefix = `draftail-table-${++overlayCount}`;
    const features = {
      styles: new Set((cellOptions.inlineStyles || []).map((style) => style.type)),
      link: (cellOptions.entityTypes || []).some((type) => type.type === 'LINK'),
    };
    let cellCount = 0;
    // The selection is the rectangle between these two cells. `anchor` is the
    // current cell, the one that has the focus.
    let anchor = { row: model.rows.length - 1, col: model.rows[0].length - 1 };
    let extent = anchor;
    let drag = null;
    let menu = null;
    let closed = false;
    let saving = false;
    const replayed = new WeakSet();

    const headerSelect = el('select', { id: `${prefix}-header` });
    [
      ['none', labels.headerNone],
      ['row', labels.headerRow],
      ['column', labels.headerColumn],
      ['both', labels.headerBoth],
    ].forEach(([value, text]) => {
      headerSelect.append(el('option', { value: value }, text));
    });
    headerSelect.value = model.header;

    const tbody = el('tbody');
    const body = el('div', { className: 'TableEditor__body' },
      el('table', { className: 'TableEditor__table' }, tbody));
    const saveButton = button(labels.save, 'button-primary', save);
    const cancelButton = button(labels.cancel, 'button-secondary', cancel);

    const overlay = el('div', {
      className: 'TableEditor',
      role: 'dialog',
      'aria-modal': 'true',
      'aria-label': labels.title,
    },
      el('div', { className: 'TableEditor__bar' },
        el('h2', { className: 'TableEditor__title' }, labels.title),
        el('label', { for: headerSelect.id, className: 'TableEditor__label' }, labels.header),
        headerSelect,
        el('span', { className: 'TableEditor__spacer' }),
        cancelButton,
        saveButton,
      ),
      body,
      el('p', { className: 'TableEditor__help' }, labels.help),
    );

    const rowCount = () => tbody.rows.length;
    const colCount = () => tbody.rows[0].cells.length;
    const cellAt = (position) => tbody.rows[position.row].cells[position.col];
    const contentOf = (td) => td.querySelector('.public-DraftEditor-content');
    const positionOf = (td) => ({ row: td.parentElement.sectionRowIndex, col: td.cellIndex });
    const samePosition = (a, b) => a.row === b.row && a.col === b.col;
    const cellOf = (node) => {
      const td = node instanceof Element ? node.closest('td[data-row]') : null;
      return td && tbody.contains(td) ? td : null;
    };

    function selection() {
      return {
        top: Math.min(anchor.row, extent.row),
        bottom: Math.max(anchor.row, extent.row),
        left: Math.min(anchor.col, extent.col),
        right: Math.max(anchor.col, extent.col),
      };
    }

    const hasRange = () => !samePosition(anchor, extent);

    function isSelected({ row, col }) {
      const area = selection();
      return row >= area.top && row <= area.bottom && col >= area.left && col <= area.right;
    }

    function refresh() {
      Array.from(tbody.rows).forEach((tr, r) => {
        Array.from(tr.cells).forEach((td, c) => {
          const position = { row: r, col: c };
          td.dataset.row = r;
          td.dataset.col = c;
          td.classList.toggle('is-header', isHeaderCell(model.header, r, c));
          td.classList.toggle('is-current', samePosition(position, anchor));
          td.classList.toggle('is-selected', hasRange() && isSelected(position));
        });
      });
      overlay.classList.toggle('has-range', hasRange());
    }

    function select(from, to) {
      anchor = from;
      extent = to || from;
      refresh();
    }

    function createCell(raw) {
      cellCount += 1;
      return el('td', null, createCellInput(raw, `${prefix}-${cellCount}`, cellOptions));
    }

    function createRow(cells) {
      return el('tr', null, ...cells.map(createCell));
    }

    // Changes of structure only add or remove cells, so the other editors stay
    // as they are, with the text that they have not yet written to their input.
    function addRows(at, count) {
      const width = tbody.rows.length ? colCount() : model.rows[0].length;
      const next = tbody.rows[at] || null;
      for (let i = 0; i < count; i++) {
        tbody.insertBefore(createRow(Array.from({ length: width }, emptyCell)), next);
      }
    }

    function addColumns(at, count) {
      Array.from(tbody.rows).forEach((tr) => {
        const next = tr.cells[at] || null;
        for (let i = 0; i < count; i++) {
          tr.insertBefore(createCell(emptyCell()), next);
        }
      });
    }

    // Draftail keeps no way to set the content of an editor, so it gets a new one.
    function replaceContent(td, raw) {
      cellCount += 1;
      td.replaceChildren(createCellInput(raw, `${prefix}-${cellCount}`, cellOptions));
    }

    function placeCaret(content, atStart) {
      content.focus();
      const range = document.createRange();
      const blocks = content.querySelectorAll('[data-text="true"], [data-offset-key] > br');
      const node = blocks[atStart ? 0 : blocks.length - 1];
      if (!node) return;
      if (node.tagName === 'BR') range.setStartBefore(node);
      else range.setStart(node.firstChild || node, atStart ? 0 : (node.textContent || '').length);
      range.collapse(true);
      const nativeSelection = window.getSelection();
      nativeSelection.removeAllRanges();
      nativeSelection.addRange(range);
    }

    // The editor of a new cell starts a moment after its input is added.
    function focusCell(position, atStart, tries = 50) {
      if (closed) return;
      const td = tbody.rows[position.row] && cellAt(position);
      if (!td) return;
      const content = contentOf(td);
      if (content) {
        placeCaret(content, atStart);
        content.scrollIntoView({ block: 'nearest', inline: 'nearest' });
      } else if (tries) {
        window.requestAnimationFrame(() => focusCell(position, atStart, tries - 1));
      }
    }

    // Removing a focused editor would leave its toolbar behind.
    function blurCell() {
      if (tbody.contains(document.activeElement)) document.activeElement.blur();
    }

    function moveTo(position, atStart) {
      select(position);
      focusCell(position, atStart);
    }

    function insertRows(at, count) {
      const area = selection();
      const { col } = anchor;
      const otherCol = col === area.left ? area.right : area.left;
      blurCell();
      addRows(at, count);
      select({ row: at, col: col }, { row: at + count - 1, col: otherCol });
      focusCell(anchor);
    }

    function insertColumns(at, count) {
      const area = selection();
      const { row } = anchor;
      const otherRow = row === area.top ? area.bottom : area.top;
      blurCell();
      addColumns(at, count);
      select({ row: row, col: at }, { row: otherRow, col: at + count - 1 });
      focusCell(anchor);
    }

    function deleteRows() {
      const { top, bottom } = selection();
      if (bottom - top + 1 >= rowCount()) return;
      const { col } = anchor;
      blurCell();
      for (let r = bottom; r >= top; r--) tbody.rows[r].remove();
      moveTo({ row: Math.min(top, rowCount() - 1), col: col });
    }

    function deleteColumns() {
      const { left, right } = selection();
      if (right - left + 1 >= colCount()) return;
      const { row } = anchor;
      blurCell();
      Array.from(tbody.rows).forEach((tr) => {
        for (let c = right; c >= left; c--) tr.cells[c].remove();
      });
      moveTo({ row: row, col: Math.min(left, colCount() - 1) });
    }

    function clearSelection() {
      const area = selection();
      blurCell();
      for (let r = area.top; r <= area.bottom; r++) {
        for (let c = area.left; c <= area.right; c++) {
          replaceContent(tbody.rows[r].cells[c], emptyCell());
        }
      }
      refresh();
      focusCell(anchor);
    }

    function pasteGrid(grid) {
      const { top, left } = selection();
      const height = grid.length;
      const width = grid[0].length;
      blurCell();
      if (left + width > colCount()) addColumns(colCount(), left + width - colCount());
      if (top + height > rowCount()) addRows(rowCount(), top + height - rowCount());
      grid.forEach((row, r) => {
        row.forEach((raw, c) => replaceContent(tbody.rows[top + r].cells[left + c], raw));
      });
      select({ row: top, col: left }, { row: top + height - 1, col: left + width - 1 });
      focusCell(anchor);
    }

    // Context menu.

    function closeMenu(refocus) {
      if (!menu) return;
      menu.remove();
      menu = null;
      if (refocus) focusCell(anchor);
    }

    function menuItem(label, action, { danger, disabled, hint } = {}) {
      const item = el('button', {
        type: 'button',
        role: 'menuitem',
        tabindex: '-1',
        className: `TableEditor__item${danger ? ' is-danger' : ''}`,
      }, label);
      if (hint) item.append(el('kbd', { 'aria-hidden': 'true' }, hint));
      item.disabled = !!disabled;
      item.addEventListener('click', () => {
        closeMenu(false);
        action();
      });
      return item;
    }

    function menuSeparator() {
      return el('div', { role: 'separator', className: 'TableEditor__separator' });
    }

    function openMenu(x, y) {
      closeMenu(false);
      const area = selection();
      const rows = area.bottom - area.top + 1;
      const cols = area.right - area.left + 1;
      const label = (count, one, many, values) => format(count > 1 ? many : one, values);
      const rowNames = { first: area.top + 1, last: area.bottom + 1, count: rows };
      const colNames = { first: columnName(area.left), last: columnName(area.right), count: cols };

      menu = el('div', { className: 'TableEditor__menu', role: 'menu', 'aria-label': labels.title },
        menuItem(labels.clear, clearSelection, { hint: hasRange() ? labels.deleteKey : null }),
        menuSeparator(),
        menuItem(label(rows, labels.insertRowAbove, labels.insertRowsAbove, rowNames),
          () => insertRows(area.top, rows)),
        menuItem(label(rows, labels.insertRowBelow, labels.insertRowsBelow, rowNames),
          () => insertRows(area.bottom + 1, rows)),
        menuItem(label(rows, labels.deleteRow, labels.deleteRows, rowNames), deleteRows,
          { danger: true, disabled: rows >= rowCount() }),
        menuSeparator(),
        menuItem(label(cols, labels.insertColumnLeft, labels.insertColumnsLeft, colNames),
          () => insertColumns(area.left, cols)),
        menuItem(label(cols, labels.insertColumnRight, labels.insertColumnsRight, colNames),
          () => insertColumns(area.right + 1, cols)),
        menuItem(label(cols, labels.deleteColumn, labels.deleteColumns, colNames), deleteColumns,
          { danger: true, disabled: cols >= colCount() }),
      );
      overlay.append(menu);
      const size = menu.getBoundingClientRect();
      menu.style.left = `${Math.max(0, Math.min(x, window.innerWidth - size.width - 4))}px`;
      menu.style.top = `${Math.max(0, Math.min(y, window.innerHeight - size.height - 4))}px`;
      menu.querySelector('button:not(:disabled)').focus();
    }

    function menuKeyDown(event) {
      const items = Array.from(menu.querySelectorAll('button:not(:disabled)'));
      const index = items.indexOf(document.activeElement);
      const go = {
        ArrowDown: index + 1,
        ArrowUp: index - 1,
        Home: 0,
        End: items.length - 1,
      }[event.key];
      if (go !== undefined) {
        items[(go + items.length) % items.length].focus();
      } else if (event.key === 'Escape' || event.key === 'Tab') {
        closeMenu(true);
      } else if (event.key === 'Enter' || event.key === ' ') {
        // The browser clicks the focused item.
        return;
      }
      event.preventDefault();
      event.stopPropagation();
    }

    // Events. Keys and paste are caught in the capture phase, before Draft.js.

    // Alt+Enter and Shift+Enter must give what Enter gives in a Draftail editor
    // alone, so Draft.js gets a plain Enter.
    function splitLine(target) {
      const enter = new KeyboardEvent('keydown', {
        key: 'Enter', code: 'Enter', keyCode: 13, which: 13, bubbles: true, cancelable: true,
      });
      replayed.add(enter);
      target.dispatchEvent(enter);
    }

    // Returns whether the key was used.
    function cellKeyDown(event, content) {
      const { row, col } = anchor;
      const plain = !event.shiftKey && !event.altKey && !event.ctrlKey && !event.metaKey;

      if (event.key === 'Tab' && !event.altKey && !event.ctrlKey && !event.metaKey) {
        if (event.shiftKey) {
          // From the first cell, the browser leaves the grid: the way out for
          // keyboard users, as Tab adds rows at the other end.
          if (!row && !col) return false;
          moveTo(col ? { row: row, col: col - 1 } : { row: row - 1, col: colCount() - 1 });
        } else if (col < colCount() - 1) {
          moveTo({ row: row, col: col + 1 });
        } else {
          if (row === rowCount() - 1) addRows(rowCount(), 1);
          moveTo({ row: row + 1, col: 0 });
        }
        return true;
      }

      if (event.key === 'Enter' && !event.ctrlKey && !event.metaKey) {
        if (event.altKey || event.shiftKey) splitLine(event.target);
        else if (row < rowCount() - 1) moveTo({ row: row + 1, col: col });
        return true;
      }

      if (!plain || !event.key.startsWith('Arrow')) return false;
      const edges = hasRange() ? null : caretEdges(content);
      const [edge, to, atStart] = {
        ArrowLeft: ['start', { row: row, col: col - 1 }, false],
        ArrowRight: ['end', { row: row, col: col + 1 }, true],
        ArrowUp: ['firstLine', { row: row - 1, col: col }, false],
        ArrowDown: ['lastLine', { row: row + 1, col: col }, false],
      }[event.key];
      const inside = to.row >= 0 && to.row < rowCount() && to.col >= 0 && to.col < colCount();
      if (edges && !edges[edge]) return false;
      if (inside) moveTo(to, atStart);
      else if (hasRange()) select(anchor);
      else return false;
      return true;
    }

    function keyDown(event) {
      if (replayed.has(event) || event.isComposing || saving) return;
      if (menu) {
        menuKeyDown(event);
        return;
      }
      const td = cellOf(event.target);
      const content = td && event.target.classList.contains('public-DraftEditor-content')
        ? event.target
        : null;
      let used = false;

      if (event.key === 'ContextMenu' || (event.key === 'F10' && event.shiftKey)) {
        if (!td) return;
        if (!samePosition(positionOf(td), anchor)) select(positionOf(td));
        const box = cellAt(anchor).getBoundingClientRect();
        openMenu(box.left + 16, box.bottom - 4);
        used = true;
      } else if (event.key === 'Escape' && hasRange()) {
        select(anchor);
        used = true;
      } else if ((event.key === 'Delete' || event.key === 'Backspace') && hasRange()
          && !event.target.matches('input, select, textarea')) {
        clearSelection();
        used = true;
      } else if (content) {
        used = cellKeyDown(event, content);
      }
      if (used) {
        event.preventDefault();
        event.stopPropagation();
      }
    }

    function paste(event) {
      if (!pressedCell(event.target) || saving) return;
      const grid = readClipboard(event.clipboardData, features);
      if (!grid) {
        if (hasRange()) select(anchor);
        return;
      }
      event.preventDefault();
      event.stopPropagation();
      pasteGrid(grid);
    }

    // The cell under a press on its text or padding, not on a toolbar or a tooltip.
    function pressedCell(target) {
      const td = cellOf(target);
      if (!td) return null;
      return target === td || target.closest('.DraftEditor-root') ? td : null;
    }

    function dragMove(event) {
      if (!(event.buttons & 1)) {
        dragEnd();
        return;
      }
      // Toolbars are hidden while dragging, so that they do not hide cells.
      overlay.classList.add('is-dragging');
      const td = cellOf(document.elementFromPoint(event.clientX, event.clientY));
      if (!td) return;
      const position = positionOf(td);
      if (!samePosition(position, extent)) select(anchor, position);
    }

    function dragEnd() {
      if (!drag) return;
      drag = null;
      document.removeEventListener('mousemove', dragMove);
      document.removeEventListener('mouseup', dragEnd);
      overlay.classList.remove('is-dragging');
      // The browser also selected text in the first cell while the mouse moved.
      if (hasRange()) {
        const nativeSelection = window.getSelection();
        if (nativeSelection.rangeCount) nativeSelection.collapseToStart();
      }
    }

    function mouseDown(event) {
      const td = pressedCell(event.target);
      if (!td) return;
      const position = positionOf(td);
      if (event.button === 2) {
        // Keep the caret and the selection for our menu. With Shift, the
        // browser shows its own, for the spell checker.
        if (!event.shiftKey) event.preventDefault();
        return;
      }
      if (event.button !== 0) return;
      if (event.shiftKey && !samePosition(position, anchor)) {
        event.preventDefault();
        select(anchor, position);
        if (!cellAt(anchor).contains(document.activeElement)) focusCell(anchor);
        return;
      }
      // Shift+click in the current cell extends the text selection.
      if (event.shiftKey && !hasRange()) return;
      select(position);
      if (event.target === td) {
        event.preventDefault();
        focusCell(position);
      }
      drag = position;
      document.addEventListener('mousemove', dragMove);
      document.addEventListener('mouseup', dragEnd);
    }

    function contextMenu(event) {
      if (menu && menu.contains(event.target)) {
        event.preventDefault();
        return;
      }
      const td = pressedCell(event.target);
      if (!td || event.shiftKey || saving) return;
      event.preventDefault();
      const position = positionOf(td);
      if (!isSelected(position)) moveTo(position);
      openMenu(event.clientX, event.clientY);
    }

    function destroy() {
      closed = true;
      dragEnd();
      window.removeEventListener('resize', resize);
      overlay.remove();
    }

    function resize() {
      closeMenu(true);
    }

    function cancel() {
      if (closed) return;
      destroy();
      onCancel();
    }

    function collect() {
      return Array.from(tbody.rows).map((tr) => Array.from(tr.cells).map((td) => {
        try {
          return normalizeCell(JSON.parse(td.querySelector('input[data-draftail-input]').value));
        } catch (error) {
          return emptyCell();
        }
      }));
    }

    function save() {
      if (closed) return;
      saving = true;
      closeMenu(false);
      overlay.querySelectorAll('button').forEach((node) => {
        node.disabled = true;
      });
      window.setTimeout(() => {
        if (closed) return;
        const rows = collect();
        destroy();
        onSave({ header: model.header, rows: rows });
      }, SAVE_DELAY);
    }

    headerSelect.addEventListener('change', () => {
      model.header = headerSelect.value;
      refresh();
    });
    tbody.addEventListener('focusin', (event) => {
      const td = cellOf(event.target);
      if (td && !samePosition(positionOf(td), anchor)) select(positionOf(td));
    });
    // Typing goes into the current cell only.
    tbody.addEventListener('beforeinput', () => {
      if (hasRange()) select(anchor);
    }, true);
    overlay.addEventListener('keydown', keyDown, true);
    overlay.addEventListener('paste', paste, true);
    overlay.addEventListener('contextmenu', contextMenu);
    overlay.addEventListener('mousedown', (event) => {
      if (menu && !menu.contains(event.target)) closeMenu(false);
      mouseDown(event);
    }, true);
    body.addEventListener('scroll', () => closeMenu(true));
    window.addEventListener('resize', resize);

    model.rows.forEach((row) => tbody.append(createRow(row)));
    refresh();
    document.body.append(overlay);
    headerSelect.focus();

    return { destroy: destroy };
  }

  // Draftail glue.

  function TableSource({ editorState, entity, entityKey, entityType, onComplete, onClose }) {
    useEffect(() => {
      const labels = Object.assign({}, DEFAULT_LABELS, entityType.labels);
      const editor = openTableEditor({
        data: entity ? JSON.parse(JSON.stringify(entity.getData())) : null,
        cellOptions: entityType.cellOptions || {},
        labels: labels,
        onCancel: onClose,
        onSave(data) {
          const content = editorState.getCurrentContent();
          if (entity && entityKey) {
            const block = content.getBlockMap().find((b) => b.getEntityAt(0) === entityKey);
            onComplete(DraftUtils.updateBlockEntity(editorState, block, data));
          } else {
            const key = content
              .createEntity(entityType.type, 'IMMUTABLE', data)
              .getLastCreatedEntityKey();
            onComplete(AtomicBlockUtils.insertAtomicBlock(editorState, key, ' '));
          }
        },
      });
      return () => editor.destroy();
    }, []);
    return null;
  }

  window.draftail.registerPlugin({
    type: 'TABLE',
    source: TableSource,
    block: TableBlock,
  }, 'entityTypes');
})();
