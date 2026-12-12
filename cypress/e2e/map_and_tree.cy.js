describe('Map and tree', () => {
  it('shows a marker for an event at a geolocated place', () => {
    // The map is only offered to signed-in users.
    cy.visit('/connexion')
    cy.get('input[name="login"]').type('demo')
    cy.get('input[name="password"]').type('admin{enter}')
    // A refused sign-in stays on /connexion/ or goes to /confirmation-email/.
    cy.location('pathname').should('not.match', /^\/(connexion|confirmation-email)/)

    cy.visit('/evenements/?show_map=True')
    cy.get('#map .leaflet-container, #map.leaflet-container').should('exist')
    // The default level of detail hides places with fewer than ten events.
    cy.window().then((win) => {
      win.$('#min-places-slider').slider('value', 1)
    })
    // Leaflet 0.7 draws a circle marker as an SVG path. Tiles are external
    // and not waited for.
    cy.get('#map path.leaflet-clickable').should('have.length.at.least', 1)
  })

  it('renders the place tree', () => {
    cy.visit('/lieux-et-institutions/paris/')
    cy.get('#lieu-tree .jqtree-element').should('have.length.at.least', 1)
    cy.get('#lieu-tree').contains('Salle du Grand Manège')
  })
})
