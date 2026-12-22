// Spreadsheet-like behaviour of the table overlay. Keys and mouse go through
// the browser's debugger protocol, so that they are real input: Draft.js, focus
// and text selection react as they do for a user. Chromium-based browsers only.
const PAGE_ID = Cypress.expose('PAGE_ID') || 3
const FIELD = Cypress.expose('FIELD') || 'body'

const editor = () => cy.get(`input[name="${FIELD}"]`).siblings('[data-draftail-editor-wrapper]')
const td = (row, col) => cy.get(`.TableEditor td[data-row="${row}"][data-col="${col}"]`)
const cell = (row, col) => td(row, col).find('.public-DraftEditor-content')

const debug = (command, params) => Cypress.automation('remote:debugger:protocol', { command, params })

const ALT = 1
const SHIFT = 8
const KEYS = {
  Tab: 9, Enter: 13, Escape: 27, End: 35, Home: 36, ArrowLeft: 37, ArrowUp: 38,
  ArrowRight: 39, ArrowDown: 40, Delete: 46, Backspace: 8, ContextMenu: 93, F10: 121,
}

const press = (key, modifiers = 0) => {
  const params = { key, code: key, modifiers, windowsVirtualKeyCode: KEYS[key] }
  const text = key === 'Enter' ? '\r' : undefined
  cy.wrap(null, { log: false }).then(() => debug('Input.dispatchKeyEvent', { ...params, type: text ? 'keyDown' : 'rawKeyDown', text }))
  cy.wrap(null, { log: false }).then(() => debug('Input.dispatchKeyEvent', { ...params, type: 'keyUp' }))
  cy.wait(50, { log: false })
}

const type = (text) => {
  cy.wrap(null, { log: false }).then(() => debug('Input.insertText', { text }))
  cy.wait(50, { log: false })
}

// The debugger protocol works in the coordinates of the Cypress window.
const pointIn = (element) => {
  const rect = element.getBoundingClientRect()
  const frame = window.parent.document.querySelector('iframe.aut-iframe')
  const box = frame.getBoundingClientRect()
  const scale = box.width / frame.offsetWidth
  return {
    x: box.left + (rect.left + Math.min(rect.width / 2, 60)) * scale,
    y: box.top + (rect.top + rect.height / 2) * scale,
  }
}

const mouse = (type, point, extra = {}) => debug('Input.dispatchMouseEvent', { type, ...point, ...extra })

const click = (row, col, { button = 'left', modifiers = 0 } = {}) => {
  td(row, col).then(($td) => {
    const point = pointIn($td[0])
    const extra = { button, modifiers, clickCount: 1 }
    return mouse('mousePressed', point, { ...extra, buttons: button === 'left' ? 1 : 2 })
      .then(() => mouse('mouseReleased', point, extra))
  })
  cy.wait(100, { log: false })
}

const drag = (from, to) => {
  td(...from).then(($from) => td(...to).then(($to) => {
    const start = pointIn($from[0])
    const end = pointIn($to[0])
    const held = { button: 'left', buttons: 1 }
    return mouse('mousePressed', start, { ...held, clickCount: 1 })
      .then(() => mouse('mouseMoved', { x: (start.x + end.x) / 2, y: (start.y + end.y) / 2 }, held))
      .then(() => mouse('mouseMoved', end, held))
      .then(() => mouse('mouseReleased', end, { button: 'left', clickCount: 1 }))
  }))
  cy.wait(100, { log: false })
}

const focused = (row, col) => {
  cy.get('.TableEditor td.is-current').should('have.attr', 'data-row', String(row))
    .and('have.attr', 'data-col', String(col))
  cell(row, col).should(($content) => {
    expect($content[0].ownerDocument.activeElement, `focus in (${row}, ${col})`).to.equal($content[0])
  })
  // Draft.js takes the selection in a later tick.
  cy.wait(50, { log: false })
}

const size = (rows, cols) => {
  cy.get('.TableEditor tbody tr').should('have.length', rows)
  cy.get('.TableEditor td').should('have.length', rows * cols)
}

const texts = (expected) => {
  cy.get('.TableEditor tbody').should(($body) => {
    const found = Array.from($body[0].rows).map((tr) => Array.from(tr.cells).map((c) =>
      Array.from(c.querySelectorAll('[data-block="true"]')).map((b) => b.textContent).join('\n')))
    expect(found).to.deep.equal(expected)
  })
}

