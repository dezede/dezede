// The dossier selection chooser: Wagtail's chooser modal, where each checkbox
// saves at once instead of returning a choice to the page.
(function () {
  'use strict';

  document.addEventListener('click', function (event) {
    var button = event.target.closest('[data-dossier-selection-open]');
    if (!button) {
      return;
    }
    event.preventDefault();
    window.ModalWorkflow({
      url: button.dataset.chooserUrl,
      urlParams: {dossier: button.dataset.dossier},
      onload: new window.ChooserModalOnloadHandlerFactory().getOnLoadHandlers(),
      responses: {},
    });
  });

  document.addEventListener('change', function (event) {
    var box = event.target.closest('[data-dossier-selection-toggle]');
    if (!box) {
      return;
    }
    var body = new FormData();
    body.append('target', box.value);
    body.append('checked', box.checked ? '1' : '0');
    box.disabled = true;
    fetch(box.dataset.url, {
      method: 'POST',
      headers: {'X-CSRFToken': window.wagtailConfig.CSRF_TOKEN},
      body: body,
    }).then(function (response) {
      var isJson = (response.headers.get('Content-Type') || '')
        .indexOf('application/json') !== -1;
      if (!isJson) {
        // An error page (403, 500…) has no message of ours to show, so use
        // the generic one from the template and add the status.
        throw new Error(
          box.dataset.errorMessage + ' (HTTP ' + response.status + ')');
      }
      return response.json().then(function (data) {
        if (!response.ok) {
          throw new Error(data.error || response.statusText);
        }
        // The response is the whole panel, container included, hence
        // outerHTML. Safe as HTML: the server rendered it from an
        // autoescaped template.
        document.querySelectorAll('[data-dossier-selection-totals]').forEach(
          function (element) {
            element.outerHTML = data.totals_html;
          });
        var field = box.dataset.fieldName;
        document.querySelectorAll(
          '[data-dossier-selection-count="' + field + '"]'
        ).forEach(function (element) {
          element.textContent = data.count_label;
        });
        document.querySelectorAll(
          '[data-dossier-selection-preview="' + field + '"]'
        ).forEach(function (element) {
          // Names are user data: only ever set as text.
          var items = data.preview.slice();
          if (data.more) {
            items.push('…');
          }
          element.replaceChildren.apply(element, items.map(function (name) {
            var item = document.createElement('li');
            item.textContent = name;
            return item;
          }));
          element.hidden = items.length === 0;
        });
      });
    }).catch(function (error) {
      box.checked = !box.checked;
      window.alert(error.message);
    }).finally(function () {
      box.disabled = false;
    });
  });
})();
