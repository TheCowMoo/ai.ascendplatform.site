/* AscendPlatform console view: Home > Google search (#/app/seo). */
// How people find the business on Google (Search Console), whether a page is on Google,
// and how fast the client's pages are (PageSpeed). Anyone in the workspace can read it;
// connecting, linking and re-sending are client-admin only, and the server guards them.
(function () {
  'use strict';
  window.AscendViews = window.AscendViews || {};

  window.AscendViews.seo = function (shell) {
    var api = shell.api, el = shell.el, esc = shell.esc, toast = shell.toast,
      state = shell.state, canAdmin = shell.canAdmin, isOwner = shell.isOwner,
      shortTime = shell.shortTime, askAgencyButton = shell.askAgencyButton,
      openStudioWithPrompt = shell.openStudioWithPrompt,
      sampleBlock = shell.sampleBlock, sampleBusinessName = shell.sampleBusinessName,
      ideasPanel = shell.ideasPanel;

    function button(label, cls, onclick) {
      var b = el('button', cls || 'btn btn-ghost', label);
      b.type = 'button';
      b.onclick = onclick;
      return b;
    }

    function busy(b, promise) {
      b.disabled = true;
      return promise.then(function (v) { b.disabled = false; return v; },
        function (e) { b.disabled = false; throw e; });
    }

    function card(title, intro) {
      var box = el('div', 'panel-card mt');
      box.appendChild(el('h3', null, title));
      if (intro) box.appendChild(el('p', 'muted', intro));
      return box;
    }

    function change(now, before, lowerIsBetter) {
      if (!before) return '<div class="pill flat">new</div>';
      var pct = Math.round((now - before) * 100 / before);
      var good = lowerIsBetter ? pct < 0 : pct > 0;
      var cls = pct === 0 ? 'pill flat' : (good ? 'pill up' : 'pill down');
      return '<div class="' + cls + '">' + (pct > 0 ? '▲ ' : (pct < 0 ? '▼ ' : '')) +
        Math.abs(pct) + '%</div>';
    }

    function scoreClass(n) {
      if (n === null || n === undefined) return 'seo-score';
      return 'seo-score ' + (n >= 90 ? 'is-good' : (n >= 50 ? 'is-ok' : 'is-bad'));
    }

    function viewSeo(notice) {
      var admin = canAdmin(state.user);
      var owner = isOwner(state.user);
      var container = el('div', 'container');
      var head = el('div', 'page-head');
      head.innerHTML = '<div><h2>Google search</h2><p class="muted">What people search ' +
        'to find you, whether your pages are on Google, and how fast your website is.' +
        '</p></div>';
      container.appendChild(head);
      var body = el('div');
      container.appendChild(body);

      if (notice === 'oauth-ok' || notice === 'oauth-error') {
        api('GET', '/api/analytics/oauth/notice').then(function (d) {
          var note = d.notice || {};
          if (note.message) toast(note.message, note.kind === 'ok');
        }).catch(function () { /* the page says what to do next */ });
        try { history.replaceState(null, '', '#/app/seo'); } catch (e) { /* old browser */ }
      }

      function load() {
        body.innerHTML = '<div class="empty-state">Loading…</div>';
        api('GET', '/api/search').then(function (d) {
          body.innerHTML = '';
          renderSearch(d);
          renderIndexCheck(d);
          renderSpeed(d);
          renderMore(d);
        }).catch(function (e) {
          body.innerHTML = '';
          body.appendChild(el('div', 'panel-card form-error', e.message));
        });
      }

      // ---------- Search Console ----------
      function connect(agency) {
        return api('POST', '/api/search/connect', { agency: !!agency })
          .then(function (d) { location.href = d.auth_url; });
      }

      function renderSearch(d) {
        var sc = d.search_console;
        if (!sc) {
          renderConnect(d);
          body.appendChild(sampleSearch());
          return;
        }
        var box = el('div', 'panel-card');
        var top = el('div', 'seo-head');
        top.innerHTML = '<div><h3>How people find you on Google</h3><div class="muted">' +
          esc(sc.site_url) + (sc.start ? ' · ' + esc(sc.start) + ' to ' + esc(sc.end)
            : '') + '</div></div>';
        if (admin) {
          top.appendChild(button('Refresh', 'btn btn-ghost', function () {
            busy(this, api('POST', '/api/search/sync')).then(function () {
              toast('Up to date.', true);
              load();
            }).catch(function (e) { toast(e.message, false); load(); });
          }));
        }
        box.appendChild(top);
        body.appendChild(box);
        if (sc.last_error) box.appendChild(el('p', 'form-error', sc.last_error));
        var t = sc.totals;
        if (!t) {
          box.appendChild(el('p', 'muted', 'No numbers yet. Google needs a few days of ' +
            'data for a new website.'));
          body.appendChild(sampleSearch());
          return;
        }
        var p = sc.previous || {};
        var grid = el('div', 'kpi-grid mt');
        [['Visits from Google', t.clicks, p.clicks, false, String(t.clicks)],
         ['Times you were seen', t.impressions, p.impressions, false, String(t.impressions)],
         ['Average position', t.position, p.position, true, String(t.position || '–')],
         ['Click rate', t.ctr, p.ctr, false, (t.ctr || 0) + '%']
        ].forEach(function (k) {
          var tile = el('div', 'panel-card kpi');
          tile.innerHTML = '<div class="kpi-label">' + esc(k[0]) + '</div>' +
            '<div class="kpi-value">' + esc(k[4]) + '</div>' + change(k[1], k[2], k[3]);
          grid.appendChild(tile);
        });
        body.appendChild(grid);
        body.appendChild(el('p', 'muted', 'Last ' + (sc.days || 28) + ' days compared ' +
          'with the ' + (sc.days || 28) + ' before. Position 1 is the top of Google.'));

        var ops = sc.opportunities || [];
        var opBox = card('Close to page one', ops.length
          ? 'You already show up for these searches, just not near the top. A page ' +
            'written for one is the quickest way to more visitors.'
          : 'Nothing close to page one yet. This fills in as Google shows your site more.');
        ops.forEach(function (row) {
          var item = el('div', 'seo-row');
          var text = el('div');
          text.innerHTML = '<strong>“' + esc(row.query) + '”</strong><div ' +
            'class="muted">Seen ' + esc(String(row.impressions)) + ' times · position ' +
            esc(String(row.position)) + '</div>';
          item.appendChild(text);
          item.appendChild(button('Write a page for this', 'btn btn-primary', function () {
            openStudioWithPrompt('Write a website page or blog post that answers the ' +
              'search “' + row.query + '” for my business.', false);
          }));
          opBox.appendChild(item);
        });
        body.appendChild(opBox);

        var topBox = card('Top searches');
        var queries = sc.top_queries || [];
        topBox.appendChild(queries.length ? table(['Search', 'Visits', 'Seen', 'Position'],
          queries.map(function (r) {
            return [r.query, r.clicks, r.impressions, r.position];
          })) : el('p', 'muted', 'No searches yet.'));
        var drops = sc.slipping || [];
        if (drops.length) {
          topBox.appendChild(el('h4', 'mt', 'Getting fewer visits'));
          topBox.appendChild(table(['Search', 'Before', 'Now'], drops.map(function (r) {
            return [r.query, r.clicks_before, r.clicks_now];
          })));
        }
        body.appendChild(topBox);
      }

      // ---------- Samples: what each part looks like once Google has data ----------
      function kpis(rows) {
        var grid = el('div', 'kpi-grid');
        rows.forEach(function (k) {
          var tile = el('div', 'panel-card kpi');
          tile.innerHTML = '<div class="kpi-label">' + esc(k[0]) + '</div>' +
            '<div class="kpi-value">' + esc(k[4]) + '</div>' + change(k[1], k[2], k[3]);
          grid.appendChild(tile);
        });
        return grid;
      }

      function sampleSearch() {
        var name = sampleBusinessName();
        var box = sampleBlock('This is how your Google search numbers look once Search ' +
          'Console has a few weeks of data. Your real searches replace it on their own.');
        box.appendChild(kpis([
          ['Visits from Google', 312, 264, false, '312'],
          ['Times you were seen', 8940, 7410, false, '8940'],
          ['Average position', 14.2, 17.8, true, '14.2'],
          ['Click rate', 3.5, 3.2, false, '3.5%']]));
        var ops = card('Close to page one', 'You already show up for these searches, just ' +
          'not near the top. A page written for one is the quickest way to more visitors.');
        [['services near me', 1240, 11.4], [name + ' prices', 380, 9.6],
         ['best local services', 610, 13.1]].forEach(function (r) {
          var item = el('div', 'seo-row');
          item.innerHTML = '<div><strong>“' + esc(r[0]) + '”</strong><div class="muted">' +
            'Seen ' + r[1] + ' times · position ' + r[2] + '</div></div>';
          ops.appendChild(item);
        });
        box.appendChild(ops);
        var top = card('Top searches');
        top.appendChild(table(['Search', 'Visits', 'Seen', 'Position'], [
          [name, 128, 690, 1.4], [name + ' opening hours', 54, 410, 2.1],
          ['services near me', 41, 1240, 11.4], [name + ' reviews', 29, 260, 3.8]]));
        box.appendChild(top);
        box.appendChild(ideasPanel(null, function (prompt) {
          openStudioWithPrompt(prompt, false);
        }, { sample: true, title: 'What your AI team would suggest' }));
        return box;
      }

      function sampleIndex() {
        var box = sampleBlock('This is how your pages’ Google status looks once Search ' +
          'Console is linked.');
        var inner = card('Your pages on Google', '9 of 10 pages are on Google.');
        [['/', true, 'On Google'], ['/services', true, 'On Google'],
         ['/about', true, 'On Google'], ['/contact', true, 'On Google'],
         ['/holiday-hours', false, 'Found, not on Google yet. New pages usually take a few ' +
           'days.']].forEach(function (r) {
          var row = el('div', 'seo-row');
          row.innerHTML = '<strong>' + esc(r[0]) + '</strong><span class="' +
            (r[1] ? 'seo-yes' : 'seo-no') + '">' + esc(r[2]) + '</span>';
          inner.appendChild(row);
        });
        box.appendChild(inner);
        return box;
      }

      function sampleSpeed() {
        var box = sampleBlock('This is what a speed check from Google Lighthouse shows. ' +
          'Your own scores appear after your first check.');
        var scores = el('div', 'seo-scores');
        [['Speed', 94], ['Found by Google', 100], ['Easy for everyone', 96],
         ['Good practice', 92]].forEach(function (s) {
          var tile = el('div', scoreClass(s[1]));
          tile.innerHTML = '<span class="seo-score-n">' + s[1] + '</span>' +
            '<span class="seo-score-l">' + esc(s[0]) + '</span>';
          scores.appendChild(tile);
        });
        box.appendChild(scores);
        box.appendChild(el('p', 'muted', 'Main content shows after 1.6 s · speed was 81 ' +
          'last time'));
        var list = el('ul', 'seo-issues');
        ['Images could be smaller (save about 0.4 s)',
         'One font loads before the page can show'].forEach(function (t) {
          list.appendChild(el('li', null, t));
        });
        box.appendChild(list);
        return box;
      }

      function table(headers, rows) {
        var wrap = el('div', 'table-wrap');
        wrap.innerHTML = '<table class="table"><thead><tr>' + headers.map(function (h, i) {
          return '<th' + (i ? ' class="num"' : '') + '>' + esc(h) + '</th>';
        }).join('') + '</tr></thead><tbody>' + rows.map(function (r) {
          return '<tr>' + r.map(function (c, i) {
            return '<td' + (i ? ' class="num"' : '') + '>' + esc(String(c)) + '</td>';
          }).join('') + '</tr>';
        }).join('') + '</tbody></table>';
        return wrap;
      }

      function renderConnect(d) {
        var box = el('div', 'panel-card empty-state');
        box.innerHTML = '<div class="big"><svg class="icon" aria-hidden="true"><use href="#i-search"/></svg></div><strong>See what people search to ' +
          'find you</strong><p>Link Google Search Console and your AI team can see the ' +
          'searches that bring visitors, spot the ones you are close to winning, and ' +
          'write pages for them.</p>';
        var row = el('div', 'empty-actions');
        box.appendChild(row);
        body.appendChild(box);
        if (!admin) {
          box.appendChild(el('p', 'muted', 'Ask an admin on your team to link it.'));
          return;
        }
        if (!d.oauth_ready) {
          row.appendChild(askAgencyButton('website', 'Ask an Ascend specialist to link it',
            'Link Google Search Console',
            'Please link Google Search Console for my website.', 'btn btn-primary'));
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
          box.appendChild(el('p', 'muted', 'Sign in with the Google account that has your ' +
            'website in Search Console, and tick the Search Console box.'));
          return;
        }
        var list = el('div', 'g-pick');
        list.textContent = 'Finding your websites in Search Console…';
        box.appendChild(list);
        api('GET', '/api/search/properties').then(function (r) {
          list.innerHTML = '';
          var found = r.properties || [];
          if (!found.length) {
            list.appendChild(el('p', 'muted', 'This Google account has no websites in ' +
              'Search Console yet. Add your website at search.google.com/search-console, ' +
              'or ask an Ascend specialist to do it.'));
            return;
          }
          list.appendChild(el('p', 'muted', 'Which one is your website?'));
          found.forEach(function (prop) {
            var item = el('div', 'g-pick-row');
            var text = el('div');
            text.innerHTML = '<strong>' + esc(prop.site_url) + '</strong>' +
              (prop.matches_site ? ' <span class="badge badge-done">your website</span>' : '') +
              (owner && prop.via === 'agency' ? '<div class="muted">agency account</div>' : '');
            item.appendChild(text);
            item.appendChild(button('Use this website', 'btn btn-primary', function () {
              busy(this, api('POST', '/api/search/link', {
                site_url: prop.site_url, connection_id: prop.connection_id
              })).then(function (res) {
                toast(res.warning || 'Search Console linked.', !res.warning);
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

      // ---------- Is this page on Google? ----------
      function renderIndexCheck(d) {
        if (!d.search_console) {
          body.appendChild(sampleIndex());
          return;
        }
        var box = card('Is a page on Google?', 'Paste the address of one of your pages.');
        var form = el('form', 'seo-inline');
        var input = el('input');
        input.type = 'url';
        input.placeholder = 'https://';
        input.setAttribute('aria-label', 'Page address');
        var go = el('button', 'btn btn-ghost', 'Check');
        go.type = 'submit';
        var out = el('p');
        form.appendChild(input);
        form.appendChild(go);
        form.onsubmit = function (ev) {
          ev.preventDefault();
          out.className = 'muted';
          out.textContent = 'Asking Google…';
          busy(go, api('POST', '/api/search/inspect', { url: input.value })).then(function (r) {
            out.className = r.on_google ? 'seo-yes' : 'seo-no';
            out.textContent = r.summary + (r.last_crawl ? ' Google last visited it ' +
              shortTime(String(r.last_crawl).replace('T', ' ').slice(0, 19)) + '.' : '');
          }).catch(function (e) { out.className = 'form-error'; out.textContent = e.message; });
        };
        box.appendChild(form);
        box.appendChild(out);
        body.appendChild(box);
      }

      // ---------- Speed ----------
      function renderSpeed(d) {
        var live = (d.sites || []).filter(function (s) { return s.status === 'live'; });
        var box = card('Website speed', 'Google’s own check, on a phone. Faster ' +
          'pages keep more visitors and rank higher. 90 or more is great.');
        body.appendChild(box);
        if (!live.length) {
          box.appendChild(el('p', 'muted', 'Speed checks start once your website is live.'));
          box.appendChild(sampleSpeed());
          return;
        }
        var checks = {};
        (d.speed || []).forEach(function (c) {
          if (c.strategy === 'mobile' && !checks[c.url]) checks[c.url] = c;
        });
        live.forEach(function (site) {
          var url = 'https://' + site.domain + '/';
          var row = el('div', 'seo-speed');
          box.appendChild(row);
          paint(row, url, checks[url]);
        });
        if (!Object.keys(checks).length) box.appendChild(sampleSpeed());
      }

      function paint(row, url, check) {
        row.innerHTML = '';
        var headLine = el('div', 'seo-row');
        var label = el('div');
        label.innerHTML = '<strong>' + esc(url) + '</strong><div class="muted">' +
          (check ? 'Checked ' + esc(shortTime(check.created_at)) : 'Not checked yet') +
          '</div>';
        headLine.appendChild(label);
        var run = button(check ? 'Check again' : 'Check now', 'btn btn-ghost', function () {
          var note = el('span', 'muted', ' Checking… this takes up to a minute.');
          headLine.appendChild(note);
          busy(run, api('POST', '/api/search/speed', { url: url })).then(function (r) {
            var sample = row.parentNode && row.parentNode.querySelector('.sample-block');
            if (sample) sample.remove();  // the real score replaces the sample
            paint(row, url, r.check);
          }).catch(function (e) { note.remove(); toast(e.message, false); });
        });
        headLine.appendChild(run);
        row.appendChild(headLine);
        if (!check) return;
        var scores = el('div', 'seo-scores');
        [['Speed', check.performance], ['Found by Google', check.seo],
         ['Easy for everyone', check.accessibility], ['Good practice', check.best_practices]
        ].forEach(function (s) {
          var tile = el('div', scoreClass(s[1]));
          tile.innerHTML = '<span class="seo-score-n">' +
            (s[1] === null || s[1] === undefined ? '–' : esc(String(s[1]))) +
            '</span><span class="seo-score-l">' + esc(s[0]) + '</span>';
          scores.appendChild(tile);
        });
        row.appendChild(scores);
        var facts = [];
        if (check.lcp_ms) facts.push('Main content shows after ' +
          (check.lcp_ms / 1000).toFixed(1) + ' s');
        if (check.previous_performance !== null && check.previous_performance !== undefined) {
          facts.push('speed was ' + check.previous_performance + ' last time');
        }
        if (facts.length) row.appendChild(el('p', 'muted', facts.join(' · ')));
        var issues = check.issues || [];
        if (issues.length) {
          var list = el('ul', 'seo-issues');
          issues.slice(0, 4).forEach(function (i) {
            list.appendChild(el('li', null, i.title + (i.detail ? ' (' + i.detail + ')' : '')));
          });
          row.appendChild(list);
          row.appendChild(button('Ask the AI to fix these', 'btn-link', function () {
            openStudioWithPrompt('Check the speed of ' + url + ' and fix the biggest ' +
              'problems.', false);
          }));
        }
      }

      // ---------- More options ----------
      function renderMore(d) {
        if (!admin) return;
        var more = el('details', 'panel-card mt g-more');
        more.appendChild(el('summary', null, 'More options'));
        var live = (d.sites || []).filter(function (s) { return s.status === 'live'; });
        if (live.length) {
          var resend = el('div', 'g-more-block');
          resend.appendChild(el('h4', null, 'Tell search engines about your website'));
          resend.appendChild(el('p', 'muted', 'Publishing a page already does this. ' +
            'Use it after many changes at once.'));
          live.forEach(function (site) {
            resend.appendChild(button('Send ' + site.domain, 'btn btn-ghost', function () {
              busy(this, api('POST', '/api/search/submit', { site_id: site.id }))
                .then(function () { toast('Sent to search engines.', true); })
                .catch(function (e) { toast(e.message, false); });
            }));
          });
          more.appendChild(resend);
        }
        if (d.search_console) {
          var unlink = el('div', 'g-more-block');
          unlink.appendChild(el('h4', null, 'Unlink Search Console'));
          unlink.appendChild(button('Unlink', 'btn btn-ghost', function () {
            if (!window.confirm('Unlink Search Console?')) return;
            busy(this, api('DELETE', '/api/search')).then(function () {
              toast('Unlinked.', true);
              load();
            }).catch(function (e) { toast(e.message, false); });
          }));
          more.appendChild(unlink);
        }
        if (more.children.length > 1) body.appendChild(more);
      }

      load();
      return container;
    }

    return { viewSeo: viewSeo };
  };
})();
