// The dossier selection chooser: Wagtail's chooser modal, where ticking a
// checkbox only records a pending change. Pending changes live in two hidden
// inputs per selection (pks to add, pks to remove, comma separated), found by
// their data attributes. Changing an input's value is enough for Wagtail's
// unsaved-edits check, which polls the form data.
(function () {
  'use strict';

  // The pending lists travel in the URL of every chooser request, and gunicorn
  // refuses a request line over 4094 bytes by default. Counted URL-encoded
  // (a comma is 3 bytes): the rest of the line, with a search term of accented
  // letters, needs about 950 bytes.
  var MAX_PENDING_URL_BYTES = 3000;

  // The selection whose chooser is open, for the pagination links.
  var activeField = null;

  function pendingInput(field, action) {
    return document.querySelector(
      'input[data-dossier-selection-pending="' + action + '"]' +
      '[data-field-name="' + field + '"]');
  }

  function pendingValue(field, action) {
    var input = pendingInput(field, action);
    return input ? input.value : '';
  }

  // The server renders the wordings once per page.
  function labels() {
    return JSON.parse(
      document.getElementById('dossier-selection-labels').textContent);
  }

  function readPks(input) {
    var pks = new Set();
    if (input) {
      input.value.split(',').forEach(function (pk) {
        if (pk) {
          pks.add(pk);
        }
      });
    }
    return pks;
  }

  function writePks(input, pks) {
    if (input) {
      input.value = Array.from(pks).join(',');
    }
  }

  function encodedSize(pks) {
    return encodeURIComponent(Array.from(pks).join(',')).length;
  }

  function pendingSize(field) {
    return ['add', 'remove'].reduce(function (size, action) {
      return size + encodeURIComponent(pendingValue(field, action)).length;
    }, 0);
  }

  // Inside the modal, after the search form, so it shows above the results
  // and goes away with the modal.
  function limitMessage(box, create) {
    var form = box.closest('.modal').querySelector(
      'form[data-chooser-modal-search]');
    var message = form.parentElement.querySelector(
      '[data-dossier-selection-limit]');
    if (!message && create) {
      message = document.createElement('div');
      message.className = 'help-block help-warning';
      message.setAttribute('role', 'alert');
      message.setAttribute('data-dossier-selection-limit', '');
      form.insertAdjacentElement('afterend', message);
    }
    return message;
  }

  function showLimitMessage(box) {
    var message = limitMessage(box, true);
    // Set as text: the wording is data, not markup.
    message.textContent = labels().limit;
    message.hidden = false;
  }

  function hideLimitMessage(box) {
    var message = limitMessage(box, false);
    if (message) {
      message.hidden = true;
    }
  }

  function format(template, values) {
    return Object.keys(values).reduce(function (text, key) {
      return text.replace('{' + key + '}', values[key]);
    }, template);
  }

  function number(n) {
    return n.toLocaleString(document.documentElement.lang || undefined);
  }

  // Wordings come from the server, one per plural form (0, 1, 2 and more).
  function wording(pluralForms, n) {
    return pluralForms[Math.max(0, Math.min(n, 2))];
  }

  // The count is the saved one plus the pending changes. The preview and the
  // totals stay as saved: they need the server.
  function refreshCount(field) {
    var count = document.querySelector(
      '[data-dossier-selection-count="' + field + '"]');
    var note = document.querySelector(
      '[data-dossier-selection-pending-note="' + field + '"]');
    if (!count) {
      return;
    }
    var wordings = labels();
    var added = readPks(pendingInput(field, 'add')).size;
    var removed = readPks(pendingInput(field, 'remove')).size;
    // The page's saved count can lag behind the chooser's, so never go below 0.
    var total = Math.max(
      0, Number(count.dataset.savedCount) + added - removed);
    count.textContent = format(
      wording(wordings.count, total), {n: number(total)});
    if (!note) {
      return;
    }
    var parts = [];
    if (added) {
      parts.push(format(wording(wordings.added, added), {n: number(added)}));
    }
    if (removed) {
      parts.push(
        format(wording(wordings.removed, removed), {n: number(removed)}));
    }
    note.textContent = parts.length ? format(
      wording(wordings.unsaved, added + removed), {parts: parts.join(', ')}) : '';
    note.hidden = parts.length === 0;
  }

  // The modal's search form submits these with every reload of the results.
  function syncSearchForm(field) {
    ['add', 'remove'].forEach(function (action) {
      document.querySelectorAll(
        'form[data-chooser-modal-search] input[name="pending_' + action + '"]'
      ).forEach(function (input) {
        input.value = pendingValue(field, action);
      });
    });
  }

  document.addEventListener('click', function (event) {
    var button = event.target.closest('[data-dossier-selection-open]');
    if (!button) {
      return;
    }
    event.preventDefault();
    activeField = button.dataset.fieldName;
    window.ModalWorkflow({
      url: button.dataset.chooserUrl,
      urlParams: {
        dossier: button.dataset.dossier,
        pending_add: pendingValue(activeField, 'add'),
        pending_remove: pendingValue(activeField, 'remove'),
      },
      onload: new window.ChooserModalOnloadHandlerFactory().getOnLoadHandlers(),
      responses: {},
    });
  });

  // Capture phase, before Wagtail's own handler fetches the link: the links
  // were built from the request that rendered them, so their pending
  // parameters miss the ticks made since.
  document.addEventListener('click', function (event) {
    var link = event.target.closest('.modal .pagination a[href]');
    // Only our chooser's modal: other choosers have no pending inputs.
    if (!link || !activeField || !link.closest('.modal').querySelector(
      'input[name="pending_add"]')) {
      return;
    }
    var url = new URL(link.getAttribute('href'), window.location.href);
    ['add', 'remove'].forEach(function (action) {
      var value = pendingValue(activeField, action);
      var name = 'pending_' + action;
      if (value) {
        url.searchParams.set(name, value);
      } else {
        url.searchParams.delete(name);
      }
    });
    link.setAttribute('href', url.pathname + url.search + url.hash);
  }, true);

  document.addEventListener('change', function (event) {
    var box = event.target.closest('[data-dossier-selection-toggle]');
    if (!box) {
      return;
    }
    var field = box.dataset.fieldName;
    var additions = readPks(pendingInput(field, 'add'));
    var removals = readPks(pendingInput(field, 'remove'));
    // Back to the saved state: no change to send for this row.
    additions.delete(box.value);
    removals.delete(box.value);
    var saved = box.hasAttribute('data-saved');
    if (box.checked && !saved) {
      additions.add(box.value);
    } else if (!box.checked && saved) {
      removals.add(box.value);
    }
    var oldSize = pendingSize(field);
    var newSize = encodedSize(additions) + encodedSize(removals);
    if (newSize > MAX_PENDING_URL_BYTES && newSize > oldSize) {
      // Undoing a change is always allowed, so the editor can get back under.
      box.checked = !box.checked;
      showLimitMessage(box);
      return;
    }
    hideLimitMessage(box);
    writePks(pendingInput(field, 'add'), additions);
    writePks(pendingInput(field, 'remove'), removals);
    // First: the count must not stop the modal from getting the new state.
    syncSearchForm(field);
    refreshCount(field);
  });

  // Only the selections with pending changes (a page re-rendered after a
  // validation error): the others keep the server's own count text.
  function refreshAll() {
    document.querySelectorAll('[data-dossier-selection-count]').forEach(
      function (element) {
        var field = element.dataset.dossierSelectionCount;
        if (pendingValue(field, 'add') || pendingValue(field, 'remove')) {
          refreshCount(field);
        }
      });
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', refreshAll);
  } else {
    refreshAll();
  }
})();
