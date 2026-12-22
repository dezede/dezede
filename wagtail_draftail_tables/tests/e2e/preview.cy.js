// The table preview of the main editor must look like the Draftail cells.
const PAGE_ID = Cypress.expose('PAGE_ID') || 3
const FIELD = Cypress.expose('FIELD') || 'body'

// One paragraph per cell. `ranges` are [text to find, style or entity].
const cell = (text, styles = [], entities = []) => ({ text, styles, entities })

// The test project has two decorators of its own. `hashtag` leaves entities
// alone, so this link stays whole. `exclamation` takes its character anyway, so
// the second link is lost, in the cell editor and in the preview alike.
const LINKED_HASHTAG = 'linked #tag here'
const LOST_LINK = 'lost ¡ link'
// Contentstate offsets count code points, and the clef is one.
const ASTRAL = '𝄞 #clef and #note'
const LINKS = 6

const CELLS = [
  cell('external link', [['link', 'BOLD']], [['external link', 'LINK', { url: 'https://example.com/' }]]),
  cell('write to us', [], [['write to us', 'LINK', { url: 'mailto:a@example.com' }]]),
  cell('broken link', [], [['broken link', 'LINK', { url: null }]]),
  cell('a document', [], [['a document', 'DOCUMENT', { id: 1, url: '/documents/1/a.pdf', filename: 'a.pdf' }]]),
  cell('a page', [], [['a page', 'LINK', { id: 3, url: '/x/', parentId: 1 }]]),
  cell(LINKED_HASHTAG, [], [[LINKED_HASHTAG, 'LINK', { url: 'https://example.com/' }]]),
  cell(LOST_LINK, [], [[LOST_LINK, 'LINK', { url: 'https://example.com/' }]]),
  cell(ASTRAL, [['#note', 'ITALIC']]),
  cell('plain highlighted bold', [['highlighted bold', 'HIGHLIGHT'], ['bold', 'BOLD']]),
  cell('Mme struck bold italic', [
    ['me', 'SUPERSCRIPT'], ['struck', 'STRIKETHROUGH'], ['bold', 'BOLD'], ['italic', 'ITALIC'],
  ]),
]

// What the decorators of the project mark in each cell.
const MARKS = {
  [LOST_LINK]: [['¡', 'TestExclamation']],
  [ASTRAL]: [['#clef', 'TestHashtag'], ['#note', 'TestHashtag']],
}

const codePoints = (text) => Array.from(text).length
const range = (text, part) => ({
  offset: codePoints(text.slice(0, text.indexOf(part))), length: codePoints(part),
})

const toRaw = ({ text, styles, entities }, index) => ({
  blocks: [{
    key: `cell${index}`, text, type: 'unstyled', depth: 0, data: {},
    inlineStyleRanges: styles.map(([part, style]) => ({ ...range(text, part), style })),
    entityRanges: entities.map(([part], key) => ({ ...range(text, part), key })),
  }],
  entityMap: Object.fromEntries(entities.map(([, type, data], key) => [key, { type, mutability: 'MUTABLE', data }])),
})

const PARAGRAPH = 'outside #one then linked #two'

const CONTENT = {
  blocks: [{
    key: 'text1', text: PARAGRAPH, type: 'unstyled', depth: 0, data: {}, inlineStyleRanges: [],
    entityRanges: [{ ...range(PARAGRAPH, 'linked #two'), key: 1 }],
  }, {
    key: 'table', text: ' ', type: 'atomic', depth: 0, data: {}, inlineStyleRanges: [],
    entityRanges: [{ offset: 0, length: 1, key: 0 }],
  }],
  entityMap: {
    1: { type: 'LINK', mutability: 'MUTABLE', data: { url: 'https://example.com/' } },
    0: { type: 'TABLE', mutability: 'IMMUTABLE', data: { header: 'none', rows: CELLS.map((c, i) => [toRaw(c, i)]) } },
  },
}

const MARK = '.TestHashtag, .TestExclamation, .TestUnlisted'

