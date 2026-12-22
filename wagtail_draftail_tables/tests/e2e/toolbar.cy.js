// Text-styling toolbars inside the table overlay, in both Draftail toolbar
// modes. Nothing is saved: the table only lives in the editor state.
const PAGE_ID = Cypress.expose('PAGE_ID') || 3
const FIELD = Cypress.expose('FIELD') || 'body'

const editor = () => cy.get(`input[name="${FIELD}"]`).siblings('[data-draftail-editor-wrapper]')
const cellTd = (row, col) => cy.get(`.TableEditor td[data-row="${row}"][data-col="${col}"]`)
const cell = (row, col) => cellTd(row, col).find('.public-DraftEditor-content')

const openOverlay = (mode) => {
  cy.visit(`/wagtail-admin/pages/${PAGE_ID}/edit/`, {
    onBeforeLoad: (win) => win.localStorage.setItem('wagtail:draftail-toolbar', mode),
  })
  editor().then(($editor) => {
    $editor.find('.TableBlock button.no').each((_, deleteButton) => deleteButton.click())
  })
  editor().find('.public-DraftStyleDefault-block').first().click().type('{ctrl}{end}{enter}')
  editor().find('.Draftail-BlockToolbar__trigger').click()
  cy.focused().type('Tabl')
  cy.contains(/^\s*(Tableau|Table)\s*$/).click()
  cy.get('.TableEditor').should('be.visible')
  cy.get('.TableEditor td').should('have.length', 4)
}

// The button must be what the user hits at its centre: not hidden behind
// another element, not clipped by the grid.
const topmostAtCentre = ($el) => {
  const rect = $el[0].getBoundingClientRect()
  const hit = $el[0].ownerDocument.elementFromPoint(rect.left + rect.width / 2, rect.top + rect.height / 2)
  return { rect, inside: $el[0].contains(hit), hit: hit && hit.className }
}

;['floating', 'sticky'].forEach((mode) => {
  describe(`Table overlay toolbar, ${mode} mode`, () => {
    beforeEach(() => {
      cy.visit('/wagtail-admin/login/')
      cy.get('#id_username').type('demo')
      cy.get('#id_password').type('admin{enter}')
      cy.url().should('not.include', '/login/')
      openOverlay(mode)
    })

    const checkToolbar = (row, col) => {
      cell(row, col).click().type('Name{selectall}')
      cy.get('.TableEditor .Draftail-FloatingToolbar, .TableEditor .Draftail-Editor--focus .Draftail-Toolbar')
        .filter(':visible').first().as('toolbar')
      cy.get('@toolbar').then(($toolbar) => {
        const bar = $toolbar[0].getBoundingClientRect()
        cy.log(`toolbar rect ${JSON.stringify(bar)}`)
        expect(bar.width, 'toolbar width').to.be.greaterThan(50)
        const td = Cypress.$(`.TableEditor td[data-row="${row}"][data-col="${col}"]`)[0]
        const textRect = td.querySelector('.public-DraftStyleDefault-block').getBoundingClientRect()
        // Above the selected text. The floating toolbar sits on the selection,
        // so it may cover the padding at the top of the cell.
        expect(bar.bottom, 'toolbar bottom <= text top + 1').to.be.at.most(textRect.top + 1)
        expect(bar.top, 'toolbar top inside the viewport').to.be.at.least(0)
      })
      cy.get('@toolbar').find('.Draftail-ToolbarButton').filter(':visible').first().then(($button) => {
        const { inside, hit } = topmostAtCentre($button)
        expect(inside, `first button on top, hit: ${hit}`).to.equal(true)
      })
    }

    it('shows a clickable toolbar above a first-row cell', () => {
      checkToolbar(0, 0)
      cy.screenshot(`toolbar-${mode}-first-row`)
      cy.get('@toolbar').find('[aria-label="Bold"], [aria-label="Gras"], [name="BOLD"]').first().click()
      cy.get(`input[name="${FIELD}"]`).should('exist')
      cell(0, 0).find('strong, [style*="bold"]').should('exist')
    })

    it('shows a clickable toolbar above a second-row cell', () => {
      checkToolbar(1, 1)
      cy.screenshot(`toolbar-${mode}-second-row`)
    })

    it('keeps the toolbar on top when the grid is scrolled', () => {
      cy.viewport(1000, 220)
      cy.get('.TableEditor__body').then(($body) => {
        expect($body[0].scrollHeight, 'grid scrolls').to.be.greaterThan($body[0].clientHeight)
        $body[0].scrollTop = 40
      })
      cell(0, 0).click().type('Name{selectall}')
      cy.get('.TableEditor .Draftail-FloatingToolbar, .TableEditor .Draftail-Editor--focus .Draftail-Toolbar')
        .filter(':visible').first().then(($toolbar) => {
          const bar = $toolbar[0].getBoundingClientRect()
          const text = Cypress.$('.TableEditor td[data-row="0"][data-col="0"] .public-DraftStyleDefault-block')[0].getBoundingClientRect()
          // Not over the text of the cell: above it, or flipped below it when
          // there is no room above.
          expect(bar.bottom <= text.top + 1 || bar.top >= text.bottom - 1, 'toolbar does not cover the text').to.equal(true)
        })
      cy.get('.TableEditor .Draftail-FloatingToolbar, .TableEditor .Draftail-Editor--focus .Draftail-Toolbar')
        .filter(':visible').first().find('.Draftail-ToolbarButton').filter(':visible').first().then(($button) => {
          const { inside, hit, rect } = topmostAtCentre($button)
          expect(rect.top, 'button inside the viewport').to.be.at.least(0)
          expect(inside, `first button on top, hit: ${hit}`).to.equal(true)
        })
      cy.screenshot(`toolbar-${mode}-scrolled`)
    })

    it('does not resize the cell on focus and hides the block button', () => {
      cellTd(0, 1).then(($td) => {
        const before = $td[0].getBoundingClientRect()
        cell(0, 1).click()
        cy.get('.TableEditor .Draftail-Editor--focus').should('exist')
        cellTd(0, 1).then(($after) => {
          const after = $after[0].getBoundingClientRect()
          expect(after.width, 'width').to.equal(before.width)
          expect(after.height, 'height').to.equal(before.height)
        })
      })
      cy.get('.TableEditor .Draftail-BlockToolbar__trigger').should('not.be.visible')
      cy.get('.TableEditor .DraftEditor-root').then(($roots) => {
        $roots.each((_, root) => {
          expect(getComputedStyle(root).marginInlineStart, 'no block button offset').to.equal('0px')
        })
      })
    })
  })
})
