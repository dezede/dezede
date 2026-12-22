// The table preview of wagtail-draftail-tables must show what Dezède adds to
// the cells as the cell editors do: links to records, non-breaking spaces and
// small capitals. The letter comes from `./manage.py seed_demo`.
const LETTER = 'Lambert Delorme à Corentin Aubrac, 3 février 1772'

const NBSP = '\u00a0'
const NARROW = '\u202f'

// One paragraph per cell. `ranges` are [text to find, style or entity].
const cell = (text, styles = [], entities = []) => ({ text, styles, entities })

// The `nbsp` decorator leaves the spaces of a link alone, or the link would not
// be drawn.
const LINKED_SPACE = `linked${NBSP}space${NARROW}here`
const MARKED = `M.${NBSP}Duprez 10${NARROW}000`
const SMALL_CAPS = 'in small caps'
const LINKS = 3

const CELLS = [
  cell('Berlioz', [], [['Berlioz', 'INDIVIDU-LINK', { id: '1', string: 'Berlioz' }]]),
  cell('Paris', [], [['Paris', 'LIEU-LINK', { id: '1', string: 'Paris' }]]),
  cell(MARKED),
  cell(LINKED_SPACE, [], [[LINKED_SPACE, 'LINK', { url: 'https://example.com/' }]]),
  cell(SMALL_CAPS, [['small caps', 'SMALL_CAPS']]),
]

const toRaw = ({ text, styles, entities }, index) => ({
  blocks: [{
    key: `cell${index}`, text, type: 'unstyled', depth: 0, data: {},
    inlineStyleRanges: styles.map(([part, style]) => ({ offset: text.indexOf(part), length: part.length, style })),
    entityRanges: entities.map(([part], key) => ({ offset: text.indexOf(part), length: part.length, key })),
  }],
  entityMap: Object.fromEntries(entities.map(([, type, data], key) => [key, { type, mutability: 'MUTABLE', data }])),
})

const PARAGRAPH = `outside${NBSP}then linked${NBSP}space`

const CONTENT = {
  blocks: [{
    key: 'text1', text: PARAGRAPH, type: 'unstyled', depth: 0, data: {}, inlineStyleRanges: [],
    entityRanges: [{ offset: PARAGRAPH.indexOf('linked'), length: `linked${NBSP}space`.length, key: 1 }],
  }, {
    key: 'table', text: ' ', type: 'atomic', depth: 0, data: {}, inlineStyleRanges: [],
    entityRanges: [{ offset: 0, length: 1, key: 0 }],
  }],
  entityMap: {
    1: { type: 'LINK', mutability: 'MUTABLE', data: { url: 'https://example.com/' } },
    0: { type: 'TABLE', mutability: 'IMMUTABLE', data: { header: 'none', rows: CELLS.map((c, i) => [toRaw(c, i)]) } },
  },
}

const PROPERTIES = [
  'color', 'fontSize', 'fontWeight', 'fontStyle', 'fontVariantCaps', 'textDecorationLine',
  'verticalAlign', 'backgroundColor',
]

// What a reader sees of each piece of a cell: entities with their icon, marked
// spaces, and the computed style of the innermost element of each text.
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
  const spaces = Array.from(element.querySelectorAll('.Draftail-nbsp')).map((span) => [
    span.textContent, span.className, win.getComputedStyle(span).backgroundColor,
  ])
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
  return { links, spaces, styles }
}

describe('Table preview in the editor', () => {
  beforeEach(() => {
    cy.visit('/connexion')
    cy.get('input[name="login"]').type('demo')
    cy.get('input[name="password"]').type('admin{enter}')
    // A refused sign-in stays on /connexion/ or goes to /confirmation-email/.
    cy.location('pathname').should('not.match', /^\/(connexion|confirmation-email)/)

    cy.visit('/wagtail-admin/pages/search/?q=Aubrac')
    cy.contains('a', LETTER).invoke('attr', 'href').then((href) => {
      // The content is set before Wagtail starts the editor. Nothing is saved.
      cy.visit(href, {
        onBeforeLoad: (win) => win.document.addEventListener('DOMContentLoaded', () => {
          win.document.querySelector('input[name="description"]').value = JSON.stringify(CONTENT)
        }),
      })
    })
  })

  it('draws record links, spaces and small capitals as a cell editor does', () => {
    cy.get('.TableBlock__table td').should('have.length', CELLS.length)
    cy.get('.TableBlock__table a').should('have.length', LINKS)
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
          expect(preview.spaces, `spaces of cell ${i}`).to.deep.equal(real.spaces)
          expect(preview.styles, `styles of cell ${i}`).to.deep.equal(real.styles)
          if (CELLS[i].text === MARKED) {
            expect(real.spaces.map(([char, classes]) => [char, classes])).to.deep.equal([
              [NBSP, 'Draftail-nbsp'], [NARROW, 'Draftail-nbsp Draftail-nbsp--narrow'],
            ])
          }
          if (CELLS[i].text === LINKED_SPACE) {
            expect(preview.links.map((l) => l.text)).to.deep.equal([LINKED_SPACE])
            expect(preview.spaces, 'no mark inside a link').to.have.length(0)
          }
          if (CELLS[i].text === SMALL_CAPS) {
            const caps = preview.styles.filter(([, , , , , variant]) => variant === 'small-caps')
            expect(caps.map(([char]) => char).join('')).to.equal('small caps')
          }
        })
      })
    })
  })

  it('marks the spaces of a link once the link is removed', () => {
    const main = () => cy.get('input[name="description"] ~ [data-draftail-editor-wrapper] .DraftEditor-root')
      .find('[data-block="true"]').first()
    // The link is drawn, and only the space outside it is marked.
    const check = (block, outside, inside) => {
      block().find('a.TooltipEntity').should('have.length', 1).and('contain', inside)
        .find('.icon-link').should('exist')
      block().find('.Draftail-nbsp').should('have.length', outside)
      block().find('.TooltipEntity .Draftail-nbsp').should('not.exist')
    }
    const removeLink = (block) => {
      block().find('a.TooltipEntity').click()
      cy.contains('.Tooltip__button', /Remove|Supprimer/).click()
      block().find('a.TooltipEntity').should('not.exist')
    }

    check(main, 1, `linked${NBSP}space`)
    removeLink(main)
    main().find('.Draftail-nbsp').should('have.length', 2)

    cy.contains('.TableBlock button', /Edit|Modifier/).click()
    const index = CELLS.findIndex((c) => c.text === LINKED_SPACE)
    const linked = () => cy.get(`.TableEditor td[data-row="${index}"]`)
    check(linked, 0, LINKED_SPACE)
    removeLink(linked)
    linked().find('.Draftail-nbsp').should('have.length', 2)
    linked().find('.Draftail-nbsp--narrow').should('have.length', 1)
  })
})
