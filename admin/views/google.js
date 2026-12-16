/* AscendPlatform console view: My website > Google listing (#/app/google). */
// How the business shows up on Google Search and Maps: reviews and replies, posts,
// hours and description, the last 28 days of numbers, and nearby businesses. Anyone in
// the workspace can read it; changing anything is client-admin only, and the server
// guards every change (a hidden button is not a permission check).
(function () {
  'use strict';
  window.AscendViews = window.AscendViews || {};

  window.AscendViews.google = function (shell) {
    var api = shell.api, el = shell.el, esc = shell.esc, toast = shell.toast,
      state = shell.state, canAdmin = shell.canAdmin, isOwner = shell.isOwner,
      formModal = shell.formModal, shortTime = shell.shortTime,
      askAgencyButton = shell.askAgencyButton;

    var DAYS = ['monday', 'tuesday', 'wednesday', 'thursday', 'friday', 'saturday',
                'sunday'];
    var BUTTONS = [
      { value: '', label: 'No button' }, { value: 'LEARN_MORE', label: 'Learn more' },
      { value: 'BOOK', label: 'Book' }, { value: 'ORDER', label: 'Order online' },
      { value: 'SHOP', label: 'Shop' }, { value: 'SIGN_UP', label: 'Sign up' },
      { value: 'CALL', label: 'Call now' }
    ];

    function stars(n) {
      n = Math.max(0, Math.min(5, Math.round(Number(n) || 0)));
      return '<span class="g-stars" aria-label="' + n + ' out of 5 stars">' +
        '★★★★★'.slice(0, n) +
        '<span class="g-stars-off">' + '★★★★★'.slice(0, 5 - n) +
        '</span></span>';
    }

    function card(title, intro) {
      var box = el('div', 'panel-card mt');
      box.appendChild(el('h3', null, title));
      if (intro) box.appendChild(el('p', 'muted', intro));
      return box;
    }

    function button(label, cls, onclick) {
      var b = el('button', cls || 'btn btn-ghost', label);
      b.type = 'button';
      b.onclick = onclick;
      return b;
    }

    function busy(b, promise) {
      b.disabled = true;
      return promise.then(function (value) { b.disabled = false; return value; },
        function (err) { b.disabled = false; throw err; });
    }

    function viewGoogle(notice) {
      var admin = canAdmin(state.user);
      var owner = isOwner(state.user);
      var container = el('div', 'container');
      var head = el('div', 'page-head');
      head.innerHTML = '<div><h2>Google listing</h2><p class="muted">How your business ' +
        'shows up on Google Search and Maps: reviews, posts, opening hours and how many ' +
        'people find you.</p></div>';
      container.appendChild(head);
      var body = el('div');
      container.appendChild(body);

      if (notice === 'oauth-ok' || notice === 'oauth-error') {
        api('GET', '/api/analytics/oauth/notice').then(function (d) {
          var note = d.notice || {};
          if (note.message) toast(note.message, note.kind === 'ok');
        }).catch(function () { /* the page below says what to do next */ });
        try { history.replaceState(null, '', '#/app/google'); } catch (e) { /* old browser */ }
      }

      function load() {
        body.innerHTML = '<div class="empty-state">Loading…</div>';
        api('GET', '/api/google-listing').then(function (d) {
          body.innerHTML = '';
          if (d.listing) renderListing(d);
          else renderConnect(d);
        }).catch(function (e) {
          body.innerHTML = '';
          body.appendChild(el('div', 'panel-card form-error', e.message));
        });
      }

      // ---------- Not linked yet ----------
      function connect(agency) {
        return api('POST', '/api/google-listing/connect', { agency: !!agency })
          .then(function (d) { location.href = d.auth_url; });
      }

      function renderConnect(d) {
        var box = el('div', 'panel-card empty-state');
        box.innerHTML = '<div class="big"><svg class="icon" aria-hidden="true"><use href="#i-star"/></svg></div><strong>Link your Google listing' +
          '</strong><p>Once it is linked, your AI team can draft replies to reviews, post ' +
          'updates and offers, keep your hours right and tell you how many people called ' +
          'or asked for directions.</p>';
        var row = el('div', 'empty-actions');
        box.appendChild(row);
        body.appendChild(box);
        if (!admin) {
          box.appendChild(el('p', 'muted', 'Ask an admin on your team to link it.'));
          return;
        }
        if (!d.oauth_ready) {
          row.appendChild(askAgencyButton('other', 'Ask an Ascend specialist to link it',
            'Link my Google listing',
            'Please link our Google Business Profile so the AI can manage it.',
            'btn btn-primary'));
          return;
        }
        if (!d.connection.ready) {
          row.appendChild(button('Connect Google', 'btn btn-primary', function () {
            busy(this, connect(false)).catch(function (e) { toast(e.message, false); });
          }));
          if (owner) {
            row.appendChild(button('Use the agency Google account', 'btn btn-ghost',
              function () {
                busy(this, connect(true)).catch(function (e) { toast(e.message, false); });
              }));
          }
          box.appendChild(el('p', 'muted', 'Sign in with the Google account that ' +
            'manages your business on Google, and tick the box that lets us manage it.'));
          return;
        }
        pickLocation(box, row);
      }

      function pickLocation(box, row) {
        var list = el('div', 'g-pick');
        list.textContent = 'Finding your Google listings…';
        box.appendChild(list);
        api('GET', '/api/google-listing/locations').then(function (d) {
          list.innerHTML = '';
          var found = d.locations || [];
          if (!found.length) {
            list.appendChild(el('p', 'muted', 'This Google account does not manage any ' +
              'listings yet. Sign in with the account that owns your Google Business ' +
              'Profile.'));
            row.appendChild(button('Connect a different Google account', 'btn btn-ghost',
              function () { connect(false).catch(function (e) { toast(e.message, false); }); }));
            return;
          }
          list.appendChild(el('p', 'muted', 'Which one is this business?'));
          found.forEach(function (loc) {
            var item = el('div', 'g-pick-row');
            var text = el('div');
            text.innerHTML = '<strong>' + esc(loc.title || 'Untitled listing') + '</strong>' +
              '<div class="muted">' + esc([loc.address, loc.category].filter(Boolean)
                .join(' · ')) + (owner && loc.via === 'agency'
                ? ' · agency account' : '') + '</div>';
            item.appendChild(text);
            item.appendChild(button('Use this listing', 'btn btn-primary', function () {
              busy(this, api('POST', '/api/google-listing/link', {
                account: loc.account, location: loc.location,
                connection_id: loc.connection_id
              })).then(function (r) {
                toast(r.warning || 'Google listing linked.', !r.warning);
                load();
              }).catch(function (e) { toast(e.message, false); });
            }));
            list.appendChild(item);
          });
        }).catch(function (e) {
          list.innerHTML = '';
          list.appendChild(el('p', 'form-error', e.message));
        });
      }

      // ---------- Linked ----------
      function renderListing(d) {
        var g = d.listing;
        var top = el('div', 'panel-card g-summary');
        var who = el('div');
        who.innerHTML = '<h3>' + esc(g.title || 'Your listing') + '</h3>' +
          '<div class="muted">' + esc([g.category, g.address].filter(Boolean)
            .join(' · ')) + '</div>' +
          '<div class="g-rating">' + (g.review_count
            ? stars(g.rating) + ' <strong>' + Number(g.rating || 0).toFixed(1) +
              '</strong> <span class="muted">(' + g.review_count + ' reviews)</span>'
            : '<span class="muted">No reviews yet</span>') + '</div>';
        top.appendChild(who);
        var side = el('div', 'g-summary-actions');
        if (g.maps_uri) {
          var maps = el('a', 'btn btn-ghost', 'View on Google Maps');
          maps.href = g.maps_uri;
          maps.target = '_blank';
          maps.rel = 'noopener';
          side.appendChild(maps);
        }
        if (admin) {
          side.appendChild(button('Refresh', 'btn btn-ghost', function () {
            busy(this, api('POST', '/api/google-listing/sync')).then(function (r) {
              var n = (r.result || {}).new_reviews || 0;
              toast(n ? n + ' new review' + (n === 1 ? '' : 's') + '.' : 'Up to date.', true);
              load();
            }).catch(function (e) { toast(e.message, false); load(); });
          }));
        }
        top.appendChild(side);
        body.appendChild(top);
        if (g.last_error) body.appendChild(el('div', 'panel-card mt form-error', g.last_error));
        if (admin && !d.live) {
          body.appendChild(el('p', 'muted mt', 'Posting to Google is switched off for ' +
            'this workspace right now, so replies and posts are saved but not published. ' +
            'An Ascend specialist can switch it on.'));
        }
        renderNumbers(g);
        renderReviews(g, d.live);
        renderPosts(d.live);
        renderDetails(g, d.live);
        renderMore(d);
      }

      function renderNumbers(g) {
        var t = g.numbers || {};
        if (!Object.keys(t).length) {
          if (g.numbers_error) {
            body.appendChild(el('p', 'muted mt', 'Numbers are not available yet: ' +
              g.numbers_error));
          }
          return;
        }
        var grid = el('div', 'kpi-grid mt');
        [['views', 'People who saw you'], ['calls', 'Calls'],
         ['directions', 'Asked for directions'], ['website_clicks', 'Website visits']
        ].forEach(function (pair) {
          var v = t[pair[0]] || { current: 0, previous: 0 };
          var change = v.previous ? Math.round((v.current - v.previous) * 100 / v.previous) : 0;
          var box = el('div', 'panel-card kpi');
          var cls = change === 0 ? 'pill flat' : (change > 0 ? 'pill up' : 'pill down');
          box.innerHTML = '<div class="kpi-label">' + esc(pair[1]) + '</div>' +
            '<div class="kpi-value">' + esc(String(v.current || 0)) + '</div>' +
            '<div class="' + cls + '">' + (change > 0 ? '▲ ' : (change < 0 ? '▼ ' : '')) +
            Math.abs(change) + '%</div>';
          grid.appendChild(box);
        });
        body.appendChild(grid);
        body.appendChild(el('p', 'muted', 'Last ' + (g.days || 28) +
          ' days, compared with the ' + (g.days || 28) + ' days before.'));
      }

      function renderReviews(g, live) {
        var box = card('Reviews', g.unanswered
          ? g.unanswered + ' waiting for a reply. Replying to every review helps you ' +
            'rank higher on Google.'
          : 'Every review has a reply.');
        var filter = el('select', 'range-select');
        filter.setAttribute('aria-label', 'Which reviews');
        filter.innerHTML = '<option value="1">Waiting for a reply</option>' +
          '<option value="0">All reviews</option>';
        if (!g.unanswered) filter.value = '0';
        box.appendChild(filter);
        var list = el('div', 'g-reviews');
        box.appendChild(list);
        body.appendChild(box);

        function fill() {
          list.innerHTML = '<div class="muted">Loading…</div>';
          api('GET', '/api/google-listing/reviews?unanswered=' + filter.value)
            .then(function (d) {
              list.innerHTML = '';
              var rows = d.reviews || [];
              if (!rows.length) {
                list.appendChild(el('p', 'muted', filter.value === '1'
                  ? 'Nothing waiting. Nice work.' : 'No reviews yet.'));
              }
              rows.forEach(function (r) { list.appendChild(reviewRow(r, live, fill)); });
            }).catch(function (e) {
              list.innerHTML = '';
              list.appendChild(el('p', 'form-error', e.message));
            });
        }
        filter.onchange = fill;
        fill();
      }

      function reviewRow(r, live, refill) {
        var row = el('div', 'g-review');
        var headLine = el('div', 'g-review-head');
        headLine.innerHTML = stars(r.rating) + ' <strong>' + esc(r.reviewer) + '</strong>' +
          ' <span class="muted">' + esc(shortTime(r.review_time)) + '</span>';
        row.appendChild(headLine);
        row.appendChild(el('p', null, r.comment || '(No written review, just a rating.)'));
        if (r.reply) {
          var reply = el('div', 'g-reply');
          reply.innerHTML = '<span class="muted">Your reply</span><p>' + esc(r.reply) + '</p>';
          row.appendChild(reply);
          return row;
        }
        if (!admin) return row;
        var text = el('textarea', 'g-reply-box');
        text.rows = 3;
        text.value = r.draft_reply || '';
        text.placeholder = 'Write a reply, or let the AI suggest one.';
        text.setAttribute('aria-label', 'Reply to ' + r.reviewer);
        row.appendChild(text);
        var actions = el('div', 'g-review-actions');
        actions.appendChild(button(live ? 'Post reply' : 'Save reply', 'btn btn-primary',
          function () {
            var b = this;
            var path = live ? '/reply' : '/draft';
            busy(b, api('POST', '/api/google-listing/reviews/' + r.id + path,
              { text: text.value })).then(function () {
              toast(live ? 'Reply posted on Google.' : 'Reply saved.', true);
              refill();
            }).catch(function (e) { toast(e.message, false); });
          }));
        actions.appendChild(button('✨ Suggest a reply', 'btn-link', function () {
          var b = this;
          busy(b, api('POST', '/api/google-listing/reviews/' + r.id + '/draft', {}))
            .then(function (d) { text.value = (d.review || {}).draft_reply || ''; })
            .catch(function (e) { toast(e.message, false); });
        }));
        row.appendChild(actions);
        return row;
      }

      function renderPosts(live) {
        var box = card('Posts', 'Share news, offers and events. Posts appear on your ' +
          'listing in Google Search and Maps.');
        if (admin) {
          box.appendChild(button('New post', 'btn btn-primary', function () {
            formModal('New Google post', [
              { name: 'summary', label: 'What do you want to say?', type: 'textarea',
                help: 'Up to 1,500 characters. Google rejects phone numbers in posts.' },
              { name: 'button', label: 'Button', type: 'select', options: BUTTONS },
              { name: 'link', label: 'Button link', placeholder: 'https://',
                help: 'Where the button goes. Not needed for Call now.' },
              { name: 'event_title', label: 'Event or offer name (optional)' },
              { name: 'start_date', label: 'Starts', type: 'date' },
              { name: 'end_date', label: 'Ends', type: 'date' },
              { name: 'offer_code', label: 'Offer code (optional)',
                help: 'Adding a code makes this an offer.' }
            ], function (data, fail, ok) {
              api('POST', '/api/google-listing/posts', data).then(function () {
                ok();
                toast('Posted on Google. It can take a few minutes to appear.', true);
                fill();
              }).catch(function (e) { fail(e.message); });
            }, live ? 'Publish on Google' : 'Publish');
          }));
        }
        var list = el('div', 'g-posts');
        box.appendChild(list);
        body.appendChild(box);
        function fill() {
          list.innerHTML = '<div class="muted">Loading…</div>';
          api('GET', '/api/google-listing/posts').then(function (d) {
            list.innerHTML = '';
            var rows = d.posts || [];
            if (!rows.length) list.appendChild(el('p', 'muted', 'No posts yet.'));
            rows.forEach(function (p) {
              var item = el('div', 'g-post');
              item.innerHTML = '<div class="muted">' + esc(shortTime(p.created)) +
                (p.event ? ' · ' + esc(p.event) : '') + '</div><p>' +
                esc(p.summary) + '</p>';
              list.appendChild(item);
            });
          }).catch(function (e) {
            list.innerHTML = '';
            list.appendChild(el('p', 'muted', e.message));
          });
        }
        fill();
      }

      function renderDetails(g, live) {
        var details = g.details || {};
        var box = card('Hours and details', 'What people see when they find you on ' +
          'Google.');
        var dl = el('dl', 'g-details');
        var hours = details.hours || {};
        dl.innerHTML =
          '<dt>Description</dt><dd>' + esc(details.description || 'Not set') + '</dd>' +
          '<dt>Website</dt><dd>' + esc(details.website || 'Not set') + '</dd>' +
          '<dt>Phone</dt><dd>' + esc(details.phone || 'Not set') + '</dd>' +
          '<dt>Hours</dt><dd>' + (Object.keys(hours).length ? DAYS.map(function (day) {
            return '<div><span class="g-day">' + esc(day.charAt(0).toUpperCase() +
              day.slice(1)) + '</span> ' + esc(hours[day] || 'closed') + '</div>';
          }).join('') : 'Not set') + '</dd>';
        box.appendChild(dl);
        if (admin) {
          box.appendChild(button('Edit details', 'btn btn-ghost', function () {
            formModal('Edit your Google listing', [
              { name: 'description', label: 'Description', type: 'textarea',
                value: details.description || '', help: 'Up to 750 characters.' },
              { name: 'website', label: 'Website', value: details.website || '' },
              { name: 'phone', label: 'Phone', value: details.phone || '' },
              { name: 'hours', label: 'Opening hours', type: 'textarea',
                value: DAYS.map(function (day) {
                  return day + ': ' + (hours[day] || 'closed');
                }).join('\n'),
                help: 'One day per line, like "monday: 09:00-17:00" or "sunday: closed". ' +
                      'Split days look like "09:00-12:00, 13:00-17:00".' }
            ], function (data, fail, ok) {
              var parsed = {};
              var bad = '';
              String(data.hours || '').split('\n').forEach(function (line) {
                if (!line.trim()) return;
                var at = line.indexOf(':');
                if (at < 0) { bad = line; return; }
                parsed[line.slice(0, at).trim().toLowerCase()] = line.slice(at + 1).trim();
              });
              if (bad) { fail('Check this line: ' + bad); return; }
              var payload = {};
              if (data.description !== (details.description || '')) {
                payload.description = data.description;
              }
              if (data.website !== (details.website || '')) payload.website = data.website;
              if (data.phone !== (details.phone || '')) payload.phone = data.phone;
              var changedHours = DAYS.some(function (day) {
                return (parsed[day] || 'closed') !== (hours[day] || 'closed');
              });
              if (changedHours) payload.hours = parsed;
              if (!Object.keys(payload).length) { ok(); return; }
              api('POST', '/api/google-listing/details', payload).then(function () {
                ok();
                toast('Your Google listing was updated.', true);
                load();
              }).catch(function (e) { fail(e.message); });
            }, live ? 'Update on Google' : 'Save');
          }));
        }
        body.appendChild(box);
      }

      function renderMore(d) {
        var more = el('details', 'panel-card mt g-more');
        more.appendChild(el('summary', null, 'More options'));
        var inner = el('div');
        more.appendChild(inner);

        if (d.nearby_ready) {
          var nearby = el('div', 'g-more-block');
          nearby.appendChild(el('h4', null, 'Compare with nearby businesses'));
          var out = el('div');
          nearby.appendChild(button('Compare', 'btn btn-ghost', function () {
            out.innerHTML = '<div class="muted">Looking…</div>';
            busy(this, api('GET', '/api/google-listing/nearby')).then(function (r) {
              var rows = [r.you].concat(r.nearby || []);
              out.innerHTML = '<table class="table"><thead><tr><th>Business</th>' +
                '<th>Rating</th><th>Reviews</th></tr></thead><tbody>' +
                rows.map(function (p, i) {
                  return '<tr' + (i === 0 ? ' class="g-you"' : '') + '><td>' +
                    esc(p.name) + (i === 0 ? ' (you)' : '') + '</td><td>' +
                    (p.rating ? Number(p.rating).toFixed(1) : '–') + '</td><td>' +
                    esc(String(p.reviews || 0)) + '</td></tr>';
                }).join('') + '</tbody></table>';
            }).catch(function (e) { out.innerHTML = ''; toast(e.message, false); });
          }));
          nearby.appendChild(out);
          inner.appendChild(nearby);
        }

        var map = el('div', 'g-more-block');
        map.appendChild(el('h4', null, 'Show a map on your website'));
        map.appendChild(el('p', 'muted', 'Ask your AI team to "add a map to my contact ' +
          'page", or copy this code into a page.'));
        var code = el('textarea', 'g-embed');
        code.readOnly = true;
        code.rows = 3;
        code.setAttribute('aria-label', 'Map code');
        map.appendChild(code);
        more.addEventListener('toggle', function () {
          if (!more.open || code.value) return;
          api('GET', '/api/google-listing/embed').then(function (r) { code.value = r.html; })
            .catch(function (e) { code.value = e.message; });
        });
        inner.appendChild(map);

        if (admin) {
          var unlink = el('div', 'g-more-block');
          unlink.appendChild(el('h4', null, 'Unlink this listing'));
          unlink.appendChild(el('p', 'muted', 'Stops syncing. Nothing changes on Google.'));
          unlink.appendChild(button('Unlink', 'btn btn-ghost', function () {
            if (!window.confirm('Unlink this Google listing?')) return;
            busy(this, api('DELETE', '/api/google-listing')).then(function () {
              toast('Unlinked.', true);
              load();
            }).catch(function (e) { toast(e.message, false); });
          }));
          inner.appendChild(unlink);
        }
        body.appendChild(more);
      }

      load();
      return container;
    }

    return { viewGoogle: viewGoogle };
  };
})();
