/* AscendPlatform console view: Google Drive and Google Photos on the Media page. */
// A client admin connects their own Google account here, picks files in Google's own
// window, checks the alt text and description, and adds them to Media. The browser only
// ever handles our own ids: Google's addresses and lasting tokens stay on the server.
(function () {
  'use strict';
  window.AscendViews = window.AscendViews || {};

  window.AscendViews.googleFiles = function (shell) {
    var api = shell.api, el = shell.el, esc = shell.esc, toast = shell.toast,
      formatBytes = shell.formatBytes;

    function button(label, cls, onclick) {
      var b = el('button', cls || 'btn btn-ghost btn-sm', label);
      b.type = 'button';
      b.onclick = onclick;
      return b;
    }

    // The panel above the upload form. `onSaved` refreshes the Media grid.
    function panel(onSaved) {
      var card = el('section', 'panel-card gfiles');
      card.hidden = true;
      card.setAttribute('aria-label', 'Google Drive and Google Photos');
      var polling = 0;       // the running Photos poll; 0 when stopped
      var driveWindow = false;

      function fail(e) { toast(e.message, false); load(); }

      function load() {
        return api('GET', '/api/google/status').then(function (d) {
          if (d.notice) toast(d.notice.message, d.notice.kind === 'ok');
          render(d);
        }).catch(function () { card.hidden = true; });
      }

      function render(d) {
        var services = d.services || [];
        var usable = services.some(function (s) { return s.configured || s.connected; });
        card.innerHTML = '';
        // A client cannot act on a missing platform setting, so they see nothing.
        card.hidden = !usable && !(d.missing && d.missing.length);
        card.appendChild(el('h3', null, 'Add from Google'));
        card.appendChild(el('p', 'muted', 'You choose the files in Google. We only see ' +
          'the ones you pick.'));
        services.forEach(function (s) {
          if (s.configured || s.connected || d.missing) card.appendChild(row(s));
        });
        if (d.missing && d.missing.length) {
          card.appendChild(el('p', 'fine-print', 'Only you see this: set ' +
            d.missing.join(', ') + ' in Platform settings to switch everything on.'));
        }
      }

      function row(s) {
        var line = el('div', 'gfiles-row');
        var text = el('div', 'gfiles-text');
        text.innerHTML = '<strong>' + esc(s.label) + '</strong> ' + (
          s.needs_reconnect ? '<span class="badge badge-warn">Reconnect</span>'
            : s.connected ? '<span class="badge badge-done">Connected</span>'
              : '<span class="badge badge-status">Not connected</span>');
        if (s.account_email) text.appendChild(el('div', 'muted', s.account_email));
        line.appendChild(text);
        var actions = el('div', 'gfiles-actions');
        line.appendChild(actions);
        if (!s.connected || s.needs_reconnect) {
          var link = button((s.needs_reconnect ? 'Reconnect ' : 'Connect ') + s.label,
            'btn btn-primary btn-sm', function () { connect(s.service, link); });
          link.disabled = !s.configured;
          actions.appendChild(link);
        } else {
          if (s.waiting) {
            actions.appendChild(button('Check ' + s.waiting + ' picked file' +
              (s.waiting === 1 ? '' : 's'), 'btn btn-primary btn-sm',
            function () { openWaiting(s.service); }));
          }
          actions.appendChild(button('Import from ' + s.label,
            s.waiting ? 'btn btn-ghost btn-sm' : 'btn btn-primary btn-sm', function () {
              if (s.service === 'photos') pickPhotos(line); else pickDrive(line);
            }));
          if (s.picking && !s.waiting && !polling) watchPhotos(line, 5);
        }
        if (s.connected) {
          actions.appendChild(button('Disconnect', null, function () { disconnect(s); }));
        }
        return line;
      }

      function connect(service, b) {
        b.disabled = true;
        api('POST', '/api/google/oauth/start', { service: service }).then(function (d) {
          window.location.href = d.auth_url;
        }).catch(function (e) { b.disabled = false; toast(e.message, false); });
      }

      function disconnect(s) {
        if (!window.confirm('Disconnect ' + s.label + '? Files already in Media stay ' +
          'there.')) return;
        stop();
        api('POST', '/api/google/' + s.service + '/disconnect').then(function (d) {
          toast(s.label + ' is disconnected.' + (d.revoked ? '' : ' To remove this app ' +
            'from your Google account too, open myaccount.google.com/permissions.'), true);
          load();
        }).catch(fail);
      }

      // One status line under a row: what to do next, and a way out.
      function tell(line, message, url, onStop) {
        var old = line.querySelector('.gfiles-note');
        if (old) old.remove();
        if (!message) return;
        var note = el('div', 'gfiles-note');
        note.setAttribute('role', 'status');
        note.appendChild(el('span', null, message));
        if (url) {
          var open = el('a', null, 'Open it here');
          open.href = url;
          open.target = '_blank';
          open.rel = 'noopener';
          note.appendChild(open);
        }
        if (onStop) note.appendChild(button('Stop', null, onStop));
        line.appendChild(note);
      }

      function stop() { clearTimeout(polling); polling = 0; }

      function pickPhotos(line) {
        stop();
        // Opened inside the click, or the browser blocks it; the address comes next.
        var win = window.open('', '_blank');
        if (win) win.opener = null;
        tell(line, 'Opening Google Photos…');
        api('POST', '/api/google/photos/session').then(function (d) {
          if (win && !win.closed) win.location.replace(d.picker_uri);
          watchPhotos(line, d.poll_seconds, win ? '' : d.picker_uri,
            Date.now() + d.timeout_seconds * 1000);
        }).catch(function (e) {
          if (win) win.close();
          fail(e);
        });
      }

      function watchPhotos(line, seconds, url, until) {
        until = until || Date.now() + 30 * 60 * 1000;
        tell(line, 'Choose your photos in the Google Photos tab and press Done. They ' +
          'appear here.', url, function () {
          stop();
          api('DELETE', '/api/google/photos/items').then(load, fail);
        });
        function next() { polling = setTimeout(check, seconds * 1000); }
        function check() {
          if (!document.body.contains(card)) { stop(); return; }
          api('GET', '/api/google/photos/session').then(function (d) {
            if (!polling) return;                     // stopped while asking
            if (d.state === 'waiting' && Date.now() < until) {
              seconds = d.poll_seconds;
              next();
              return;
            }
            stop();
            load();
            if (d.state === 'ready') review('photos', d.items);
            else toast('The Google Photos window timed out. Try again.', false);
          }).catch(function (e) { stop(); fail(e); });
        }
        next();
      }

      function pickDrive(line) {
        var win = window.open('/google/drive-picker', 'google-drive-picker',
          'width=1100,height=760');
        driveWindow = true;
        tell(line, 'Choose your files in the Google Drive window.',
          win ? '' : '/google/drive-picker');
      }

      function openWaiting(service) {
        api('GET', '/api/google/' + service + '/items').then(function (d) {
          review(service, d.items);
        }).catch(fail);
      }

      function onMessage(event) {
        if (!document.body.contains(card)) {
          window.removeEventListener('message', onMessage);
          window.removeEventListener('focus', onFocus);
          return;
        }
        if (event.origin !== window.location.origin || !event.data ||
            event.data.type !== 'google-drive-picked') return;
        driveWindow = false;
        (event.data.errors || []).forEach(function (text) { toast(text, false); });
        load();
        openWaiting('drive');
      }
      // A phone may not let the picker tab talk to this one, so look again on return.
      function onFocus() {
        if (driveWindow && document.body.contains(card)) load();
      }
      window.addEventListener('message', onMessage);
      window.addEventListener('focus', onFocus);

      // Every file needs alt text and a description that a person has looked at.
      function review(service, items) {
        items = (items || []).filter(function (item) { return !item.media_id; });
        if (!items.length) { toast('Those files are already in Media.', true); return; }
        var backdrop = el('div', 'modal-backdrop');
        var modal = el('div', 'modal modal-wide');
        modal.setAttribute('role', 'dialog');
        modal.setAttribute('aria-modal', 'true');
        modal.setAttribute('aria-label', 'Check your files');
        modal.appendChild(el('h3', null, 'Check your files'));
        modal.appendChild(el('p', 'muted', 'Every file needs alt text (what is visible) ' +
          'and a description. Untick what you do not want.'));
        var rows = items.map(reviewRow);
        rows.forEach(function (r) { modal.appendChild(r.node); });
        var error = el('div', 'form-error');
        error.setAttribute('role', 'alert');
        modal.appendChild(error);
        var actions = el('div', 'modal-actions');
        var drop = button('Remove these picks', 'btn btn-ghost', function () {
          api('DELETE', '/api/google/' + service + '/items').then(function () {
            backdrop.remove();
            load();
          }).catch(function (e) { error.textContent = e.message; });
        });
        var later = button('Not now', 'btn btn-ghost', function () {
          backdrop.remove();
          load();
        });
        var go = button('Add to Media', 'btn btn-primary', save);
        [drop, later, go].forEach(function (b) { actions.appendChild(b); });
        modal.appendChild(actions);
        backdrop.appendChild(modal);
        document.body.appendChild(backdrop);
        count();

        function chosen() {
          return rows.filter(function (r) { return r.tick.checked && !r.done; });
        }
        function count() {
          var n = chosen().length;
          go.textContent = n ? 'Add ' + n + ' to Media' : 'Add to Media';
          go.disabled = !n;
        }
        rows.forEach(function (r) { r.tick.onchange = count; });

        function save() {
          error.textContent = '';
          var missing = chosen().filter(function (r) {
            return !r.alt.value.trim() || !r.desc.value.trim();
          });
          if (missing.length) {
            error.textContent = 'Fill in the alt text and description for ' +
              missing[0].item.name + '.';
            (missing[0].alt.value.trim() ? missing[0].desc : missing[0].alt).focus();
            return;
          }
          [drop, later, go].forEach(function (b) { b.disabled = true; });
          var queue = chosen(), saved = 0, failed = 0;
          // One at a time: each is a download, and each can fail on its own.
          (function step() {
            var r = queue.shift();
            if (!r) { finish(); return; }
            go.textContent = 'Adding ' + (saved + failed + 1) + ' of ' +
              (saved + failed + 1 + queue.length) + '…';
            r.say('Adding…');
            api('POST', '/api/google/' + service + '/import', { items: [
              { id: r.item.id, alt_text: r.alt.value, description: r.desc.value }
            ] }).then(function (d) {
              var result = d.results[0];
              if (result.error) throw new Error(result.error);
              saved += 1;
              r.finish();
            }).catch(function (e) {
              failed += 1;
              r.say(e.message, true);
            }).then(step);
          })();

          function finish() {
            if (saved) {
              toast(saved + ' file' + (saved === 1 ? '' : 's') + ' added to Media.', true);
              onSaved();
            }
            if (!failed) {
              backdrop.remove();
              // Forget what was left unticked and close Google's picking session.
              api('DELETE', '/api/google/' + service + '/items').then(load, load);
              return;
            }
            drop.disabled = later.disabled = false;
            error.textContent = failed + ' file' + (failed === 1 ? ' was' : 's were') +
              ' not added. The reason is next to each one.';
            count();
          }
        }
      }

      function reviewRow(item) {
        var node = el('div', 'gfiles-item');
        var head = el('label', 'gfiles-item-head');
        var tick = el('input');
        tick.type = 'checkbox';
        tick.checked = !item.blocked;
        tick.disabled = !!item.blocked;
        head.appendChild(tick);
        if (item.thumb) {
          var img = el('img', 'gfiles-thumb');
          img.src = item.thumb;
          img.alt = '';
          img.loading = 'lazy';
          img.onerror = function () { img.remove(); };
          head.appendChild(img);
        }
        var title = el('span', 'gfiles-name');
        title.appendChild(el('strong', null, item.name));
        title.appendChild(el('small', 'muted',
          (item.kind === 'document' ? 'PDF' : item.kind || 'File') +
          (item.bytes ? ' · ' + formatBytes(item.bytes) : '')));
        head.appendChild(title);
        node.appendChild(head);
        var alt = el('input');
        alt.type = 'text';
        alt.maxLength = 300;
        alt.value = item.alt_text;
        alt.placeholder = 'Describe what is visible';
        var desc = el('textarea');
        desc.maxLength = 2000;
        desc.rows = 2;
        desc.value = item.description;
        if (!item.blocked) {
          [['Alt text', alt], ['Description', desc]].forEach(function (pair) {
            var field = el('label', 'field media-required');
            field.appendChild(el('span', null, pair[0]));
            field.appendChild(pair[1]);
            node.appendChild(field);
          });
        }
        var note = el('div', 'gfiles-item-note', item.blocked || '');
        node.appendChild(note);
        var out = { item: item, node: node, tick: tick, alt: alt, desc: desc, done: false,
          say: function (text, bad) {
            note.textContent = text;
            note.className = 'gfiles-item-note' + (bad ? ' form-error' : '');
          },
          finish: function () {
            out.done = true;
            tick.disabled = alt.disabled = desc.disabled = true;
            out.say('In Media');
          } };
        return out;
      }

      load();
      return card;
    }

    return { panel: panel };
  };
})();
