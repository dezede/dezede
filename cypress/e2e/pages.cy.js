// Cypress fails a test on any uncaught exception in the page, which is the
// point of these specs. The URLs come from `./manage.py seed_demo`.
const PAGES = {
  'home': '/',
  'event list': '/evenements/',
  'place detail': '/lieux-et-institutions/paris/',
  // Loads the legacy React bundle (js/bundle.min.js).
  'source detail': '/sources/id/1/',
}

describe('Public pages', () => {
  Object.entries(PAGES).forEach(([name, url]) => {
    it(`loads the ${name} with its styles`, () => {
      cy.visit(url)
      cy.get('nav.navbar').should('be.visible')
      // Bootstrap gives the fixed navbar its position. With a missing
      // stylesheet it falls back to static.
      cy.get('nav.navbar').should('have.css', 'position', 'fixed')
    })
  })

  it('mounts the React source viewer', () => {
    cy.visit(PAGES['source detail'])
    cy.get('.source-view').children().should('exist')
  })
})
