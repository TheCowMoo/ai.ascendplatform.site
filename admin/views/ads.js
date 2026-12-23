/* AscendPlatform console view: Home > Ads (#/app/ads). */
// What the client's Facebook and Instagram, Google and LinkedIn ads did over a period,
// on one scale. Read only, for anyone in the workspace.
(function () {
  'use strict';
  window.AscendViews = window.AscendViews || {};

  window.AscendViews.ads = function (shell) {
    var api = shell.api, el = shell.el, state = shell.state, canAdmin = shell.canAdmin,
      isOwner = shell.isOwner, askAgencyButton = shell.askAgencyButton;

    function count(value) { return Number(value || 0).toLocaleString(); }
    function money(value) {
      return value == null ? '\u2013' : Number(value).toLocaleString(undefined, {
        minimumFractionDigits: 2, maximumFractionDigits: 2 });
    }

    function viewAds() {
      var admin = canAdmin(state.user);
      var container = el('div', 'container');
      var head = el('div', 'page-head');
      var title = el('div');
      title.appendChild(el('h2', null, 'Ads'));
      title.appendChild(el('p', 'muted', 'What your paid ads cost and what they brought ' +
        'in, across every network in one view.'));
      head.appendChild(title);
      var picker = el('select');
      picker.setAttribute('aria-label', 'Period');
      head.appendChild(picker);
      container.appendChild(head);
      var body = el('div');
      container.appendChild(body);
      picker.onchange = function () { load(Number(picker.value)); };

      function tile(label, value) {
        var card = el('div', 'panel-card stat-card');
        card.appendChild(el('div', 'stat-value', value));
        card.appendChild(el('div', 'stat-label', label));
        return card;
      }

      function paint(d) {
        body.innerHTML = '';
        if (!picker.options.length) {
          d.periods.forEach(function (days) {
            var opt = el('option', null, 'Last ' + days + ' days');
            opt.value = days;
            picker.appendChild(opt);
          });
        }
        picker.hidden = !d.connected;
        if (d.error) body.appendChild(el('div', 'panel-card form-error', d.error));
        if (!d.connected) {
          var box = el('div', 'panel-card social-note');
          box.appendChild(el('strong', null, 'Ad results are not set up yet'));
          box.appendChild(el('p', 'muted', 'Once your ad accounts are connected, you see ' +
            'here what you spent and how many leads it brought in.'));
          if (admin && !isOwner(state.user)) {
            box.appendChild(askAgencyButton('ads', 'Ask an Ascend specialist to set ' +
              'this up', 'Show my ad results', 'Please connect my ad accounts so I can ' +
              'see my ad results in Ascend.', 'btn btn-ghost'));
          }
          body.appendChild(box);
          return;
        }
        var r = d.results;
        if (!r) return;
        picker.value = r.days;
        if (!r.networks.length) {
          body.appendChild(el('div', 'empty-state', 'No ads ran in the last ' + r.days +
            ' days.'));
        } else {
          var grid = el('div', 'stats-grid');
          grid.appendChild(tile('Spent', money(r.total.spend)));
          grid.appendChild(tile('Leads', count(r.total.leads)));
          grid.appendChild(tile('Cost per lead', money(r.total.cost_per_lead)));
          grid.appendChild(tile('Clicks', count(r.total.clicks)));
          grid.appendChild(tile('Times shown', count(r.total.shown)));
          body.appendChild(grid);

          var wrap = el('div', 'panel-card table-scroll');
          var table = el('table', 'table');
          var thead = el('thead');
          var hr = el('tr');
          ['Network', 'Spent', 'Times shown', 'Clicks', 'Cost per click', 'Leads',
            'Cost per lead'].forEach(function (label, i) {
            var th = el('th', i ? 'num' : null, label);
            th.scope = 'col';
            hr.appendChild(th);
          });
          thead.appendChild(hr);
          table.appendChild(thead);
          var tbody = el('tbody');
          r.networks.forEach(function (n) {
            var tr = el('tr');
            var name = el('th', null, n.label);
            name.scope = 'row';
            tr.appendChild(name);
            [money(n.spend), count(n.shown), count(n.clicks), money(n.cost_per_click),
              count(n.leads), money(n.cost_per_lead)].forEach(function (value) {
              tr.appendChild(el('td', 'num', value));
            });
            tbody.appendChild(tr);
          });
          table.appendChild(tbody);
          wrap.appendChild(table);
          body.appendChild(wrap);
          body.appendChild(el('p', 'fine-print', r.start + ' to ' + r.end + '. Money is ' +
            'in the currency of each ad account. A lead is what the ad network counts ' +
            'as a conversion.'));
        }
        (r.notes || []).forEach(function (note) {
          body.appendChild(el('p', 'fine-print', 'Agency note: ' + note));
        });
      }

      function load(days) {
        body.innerHTML = '<div class="empty-state">Loading…</div>';
        api('GET', '/api/ads?days=' + days).then(paint).catch(function (e) {
          body.innerHTML = '';
          body.appendChild(el('div', 'panel-card form-error', e.message));
        });
      }

      picker.hidden = true;
      load(28);
      return container;
    }

    return { viewAds: viewAds };
  };
})();
