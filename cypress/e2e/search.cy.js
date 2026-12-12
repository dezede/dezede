describe('Navbar search', () => {
  it('suggests a record while typing and opens it', () => {
    cy.intercept('GET', '/autocomplete*').as('autocomplete')
    cy.visit('/')
    cy.get('#navbar-search').type('symph')
    cy.wait('@autocomplete').its('response.statusCode').should('eq', 200)
    cy.get('.tt-suggestion').contains('Symphonie').click()
    cy.location('pathname').should('eq', '/oeuvres/symphonie-n-1/')
  })
})