const selected = (count) => cy.get('.TableEditor td.is-selected').should('have.length', count)
const menu = () => cy.get('.TableEditor__menu')
const item = (name) => cy.contains('.TableEditor__menu [role="menuitem"]', name)

const fill = (rows) => {
  rows.forEach((row, r) => row.forEach((text, c) => {
    click(r, c)
    focused(r, c)
    type(text)
  }))
}

// The table as it will be saved, read from the main editor.
const confirmAndRead = () => {
  cy.contains('.TableEditor button', /Confirm|Valider/).click()
  cy.get('.TableEditor').should('not.exist')
  cy.wait(500)
  return cy.get(`input[name="${FIELD}"]`).then(($input) => {
    const content = JSON.parse($input.val())
    return Object.values(content.entityMap).find((e) => e.type === 'TABLE').data
  })
}

const paste = (row, col, data) => {
  cell(row, col).then(($content) => {
    const win = $content[0].ownerDocument.defaultView
    const clipboard = new win.DataTransfer()
    Object.entries(data).forEach(([mime, value]) => clipboard.setData(mime, value))
    $content[0].dispatchEvent(new win.ClipboardEvent('paste', {
      clipboardData: clipboard, bubbles: true, cancelable: true,
    }))
  })
  cy.wait(300)
}

const EXCEL_HTML = `<html xmlns:o="urn:schemas-microsoft-com:office:office">
<head>
<meta charset="utf-8">
<style>
<!--table
  {mso-displayed-decimal-separator:"\\,";}
@page {margin:.75in .7in .75in .7in;}
td
  {font-weight:400; font-style:normal; text-decoration:none; vertical-align:bottom;}
.xl65
  {font-weight:700;}
.xl66
  {font-style:italic; text-decoration:underline; text-underline-style:single;}
.xl67
  {text-decoration:line-through;}
.font5
  {font-size:11.0pt; vertical-align:super;}
.xl68
  {color:#0563C1; text-decoration:underline; text-underline-style:single;}
-->
</style>
</head>
<body>
<table border=0 cellpadding=0 cellspacing=0 width=240>
<!--StartFragment-->
 <col width=80 span=3>
 <tr height=20>
  <td height=20 class=xl65 width=80>Rôle</td>
  <td class=xl66>ital souligné</td>
  <td class=xl67>barré</td>
 </tr>
 <tr height=20>
  <td height=20>M<font class="font5">me</font> <b>gras</b></td>
  <td class=xl68><a href="https://example.com/a">un lien</a></td>
  <td><a href="javascript:alert(1)">piège</a><img src="x" onerror="window.top.__pasted = true"></td>
 </tr>
 <tr height=40>
  <td height=40 style='mso-data-placement:same-cell'>ligne 1<br>
    ligne 2</td>
  <td colspan=2 style='mso-ignore:colspan'>large &amp; 𝄞 <i>fin</i></td>
 </tr>
<!--EndFragment-->
</table>
</body></html>`

const openTable = (mode) => {
  cy.viewport(1100, 660)
  cy.visit('/wagtail-admin/login/')
  cy.get('#id_username').type('demo')
  cy.get('#id_password').type('admin{enter}')
  cy.url().should('not.include', '/login/')
  cy.visit(`/wagtail-admin/pages/${PAGE_ID}/edit/`, {
    onBeforeLoad: (win) => win.localStorage.setItem('wagtail:draftail-toolbar', mode),
  })
  editor().then(($editor) => {
    $editor.find('.TableBlock button.no').each((_, button) => button.click())
  })
  editor().find('.public-DraftStyleDefault-block').first().click().type('{ctrl}{end}{enter}')
  editor().find('.Draftail-BlockToolbar__trigger').click()
  cy.focused().type('Tabl')
  cy.contains(/^\s*(Tableau|Table)\s*$/).click()
  size(2, 2)
  cell(1, 1).should('exist')
}