const PROPERTIES = [
  'color', 'fontSize', 'fontWeight', 'fontStyle', 'fontVariantCaps', 'textDecorationLine',
  'verticalAlign', 'backgroundColor',
]

// What a reader sees of each piece of a cell: entities with their icon, the
// marks of the decorators, and the computed style of each character.
const describeCell = (element) => {
  const win = element.ownerDocument.defaultView
  const links = Array.from(element.querySelectorAll('.TooltipEntity')).map((link) => {
    const icon = link.querySelector('svg')
    return {
      text: link.textContent,
      icon: icon.getAttribute('class').split(' ').filter((c) => c.startsWith('icon')),
      iconSize: [win.getComputedStyle(icon).width, win.getComputedStyle(icon).height],
      color: win.getComputedStyle(link).color,
      underline: win.getComputedStyle(link).textDecorationLine,
    }
  })
  const marks = Array.from(element.querySelectorAll(MARK)).map((span) => [span.textContent, span.className])
  const styles = []
  const walker = element.ownerDocument.createTreeWalker(element, win.NodeFilter.SHOW_TEXT)
  for (let node = walker.nextNode(); node; node = walker.nextNode()) {
    // Text decorations are not inherited, so they are gathered up to the cell.
    const decorations = new Set()
    for (let e = node.parentElement; e !== element; e = e.parentElement) {
      win.getComputedStyle(e).textDecorationLine.split(' ').forEach((d) => d !== 'none' && decorations.add(d))
    }
    const style = win.getComputedStyle(node.parentElement)
    Array.from(node.data).forEach((char) => styles.push([
      char,
      ...PROPERTIES.filter((p) => !['backgroundColor', 'textDecorationLine', 'verticalAlign'].includes(p)).map((p) => style[p]),
      Array.from(decorations).sort().join(' '),
      node.parentElement.closest('sup, [style*="vertical-align: super"]') ? 'super' : '',
    ]))
  }
  return { links, marks, styles }
}

