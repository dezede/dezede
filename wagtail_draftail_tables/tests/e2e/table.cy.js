// The page and the user come from `create_test_data` of the test project.
const PAGE_ID = Cypress.expose('PAGE_ID') || 3
const FIELD = Cypress.expose('FIELD') || 'body'

const editor = () => cy.get(`input[name="${FIELD}"]`).siblings('[data-draftail-editor-wrapper]')
const cell = (row, col) => cy.get(`.TableEditor td[data-row="${row}"][data-col="${col}"] .public-DraftEditor-content`)

describe('Draftail tables', () => {
  beforeEach(() => {
    cy.visit('/wagtail-admin/login/')
    cy.get('#id_username').type('demo')
    cy.get('#id_password').type('admin{enter}')
    cy.url().should('not.include', '/login/')
  })

  it('inserts, saves, reloads and edits a table', () => {
    cy.visit(`/wagtail-admin/pages/${PAGE_ID}/edit/`)

    // Start from a field without a table, whatever an earlier run left in the draft.
    editor().then(($editor) => {
      $editor.find('.TableBlock button.no').each((_, deleteButton) => deleteButton.click())
    })

    editor().find('.public-DraftStyleDefault-block').first().click().type('{ctrl}{end}{enter}')
    editor().find('.Draftail-BlockToolbar__trigger').click()
    cy.focused().type('Tabl')
    cy.contains(/^\s*(Tableau|Table)\s*$/).click()

    cy.get('.TableEditor').should('be.visible')
    // The overlay must stay under Wagtail's modals.
    cy.get('.TableEditor').should('have.css', 'z-index', '480')
    cy.get('.TableEditor td').should('have.length', 4)
    cy.get('.TableEditor select').should('have.value', 'none')
    cy.get('.TableEditor td.is-header').should('not.exist')

    cell(0, 0).click().type('Name')
    cell(0, 1).click().type('Info')
    cell(1, 1).click().type('one {ctrl}i').type('ital{ctrl}i')
    // Ctrl+K opens the link chooser for the selected text.
    cell(1, 0).click().type('link{selectall}{ctrl}k')

    cy.get('.modal').should('be.visible')
    // The external link form arrives by AJAX and is rendered once more just
    // after; text typed into the first copy is lost.
    cy.intercept('GET', '**/choose-external-link/**').as('externalForm')
    cy.contains('.modal a', /External link|Lien externe/).click()
    cy.wait('@externalForm')
    cy.wait(500)
    cy.get('.modal input[name="external-link-chooser-url"]').type('https://example.com/')
    cy.get('.modal input[name="external-link-chooser-url"]').should('have.value', 'https://example.com/')
    cy.get('.modal form[data-external-link-chooser-form] [type="submit"], .modal form:has(input[name="external-link-chooser-url"]) [type="submit"]')
      .first().click()
    cy.get('.modal').should('not.exist')

    // The current cell is the last one that had the focus: (1, 0). The new row
    // goes below it, and the new column goes at its right, at index 1.
    cell(1, 0).rightclick()
    cy.contains('.TableEditor__menu button', /Insert a row below|Insérer une ligne en dessous/).click()
    cy.get('.TableEditor td').should('have.length', 6)
    cell(2, 0).should('have.focus')
    cell(2, 0).rightclick()
    cy.contains('.TableEditor__menu button', /Insert a column on the right|Insérer une colonne à droite/).click()
    cy.get('.TableEditor td').should('have.length', 9)
    cell(2, 0).click().type('r2')

    cy.get('.TableEditor select').select('column')
    cy.get('.TableEditor td[data-col="0"].is-header').should('have.length', 3)

    cy.screenshot('overlay-before-save')
    cy.contains('.TableEditor button', /Confirm|Valider/).click()
    cy.get('.TableEditor').should('not.exist')

    // The preview in the main editor.
    editor().find('.TableBlock table th').first().should('contain', 'Name')
    editor().find('.TableBlock table td em').should('contain', 'ital')

    // Draftail copies its state to the input 250 ms after the last change.
    cy.wait(500)
    cy.contains('button', /Save draft|Enregistrer le brouillon/).click()
    cy.contains('.messages', /updated|saved|mise? à jour|enregistr/i)

    // Reload: the preview shows, and Edit opens the overlay with the saved content.
    cy.visit(`/wagtail-admin/pages/${PAGE_ID}/edit/`)
    editor().find('.TableBlock table th').first().should('contain', 'Name')
    editor().contains('.TableBlock button', /Edit|Modifier/).click()
    cy.get('.TableEditor').should('be.visible')
    cy.get('.TableEditor td').should('have.length', 9)
    cy.get('.TableEditor select').should('have.value', 'column')
    cell(0, 0).should('contain', 'Name')
    cell(0, 2).should('contain', 'Info')
    cell(1, 2).should('contain', 'one ital')
    cell(1, 0).should('contain', 'link')
    cell(2, 0).should('contain', 'r2')
    cy.screenshot('overlay-after-reload')
    cy.contains('.TableEditor button', /Cancel|Annuler/).click()
    cy.get('.TableEditor').should('not.exist')
  })
})