describe('Spreadsheet behaviour', () => {
  beforeEach(() => openTable('floating'))

  it('has no button bar, only a help line', () => {
    cy.get('.TableEditor button.button').should('have.length', 2)
    cy.get('.TableEditor__tools').should('not.exist')
    cy.get('.TableEditor__help').should('be.visible').and('contain', 'Tab')
    cy.get('.TableEditor__help').should(($help) => expect($help[0].offsetHeight, 'one line').to.be.lessThan(40))
  })

  it('moves with Tab, Shift+Tab and Enter, and adds a row at the end', () => {
    click(0, 0)
    focused(0, 0)
    type('a')
    press('Tab')
    focused(0, 1)
    type('b')
    press('Tab')
    focused(1, 0)
    press('Tab', SHIFT)
    focused(0, 1)
    press('Tab')
    press('Tab')
    focused(1, 1)
    type('d')
    press('Tab')
    size(3, 2)
    focused(2, 0)
    type('e')
    // Enter goes down, and stays in the last row.
    click(0, 1)
    focused(0, 1)
    press('Enter')
    focused(1, 1)
    press('Enter')
    focused(2, 1)
    press('Enter')
    focused(2, 1)
    size(3, 2)
    // Typed just before a row was added, with no pause: nothing is lost.
    texts([['a', 'b'], ['', 'd'], ['e', '']])
    // Shift+Tab in the first cell leaves the grid.
    click(0, 0)
    focused(0, 0)
    press('Tab', SHIFT)
    cy.document().should((doc) => {
      expect(doc.activeElement.closest('.TableEditor td'), 'focus left the cells').to.equal(null)
    })
  })

  it('inserts a new line with Alt+Enter and Shift+Enter', () => {
    click(1, 0)
    focused(1, 0)
    type('one')
    press('Enter', ALT)
    type('two')
    press('Enter', SHIFT)
    type('three')
    focused(1, 0)
    texts([['', ''], ['one\ntwo\nthree', '']])
    confirmAndRead().then((data) => {
      const blocks = data.rows[1][0].blocks
      expect(blocks.map((b) => [b.type, b.text])).to.deep.equal(
        [['unstyled', 'one'], ['unstyled', 'two'], ['unstyled', 'three']])
    })
    editor().find('.TableBlock table tbody tr').eq(1).find('td').first().find('br').should('have.length', 2)
  })

  it('moves with the arrows only from the edge of the text', () => {
    fill([['abc', 'def'], ['ghi', 'jkl']])
    click(0, 0)
    focused(0, 0)
    press('End')
    press('ArrowLeft')
    focused(0, 0)
    press('ArrowRight')
    focused(0, 0)
    press('ArrowRight')
    focused(0, 1)
    // The caret arrives at the start of the next cell.
    press('ArrowLeft')
    focused(0, 0)
    press('ArrowDown')
    focused(1, 0)
    press('ArrowUp')
    focused(0, 0)
    // No neighbour: nothing happens.
    press('ArrowUp')
    focused(0, 0)
    // In a cell with two lines, Up and Down first move inside the text.
    press('End')
    press('Enter', ALT)
    type('second')
    press('ArrowUp')
    focused(0, 0)
    press('ArrowDown')
    focused(0, 0)
    press('ArrowDown')
    focused(1, 0)
    // Shift+arrows stay in the text.
    press('ArrowLeft', SHIFT)
    focused(1, 0)
  })

  it('selects a range by dragging or Shift+click, and clears it', () => {
    fill([['a', 'b'], ['c', 'd']])
    drag([0, 0], [1, 1])
    selected(4)
    focused(0, 0)
    press('Escape')
    selected(0)
    focused(0, 0)

    click(1, 0)
    click(1, 1, { modifiers: SHIFT })
    selected(2)
    focused(1, 0)
    press('Delete')
    selected(2)
    texts([['a', 'b'], ['', '']])
    press('Escape')

    click(0, 0)
    click(0, 1, { modifiers: SHIFT })
    press('Backspace')
    texts([['', ''], ['', '']])
    focused(0, 0)
    // Typing goes into the current cell and ends the range.
    type('z')
    selected(0)
    texts([['z', ''], ['', '']])
  })

  it('still selects text by dragging inside one cell', () => {
    fill([['some words here', '']])
    cell(0, 0).find('[data-text="true"]').then(($text) => {
      const rect = $text[0].getBoundingClientRect()
      const at = (x) => {
        const range = { getBoundingClientRect: () => ({ left: x, top: rect.top, width: 0, height: rect.height }) }
        return pointIn(range)
      }
      const held = { button: 'left', buttons: 1 }
      return mouse('mousePressed', at(rect.left + 1), { ...held, clickCount: 1 })
        .then(() => mouse('mouseMoved', at(rect.left + rect.width / 2), held))
        .then(() => mouse('mouseMoved', at(rect.right), held))
        .then(() => mouse('mouseReleased', at(rect.right), { button: 'left', clickCount: 1 }))
    })
    cy.window().should((win) => expect(win.getSelection().toString()).to.equal('some words here'))
    selected(0)
    press('Delete')
    texts([['', ''], ['', '']])
  })

  it('inserts and deletes through the right-click menu', () => {
    fill([['a', 'b'], ['c', 'd']])
    click(1, 1, { button: 'right' })
    menu().should('be.visible')
    item(/Delete row 2|Supprimer la ligne 2/)
    item(/Delete column B|Supprimer la colonne B/)
    item(/Insert a row above|Insérer une ligne au-dessus/).click()
    menu().should('not.exist')
    size(3, 2)
    texts([['a', 'b'], ['', ''], ['c', 'd']])
    focused(1, 1)

    // Right-click inside a range keeps it; the labels are plural.
    drag([0, 0], [1, 1])
    click(1, 0, { button: 'right' })
    selected(4)
    item(/Insert 2 rows below|Insérer 2 lignes en dessous/)
    item(/Delete rows 1 to 2|Supprimer les lignes 1 à 2/)
    item(/Delete columns A to B|Supprimer les colonnes A à B/).should('be.disabled')
    item(/Insert 2 columns on the right|Insérer 2 colonnes à droite/).click()
    size(3, 4)
    texts([['a', 'b', '', ''], ['', '', '', ''], ['c', 'd', '', '']])
    selected(4)

    // Right-click outside the range selects that cell first.
    click(2, 0, { button: 'right' })
    selected(0)
    item(/Delete row 3|Supprimer la ligne 3/).click()
    size(2, 4)

    drag([0, 1], [0, 3])
    click(0, 2, { button: 'right' })
    item(/Delete columns B to D|Supprimer les colonnes B à D/).click()
    size(2, 1)
    texts([['a'], ['']])
    click(0, 0, { button: 'right' })
    item(/Delete column A|Supprimer la colonne A/).should('be.disabled')
    item(/Insert a column on the left|Insérer une colonne à gauche/).click()
    size(2, 2)
    texts([['', 'a'], ['', '']])
    click(0, 1, { button: 'right' })
    item(/Clear contents|Effacer le contenu/).click()
    texts([['', ''], ['', '']])
  })

  it('opens the menu from the keyboard', () => {
    click(0, 0)
    focused(0, 0)
    press('F10', SHIFT)
    menu().should('be.visible')
    item(/Clear contents|Effacer le contenu/).should('have.focus')
    press('ArrowDown')
    item(/Insert a row above|Insérer une ligne au-dessus/).should('have.focus')
    press('End')
    item(/Delete column A|Supprimer la colonne A/).should('have.focus')
    press('ArrowDown')
    item(/Clear contents|Effacer le contenu/).should('have.focus')
    press('Escape')
    menu().should('not.exist')
    focused(0, 0)

    press('ContextMenu')
    menu().should('be.visible')
    press('ArrowDown')
    press('ArrowDown')
    press('Enter')
    menu().should('not.exist')
    size(3, 2)
    focused(1, 0)
    press('F10', SHIFT)
    press('Tab')
    menu().should('not.exist')
    focused(1, 0)
  })

  it('leaves Shift+right-click to the browser', () => {
    cell(0, 0).then(($content) => {
      const win = $content[0].ownerDocument.defaultView
      const event = new win.MouseEvent('contextmenu', { shiftKey: true, bubbles: true, cancelable: true })
      expect($content[0].dispatchEvent(event), 'not prevented').to.equal(true)
    })
    menu().should('not.exist')
  })

  it('fills cells from an Excel clipboard, with the enabled formatting only', () => {
    click(0, 0)
    focused(0, 0)
    paste(0, 0, { 'text/html': EXCEL_HTML, 'text/plain': 'Rôle\tital souligné\tbarré' })
    size(3, 3)
    selected(9)
    texts([
      ['Rôle', 'ital souligné', 'barré'],
      ['Mme gras', 'un lien', 'piège'],
      ['ligne 1\nligne 2', 'large & 𝄞 fin', ''],
    ])
    cy.window().its('__pasted').should('not.exist')
    cy.get('.TableEditor img, .TableEditor .public-DraftEditor-content style').should('not.exist')
    confirmAndRead().then((data) => {
      const block = (r, c) => data.rows[r][c].blocks[0]
      const styles = (r, c) => block(r, c).inlineStyleRanges.map((s) => [s.style, s.offset, s.length])
      expect(styles(0, 0)).to.deep.equal([['BOLD', 0, 4]])
      // The default editor has no underline.
      expect(styles(0, 1)).to.deep.equal([['ITALIC', 0, 13]])
      expect(styles(0, 2)).to.deep.equal([['STRIKETHROUGH', 0, 5]])
      expect(styles(1, 0)).to.have.deep.members([['SUPERSCRIPT', 1, 2], ['BOLD', 4, 4]])
      expect(Object.values(data.rows[1][1].entityMap).map((e) => [e.type, e.data.url]))
        .to.deep.equal([['LINK', 'https://example.com/a']])
      expect(block(1, 1).inlineStyleRanges).to.deep.equal([])
      expect(Object.keys(data.rows[1][2].entityMap)).to.have.length(0)
      // Offsets count code points: the clef is one.
      expect(styles(2, 1)).to.deep.equal([['ITALIC', 10, 3]])
    })
    editor().find('.TableBlock table sup').should('have.text', 'me')
  })

  it('fills cells from tab-separated text and grows the table', () => {
    click(1, 1)
    focused(1, 1)
    paste(1, 1, { 'text/plain': 'a\t"two\nlines, ""quoted"""\tc\r\nd\t\tf\r\n' })
    size(3, 4)
    texts([['', '', '', ''], ['', 'a', 'two\nlines, "quoted"', 'c'], ['', 'd', '', 'f']])
    focused(1, 1)
    type('!')
    texts([['', '', '', ''], ['', 'a!', 'two\nlines, "quoted"', 'c'], ['', 'd', '', 'f']])
  })

  it('pastes a single value as before', () => {
    click(0, 0)
    focused(0, 0)
    type('x ')
    paste(0, 0, { 'text/html': '<table><tr><td>one value</td></tr></table>', 'text/plain': 'one value' })
    size(2, 2)
    cell(0, 0).should('contain', 'one value')
    paste(0, 0, { 'text/plain': ' and\nlines' })
    size(2, 2)
    cell(0, 0).should('contain', 'lines')
    cell(0, 1).should('have.text', '')
  })

  it('pastes a large block', () => {
    click(0, 0)
    focused(0, 0)
    const text = Array.from({ length: 40 }, (_, r) => `${r}\tb\tc\td\te`).join('\n')
    const started = Date.now()
    paste(0, 0, { 'text/plain': text })
    size(40, 5)
    cell(39, 4).should('contain', 'e')
    cy.then(() => cy.log(`200 cells in ${Date.now() - started} ms`))
  })

  it('looks like a spreadsheet', () => {
    cy.get('.TableEditor select').select('row')
    fill([['Rôle', 'Interprète'], ['Faust', 'M. Duprez']])
    click(1, 1)
    paste(1, 1, { 'text/plain': 'M. Duprez\tténor\nM. Levasseur\tbasse\nMme Dorus-Gras\tsoprano' })
    click(0, 2)
    type('Tessiture')
    click(2, 0)
    type('Méphistophélès')
    click(3, 0)
    type('Marguerite')
    drag([1, 1], [3, 2])
    selected(6)
    click(3, 2, { button: 'right' })
    menu().should('be.visible')
    item(/Insert 3 rows above|Insérer 3 lignes au-dessus/)
    // The Django debug toolbar of a dev server is not part of the editor.
    cy.document().then((doc) => doc.getElementById('djDebug')?.remove())
    cy.screenshot('range-and-menu', { capture: 'viewport', overwrite: true })
  })
})

describe('Spreadsheet behaviour, pinned toolbar', () => {
  beforeEach(() => openTable('sticky'))

  it('selects upwards through the toolbar of the current cell', () => {
    click(1, 0)
    focused(1, 0)
    cy.get('.TableEditor .Draftail-Editor--focus .Draftail-Toolbar').should('be.visible')
    drag([1, 0], [0, 0])
    selected(2)
    focused(1, 0)
    press('Escape')
    selected(0)
  })
})
