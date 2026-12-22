// The preview of the main editor cannot be edited, so selecting in it must not
// open the toolbar. Mouse and keys go through the browser's debugger protocol:
// only real input makes a native selection. Chromium-based browsers only.
const PAGE_ID = Cypress.expose('PAGE_ID') || 3
const FIELD = Cypress.expose('FIELD') || 'body'

const debug = (command, params) => Cypress.automation('remote:debugger:protocol', { command, params })
const mouse = (type, point, extra) => debug('Input.dispatchMouseEvent', { type, ...point, ...extra })

// A point in the text of an element, in the coordinates of the Cypress window.
const pointIn = (element, at) => {
  const range = element.ownerDocument.createRange()
  range.selectNodeContents(element)
  const rect = range.getBoundingClientRect()
  const frame = window.parent.document.querySelector('iframe.aut-iframe')
  const box = frame.getBoundingClientRect()
  const scale = box.width / frame.offsetWidth
  return {
    x: box.left + (rect.left + 1 + (rect.width - 2) * at) * scale,
    y: box.top + (rect.top + rect.height / 2) * scale,
  }
}

const text = (content) => cy.contains('[data-text="true"]', content)
const previewCell = (index) => cy.get('.TableBlock__table td').eq(index)
const toolbar = () => cy.get('.Draftail-FloatingToolbar')

const drag = (from, start, to, end) => {
  from.then(($from) => to.then(($to) => {
    const points = [pointIn($from[0], start), pointIn($to[0], end)]
    const held = { button: 'left', buttons: 1 }
    const middle = { x: (points[0].x + points[1].x) / 2, y: (points[0].y + points[1].y) / 2 }
    return mouse('mousePressed', points[0], { ...held, clickCount: 1 })
      .then(() => mouse('mouseMoved', middle, held))
      .then(() => mouse('mouseMoved', points[1], held))
      .then(() => mouse('mouseReleased', points[1], { button: 'left', clickCount: 1 }))
  }))
  // Draft.js reads the selection, and the toolbar opens, a moment later.
  cy.wait(300)
}

const clicks = (target, count) => {
  target.then(($target) => {
    const point = pointIn($target[0], 0.3)
    let chain = Cypress.Promise.resolve()
    for (let i = 1; i <= count; i++) {
      chain = chain
        .then(() => mouse('mousePressed', point, { button: 'left', buttons: 1, clickCount: i }))
        .then(() => mouse('mouseReleased', point, { button: 'left', clickCount: i }))
    }
    return chain
  })
  cy.wait(300)
}

const press = (key, code, windowsVirtualKeyCode, modifiers = 0, commands = []) => {
  const params = { key, code, windowsVirtualKeyCode, modifiers }
  cy.wrap(null, { log: false }).then(() => debug('Input.dispatchKeyEvent', { ...params, type: 'rawKeyDown', commands }))
  cy.wrap(null, { log: false }).then(() => debug('Input.dispatchKeyEvent', { ...params, type: 'keyUp' }))
  cy.wait(200, { log: false })
}
const CTRL = 2

const block = (key, content) => ({
  key, text: content, type: 'unstyled', depth: 0, data: {}, inlineStyleRanges: [], entityRanges: [],
})
const cellOf = (content) => ({ blocks: [block(`c${content.length}`, content)], entityMap: {} })
const CONTENT = {
  blocks: [
    block('a', 'before the table'),
    { ...block('t', ' '), type: 'atomic', entityRanges: [{ offset: 0, length: 1, key: 0 }] },
    block('z', 'after the table'),
  ],
  entityMap: {
    0: {
      type: 'TABLE',
      mutability: 'IMMUTABLE',
      data: {
        header: 'none',
        rows: [[cellOf('alpha beta gamma'), cellOf('delta epsilon')], [cellOf('zeta eta'), cellOf('theta iota')]],
      },
    },
  },
}

// The types of the blocks that would be saved.
const blocksShouldBe = (types) => {
  cy.get(`input[name="${FIELD}"]`).should(($input) => {
    expect(JSON.parse($input.val()).blocks.map((b) => b.type)).to.deep.equal(types)
  })
}

describe('Selection in the table preview', () => {
  beforeEach(() => {
    cy.viewport(1100, 700)
    cy.visit('/wagtail-admin/login/')
    cy.get('#id_username').type('demo')
    cy.get('#id_password').type('admin{enter}')
    cy.url().should('not.include', '/login/')
    // The content is set before Wagtail starts the editor. Nothing is saved.
    cy.visit(`/wagtail-admin/pages/${PAGE_ID}/edit/`, {
      onBeforeLoad: (win) => {
        win.localStorage.setItem('wagtail:draftail-toolbar', 'floating')
        win.document.addEventListener('DOMContentLoaded', () => {
          win.document.querySelector(`input[name="${FIELD}"]`).value = JSON.stringify(CONTENT)
        })
      },
    })
    cy.get('.TableBlock__table td').should('have.length', 4)
    cy.get('.TableBlock').then(($block) => $block[0].scrollIntoView({ block: 'center' }))
    cy.wait(300)
  })

  const gestures = {
    'a drag inside a cell': () => drag(previewCell(0), 0, previewCell(0), 0.8),
    'a drag across cells': () => drag(previewCell(0), 0.2, previewCell(3), 0.8),
    'a drag from the table into the text': () => drag(previewCell(0), 0.5, text('after the table'), 0.5),
    'a double click': () => clicks(previewCell(0), 2),
    'a triple click': () => clicks(previewCell(0), 3),
  }
  Object.entries(gestures).forEach(([name, gesture]) => {
    it(`does not open the toolbar on ${name}`, () => {
      gesture()
      toolbar().should('not.exist')
      cy.window().should((win) => expect(win.getSelection().toString()).to.equal(''))
    })
  })

  it('still opens the toolbar on the text after the table', () => {
    drag(text('after the table'), 0, text('after the table'), 0.5)
    toolbar().should('be.visible')
  })

  // The table block is then part of the selection of the editor.
  it('still opens the toolbar on a selection that spans the table', () => {
    drag(text('before the table'), 0.3, text('after the table'), 0.5)
    toolbar().should('be.visible')
    cy.window().should((win) => {
      expect(win.getSelection().toString()).to.contain('the table').and.not.contain('alpha')
    })
  })

  it('copies, pastes and deletes the table with the text around it', () => {
    text('after the table').click()
    press('a', 'KeyA', 65, CTRL, ['selectAll'])
    press('x', 'KeyX', 88, CTRL, ['cut'])
    cy.get('.TableBlock').should('not.exist')
    press('v', 'KeyV', 86, CTRL, ['paste'])
    cy.get('.TableBlock__table td').should('have.length', 4).first().should('have.text', 'alpha beta gamma')
    blocksShouldBe(['unstyled', 'atomic', 'unstyled'])
  })

  it('deletes the table with Backspace from the next line', () => {
    text('after the table').click()
    press('Home', 'Home', 36)
    press('Backspace', 'Backspace', 8)
    cy.get('.TableBlock').should('not.exist')
    blocksShouldBe(['unstyled', 'unstyled'])
  })

  it('keeps the buttons of the preview working', () => {
    cy.contains('.TableBlock button', /Edit|Modifier/).click()
    cy.get('.TableEditor').should('be.visible')
    cy.contains('.TableEditor button', /Cancel|Annuler/).click()
    cy.contains('.TableBlock button', /Delete|Supprimer/).click()
    cy.get('.TableBlock').should('not.exist')
  })
})
