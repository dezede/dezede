// A plain object, so the config loads inside the cypress/included image
// without installing the `cypress` package next to it.
module.exports = {
  e2e: {
    baseUrl: process.env.CYPRESS_BASE_URL || 'http://localhost:8000',
    specPattern: 'e2e/**/*.cy.js',
    supportFile: false,
    screenshotsFolder: 'screenshots',
    videosFolder: 'videos',
    video: true,
    defaultCommandTimeout: 10000,
  },
}