describe('Table preview', () => {
  beforeEach(() => {
    cy.viewport(1100, 660)
    cy.visit('/wagtail-admin/login/')
    cy.get('#id_username').type('demo')
    cy.get('#id_password').type('admin{enter}')
    cy.url().should('not.include', '/login/')
    // The content is set before Wagtail starts the editor. Nothing is saved.
    cy.visit(`/wagtail-admin/pages/${PAGE_ID}/edit/`, {
      onBeforeLoad: (win) => win.document.addEventListener('DOMContentLoaded', () => {
        win.document.querySelector(`input[name="${FIELD}"]`).value = JSON.stringify(CONTENT)
      }),
    })
  })

  it('draws links, decorators and styles as a cell editor does', () => {
    // One decorator script loads before the one of the package and one after.
    cy.get('script[src]').then(($scripts) => {
      const order = Array.from($scripts, (script) => script.src.split('/').pop().split('.')[0])
      const index = (name) => order.indexOf(name)
      expect(index('exclamation')).to.be.at.least(0).and.below(index('table'))
      expect(index('hashtag')).to.be.above(index('table'))
    })
    cy.get('.TableBlock__table td').should('have.length', CELLS.length)
    cy.get('.TableBlock__table a').should('have.length', LINKS).and('not.have.attr', 'href')
    cy.get('.TableBlock').then(($block) => $block[0].scrollIntoView({ block: 'center' }))
    cy.wait(300)
    cy.screenshot('preview-in-editor', { capture: 'viewport', overwrite: true })
    cy.get('.TableBlock__table td').eq(0).find('a.TooltipEntity').click()
    cy.get('.Tooltip__button').should('not.exist')
    cy.url().should('include', '/edit/')

    cy.contains('.TableBlock button', /Edit|Modifier/).click()
    cy.get('.TableEditor .public-DraftEditor-content').should('have.length', CELLS.length)
    cy.get('.TableEditor .TooltipEntity').should('have.length', LINKS)
    cy.wait(500)
    cy.get('.TableEditor .public-DraftEditor-content').then(($cells) => {
      cy.get('.TableBlock__table td').then(($previews) => {
        // The preview has the text size of the main editor, cells are smaller.
        const { fontSize } = $cells[0].ownerDocument.defaultView.getComputedStyle($cells[0])
        $previews[0].closest('table').style.fontSize = fontSize
        $cells.each((i, content) => {
          const real = describeCell(content)
          const preview = describeCell($previews[i])
          expect(preview.links, `links of cell ${i}`).to.deep.equal(real.links)
          expect(preview.marks, `marks of cell ${i}`).to.deep.equal(real.marks)
          expect(real.marks, `decorators of cell ${i}`).to.deep.equal(MARKS[CELLS[i].text] || [])
          if (CELLS[i].text === LINKED_HASHTAG) {
            expect(real.links.map((l) => [l.text, l.icon])).to.deep.equal(
              [[LINKED_HASHTAG, ['icon', 'icon-link']]])
          }
          if (CELLS[i].text === LOST_LINK) expect(real.links).to.have.length(0)
          expect(preview.styles, `styles of cell ${i}`).to.deep.equal(real.styles)
        })
        // The custom style comes from the `style` object of its feature.
        const highlighted = $previews.find('span').filter((_, span) => span.style.fontVariant === 'small-caps')
        expect(highlighted.text()).to.equal('highlighted bold')
        expect(getComputedStyle(highlighted[0]).color).to.equal('rgb(128, 0, 128)')
        // Both side by side, for the eye.
        const doc = $cells[0].ownerDocument
        const copy = doc.createElement('div')
        copy.className = 'TableBlock'
        copy.style.cssText = 'margin: 0'
        copy.append($previews[0].closest('table').cloneNode(true))
        const body = doc.querySelector('.TableEditor__body')
        body.style.cssText = 'display: flex; gap: 3rem; align-items: flex-start; padding-top: 1rem'
        const column = (title, node) => {
          const box = doc.createElement('div')
          const caption = doc.createElement('p')
          caption.textContent = title
          box.append(caption, node)
          return box
        }
        body.replaceChildren(
          column('Draftail cells', body.querySelector('table')),
          column('Preview', copy),
        )
        doc.getElementById('djDebug')?.remove()
        doc.activeElement.blur()
      })
    })
    cy.screenshot('preview-and-cells', { capture: 'viewport', overwrite: true })
  })

  it('marks the hashtag of a link once the link is removed', () => {
    const main = () => cy.get(`input[name="${FIELD}"] ~ [data-draftail-editor-wrapper] .DraftEditor-root`)
      .find('[data-block="true"]').first()
    // The link is drawn, and only the hashtag outside it is marked.
    const check = (block, outside, inside) => {
      block().find('a.TooltipEntity').should('have.length', 1).and('contain', inside)
        .find('.icon-link').should('exist')
      block().find('.TestHashtag').should('have.length', outside)
      block().find('.TooltipEntity .TestHashtag').should('not.exist')
    }
    const removeLink = (block) => {
      block().find('a.TooltipEntity').click()
      cy.contains('.Tooltip__button', /Remove|Supprimer/).click()
      block().find('a.TooltipEntity').should('not.exist')
    }

    check(main, 1, 'linked #two')
    removeLink(main)
    main().find('.TestHashtag').should('have.length', 2)

    cy.contains('.TableBlock button', /Edit|Modifier/).click()
    const index = CELLS.findIndex((c) => c.text === LINKED_HASHTAG)
    const linked = () => cy.get(`.TableEditor td[data-row="${index}"]`)
    check(linked, 0, LINKED_HASHTAG)
    removeLink(linked)
    linked().find('.TestHashtag').should('have.text', '#tag')

    // The preview follows once the table is confirmed.
    cy.contains('.TableEditor button', /Confirm|Valider/).click()
    cy.get('.TableEditor').should('not.exist')
    cy.get('.TableBlock__table td').eq(index).find('.TestHashtag').should('have.text', '#tag')
    cy.get('.TableBlock__table td').eq(index).find('a').should('not.exist')
  })
})
