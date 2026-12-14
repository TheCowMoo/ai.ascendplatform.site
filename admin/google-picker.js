/* The Google Drive file picker window (/google/drive-picker).
 *
 * Opened by the Media page. It runs apart from the console because Google's script may
 * not load there. The person picks files in Google's own window; only the chosen file
 * ids are sent to the server, and the Media page is told to show them for review.
 */
(function () {
  'use strict';

  var status = document.getElementById('status');

  function say(text) { status.textContent = text; }

  function call(method, url, body) {
    var options = { method: method, credentials: 'same-origin', headers: {} };
    if (body) {
      options.headers['Content-Type'] = 'application/json';
      options.body = JSON.stringify(body);
    }
    return fetch(url, options).then(function (res) {
      return res.json().catch(function () { return {}; }).then(function (data) {
        if (!res.ok) throw new Error(data.error || 'That did not work. Try again.');
        return data;
      });
    });
  }

  function finish(errors) {
    if (window.opener) {
      window.opener.postMessage({ type: 'google-drive-picked', errors: errors || [] },
        window.location.origin);
      window.close();
    }
    // Still here: the browser kept the window, or the Media page is gone.
    say('Your files are ready. Go back to Media to add them.');
  }

  function picked(data) {
    if (data.action === google.picker.Action.CANCEL) {
      say('No files chosen. You can close this window.');
      window.close();
      return;
    }
    if (data.action !== google.picker.Action.PICKED) return;
    say('Reading your files…');
    call('POST', '/api/google/drive/files', {
      file_ids: (data.docs || []).map(function (doc) { return doc.id; })
    }).then(function (result) { finish(result.errors); })
      .catch(function (e) { say(e.message); });
  }

  function open(config) {
    // Folders are not selectable: only files can become media.
    var view = new google.picker.DocsView(google.picker.ViewId.DOCS)
      .setIncludeFolders(true).setSelectFolderEnabled(false);
    new google.picker.PickerBuilder()
      .setTitle('Choose files for your Media library')
      .addView(view)
      .enableFeature(google.picker.Feature.MULTISELECT_ENABLED)
      .setMaxItems(config.max_items)
      .setOAuthToken(config.access_token)
      .setDeveloperKey(config.developer_key)
      .setAppId(config.app_id)
      .setOrigin(window.location.origin)
      .setCallback(picked)
      .build().setVisible(true);
    say('Choose your files in the Google window.');
  }

  window.addEventListener('load', function () {
    if (!window.gapi) {
      say('Google Drive could not be loaded. Check your connection or ad blocker, then ' +
        'try again.');
      return;
    }
    call('GET', '/api/google/drive/picker').then(function (config) {
      window.gapi.load('picker', {
        callback: function () { open(config); },
        onerror: function () { say('Google Drive could not be loaded. Try again.'); }
      });
    }).catch(function (e) { say(e.message); });
  });
})();
