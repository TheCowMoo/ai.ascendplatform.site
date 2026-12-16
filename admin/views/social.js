/* AscendPlatform console view: Create > Social posts (#/app/social). */
// The AI team's social calendar. The AI plans and writes the posts (one per network),
// a client admin reviews them here, and "Approve and schedule" puts them on the
// client's connected social accounts at the planned time. Anyone in the workspace can
// read the calendar; every change is client-admin only and guarded on the server.
(function () {
  'use strict';
  window.AscendViews = window.AscendViews || {};

  var STATUS = {
    draft: ['Draft', 'badge-queued'],
    approved: ['Approved', 'badge-running'],
    scheduled: ['Scheduled', 'badge-running'],
    published: ['Posted', 'badge-done'],
    failed: ['Needs attention', 'badge-failed'],
    cancelled: ['Cancelled', 'badge']
  };

  window.AscendViews.social = function (shell) {
    var api = shell.api, el = shell.el, esc = shell.esc, toast = shell.toast,
      state = shell.state, canAdmin = shell.canAdmin, formModal = shell.formModal,
      fmtDate = shell.fmtDate, utcToLocalInput = shell.utcToLocalInput,
      askAgencyButton = shell.askAgencyButton,
      openStudioWithPrompt = shell.openStudioWithPrompt;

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

    // A datetime-local value (the viewer's clock) as ISO with a zone for the server.
    function localToIso(value) {
      if (!value) return '';
      var when = new Date(value);
      return isNaN(when.getTime()) ? value : when.toISOString();
    }

    function dayLabel(stamp) {
      var d = new Date(String(stamp).replace(' ', 'T') + 'Z');
      if (isNaN(d.getTime())) return stamp;
      return d.toLocaleDateString(undefined, { weekday: 'long', month: 'long',
        day: 'numeric' });
    }

    function timeLabel(stamp) {
      var d = new Date(String(stamp).replace(' ', 'T') + 'Z');
      if (isNaN(d.getTime())) return '';
      return d.toLocaleTimeString(undefined, { hour: 'numeric', minute: '2-digit' });
    }

    function dayKey(stamp) {
      var d = new Date(String(stamp).replace(' ', 'T') + 'Z');
      if (isNaN(d.getTime())) return String(stamp).slice(0, 10);
      return d.getFullYear() + '-' + (d.getMonth() + 1) + '-' + d.getDate();
    }

    function viewSocial() {
      var admin = canAdmin(state.user);
      var container = el('div', 'container');
      var head = el('div', 'page-head');
      head.innerHTML = '<div><h2>Social posts</h2><p class="muted">Your AI team plans and ' +
        'writes your social media posts. Check them here, then approve and they go out ' +
        'at the planned time.</p></div>';
      var headActions = el('div', 'social-head-actions');
      head.appendChild(headActions);
      container.appendChild(head);
      var body = el('div');
      container.appendChild(body);

      if (admin) {
        headActions.appendChild(button('Plan posts with AI', 'btn btn-primary', function () {
          openStudioWithPrompt('Plan my social media posts for the next two weeks: ' +
            'check my connected social accounts and calendar first, then write one ' +
            'post per network with times and images, and save them as drafts for me ' +
            'to review.', false);
        }));
      }

      function load() {
        body.innerHTML = '<div class="empty-state">Loading…</div>';
        api('GET', '/api/social').then(function (d) {
          body.innerHTML = '';
          render(d);
        }).catch(function (e) {
          body.innerHTML = '';
          body.appendChild(el('div', 'panel-card form-error', e.message));
        });
      }

      function render(d) {
        if (d.mockup_css && !document.getElementById('social-mockup-css')) {
          var style = document.createElement('style');
          style.id = 'social-mockup-css';
          style.textContent = d.mockup_css;
          document.head.appendChild(style);
        }
        renderConnection(d);
        renderSummary(d);
        renderCalendar(d);
      }

      function renderConnection(d) {
        if (!d.connected) {
          var box = el('div', 'panel-card social-note');
          box.innerHTML = '<strong>Your social accounts are not connected yet.</strong>' +
            '<p class="muted">Your AI team can still plan and write posts. Once your ' +
            'accounts are connected, approved posts go out on their own.</p>';
          if (admin) {
            box.appendChild(askAgencyButton('social', 'Ask an Ascend specialist to ' +
              'connect them', 'Connect my social accounts',
              'Please connect my social media accounts so my approved posts can be ' +
              'scheduled.', 'btn btn-primary'));
          }
          body.appendChild(box);
          return;
        }
        var row = el('div', 'social-accounts');
        if (d.account_error) {
          row.appendChild(el('span', 'form-error', d.account_error));
        } else if (!d.accounts.length) {
          row.appendChild(el('span', 'muted', 'No social accounts are connected yet. An ' +
            'Ascend specialist can connect them.'));
        } else {
          row.appendChild(el('span', 'muted', 'Posting to:'));
          d.accounts.forEach(function (a) {
            var chip = el('span', 'social-chip' + (a.usable ? '' : ' is-off'),
              a.label + (a.name ? ' · ' + a.name : '') + (a.usable ? '' : ' (reconnect)'));
            row.appendChild(chip);
          });
        }
        body.appendChild(row);
      }

      function renderSummary(d) {
        var s = d.summary || {};
        var grid = el('div', 'kpi-grid mt');
        [['Waiting for you', s.drafts || 0], ['Going out this week', s.scheduled_next_7_days || 0],
         ['Need attention', s.failed || 0]].forEach(function (k) {
          var tile = el('div', 'panel-card kpi');
          tile.innerHTML = '<div class="kpi-label">' + esc(k[0]) + '</div>' +
            '<div class="kpi-value">' + esc(String(k[1])) + '</div>';
          grid.appendChild(tile);
        });
        body.appendChild(grid);
      }

      // Versions of one post (A/B/C) share a variant_group; only one of them can go out.
      function versionCounts(posts) {
        var counts = {};
        posts.forEach(function (p) {
          if (p.variant_group) counts[p.variant_group] = (counts[p.variant_group] || 0) + 1;
        });
        return counts;
      }

      function renderCalendar(d) {
        var posts = d.posts || [];
        var versions = versionCounts(posts);
        var undecided = {};
        var waiting = posts.filter(function (p) {
          if (p.status !== 'draft' && p.status !== 'approved') return false;
          // "Approve all" cannot choose between versions; those wait for the person.
          if (p.variant_group && versions[p.variant_group] > 1) {
            undecided[p.variant_group] = true;
            return false;
          }
          return true;
        });
        var bar = el('div', 'social-bar mt');
        bar.appendChild(el('h3', null, 'Calendar'));
        var tools = el('div', 'social-bar-actions');
        if (d.connected) {
          tools.appendChild(button('Check for updates', 'btn btn-ghost', function () {
            busy(this, api('POST', '/api/social/sync')).then(function (r) {
              toast(r.updated ? 'Updated ' + r.updated + ' post(s).' : 'Up to date.', true);
              load();
            }).catch(function (e) { toast(e.message, false); });
          }));
        }
        if (admin && d.connected && waiting.length) {
          tools.appendChild(button('Approve and schedule all ' + waiting.length,
            'btn btn-primary', function () {
              scheduleIds(this, waiting.map(function (p) { return p.id; }));
            }));
        }
        if (admin) {
          tools.appendChild(button('Add a post', 'btn btn-ghost', function () {
            editPost(null, d);
          }));
        }
        bar.appendChild(tools);
        body.appendChild(bar);
        var undecidedCount = Object.keys(undecided).length;
        if (undecidedCount) {
          body.appendChild(el('p', 'social-note-versions', undecidedCount === 1
            ? 'One post has versions to choose from. Keep the one you like below.'
            : undecidedCount + ' posts have versions to choose from. Keep the one you ' +
              'like for each below.'));
        }
        body.appendChild(el('p', 'muted', 'Times are shown in your computer’s time zone.' +
          (d.timezone && d.timezone !== 'UTC' ? ' Your AI team plans in ' + d.timezone +
            '.' : '')));

        if (!posts.length) {
          var empty = el('div', 'panel-card empty-state');
          empty.innerHTML = '<div class="big"><svg class="icon" aria-hidden="true"><use href="#i-calendar"/></svg></div><strong>No posts planned yet' +
            '</strong><p>Ask your AI team to plan a few weeks of posts. They show up ' +
            'here for you to check before anything goes out.</p>';
          body.appendChild(empty);
          return;
        }
        var lastDay = '';
        var list = null;
        var group = null;
        var groupKey = '';
        posts.forEach(function (p) {
          var key = dayKey(p.scheduled_at);
          if (key !== lastDay) {
            lastDay = key;
            groupKey = '';
            body.appendChild(el('h4', 'social-day', dayLabel(p.scheduled_at)));
            list = el('div', 'social-list');
            body.appendChild(list);
          }
          var many = p.variant_group && versions[p.variant_group] > 1;
          if (!many) {
            groupKey = '';
            list.appendChild(postCard(p, d, 0));
            return;
          }
          if (p.variant_group !== groupKey) {
            // Side by side, so choosing is comparing.
            groupKey = p.variant_group;
            group = el('div', 'social-versions');
            group.appendChild(el('div', 'social-versions-head',
              versions[p.variant_group] + ' versions of this ' + p.network_label +
              ' post. Keep the one you like.'));
            var row = el('div', 'social-versions-row');
            group.appendChild(row);
            group._row = row;
            list.appendChild(group);
          }
          group._row.appendChild(postCard(p, d, versions[p.variant_group]));
        });
      }

      function postCard(p, d, versionsOf) {
        var card = el('div', 'panel-card social-post is-' + p.status);
        var top = el('div', 'social-post-head');
        var st = STATUS[p.status] || [p.status, 'badge'];
        top.innerHTML = '<div><strong>' + esc(p.network_label) + '</strong> ' +
          (versionsOf && p.variant_label ? '<span class="badge badge-variant">Version ' +
            esc(p.variant_label) + '</span> ' : '') + '<span ' +
          'class="muted">' + esc(timeLabel(p.scheduled_at)) +
          (p.post_type !== 'post' ? ' · ' + esc(p.post_type) : '') +
          (p.topic ? ' · ' + esc(p.topic) : '') + '</span></div>' +
          '<span class="badge ' + st[1] + '">' + esc(st[0]) + '</span>';
        card.appendChild(top);
        if (p.preview) {
          // Server-rendered and escaped (social_mockup.py): the post as it will look on
          // its network, so approving means approving what people will see.
          var mock = el('div', 'social-mockup');
          mock.innerHTML = p.preview;
          card.appendChild(mock);
        } else {
          card.appendChild(el('p', 'social-caption', p.caption));
        }
        if (!p.preview && p.media && p.media.length) {
          var media = el('div', 'social-media');
          p.media.forEach(function (m) {
            var sameSite = String(m.url).indexOf(location.origin + '/') === 0;
            if (sameSite && m.type.indexOf('image/') === 0) {
              var img = el('img');
              img.src = m.url;
              img.alt = m.alt || '';
              img.loading = 'lazy';
              media.appendChild(img);
            } else {
              media.appendChild(el('span', 'social-chip',
                m.type.indexOf('video/') === 0 ? 'Video' : 'Image'));
            }
          });
          card.appendChild(media);
        }
        if (p.error) card.appendChild(el('p', 'form-error', p.error));
        if (p.preview_link && p.status === 'published') {
          var link = el('a', 'social-link', 'See the post');
          link.href = p.preview_link;
          link.target = '_blank';
          link.rel = 'noopener noreferrer';
          card.appendChild(link);
        }
        if (admin) {
          var row = el('div', 'social-post-actions');
          var editable = ['draft', 'approved', 'failed', 'cancelled'].indexOf(p.status) >= 0;
          if (editable && d.connected) {
            row.appendChild(button(p.status === 'failed' ? 'Try again' :
              versionsOf ? 'Keep and schedule' : 'Approve and schedule', 'btn btn-primary',
              function () {
                scheduleIds(this, [p.id]);
              }));
          }
          if (editable && versionsOf) {
            row.appendChild(button('Keep this version', d.connected ? 'btn btn-ghost' :
              'btn btn-primary', function () {
                if (!window.confirm('Keep version ' + p.variant_label + ' and delete the ' +
                    'other versions of this post?')) return;
                busy(this, api('POST', '/api/social/posts/' + p.id + '/keep'))
                  .then(function () {
                    toast('Kept version ' + p.variant_label + '.', true);
                    load();
                  }).catch(function (e) { toast(e.message, false); });
              }));
          }
          if (editable) {
            row.appendChild(button('Edit', 'btn btn-ghost', function () { editPost(p, d); }));
            row.appendChild(button('Delete', 'btn btn-ghost', function () {
              if (!window.confirm('Delete this post?')) return;
              busy(this, api('DELETE', '/api/social/posts/' + p.id)).then(function () {
                toast('Deleted.', true);
                load();
              }).catch(function (e) { toast(e.message, false); });
            }));
          }
          if (p.status === 'scheduled') {
            row.appendChild(button('Cancel', 'btn btn-ghost', function () {
              if (!window.confirm('Take this post off the schedule?')) return;
              busy(this, api('POST', '/api/social/posts/' + p.id + '/cancel'))
                .then(function () {
                  toast('Cancelled. It will not go out.', true);
                  load();
                }).catch(function (e) { toast(e.message, false); });
            }));
          }
          if (row.childNodes.length) card.appendChild(row);
        }
        return card;
      }

      function scheduleIds(b, ids) {
        busy(b, api('POST', '/api/social/schedule', { ids: ids })).then(function (r) {
          var failed = (r.results || []).filter(function (x) { return !x.ok; });
          if (failed.length) {
            toast(r.scheduled + ' scheduled. ' + failed.length + ' need attention: ' +
              failed[0].error, false);
          } else {
            toast(r.scheduled === 1 ? 'Scheduled.' : r.scheduled + ' posts scheduled.',
              true);
          }
          load();
        }).catch(function (e) { toast(e.message, false); load(); });
      }

      function editPost(p, d) {
        var networks = (d.networks || []).map(function (n) {
          return { value: n.id, label: n.label };
        });
        var links = p ? (p.media || []).map(function (m) { return m.url; }).join('\n') : '';
        formModal(p ? 'Edit post' : 'Add a post', [
          { name: 'network', label: 'Where', type: 'select', options: networks,
            value: p ? p.network : (d.accounts[0] && d.accounts[0].network) || 'facebook' },
          { name: 'when', label: 'When', type: 'datetime-local',
            value: p ? utcToLocalInput(p.scheduled_at) : '' },
          { name: 'caption', label: 'Post text', type: 'textarea',
            value: p ? p.caption : '' },
          { name: 'images', label: 'Image or video links (optional)', type: 'textarea',
            value: links, help: 'One https:// link per line. Instagram, TikTok and ' +
              'Pinterest need one.' }
        ], function (data, fail, done) {
          var payload = { network: data.network, caption: data.caption,
            when: localToIso(data.when) };
          var urls = data.images.split('\n').map(function (s) { return s.trim(); })
            .filter(Boolean);
          if (!p || urls.join('\n') !== links) payload.image_urls = urls;
          var req = p ? api('PUT', '/api/social/posts/' + p.id, payload)
            : api('POST', '/api/social/posts', payload);
          req.then(function () {
            done();
            toast('Saved. Approve it when it looks right.', true);
            load();
          }).catch(function (e) { fail(e.message); });
        }, 'Save');
      }

      load();
      return container;
    }

    return { viewSocial: viewSocial };
  };
})();
