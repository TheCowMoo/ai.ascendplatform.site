/* CMBGrowthAI — admin single-page app (no build step). */
(function () {
  'use strict';

  var state = { user: null };

  // Cleanup hooks for views that poll (cleared on every route change).
  var cleanups = [];
  function onCleanup(fn) { cleanups.push(fn); }
  function runCleanups() {
    cleanups.forEach(function (fn) { try { fn(); } catch (e) {} });
    cleanups = [];
  }

  // Overridden from /api/health at boot, so BRAND_NAME in the Settings tab is the
  // single source of truth and a rename needs no code change.
  var BRAND = 'AscendPlatform';

  // Two areas, not one long list. `app` is a client's workspace; `platform` is the
  // operator's console. Mixing them is how a client ended up with "Servers" in their
  // sidebar, so the area now decides the nav *and* the router gates on it.
  var AREAS = {
    app: {
      label: 'Workspace',
      home: '#/app/studio',
      nav: [
        // Seven rows instead of twenty. Items that belong together live under one
        // heading; every child keeps its old hash, so deep links, dashboard tiles, the
        // tour and the Studio links all land where they did.
        { id: 'studio', label: 'Studio', icon: 'studio', hash: '#/app/studio' },
        { id: 'overview', label: 'Home', icon: 'dashboard', children: [
          { id: 'dashboard', label: 'Dashboard', hash: '#/app/dashboard' },
          { id: 'analytics', label: 'Analytics', hash: '#/app/analytics' },
          { id: 'google', label: 'Google listing', hash: '#/app/google' },
          { id: 'seo', label: 'Google search', hash: '#/app/seo' },
          { id: 'ads', label: 'Ads', hash: '#/app/ads' },
          { id: 'usage', label: 'Usage', hash: '#/app/usage' },
          { id: 'jobs', label: 'Jobs', hash: '#/app/jobs', ownerOnly: true }
        ] },
        // One Website destination. Domain setup (#/app/domains/<id>) is a screen opened
        // from a site's "Domain setup" button; #/app/domains on its own still works for
        // the operator and sends a client to Website (see render()).
        { id: 'sites', label: 'Website', icon: 'globe', hash: '#/app/sites' },
        { id: 'content', label: 'Content', icon: 'library', children: [
          { id: 'blogs', label: 'Blog posts', hash: '#/app/blogs' },
          { id: 'funnels', label: 'Landing pages', hash: '#/app/funnels' },
          { id: 'emails', label: 'Emails', hash: '#/app/emails' },
          { id: 'social', label: 'Social posts', hash: '#/app/social' },
          { id: 'library', label: 'All content', hash: '#/app/library' },
          { id: 'media', label: 'Media', hash: '#/app/media' }
        ] },
        { id: 'customers', label: 'Leads', icon: 'user', children: [
          { id: 'contacts', label: 'Contacts', hash: '#/app/contacts' },
          // Forms list/responses are client_admin-scoped; do not show members a page
          // whose first API call would be a 403.
          { id: 'forms', label: 'Forms', hash: '#/app/forms', adminOnly: true },
          { id: 'conversations', label: 'Conversations', hash: '#/app/conversations' },
          { id: 'messages', label: 'Messages', hash: '#/app/messages' },
          { id: 'reviews', label: 'Reviews', hash: '#/app/reviews' },
          { id: 'bots', label: 'Chatbots', hash: '#/app/bots' }
        ] },
        // Keep the route for anyone who bookmarked it, but do not put a graph editor in
        // front of a client who has not asked for automations.
        { id: 'automations', label: 'Automations', icon: 'cog',
          hash: '#/app/automations', clientHidden: true },
        { id: 'account', label: 'Account', icon: 'sliders', children: [
          { id: 'profile', label: 'Business details', hash: '#/app/profile' },
          { id: 'team', label: 'Team', hash: '#/app/team', adminOnly: true },
          { id: 'settings', label: 'Settings', clientLabel: 'Settings',
            hash: '#/app/settings', adminOnly: true }
        ] }
      ],
      // What a client sees: five places named the way a business owner thinks. Every
      // old page still exists; it is reached from the tabs at the top of its place, and
      // `covers` lists the routes that light the place up in the sidebar.
      clientNav: [
        { id: 'home', label: 'Home', icon: 'dashboard', hash: '#/app/dashboard',
          covers: ['dashboard', 'analytics', 'seo', 'ads', ''],
          tabs: [
            { label: 'Overview', hash: '#/app/dashboard', covers: ['dashboard', ''] },
            { label: 'Website visitors', hash: '#/app/analytics', covers: ['analytics'] },
            { label: 'Google search', hash: '#/app/seo', covers: ['seo'] },
            { label: 'Ads', hash: '#/app/ads', covers: ['ads'] }
          ] },
        { id: 'create', label: 'Create', icon: 'studio', hash: '#/app/studio',
          covers: ['studio', 'library', 'blogs', 'funnels', 'emails', 'social', 'media'],
          tabs: [
            { label: 'Create', hash: '#/app/studio', covers: ['studio'] },
            { label: 'My content', hash: '#/app/library',
              covers: ['library', 'blogs', 'funnels', 'emails'] },
            { label: 'Social posts', hash: '#/app/social', covers: ['social'] },
            { label: 'Images', hash: '#/app/media', covers: ['media'] }
          ] },
        { id: 'website', label: 'My website', icon: 'globe', hash: '#/app/sites',
          covers: ['sites', 'domains', 'bots', 'bot', 'google'],
          tabs: [
            { label: 'Pages and address', hash: '#/app/sites', covers: ['sites', 'domains'] },
            { label: 'Google listing', hash: '#/app/google', covers: ['google'] },
            { label: 'Chatbot', hash: '#/app/bots', covers: ['bots', 'bot'] }
          ] },
        { id: 'customers', label: 'My customers', icon: 'user', hash: '#/app/contacts',
          covers: ['contacts', 'forms', 'conversations', 'messages', 'reviews'],
          tabs: [
            { label: 'People', hash: '#/app/contacts', covers: ['contacts'] },
            { label: 'Forms', hash: '#/app/forms', covers: ['forms'], adminOnly: true },
            { label: 'Chatbot conversations', hash: '#/app/conversations',
              covers: ['conversations'] },
            { label: 'Messages', hash: '#/app/messages', covers: ['messages'] },
            { label: 'Reviews', hash: '#/app/reviews', covers: ['reviews'] }
          ] },
        { id: 'settings', label: 'Settings', icon: 'sliders', hash: '#/app/profile',
          covers: ['profile', 'team', 'usage', 'settings', 'setup'],
          tabs: [
            { label: 'Business details', hash: '#/app/profile', covers: ['profile', 'setup'] },
            { label: 'Team', hash: '#/app/team', covers: ['team'], adminOnly: true },
            { label: 'Credits', hash: '#/app/usage', covers: ['usage'] },
            { label: 'Email and more', hash: '#/app/settings', covers: ['settings'],
              adminOnly: true }
          ] }
      ]
    },
    platform: {
      label: 'Platform',
      home: '#/platform/clients',
      nav: [
        { id: 'clients', label: 'Clients', icon: 'store', hash: '#/platform/clients' },
        { id: 'people', label: 'People', icon: 'user', hash: '#/platform/people' },
        { id: 'bugs', label: 'Bug tracker', icon: 'alert', hash: '#/platform/bugs' },
        { id: 'domains', label: 'Domains', icon: 'globe', hash: '#/platform/domains' },
        { id: 'usage', label: 'Usage', icon: 'credits', hash: '#/platform/usage' },
        { id: 'email', label: 'Email & invites', icon: 'mail', hash: '#/platform/email' },
        { id: 'sources', label: 'Data sources', icon: 'dashboard', hash: '#/platform/sources' },
        { id: 'servers', label: 'Servers', icon: 'server', hash: '#/platform/servers' },
        { id: 'agents', label: 'Agents', icon: 'cpu', hash: '#/platform/agents' },
        { id: 'settings', label: 'Platform settings', icon: 'sliders', hash: '#/platform/settings' }
      ]
    }
  };

  // Flattened leaves from one nav: a child is a first-class tab even though it is drawn
  // under a heading, so isSoonTab / viewSoon keep finding it.
  function flattenNav(nav) {
    var leaves = [];
    (nav || []).forEach(function (item) {
      if (item.children && item.children.length) {
        item.children.forEach(function (child) { leaves.push(child); });
      } else if (item.hash) {
        leaves.push(item);
      }
    });
    return leaves;
  }

  function groupFor(nav, tab) {
    for (var i = 0; i < (nav || []).length; i += 1) {
      var item = nav[i];
      if (!item.children) continue;
      for (var j = 0; j < item.children.length; j += 1) {
        if (item.children[j].id === tab) return item;
      }
    }
    return null;
  }

  // The client place a route belongs to, or null (the operator, or an unknown route).
  function clientPlaceFor(tab) {
    if (!state.user || isOwner(state.user)) return null;
    var places = AREAS.app.clientNav || [];
    for (var i = 0; i < places.length; i += 1) {
      if (places[i].covers.indexOf(tab) !== -1) return places[i];
    }
    return null;
  }

  function clientTabs(place) {
    return (place.tabs || []).filter(function (entry) {
      return !(entry.adminOnly && !canAdmin(state.user));
    });
  }

  // The tabs along the top of a client place. Only on a place's own pages: a form being
  // edited or one chatbot's settings keep their own back button instead.
  function clientSectionTabs(tab, rest) {
    var place = clientPlaceFor(tab);
    if (!place || (rest && rest.length && tab !== 'studio')) return null;
    var entries = clientTabs(place);
    if (entries.length < 2) return null;
    var wrap = el('div', 'container section-tabs-wrap');
    var nav = el('nav', 'section-tabs');
    nav.setAttribute('aria-label', place.label);
    entries.forEach(function (entry) {
      var current = entry.covers.indexOf(tab) !== -1;
      var link = el('a', 'section-tab' + (current ? ' active' : ''), entry.label);
      link.href = entry.hash;
      if (current) link.setAttribute('aria-current', 'page');
      nav.appendChild(link);
    });
    wrap.appendChild(nav);
    // On a phone the strip scrolls sideways: bring the current tab into view (it was
    // cut off at the edge on Settings) and fade the edge while more tabs are hidden.
    function markMore() {
      nav.classList.toggle('has-more',
        nav.scrollLeft + nav.clientWidth < nav.scrollWidth - 4);
    }
    nav.addEventListener('scroll', markMore, { passive: true });
    requestAnimationFrame(function () {
      var active = nav.querySelector('.section-tab.active');
      if (active && nav.scrollWidth > nav.clientWidth) {
        nav.scrollLeft = Math.max(0, active.offsetLeft - nav.offsetLeft - 24);
      }
      markMore();
    });
    return wrap;
  }

  // Phones show a table as one card per row (admin.css, table.table.stack). Every cell
  // carries its column name as data-label so the card can say what each value is; the
  // first named column is the card's title and unnamed ones (the row's buttons) span the
  // card. Done once here for every table, including rows a view re-renders later.
  var stackQueued = false;
  function stackTables() {
    stackQueued = false;
    var tables = document.querySelectorAll('table.table');
    Array.prototype.forEach.call(tables, function (table) {
      if (table.classList.contains('no-stack')) return;
      var heads = table.querySelectorAll('thead th');
      if (!heads.length) return;
      var labels = Array.prototype.map.call(heads, function (th) {
        return (th.textContent || '').trim();
      });
      table.classList.add('stack');
      Array.prototype.forEach.call(table.querySelectorAll('tbody tr'), function (tr) {
        var cells = tr.cells;
        if (!cells.length || cells[0].hasAttribute('data-label')) return;
        var column = 0;
        var titled = false;
        Array.prototype.forEach.call(cells, function (td) {
          var span = td.colSpan || 1;
          var label = span > 1 ? '' : (labels[column] || '');
          td.setAttribute('data-label', label);
          if (!label) td.classList.add('stack-wide');
          else if (!titled && !td.classList.contains('check')) {
            td.classList.add('stack-title');
            titled = true;
          }
          column += span;
        });
      });
    });
  }
  // typeof guards: the nav test harness evaluates this file without a browser.
  if (typeof MutationObserver !== 'undefined' && typeof document !== 'undefined') {
    new MutationObserver(function () {
      if (stackQueued) return;
      stackQueued = true;
      requestAnimationFrame(stackTables);
    }).observe(document.documentElement, { childList: true, subtree: true });
  }

  function visibleChildren(item) {
    return (item.children || []).filter(function (child) {
      if (child.adminOnly && !canAdmin(state.user)) return false;
      if (child.ownerOnly && !isOwner(state.user)) return false;
      if (child.clientHidden && !isOwner(state.user)) return false;
      return true;
    });
  }

  // Which groups are open is per user and per browser: someone who works in Emails
  // should not have to open Sites on every visit.
  function navOpenKey() {
    return 'nav:open:' + ((state.user && state.user.id) || 0);
  }

  function readOpenGroups() {
    try {
      var ids = JSON.parse(localStorage.getItem(navOpenKey()) || '[]');
      return Object.prototype.toString.call(ids) === '[object Array]' ? ids : [];
    } catch (e) { return []; }
  }

  function writeOpenGroup(id, open) {
    var ids = readOpenGroups();
    var index = ids.indexOf(id);
    if (open && index === -1) ids.push(id);
    if (!open && index !== -1) ids.splice(index, 1);
    try { localStorage.setItem(navOpenKey(), JSON.stringify(ids)); }
    catch (e) { /* private mode: it still opens for this visit */ }
  }

  // Flat view of both areas, so the "coming soon" helper keeps working.
  var NAV = flattenNav(AREAS.app.nav).concat(flattenNav(AREAS.platform.nav));

  // Platform operator, or a client's own admin - the two levels that may manage
  // people and settings. Everything else is a member.
  function canAdmin(user) {
    if (!user) return false;
    return isOwner(user) || user.role === 'client_admin';
  }

  function api(method, url, body) {
    var opts = { method: method, credentials: 'same-origin', headers: {} };
    if (body !== undefined) {
      opts.headers['Content-Type'] = 'application/json';
      opts.body = JSON.stringify(body);
    }
    return fetch(url, opts).then(function (res) {
      return res.json().catch(function () { return {}; }).then(function (data) {
        // A session that expired mid-page: send the user back to sign in. Without this the
        // console keeps painting an empty shell over a series of 401 toasts.
        if (res.status === 401 && url.indexOf('/api/auth/') !== 0) {
          sessionExpired();
        }
        if (!res.ok) {
          var e = new Error(data.error || ('HTTP ' + res.status));
          e.status = res.status;
          // Keep the body: a 502 from an invitation still carries the invite and its
          // link, so the console can recover instead of leaving the operator stuck.
          e.data = data;
          throw e;
        }
        return data;
      });
    });
  }

  // Icon reference from the sprite in index.html. `currentColor` means an icon
  // inherits the text colour, so the active nav item tints its own glyph.
  function icon(name, extra) {
    return '<svg class="icon' + (extra ? ' ' + extra : '') + '" aria-hidden="true"><use href="#i-' +
      name + '"/></svg>';
  }

  function esc(s) {
    return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c];
    });
  }

  // A relative form link is still useful in the console (it opens on whichever origin
  // served the page), but a link someone copies should be absolute.
  function absoluteLink(link) {
    return String(link || '').charAt(0) === '/' ? location.origin + link : String(link || '');
  }

  // Credits are stored in milli-credits; the console shows credits with three decimals.
  function fmtCredits(value) {
    if (value === null || value === undefined) return '-';
    var number = Number(value);
    if (!isFinite(number)) return String(value);
    return number.toLocaleString(undefined, { maximumFractionDigits: 3 });
  }

  function el(tag, cls, text) {
    var n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text != null) n.textContent = text;
    return n;
  }

  // Screen readers need every field tied to its label. Many screens draw a <label> and
  // then a sibling input without `for`, so the text is visible but not announced. This
  // links them after each render: the nearest preceding unlinked label wins, and a field
  // with no label at all falls back to its placeholder as its accessible name.
  var labelSeq = 0;
  function linkLabels(root) {
    var fields = (root || document).querySelectorAll(
      'input:not([type=hidden]):not([type=checkbox]):not([type=radio]), select, textarea');
    Array.prototype.forEach.call(fields, function (field) {
      if (field.closest('label') || field.getAttribute('aria-label') ||
          field.getAttribute('aria-labelledby')) return;
      if (field.id && document.querySelector('label[for="' + field.id + '"]')) return;
      var label = null;
      var node = field;
      for (var depth = 0; depth < 2 && node && !label; depth += 1) {
        var prev = node.previousElementSibling;
        for (var hops = 0; prev && hops < 3; hops += 1) {
          if (prev.tagName === 'LABEL' && !prev.htmlFor &&
              !prev.querySelector('input, select, textarea')) { label = prev; break; }
          if (prev.matches && prev.matches('input, select, textarea')) break;
          prev = prev.previousElementSibling;
        }
        node = node.parentElement;
      }
      if (label) {
        if (!field.id) { labelSeq += 1; field.id = 'fld-' + labelSeq; }
        label.htmlFor = field.id;
      } else if (field.placeholder) {
        field.setAttribute('aria-label', field.placeholder);
      }
    });
  }
  var labelPass = 0;
  new MutationObserver(function () {
    if (labelPass) return;
    labelPass = setTimeout(function () { labelPass = 0; linkLabels(document); }, 60);
  }).observe(document.documentElement, { childList: true, subtree: true });

  // Which build is this? Fetched once per page load and shown in the sidebar and Settings,
  // so "I deployed but nothing changed" is answerable without guessing.
  var versionPromise = null;
  function buildInfo() {
    if (!versionPromise) {
      versionPromise = api('GET', '/api/version').catch(function () { return {}; });
    }
    return versionPromise;
  }

  function toast(msg, ok) {
    var t = el('div', 'toast ' + (ok ? 'toast-success' : 'toast-error'), msg);
    t.setAttribute('role', 'status');
    t.setAttribute('aria-live', 'polite');
    document.body.appendChild(t);
    setTimeout(function () { t.remove(); }, ok ? 3000 : 6000);
  }

  // Escape closes the topmost modal. All ten of them are a .modal-backdrop with a Close
  // button, so one listener serves every call site without rewriting any of them.
  document.addEventListener('keydown', function (ev) {
    if (ev.key !== 'Escape') return;
    var open = document.querySelectorAll('.modal-backdrop');
    if (!open.length) return;
    ev.preventDefault();
    open[open.length - 1].remove();
  });

  // Called when the API says the session is gone. Guarded, because several requests can
  // fail at once and only one redirect is wanted.
  var expiring = false;
  function sessionExpired() {
    if (expiring) return;
    expiring = true;
    state.user = null;
    toast('Signed out - please sign in again.', false);
    if (location.hash !== '#/login') location.hash = '#/login';
    setTimeout(function () { expiring = false; }, 1500);
  }

  // ---------- Guided builds: plain questions, then a safe draft ----------
  // The card is shared by the Studio, the floating sheet and the Create button. The
  // server owns the questions and validation; this code only paints them.
  var BUILD_KINDS = [
    { value: 'website', label: 'Website', blurb: 'A simple one-page site with your services and contact details.' },
    { value: 'blog', label: 'Blog post', blurb: 'An article for your audience, ready to review and publish.' },
    { value: 'form', label: 'Sign-up form', blurb: 'Collect names and emails, and get a link to share.' },
    { value: 'newsletter', label: 'Newsletter', blurb: 'An email template, with an optional sign-up form.' }
  ];

  function buildCloseHost(host) {
    var backdrop = host.closest ? host.closest('.modal-backdrop') : null;
    if (backdrop && backdrop.parentNode) backdrop.parentNode.removeChild(backdrop);
  }

  function buildGo(hash, host) {
    buildCloseHost(host);
    location.hash = hash;
  }

  function openBuildPicker() {
    var backdrop = el('div', 'modal-backdrop');
    var panel = el('div', 'modal');
    var opened = false;
    backdrop.appendChild(panel);
    document.body.appendChild(backdrop);

    function showKinds() {
      panel.innerHTML = '';
      var close = el('button', 'btn btn-ghost btn-sm', '\u00d7');
      close.type = 'button';
      close.setAttribute('aria-label', 'Close');
      close.onclick = function () { backdrop.remove(); };
      panel.appendChild(close);
      var head = el('div', 'build-head');
      head.innerHTML = '<div class="build-kicker">Build with me</div>' +
        '<h3>What would you like to make?</h3>' +
        '<p class="muted">A few easy questions. You can skip what you are not sure about.</p>';
      panel.appendChild(head);
      var grid = el('div', 'build-kinds');
      BUILD_KINDS.forEach(function (kind) {
        var button = el('button', 'build-kind');
        button.type = 'button';
        button.innerHTML = '<strong>' + esc(kind.label) + '</strong>' +
          '<span>' + esc(kind.blurb) + '</span>';
        button.onclick = function () {
          opened = true;
          button.disabled = true;
          api('POST', '/api/builds', { kind: kind.value }).then(function (d) {
            panel.innerHTML = '';
            var x = el('button', 'btn btn-ghost btn-sm', '\u00d7');
            x.type = 'button';
            x.setAttribute('aria-label', 'Close');
            x.onclick = function () { backdrop.remove(); };
            panel.appendChild(x);
            showBuildCard(panel, d.build.id);
          }).catch(function (e) {
            button.disabled = false;
            toast(e.message, false);
          });
        };
        grid.appendChild(button);
      });
      panel.appendChild(grid);
    }

    api('GET', '/api/builds').then(function (d) {
      if (opened) return;
      var rows = (d.builds || []).filter(function (row) {
        return row.status !== 'cancelled';
      }).slice(0, 5);
      if (!rows.length) return;
      var resume = el('div', 'build-resume');
      resume.appendChild(el('div', 'build-kicker', 'Continue where you left off'));
      rows.forEach(function (row) {
        var button = el('button', 'build-resume-row');
        button.type = 'button';
        button.innerHTML = '<span><strong>' + esc(row.title || 'Untitled build') +
          '</strong><small>' + esc(row.status) + ' \u00b7 ' + (row.step + 1) + ' of ' +
          row.total_steps + '</small></span><span>Continue \u203a</span>';
        button.onclick = function () {
          opened = true;
          panel.innerHTML = '';
          var x = el('button', 'btn btn-ghost btn-sm', '\u00d7');
          x.type = 'button';
          x.setAttribute('aria-label', 'Close');
          x.onclick = function () { backdrop.remove(); };
          panel.appendChild(x);
          showBuildCard(panel, row.id);
        };
        resume.appendChild(button);
      });
      panel.appendChild(resume);
    }).catch(function () { /* the picker still works without the resume list */ });

    showKinds();
  }

  function showBuildCard(host, buildId) {
    var card = el('div', 'panel-card build-card');
    host.appendChild(card);
    var watching = false;

    function load(step) {
      var url = '/api/builds/' + buildId + (step == null ? '' : '?step=' + step);
      api('GET', url).then(function (d) {
        paint(d.build);
      }).catch(function (e) { toast(e.message, false); });
    }

    function paint(build) {
      card.innerHTML = '';
      var head = el('div', 'build-head');
      var progress = build.total_steps
        ? '<div class="build-progress"><span style="width:' +
          Math.round(100 * (build.progress.step / build.progress.total)) + '%"></span></div>'
        : '';
      head.innerHTML = '<div class="build-kicker">Build with me \u00b7 ' +
        esc(build.label || '') + '</div><h3>' + esc(build.title || 'Your build') +
        '</h3><p class="muted">' + esc(build.step_label || '') + '</p>' + progress;
      card.appendChild(head);
      if (build.status === 'asking') paintStep(build);
      else if (build.status === 'ready') paintReview(build);
      else if (build.status === 'building') paintBuilding(build);
      else if (build.status === 'done') paintResult(build);
      else paintBuildError(build);
    }

    function submitStep(build, button) {
      var answers = {};
      (build.questions || []).forEach(function (question) {
        var field = card.querySelector('[data-build-q="' + question.id + '"]');
        if (field && field._buildValue) answers[question.id] = field._buildValue();
      });
      button.disabled = true;
      api('POST', '/api/builds/' + buildId + '/answers',
          { step: build.step, answers: answers }).then(function (d) {
        paint(d.build);
      }).catch(function (e) {
        button.disabled = false;
        toast(e.message, false);
      });
    }

    function startBuild(build, button) {
      button.disabled = true;
      api('POST', '/api/builds/' + buildId + '/build').then(function () {
        load();
      }).catch(function (e) {
        button.disabled = false;
        toast(e.message, false);
      });
    }

    function paintStep(build) {
      var body = el('div', 'build-questions');
      (build.questions || []).forEach(function (question) {
        body.appendChild(buildQuestion(question));
      });
      card.appendChild(body);
      var actions = el('div', 'build-actions');
      if (build.step > 0) {
        var back = el('button', 'btn btn-ghost', 'Back');
        back.type = 'button';
        back.onclick = function () { load(build.step - 1); };
        actions.appendChild(back);
      }
      var next = el('button', 'btn btn-primary', 'Next');
      next.type = 'button';
      next.onclick = function () { submitStep(build, next); };
      actions.appendChild(next);
      card.appendChild(actions);
      card.appendChild(el('p', 'fine-print',
        'Leave anything you are not sure about blank - we will use a sensible default.'));
    }

    function paintReview(build) {
      var summary = build.summary || {};
      var box = el('div', 'build-review');
      function block(title, rows, cls) {
        if (!rows || !rows.length) return;
        var section = el('div', 'build-review-block' + (cls ? ' ' + cls : ''));
        section.appendChild(el('strong', null, title));
        var list = el('ul');
        rows.forEach(function (row) { list.appendChild(el('li', null, row)); });
        section.appendChild(list);
        box.appendChild(section);
      }
      block('I will build', summary.will_build);
      block('I will assume', summary.assumptions);
      block('Still useful later', summary.missing, 'build-missing');
      if (summary.publish_note) box.appendChild(el('p', 'fine-print', summary.publish_note));
      card.appendChild(box);
      var actions = el('div', 'build-actions');
      var change = el('button', 'btn btn-ghost', 'Change an answer');
      change.type = 'button';
      change.onclick = function () { load(0); };
      actions.appendChild(change);
      var buildBtn = el('button', 'btn btn-primary', 'Build it');
      buildBtn.type = 'button';
      buildBtn.onclick = function () { startBuild(build, buildBtn); };
      actions.appendChild(buildBtn);
      card.appendChild(actions);
    }

    function paintBuilding(build) {
      var status = el('span', 'activity running');
      card.appendChild(status);
      if (!watching && build.job_id) {
        watching = true;
        watchJob(build.job_id, status, function () { load(); });
      } else if (!build.job_id) {
        card.appendChild(el('p', 'muted', 'The build is queued.'));
      }
    }

    function paintResult(build) {
      var result = build.result || {};
      var box = el('div', 'build-result');
      box.appendChild(el('p', 'muted',
        'Saved. Nothing is public until you publish or send.'));
      (result.notes || []).forEach(function (note) {
        box.appendChild(el('p', 'fine-print', note));
      });
      card.appendChild(box);
      var actions = el('div', 'build-actions');
      if (result.deliverable_id) {
        var open = el('button', 'btn btn-primary', 'Change with AI');
        open.type = 'button';
        open.onclick = function () {
          buildCloseHost(card);
          openInStudio('deliverable', result.deliverable_id);
        };
        actions.appendChild(open);
        if (result.site_id) {
          var manyPages = (result.page_ids || []).length > 1;
          var publish = el('button', 'btn', manyPages ? 'Publish site' : 'Publish');
          publish.type = 'button';
          publish.onclick = function () {
            if (manyPages) publishBuildSite(build, result, publish);
            else publishBuildResult(build, result, publish);
          };
          actions.appendChild(publish);
        }
      }
      (result.pages || []).forEach(function (page) {
        if (!page.deliverable_id) return;
        var pageOpen = el('button', 'btn btn-ghost', 'Open ' + (page.title || 'page'));
        pageOpen.type = 'button';
        pageOpen.onclick = function () {
          buildCloseHost(card);
          openInStudio('deliverable', page.deliverable_id);
        };
        actions.appendChild(pageOpen);
      });
      if ((result.pages || []).some(function (page) { return page.page === 'blog'; })) {
        var refreshBlog = el('button', 'btn btn-ghost', 'Refresh blog page');
        refreshBlog.type = 'button';
        refreshBlog.onclick = function () {
          refreshBlog.disabled = true;
          api('POST', '/api/builds/' + build.id + "/refresh-blog").then(function (res) {
            toast('Blog page refreshed' + (res.url ? ' - ' + res.url : ''), true);
            refreshBlog.disabled = false;
          }).catch(function (e) {
            refreshBlog.disabled = false;
            toast(e.message, false);
          });
        };
        actions.appendChild(refreshBlog);
      }
      (result.form_links || []).forEach(function (link) {
        var url = link.public_url || link.url;
        actions.appendChild(buildLinkButton('Open ' + link.label, url));
        actions.appendChild(buildCopyButton(url));
      });
      if (result.form_url) {
        actions.appendChild(buildLinkButton('Open the form', result.form_url));
        actions.appendChild(buildCopyButton(result.form_url));
      }
      if (result.template_id) {
        var templates = el('button', 'btn btn-ghost', 'Open emails');
        templates.type = 'button';
        templates.onclick = function () { buildGo('#/app/emails', card); };
        actions.appendChild(templates);
      }
      if (result.automation_id) {
        var automation = el('button', 'btn btn-ghost', 'Review automation');
        automation.type = 'button';
        automation.onclick = function () { buildGo('#/app/automations', card); };
        actions.appendChild(automation);
      }
      card.appendChild(actions);
      var again = el('button', 'btn btn-ghost btn-sm', 'Create something else');
      again.type = 'button';
      again.onclick = function () {
        buildCloseHost(card);
        openBuildPicker();
      };
      card.appendChild(again);
    }

    function paintBuildError(build) {
      card.appendChild(el('p', 'form-error', build.error || 'The build could not finish.'));
      var actions = el('div', 'build-actions');
      var change = el('button', 'btn btn-ghost', 'Change an answer');
      change.type = 'button';
      change.onclick = function () { load(0); };
      actions.appendChild(change);
      var retry = el('button', 'btn btn-primary', 'Try again');
      retry.type = 'button';
      retry.onclick = function () { startBuild(build, retry); };
      actions.appendChild(retry);
      card.appendChild(actions);
    }

    load();
    return card;
  }

  function buildQuestion(question) {
    var box = el('div', 'build-question');
    box.setAttribute('data-build-q', question.id);
    var label = el('label', 'build-label');
    label.appendChild(el('span', null, question.label));
    if (question.required) label.appendChild(el('em', 'build-required', 'required'));
    box.appendChild(label);
    if (question.help) box.appendChild(el('p', 'build-help', question.help));

    var type = question.type || 'text';
    var value = question.value;
    if (type === 'choice' || type === 'yes_no') {
      var group = el('div', 'build-choices');
      var options = type === 'yes_no'
        ? [{ value: 'yes', label: 'Yes' }, { value: 'no', label: 'No' }]
        : (question.options || []);
      options.forEach(function (option) {
        var choice = el('label', 'build-choice');
        var radio = el('input');
        radio.type = 'radio';
        radio.name = 'b-' + question.id;
        radio.value = option.value;
        if (String(value == null ? '' : value) === String(option.value)) radio.checked = true;
        choice.appendChild(radio);
        choice.appendChild(el('span', null, option.label || option.value));
        group.appendChild(choice);
      });
      box.appendChild(group);
      box._buildValue = function () {
        var checked = group.querySelector('input:checked');
        return checked ? checked.value : '';
      };
    } else if (type === 'multi') {
      var multi = el('div', 'build-choices');
      var selected = Array.isArray(value) ? value : [];
      (question.options || []).forEach(function (option) {
        var choice = el('label', 'build-choice');
        var input = el('input');
        input.type = 'checkbox';
        input.value = option.value;
        if (selected.indexOf(option.value) !== -1) input.checked = true;
        choice.appendChild(input);
        choice.appendChild(el('span', null, option.label || option.value));
        multi.appendChild(choice);
      });
      box.appendChild(multi);
      box._buildValue = function () {
        return Array.prototype.slice.call(multi.querySelectorAll('input:checked'))
          .map(function (input) { return input.value; });
      };
    } else {
      var input = el(type === 'long_text' ? 'textarea' : 'input', 'build-input');
      if (type !== 'long_text') {
        input.type = type === 'color' ? 'color'
          : (type === 'number' ? 'number' : (type === 'email' ? 'email' : 'text'));
      }
      input.value = value == null ? '' : String(value);
      if (question.example) input.placeholder = question.example;
      if (question.example) {
        box.appendChild(el('p', 'build-example', 'e.g. ' + question.example));
      }
      box.appendChild(input);
      box._buildValue = function () { return input.value; };
    }
    return box;
  }

  function buildLinkButton(label, url) {
    var link = el('a', 'btn btn-ghost', label);
    link.href = absoluteLink(url);
    link.target = '_blank';
    link.rel = 'noopener';
    return link;
  }

  function buildCopyButton(url) {
    var button = el('button', 'btn btn-ghost', 'Copy link');
    button.type = 'button';
    button.onclick = function () {
      navigator.clipboard.writeText(absoluteLink(url))
        .then(function () { toast('Link copied', true); })
        .catch(function () { toast('Copy failed', false); });
    };
    return button;
  }

  function publishBuildSite(build, result, button) {
    var domain = result.site_domain || 'the site';
    if (!window.confirm('Publish all pages to ' + domain + '? Existing pages with the ' +
                        'same names will be replaced.')) return;
    button.disabled = true;
    api('POST', '/api/builds/' + build.id + "/publish").then(function (res) {
      toast(res.dry_run
        ? 'Dry-run: the pages are ready, but nothing was written'
        : 'Published to ' + (res.urls || []).join(', '), true);
      button.disabled = false;
    }).catch(function (e) {
      button.disabled = false;
      toast(e.message, false);
    });
  }

  function publishBuildResult(build, result, button) {
    var domain = result.site_domain || 'the site';
    if (!window.confirm('Publish this to ' + domain + '? If a page is already there, ' +
                        'it will be replaced.')) return;
    // One publish call site: the existing helper sends as_home/replace exactly as the
    // publish dialog does, so the two doors cannot drift apart.
    sendPublish({ id: result.deliverable_id }, result.site_id, null, button,
                result.kind === 'website', '');
  }

  function initials(name) {
    var parts = (name || '?').trim().split(/\s+/);
    return ((parts[0] || '?')[0] + (parts[1] ? parts[1][0] : '')).toUpperCase();
  }

  function avatarHTML(bot) {
    if (bot.logo_url) return '<img src="' + esc(bot.logo_url) + '" alt="">';
    return esc(initials(bot.name));
  }

  // True for the platform operator. The API sends is_owner; the role fallback
  // covers 'admin', the pre-tenancy spelling, so an older database still works.
  function isOwner(user) {
    if (!user) return false;
    if (typeof user.is_owner === 'boolean') return user.is_owner;
    return user.role === 'admin' || user.role === 'owner';
  }

  // ---------- Shell: sidebar + topbar ----------
  // The bar under the username is this client month: credits used against the plan
  // credits (or what was added when there is no plan). A balance gauge answers the wrong
  // question - a client runs out of an allowance, not out of a wallet - and the operator
  // gets a quiet hint instead of a blank, because the number is per client.
  var creditCache = { at: 0, data: null };

  // Work just finished, so the number under the user's name is out of date.
  function refreshCredits() {
    creditCache.at = 0;
    var node = document.querySelector('.side-credit');
    if (node) creditMeter(node);
  }

  // The assistant writes light Markdown. Bold, code, bullets and links are built as DOM
  // nodes, so nothing in a message can become markup.
  function richText(node, text) {
    String(text || '').replace(/^(\s*)[-*] /gm, '$1\u2022 ')
      .split(/(\*\*[^*\n]+\*\*|`[^`\n]+`|https?:\/\/[^\s<>"')\]]+)/)
      .forEach(function (part, index) {
        if (!part) return;
        if (index % 2 === 0) { node.appendChild(document.createTextNode(part)); return; }
        if (part.charAt(0) === '*') node.appendChild(el('strong', null, part.slice(2, -2)));
        else if (part.charAt(0) === '`') node.appendChild(el('code', null, part.slice(1, -1)));
        else {
          var tail = (part.match(/[.,;:!?]+$/) || [''])[0];
          var link = el('a', null, tail ? part.slice(0, -tail.length) : part);
          link.href = link.textContent;
          link.target = '_blank';
          link.rel = 'noopener noreferrer';
          node.appendChild(link);
          if (tail) node.appendChild(document.createTextNode(tail));
        }
      });
    return node;
  }

  function creditMeter(node) {
    function paint(d) {
      var balance = d && d.balance;
      var value = node.querySelector('.side-credit-value');
      var track = node.querySelector('.side-credit-track');
      var fill = node.querySelector('.side-credit-fill');

      if ((balance === null || balance === undefined) && d && d.orgs) {
        // The operator on All clients: usage is per client, so say so rather than leave
        // an unexplained gap.
        node.hidden = false;
        node.classList.remove('low');
        value.textContent = 'Usage · pick a client';
        track.classList.add('hidden');
        node.title = 'Credits used this month are per client. Pick one in the workspace ' +
          'switcher, or open Platform → Usage for every client.';
        return;
      }
      if (balance === null || balance === undefined) { node.hidden = true; return; }

      var allowance = Number(d.allowance || 0);
      var spent = Number(d.spent || 0);
      var added = Number(d.added || 0);
      // The month budget: the plan credits, or what was actually put in this month.
      var tank = allowance > 0 ? allowance : added;
      var over = tank > 0 && spent >= tank;
      // With no plan and nothing added there is no limit to run out of, so nothing is
      // wrong - unless enforcement really does refuse work at zero.
      var limited = tank > 0 || d.enforce === 'hard';
      var low = limited && (!!d.low || over || Number(balance) < 0);

      node.hidden = false;
      node.classList.toggle('low', low);
      if (tank > 0) {
        value.textContent = fmtCredits(spent) + ' / ' + fmtCredits(tank) + ' credits used';
        track.classList.remove('hidden');
        // The bar fills as the month is consumed; at 100% the credits are used up.
        fill.style.width = Math.max(0, Math.min(100, (spent / tank) * 100)) + '%';
        track.setAttribute('aria-valuemax', String(tank));
        track.setAttribute('aria-valuenow', String(Math.max(0, spent)));
      } else {
        // No plan and nothing added: the usage number is the whole story.
        value.textContent = fmtCredits(spent) + ' credits used this month';
        track.classList.add('hidden');
        track.removeAttribute('aria-valuemax');
        track.removeAttribute('aria-valuenow');
      }
      node.title = fmtCredits(spent) + ' credits used this month' +
        (tank > 0 ? ' of ' + fmtCredits(tank) +
          (allowance > 0 ? ' on the ' + (d.plan || 'standard') + ' plan' : ' added') : '') +
        ' · ' + fmtCredits(balance) + ' left';
    }
    var now = Date.now();
    if (creditCache.data && now - creditCache.at < 15000) {
      paint(creditCache.data);
      return;
    }
    api('GET', '/api/usage').then(function (d) {
      creditCache = { at: Date.now(), data: d };
      paint(d);
    }).catch(function () {
      node.hidden = true;       // a broken meter must not break the shell
    });
  }

  // A client's sidebar is Studio plus one deliberate disclosure. The old grouped nav is
  // still the operator's fast path; a client should not have to scan six headings before
  // asking for a page.
  var simpleNavCleanup = null;

  function simpleClientNav(tab, navLeaf) {
    if (simpleNavCleanup) {
      simpleNavCleanup();
      simpleNavCleanup = null;
    }
    var nav = el('nav', 'side-nav side-simple');
    var activeGroup = groupFor(AREAS.app.nav, tab);
    var activeLabel = '';
    var activeFound = false;
    AREAS.app.nav.forEach(function (item) {
      var children = item.children ? visibleChildren(item) : [item];
      children.forEach(function (child) {
        if (child.id === tab) {
          activeFound = true;
          activeLabel = child.clientLabel || child.label;
        }
      });
    });

    var studio = AREAS.app.nav.filter(function (item) {
      return item.id === 'studio';
    })[0];
    if (studio) {
      var primary = navLeaf(studio, false);
      primary.classList.add('side-primary');
      primary.setAttribute('data-nav-primary', 'studio');
      nav.appendChild(primary);
    }

    var open = activeFound && !!activeGroup;
    var more = el('button', 'side-more' + (open ? ' open has-active' : ''));
    more.type = 'button';
    more.id = 'side-more-button';
    more.setAttribute('aria-expanded', open ? 'true' : 'false');
    more.setAttribute('aria-controls', 'side-more-panel');
    more.innerHTML = '<span class="side-icon">' + icon('menu') + '</span>' +
      '<span class="side-label">' + (activeLabel ? 'More · ' + esc(activeLabel) : 'More') +
      '</span>' +
      (open ? '<span class="side-dot" aria-hidden="true"></span>' : '') +
      '<span class="side-chevron" aria-hidden="true">›</span>';

    var panel = el('div', 'side-more-panel');
    panel.id = 'side-more-panel';
    panel.hidden = !open;
    AREAS.app.nav.forEach(function (item) {
      if (item.id === 'studio') return;
      if (item.adminOnly && !canAdmin(state.user)) return;
      if (item.ownerOnly && !isOwner(state.user)) return;
      if (item.clientHidden && !isOwner(state.user)) return;
      var children = item.children ? visibleChildren(item) : (item.hash ? [item] : []);
      if (!children.length) return;
      var section = el('div', 'side-more-group');
      section.appendChild(el('div', 'side-more-heading', item.label));
      children.forEach(function (child) {
        var link = navLeaf(child, true);
        link.classList.add('side-more-link');
        link.addEventListener('click', function () { setOpen(false); });
        section.appendChild(link);
      });
      panel.appendChild(section);
    });
    nav.appendChild(more);
    nav.appendChild(panel);

    function onKey(event) {
      if (event.key !== 'Escape') return;
      setOpen(false);
      try { more.focus(); } catch (e) { /* not focusable */ }
    }
    function onOutside(event) {
      if (!nav.contains(event.target)) setOpen(false);
    }
    function detach() {
      document.removeEventListener('keydown', onKey);
      document.removeEventListener('click', onOutside);
      if (simpleNavCleanup === detach) simpleNavCleanup = null;
    }
    function setOpen(next) {
      open = !!next;
      panel.hidden = !open;
      more.classList.toggle('open', open);
      more.classList.toggle('has-active', open);
      more.setAttribute('aria-expanded', open ? 'true' : 'false');
      if (open) {
        if (simpleNavCleanup && simpleNavCleanup !== detach) simpleNavCleanup();
        simpleNavCleanup = detach;
        document.addEventListener('keydown', onKey);
        document.addEventListener('click', onOutside);
      } else {
        detach();
      }
    }
    more.onclick = function () { setOpen(!open); };
    if (open) setOpen(true);
    return nav;
  }

  function sidebar(parts) {
    var area = parts[0] === 'platform' ? 'platform' : 'app';
    var tab = parts[1] || '';
    var aside = el('aside', 'sidebar');
    var brand = el('div', 'side-brand');
    // The wordmark drawn for a dark surface: same mark, light letters. The small dark
    // logo on a white strip read as a sticker on the rail.
    brand.innerHTML = '<a class="side-brand-link" href="' +
      (isOwner(state.user) && area === 'platform' ? AREAS.platform.home : '#/app/dashboard') +
      '"><img class="logo-img" src="/admin/logo-light.png" alt="' + esc(BRAND) + '" /></a>';
    aside.appendChild(brand);
    aside.appendChild(workspaceSwitcher());

    // Two areas, reachable by clicking. Before this the only way from Platform back to
    // Workspace was editing the URL, which made a whole nav look missing.
    if (isOwner(state.user)) {
      var areas = el('div', 'side-areas');
      ['app', 'platform'].forEach(function (key) {
        var link = el('a', 'side-area' + (key === area ? ' active' : ''), AREAS[key].label);
        link.href = AREAS[key].home;
        areas.appendChild(link);
      });
      aside.appendChild(areas);
    }

    var openGroups = readOpenGroups();
    var activeGroup = groupFor(AREAS[area].nav, tab);
    // Clients used to get Studio plus one "More" disclosure, which hid every section
    // one click deeper. They now get the grouped nav (six short rows, the active group
    // open); simpleClientNav stays available but is no longer the default.
    var simpleClient = false;
    // The domain setup screen belongs to Website, so Website stays highlighted there.
    if (area === 'app' && tab === 'domains') tab = 'sites';

    function navLeaf(item, child) {
      var link = el('a', 'side-item' + (child ? ' side-child' : '') +
        (item.id === tab ? ' active' : ''));
      link.href = item.hash;
      if (item.id === tab) link.setAttribute('aria-current', 'page');
      var label = (!isOwner(state.user) && item.clientLabel) ? item.clientLabel : item.label;
      link.innerHTML = (child ? '' : '<span class="side-icon">' + icon(item.icon) + '</span>') +
        '<span class="side-label">' + esc(label) + '</span>' +
        (item.ready === false ? '<span class="side-soon">Soon</span>' : '');
      link.onclick = function () { document.body.classList.remove('nav-open'); };
      return link;
    }

    if (area === 'app' && !isOwner(state.user)) {
      // Five places, no groups to open: everything inside a place is a tab on its page.
      var placeNav = el('nav', 'side-nav side-nav-places');
      placeNav.setAttribute('aria-label', 'Main');
      // One chatbot's conversations are reached from My customers, so that place stays
      // lit (the route itself starts with "bot", which belongs to My website).
      var here = clientPlaceFor(parts[1] === 'bot' && parts[3] === 'conversations'
        ? 'conversations' : tab);
      (AREAS.app.clientNav || []).forEach(function (place) {
        var on = here && here.id === place.id;
        var link = el('a', 'side-item side-place' + (on ? ' active' : ''));
        link.href = place.hash;
        if (on) link.setAttribute('aria-current', 'page');
        link.innerHTML = '<span class="side-icon">' + icon(place.icon) + '</span>' +
          '<span class="side-label">' + esc(place.label) + '</span>';
        link.onclick = function () { document.body.classList.remove('nav-open'); };
        placeNav.appendChild(link);
      });
      aside.appendChild(placeNav);
    } else if (simpleClient) {
      aside.setAttribute('data-simple-nav', 'true');
      aside.appendChild(simpleClientNav(tab, navLeaf));
    } else {
      // The workspace row above already says "Workspace"; a client does not need the
      // same word twice. The operator's heading tells the two areas apart.
      if (isOwner(state.user)) aside.appendChild(el('div', 'side-heading', AREAS[area].label));
      var nav = el('nav', 'side-nav');
      AREAS[area].nav.forEach(function (item) {
        if (item.adminOnly && !canAdmin(state.user)) return;
        if (item.ownerOnly && !isOwner(state.user)) return;
        if (item.clientHidden && !isOwner(state.user)) return;
        if (!item.children || !item.children.length) {
          nav.appendChild(navLeaf(item, false));
          return;
        }
        var children = visibleChildren(item);
        if (!children.length) return;          // a member with only admin children
        var active = !!(activeGroup && activeGroup.id === item.id);
        // On a phone the drawer is short, so it behaves as an accordion: only the group
        // you are in starts open, and opening one closes the others.
        var narrow = window.matchMedia && window.matchMedia('(max-width: 900px)').matches;
        var open = active || (!narrow && openGroups.indexOf(item.id) !== -1);
        if (active && openGroups.indexOf(item.id) === -1) {
          // Remember it: a group you were just in should not snap shut when you move on.
          openGroups.push(item.id);
          writeOpenGroup(item.id, true);
        }
        var sub = el('div', 'side-sub');
        sub.id = 'side-sub-' + item.id;
        sub.hidden = !open;
        var group = el('button', 'side-group' + (open ? ' open' : '') +
          (active ? ' has-active' : ''));
        group.type = 'button';
        group.setAttribute('aria-expanded', open ? 'true' : 'false');
        group.setAttribute('aria-controls', sub.id);
        group.innerHTML = '<span class="side-icon">' + icon(item.icon) + '</span>' +
          '<span class="side-label">' + esc(item.label) + '</span>' +
          (active ? '<span class="side-dot" aria-hidden="true"></span>' : '') +
          '<span class="side-chevron" aria-hidden="true">›</span>';
        group.onclick = function () {
          var next = !group.classList.contains('open');
          if (next && window.matchMedia && window.matchMedia('(max-width: 900px)').matches) {
            Array.prototype.forEach.call(nav.querySelectorAll('.side-group.open'), function (other) {
              if (other === group) return;
              other.classList.remove('open');
              other.setAttribute('aria-expanded', 'false');
              var panel = document.getElementById(other.getAttribute('aria-controls'));
              if (panel) panel.hidden = true;
            });
          }
          group.classList.toggle('open', next);
          group.setAttribute('aria-expanded', next ? 'true' : 'false');
          sub.hidden = !next;
          writeOpenGroup(item.id, next);
        };
        children.forEach(function (child) { sub.appendChild(navLeaf(child, true)); });
        nav.appendChild(group);
        nav.appendChild(sub);
      });
      aside.appendChild(nav);
    }

    // The operator works in both areas: their own brand and sites live in the
    // workspace, the clients they host live in the console.
    if (isOwner(state.user)) {
      var other = area === 'platform' ? 'app' : 'platform';
      var swap = el('a', 'side-item side-swap');
      swap.href = AREAS[other].home;
      swap.innerHTML = '<span class="side-icon">' +
        icon(other === 'platform' ? 'arrow-right' : 'arrow-left') + '</span>' +
        '<span class="side-label">' + (other === 'platform' ? 'Platform console' : 'Client workspace') + '</span>';
      aside.appendChild(swap);
    }

    var foot = el('div', 'side-foot');
    var who = el('div', 'side-user');
    var org = state.user.org || null;
    // A client sees which workspace they are in; the operator sees the platform.
    // The workspace name is already at the top of the sidebar, so a client sees which
    // login this is instead of the business name a second time.
    var who2 = isOwner(state.user) ? (org ? esc(org.name) : 'Platform operator')
      : esc(state.user.email || (canAdmin(state.user) ? 'Admin' : 'Team member'));
    who.innerHTML = '<span class="avatar">' + esc(initials(state.user.name)) + '</span>' +
      '<div><div class="side-user-name">' + esc(state.user.name) + '</div>' +
      '<div class="side-user-role">' + who2 + '</div></div>';
    foot.appendChild(who);
    // The client's own credits, under the name: a number, and a track only when there
    // is a monthly allowance to measure it against. Clicking opens the Usage tab.
    var credit = el('a', 'side-credit');
    credit.href = area === 'platform' ? '#/platform/usage' : '#/app/usage';
    credit.hidden = true;
    credit.innerHTML = '<div class="side-credit-label">' +
      '<span class="side-credit-value">…</span></div>' +
      '<div class="side-credit-track hidden" role="progressbar" ' +
      'aria-label="Credits remaining" aria-valuemin="0">' +
      '<div class="side-credit-fill"></div></div>';
    foot.appendChild(credit);
    creditMeter(credit);
    var logout = el('button', 'btn btn-ghost btn-sm', 'Log out');
    logout.onclick = function () {
      api('POST', '/api/auth/logout').then(function () { location.reload(); });
    };
    foot.appendChild(logout);
    // The build stamp is an operator's deploy check; a client has no use for it.
    if (isOwner(state.user)) {
      var build = el('div', 'side-build', 'Version …');
      buildInfo().then(function (v) {
        build.textContent = 'Version ' + (v.version || 'unknown');
        build.title = 'commit ' + (v.commit || '?') + ' · built ' + (v.build_time || '?') +
          ' · process started ' + (v.started_at || '?');
      });
      foot.appendChild(build);
    }
    aside.appendChild(foot);
    return aside;
  }

  function topbar() {
    var bar = el('div', 'topbar');
    var inner = el('div', 'topbar-inner');
    var burger = el('button', 'burger');
    burger.innerHTML = icon('menu');
    burger.setAttribute('aria-label', 'Toggle navigation');
    burger.onclick = function () { document.body.classList.toggle('nav-open'); };
    inner.appendChild(burger);
    var brand = el('div', 'brand');
    brand.innerHTML = '<img class="logo-img" src="/admin/logo-trim.png" alt="' +
      esc(BRAND) + '" />';
    inner.appendChild(brand);
    inner.appendChild(el('div', 'spacer'));
    inner.appendChild(activityBell());
    bar.appendChild(inner);
    return bar;
  }

  function navVeil() {
    if (document.getElementById('nav-veil')) return;
    var veil = el('div', 'nav-veil');
    veil.id = 'nav-veil';
    veil.onclick = function () { document.body.classList.remove('nav-open'); };
    document.body.appendChild(veil);
  }

  // ---------- Auth pages ----------
  // Login, forgot password, reset and invitation acceptance share one card and the
  // same password controls. Keeping the markup here means the label, visibility toggle
  // and error behaviour cannot drift between the four doors into the product.
  var authSeq = 0;
  function authField(labelText, input, help) {
    var field = el('div', 'field');
    var label = el('label', null, labelText);
    if (!input.id) input.id = 'auth-field-' + (++authSeq);
    label.htmlFor = input.id;
    field.appendChild(label);
    field.appendChild(input);
    if (help) field.appendChild(el('small', 'auth-help', help));
    return field;
  }

  function authPassword(labelText, placeholder) {
    var wrap = el('div', 'password-wrap');
    var input = el('input');
    input.type = 'password';
    input.placeholder = placeholder || '';
    input.setAttribute('autocomplete', 'new-password');
    var toggle = el('button', 'pw-toggle', 'Show');
    toggle.type = 'button';
    toggle.setAttribute('aria-label', 'Show password');
    toggle.onclick = function () {
      var shown = input.type === 'text';
      input.type = shown ? 'password' : 'text';
      toggle.textContent = shown ? 'Show' : 'Hide';
      toggle.setAttribute('aria-label', shown ? 'Show password' : 'Hide password');
    };
    wrap.appendChild(input);
    wrap.appendChild(toggle);
    return { field: authField(labelText, wrap), input: input };
  }

  function authError() {
    var error = el('div', 'error');
    error.setAttribute('role', 'alert');
    error.setAttribute('aria-live', 'polite');
    return error;
  }

  function authBack(link, text) {
    var anchor = el('a', 'auth-link', text);
    anchor.href = link;
    return anchor;
  }

  function viewLogin() {
    var wrap = el('div', 'auth-wrap');
    var card = el('div', 'auth-card');
    card.innerHTML = '<img class="auth-logo" src="/admin/logo-trim.png" alt="' +
      esc(BRAND) + '" /><h1>Welcome back</h1>' +
      '<p class="sub">Sign in to see what is new for your business.</p>';
    var form = el('form', 'auth-form');
    var err = authError();
    var email = el('input');
    email.type = 'email';
    email.placeholder = 'you@example.com';
    email.setAttribute('autocomplete', 'email');
    var emailField = authField('Email', email);
    var password = el('input');
    password.type = 'password';
    password.setAttribute('autocomplete', 'current-password');
    var passwordField = authField('Password', password);
    var btn = el('button', 'btn btn-primary', 'Sign in');
    btn.type = 'submit';
    form.appendChild(err);
    form.appendChild(emailField);
    form.appendChild(passwordField);
    form.appendChild(btn);
    var forgot = authBack('#/forgot-password', 'Forgot password?');
    var links = el('div', 'auth-links');
    links.appendChild(forgot);
    form.appendChild(links);
    form.onsubmit = function (ev) {
      ev.preventDefault();
      err.textContent = '';
      btn.disabled = true;
      api('POST', '/api/auth/login', { email: email.value, password: password.value })
        .then(function (d) {
          state.user = d.user;
          // Boot only adds Ask for help for a session that already exists, so a fresh
          // sign-in had no help button (and the tour's help line had nothing to show)
          // until the page was reloaded.
          if (state.user && !document.querySelector('.assist-orb')) assistOrb();
          render(); firstRun();
        })
        .catch(function (e) {
          // Say what to do next, not only that it failed.
          err.textContent = /invalid email or password/i.test(e.message || '')
            ? 'That email or password is not right. Check for typos, or use Forgot password below.'
            : e.message;
          password.focus();
          try { password.select(); } catch (ignore) { /* not selectable */ }
        })
        .finally(function () { btn.disabled = false; });
    };
    card.appendChild(form);
    wrap.appendChild(card);
    return wrap;
  }

  function viewForgotPassword() {
    var wrap = el('div', 'auth-wrap');
    var card = el('div', 'auth-card');
    card.innerHTML = '<img class="auth-logo" src="/admin/logo-trim.png" alt="' +
      esc(BRAND) + '" /><h1>Reset your password</h1>' +
      '<p class="sub">Enter your email and we will send you a reset link.</p>';
    var form = el('form', 'auth-form');
    var err = authError();
    var email = el('input');
    email.type = 'email';
    email.placeholder = 'you@example.com';
    email.setAttribute('autocomplete', 'email');
    form.appendChild(err);
    form.appendChild(authField('Email', email));
    var btn = el('button', 'btn btn-primary', 'Send reset link');
    btn.type = 'submit';
    form.appendChild(btn);
    var back = authBack('#/login', 'Back to sign in');
    var links = el('div', 'auth-links');
    links.appendChild(back);
    form.appendChild(links);
    form.onsubmit = function (ev) {
      ev.preventDefault();
      err.textContent = '';
      btn.disabled = true;
      api('POST', '/api/auth/forgot-password', { email: email.value })
        .then(function (d) {
          card.innerHTML = '<img class="auth-logo" src="/admin/logo-trim.png" alt="' +
            esc(BRAND) + '" /><h1>Check your inbox</h1>' +
            '<p class="sub">' + esc(d.message ||
              'If that email is registered, a reset link is on its way.') +
            '</p><p class="auth-help">The link expires in 60 minutes. If it does not ' +
            'arrive, check your spam folder or ask your administrator.</p>';
          card.appendChild(authBack('#/login', 'Back to sign in'));
        })
        .catch(function (e) { err.textContent = e.message; })
        .finally(function () { btn.disabled = false; });
    };
    card.appendChild(form);
    wrap.appendChild(card);
    return wrap;
  }

  function viewResetPassword(token) {
    var wrap = el('div', 'auth-wrap');
    var card = el('div', 'auth-card');
    var header = '<img class="auth-logo" src="/admin/logo-trim.png" alt="' +
      esc(BRAND) + '" /><h1>Choose a new password</h1>' +
      '<p class="sub">Set a password for your account.</p>';
    card.innerHTML = header;
    var loading = el('p', 'muted', 'Checking your reset link…');
    card.appendChild(loading);

    function invalid(message) {
      card.innerHTML = header;
      card.appendChild(el('div', 'error', message));
      card.appendChild(authBack('#/forgot-password', 'Request a new link'));
      card.appendChild(authBack('#/login', 'Back to sign in'));
    }

    api('GET', '/api/auth/reset/' + encodeURIComponent(token)).then(function (d) {
      var reset = d.reset || {};
      if (reset.status !== 'pending') {
        var message = reset.status === 'used'
          ? 'This reset link has already been used.'
          : reset.status === 'expired'
            ? 'This reset link has expired.'
            : 'This account is not available for a password reset.';
        invalid(message);
        return;
      }
      card.innerHTML = header;
      var who = el('p', 'muted', (reset.name ? reset.name + ' · ' : '') + reset.email);
      card.appendChild(who);
      var form = el('form', 'auth-form');
      var err = authError();
      var password = authPassword('New password', 'At least 8 characters');
      password.input.autocomplete = 'new-password';
      var confirm = authPassword('Confirm password', 'Repeat your new password');
      var btn = el('button', 'btn btn-primary', 'Update password');
      btn.type = 'submit';
      btn.disabled = true;
      function update() {
        var ready = password.input.value.length >= 8 &&
          password.input.value === confirm.input.value;
        btn.disabled = !ready;
        if (password.input.value && password.input.value.length < 8) {
          err.textContent = 'Use at least 8 characters';
        } else if (confirm.input.value && password.input.value !== confirm.input.value) {
          err.textContent = 'The two passwords do not match';
        } else if (err.textContent === 'The two passwords do not match' ||
                   err.textContent === 'Use at least 8 characters') {
          err.textContent = '';
        }
      }
      password.input.oninput = update;
      confirm.input.oninput = update;
      form.appendChild(err);
      form.appendChild(password.field);
      form.appendChild(confirm.field);
      form.appendChild(btn);
      form.appendChild(authBack('#/forgot-password', 'Request a new link'));
      form.onsubmit = function (ev) {
        ev.preventDefault();
        if (!password.input.value || password.input.value !== confirm.input.value) {
          err.textContent = 'The two passwords do not match';
          return;
        }
        btn.disabled = true;
        api('POST', '/api/auth/reset', {
          token: token,
          password: password.input.value,
          confirm_password: confirm.input.value
        }).then(function (d) {
          card.innerHTML = '<img class="auth-logo" src="/admin/logo-trim.png" alt="' +
            esc(BRAND) + '" /><h1>Password updated</h1>' +
            '<p class="sub">' + esc(d.message ||
              'Your password has been updated. You can sign in now.') + '</p>';
          card.appendChild(authBack('#/login', 'Sign in'));
        }).catch(function (e) {
          btn.disabled = false;
          err.textContent = e.message;
        });
      };
      card.appendChild(form);
    }).catch(function (e) {
      card.innerHTML = header;
      card.appendChild(el('div', 'error', e.message));
      card.appendChild(authBack('#/forgot-password', 'Request a new link'));
      card.appendChild(authBack('#/login', 'Back to sign in'));
    });
    wrap.appendChild(card);
    return wrap;
  }

  // ---------- Embed modal ----------
  function showEmbed(bot) {
    // ?v=2 busts the copy a client's page already cached; the route also sends a
    // short max-age so existing snippets pick up a redesign within minutes.
    var snippet = '<script src="' + location.origin + '/widget.js?v=2" data-bot="' + bot.id + '"><\/script>';
    var backdrop = el('div', 'modal-backdrop');
    var modal = el('div', 'modal');
    modal.innerHTML = '<h3>Embed widget</h3><p class="muted">Paste this into the client\'s website, before <code>&lt;/body&gt;</code>:</p>';
    modal.appendChild(el('code', null, snippet));
    var actions = el('div', 'modal-actions');
    var close = el('button', 'btn btn-ghost', 'Close');
    close.onclick = function () { backdrop.remove(); };
    var copy = el('button', 'btn btn-primary', 'Copy');
    copy.onclick = function () {
      navigator.clipboard.writeText(snippet).then(function () { toast('Copied', true); }).catch(function () { toast('Copy failed', false); });
    };
    actions.appendChild(close);
    actions.appendChild(copy);
    modal.appendChild(actions);
    backdrop.appendChild(modal);
    backdrop.onclick = function (e) { if (e.target === backdrop) backdrop.remove(); };
    document.body.appendChild(backdrop);
  }

  // A client's way to get the chatbot onto a website. Their own Ascend website takes
  // one press (link the bot, then write the chat button into the page); the code to
  // paste is only for a website built somewhere else, so it waits folded underneath.
  function showPutOnWebsite(bot) {
    var snippet = '<script src="' + location.origin + '/widget.js?v=2" data-bot="' + bot.id + '"><\/script>';
    var backdrop = el('div', 'modal-backdrop');
    var modal = el('div', 'modal');
    modal.setAttribute('role', 'dialog');
    modal.setAttribute('aria-modal', 'true');
    modal.appendChild(el('h3', null, 'Put your chatbot on your website'));
    var list = el('div', 'put-site-list');
    list.appendChild(el('p', 'muted', 'Looking for your website\u2026'));
    modal.appendChild(list);

    var other = el('details', 'put-site-other');
    other.appendChild(el('summary', null, 'My website was built somewhere else'));
    other.appendChild(el('p', 'fine-print', 'Give this line to whoever looks after that ' +
      'website. It goes just before </body> on every page.'));
    other.appendChild(el('code', null, snippet));
    var copy = el('button', 'btn btn-ghost btn-sm', 'Copy the line');
    copy.type = 'button';
    copy.onclick = function () {
      navigator.clipboard.writeText(snippet).then(function () {
        copy.textContent = 'Copied';
        setTimeout(function () { copy.textContent = 'Copy the line'; }, 1400);
      }).catch(function () { toast('Could not copy. Select the line and copy it by hand.', false); });
    };
    other.appendChild(copy);
    modal.appendChild(other);

    var actions = el('div', 'modal-actions');
    var close = el('button', 'btn btn-ghost', 'Close');
    close.type = 'button';
    close.onclick = function () { backdrop.remove(); };
    actions.appendChild(close);
    modal.appendChild(actions);
    backdrop.appendChild(modal);
    backdrop.onclick = function (e) { if (e.target === backdrop) backdrop.remove(); };
    backdrop.addEventListener('keydown', function (e) { if (e.key === 'Escape') backdrop.remove(); });
    document.body.appendChild(backdrop);
    close.focus();

    function paint(sites) {
      list.innerHTML = '';
      if (!sites.length) {
        list.appendChild(el('p', 'muted', 'Your web address is not connected yet. Once ' +
          'it is, one press here puts the chatbot on every page.'));
        var go = el('a', 'btn btn-primary btn-sm', 'Connect my web address');
        go.href = '#/app/sites';
        go.onclick = function () { backdrop.remove(); };
        list.appendChild(go);
        return;
      }
      sites.forEach(function (site) {
        var row = el('div', 'put-site-row');
        var on = String(site.linked_bot_id || '') === String(bot.id);
        var text = el('div');
        text.appendChild(el('strong', null, site.domain));
        var note = el('div', 'fine-print', on ? 'Your chatbot is on this website.'
          : (site.linked_bot_id ? 'Another chatbot is on this website now.'
                                : 'No chatbot on this website yet.'));
        text.appendChild(note);
        row.appendChild(text);
        var add = el('button', on ? 'btn btn-ghost btn-sm' : 'btn btn-primary btn-sm',
          on ? 'Refresh it' : 'Add it here');
        add.type = 'button';
        add.onclick = function () {
          add.disabled = true;
          add.textContent = 'Working\u2026';
          api('PUT', '/api/sites/' + site.id, { linked_bot_id: bot.id }).then(function () {
            site.linked_bot_id = bot.id;
            return api('POST', '/api/sites/' + site.id + '/widget').then(function (d) {
              note.textContent = d.already ? 'Your chatbot is already on this website.'
                : (d.dry_run || d.approval_id
                  ? 'Saved. It shows on your website the next time the website is updated.'
                  : 'Done. Your chatbot is on this website now.');
            }, function () {
              // No page yet, or the website is not online: the link is saved, and the
              // button is written in when the website goes up.
              note.textContent = 'Saved. It appears as soon as your website is online.';
            });
          }).then(function () {
            add.className = 'btn btn-ghost btn-sm';
            add.textContent = 'Refresh it';
            add.disabled = false;
          }).catch(function (e) {
            note.textContent = e.message;
            note.className = 'form-error';
            add.textContent = 'Try again';
            add.disabled = false;
          });
        };
        row.appendChild(add);
        list.appendChild(row);
      });
    }
    api('GET', '/api/sites?summary=1').then(function (d) { paint(d.sites || []); })
      .catch(function () { paint([]); });
  }

  // ---------- Dashboard ----------
  // opts.href makes the whole tile a link to where the number lives; opts.icon gives it
  // a small mark so four numbers do not read as four identical boxes; opts.hint is the
  // line under a number that has no week-on-week trend.
  function statCard(value, label, trend, opts) {
    opts = opts || {};
    var card = el(opts.href ? 'a' : 'div', 'stat-card' + (opts.href ? ' stat-link' : ''));
    if (opts.href) card.href = opts.href;
    if (opts.icon) {
      var mark = el('span', 'stat-icon');
      mark.innerHTML = icon(opts.icon);
      card.appendChild(mark);
    }
    card.appendChild(el('div', 'stat-value', String(value)));
    card.appendChild(el('div', 'stat-label', label));
    if (trend) card.appendChild(trendLine(trend.now, trend.prev));
    else if (opts.hint) card.appendChild(el('div', 'stat-trend', opts.hint));
    return card;
  }

  // "Good morning, Maria" on Home: the page is theirs, and the first name is the
  // friendliest thing we know about them.
  function homeGreeting() {
    var hour = new Date().getHours();
    var part = hour < 12 ? 'Good morning' : (hour < 18 ? 'Good afternoon' : 'Good evening');
    var first = String((state.user && state.user.name) || '').trim().split(/\s+/)[0] || '';
    // An email used as a name is not a greeting.
    if (!first || first.indexOf('@') !== -1 || first.length > 24) return part;
    return part + ', ' + first;
  }

  // "3 more than last week" reads at a glance and to a screen reader; an arrow alone
  // does neither.
  function trendLine(now, prev) {
    now = now || 0;
    prev = prev || 0;
    var diff = now - prev;
    var line = el('div', 'stat-trend' + (diff > 0 ? ' is-up' : (diff < 0 ? ' is-down' : '')));
    line.textContent = diff > 0 ? '\u25B2 ' + diff + ' more than last week'
      : (diff < 0 ? '\u25BC ' + (-diff) + ' fewer than last week'
        : (now ? 'Same as last week' : 'None last week either'));
    return line;
  }

  // A recommendation card can hand its action text to the Studio without submitting it.
  // Chips only fill the composer. "Ask AI" is an explicit turn and may auto-send it.
  var pendingStudioPrompt = '';
  var pendingStudioSend = false;
  function openStudioWithPrompt(text, sendAfter) {
    pendingStudioPrompt = String(text || '').trim();
    pendingStudioSend = !!sendAfter;
    location.hash = '#/app/studio';
  }

  // Suggestions that stay visible after the first message. Domains are the user's own
  // scope; the recommendation batch supplies the next-step chips. Clicking only fills
  // the composer, so a suggestion can never start work by itself.
  function assistantChoices(host, onPick, opts) {
    if (!host || !state.user) return;
    opts = opts || {};
    var canListSites = !isOwner(state.user) ||
      !!(state.user && state.user.acting_org);
    var sitesRequest = canListSites
      ? api('GET', '/api/sites?summary=1').catch(function () { return { sites: [] }; })
      : Promise.resolve({ sites: [] });
    var ideasRequest;
    if (opts.jobId) {
      var query = '/api/suggestions?job_id=' + encodeURIComponent(opts.jobId) +
        '&surface=' + encodeURIComponent(opts.surface || 'studio');
      if (opts.siteId) query += '&site_id=' + encodeURIComponent(opts.siteId);
      if (opts.deliverableId) {
        query += '&deliverable_id=' + encodeURIComponent(opts.deliverableId);
      }
      if (opts.sessionId) query += '&session_id=' + encodeURIComponent(opts.sessionId);
      ideasRequest = api('GET', query)
        .catch(function () { return { recommendations: [] }; });
    } else {
      ideasRequest = api('GET', '/api/recommendations?limit=3')
        .catch(function () { return { recommendations: [] }; });
    }
    Promise.all([sitesRequest, ideasRequest]).then(function (results) {
      if (!host.parentNode) return;
      var sites = ((results[0] || {}).sites || []).filter(function (site) {
        return site && site.domain;
      });
      var ideas = ((results[1] || {}).recommendations || []).slice(0, 3);
      host.innerHTML = '';
      if (!sites.length && !ideas.length) { host.hidden = true; return; }
      host.hidden = false;
      function chip(label, text, title) {
        var button = el('button', 'asst-chip', label);
        button.type = 'button';
        if (title) button.title = title;
        button.onclick = function () {
          onPick(text);
          try { host.scrollIntoView({ block: 'nearest' }); } catch (e) { /* older browser */ }
        };
        host.appendChild(button);
      }
      if (sites.length) {
        host.appendChild(el('span', 'asst-suggest-label', 'Your sites'));
        sites.slice(0, 3).forEach(function (site) {
          chip(site.domain, 'Use ' + site.domain + ' for this.',
               site.status ? 'Status: ' + site.status : '');
        });
      }
      if (ideas.length) {
        host.appendChild(el('span', 'asst-suggest-label', 'Next'));
        ideas.forEach(function (idea) {
          chip(idea.title || idea.action_text || 'Next step',
               idea.action_text || idea.title || '', idea.why || '');
        });
      }
      if (opts.jobId && (results[1] || {}).refreshing &&
          (opts._attempts || 0) < 4 && host.parentNode) {
        setTimeout(function () {
          if (!host.parentNode) return;
          var next = {};
          Object.keys(opts).forEach(function (key) { next[key] = opts[key]; });
          next._attempts = (opts._attempts || 0) + 1;
          assistantChoices(host, onPick, next);
        }, 2500);
      }
    });
  }


  function loadSetupCard(host) {
    api('GET', '/api/onboarding').then(function (d) {
      var setup = (d && d.setup) || {};
      var missing = setup.missing_required || [];
      // Only when something the AI needs is actually missing. A workspace whose
      // required details are filled is set up as far as the client can tell; showing
      // "Set up your workspace" above "You are set up" contradicted itself.
      // "Your next step" already asks for the business details: a second card asking
      // for the same thing just reads as more to do.
      if (!setup.can_edit || setup.completed_at || !missing.length ||
          host.getAttribute('data-covered') === 'yes') {
        host.hidden = true;
        return;
      }
      host.hidden = false;
      host.innerHTML = '<h3>' + (setup.dismissed_at
        ? 'Finish telling us about your business'
        : 'Tell us about your business') + '</h3>' +
        '<p class="muted">' + (missing.length
          ? 'Add your business name and what you do, so everything your AI team writes sounds like you.'
          : 'Check your business details and finish whenever you are ready.') +
        ' It takes a few minutes and you can stop and come back.</p>';
      var open = el('a', 'btn btn-primary', setup.dismissed_at ? 'Pick up where I left off' : 'Start');
      open.href = '#/app/setup';
      host.appendChild(open);
    }).catch(function () { host.hidden = true; });
  }

  // Recommendation keys that already ask for a checklist step. The dashboard used to
  // say "Finish connecting your domain" twice, once in each card.
  var CHECKLIST_COVERED_BY = {
    profile: ['complete_profile'],
    domain: ['fix_site', 'finish_site', 'get_site_live'],
    page: ['publish_page', 'next_content'],
    bot: ['add_chat', 'attach_chat']
  };

  function renderChecklist(card, prof, sites, content, bots, recKeys) {
    recKeys = recKeys || [];
    var steps = [
      { topic: 'profile', label: 'Add your business details', done: !!(prof.name && prof.description),
        href: '#/app/profile' },
      // Done means visitors can reach it, not that a domain was typed in: a saved but
      // unconnected domain is exactly what the first recommendation asks to finish.
      sites.some(function (site) { return site.status === 'live'; })
        ? { topic: 'domain', label: 'Connect your web address', done: true, href: '#/app/sites' }
        : { topic: 'domain', label: sites.length ? 'Finish connecting your web address' : 'Connect your web address',
            done: false, href: '#/app/sites' },
      { topic: 'page', label: 'Create your first page', done: content.length > 0, href: '#/app/studio' },
      { topic: 'bot', label: 'Add a chatbot to answer visitors', done: bots.length > 0, href: '#/app/bots' }
    ];
    var done = steps.filter(function (step) { return step.done; }).length;
    // Once the four core steps are done the card has nothing left to say.
    if (done === steps.length) {
      card.hidden = true;
      return;
    }
    function covered(step) {
      return (CHECKLIST_COVERED_BY[step.topic] || []).some(function (prefix) {
        return recKeys.some(function (key) { return String(key).indexOf(prefix) === 0; });
      });
    }
    var left = steps.filter(function (step) { return !step.done && !covered(step); });
    // Everything left is already a next step above: the card would only repeat it.
    if (!left.length) {
      card.hidden = true;
      return;
    }
    card.hidden = false;
    card.className = 'panel-card mt checklist-card';
    // All four steps are listed, the finished ones ticked: "0 of 4 steps done" above a
    // list of two made people look for the other two.
    card.innerHTML = '<h3>Getting started</h3>' +
      '<p class="muted">' + (done ? done + ' of ' + steps.length + ' steps done. ' : '') +
      'Four steps and your business is online and bringing in leads.</p>';
    var bar = el('div', 'meter-bar');
    bar.setAttribute('role', 'progressbar');
    bar.setAttribute('aria-label', 'Setup progress');
    bar.setAttribute('aria-valuemin', '0');
    bar.setAttribute('aria-valuemax', String(steps.length));
    bar.setAttribute('aria-valuenow', String(done));
    bar.innerHTML = '<span style="width:' + Math.round(100 * done / steps.length) + '%"></span>';
    if (done) card.appendChild(bar);
    steps.forEach(function (step, index) {
      var row = el('div', 'top-item checklist-row' + (step.done ? ' is-done' : ''));
      row.innerHTML = '<span class="checklist-mark" aria-hidden="true">' +
        (step.done ? icon('check') : String(index + 1)) + '</span>' +
        '<span class="checklist-label">' + esc(step.label) +
        (step.done ? '<span class="sr-only"> (done)</span>' : '') + '</span>';
      if (!step.done) {
        // "Your next step" above holds the one primary button on this page.
        var open = el('a', 'btn btn-sm btn-ghost', 'Open');
        open.href = step.href;
        open.setAttribute('aria-label', step.label);
        row.appendChild(open);
      }
      card.appendChild(row);
    });
    card.appendChild(el('p', 'fine-print',
      'Need help? An Ascend specialist can set up anything you are unsure about.'));
  }

  function recommendationCopy(text, button) {
    if (!(navigator.clipboard && navigator.clipboard.writeText)) {
      toast('Clipboard is not available here', false);
      return;
    }
    navigator.clipboard.writeText(String(text || '')).then(function () {
      var old = button ? button.textContent : '';
      if (button) button.textContent = 'Copied';
      toast('Copied', true);
      if (button) setTimeout(function () { button.textContent = old; }, 1200);
    }).catch(function () { toast('Could not copy', false); });
  }

  function renderRecommendations(host, data, opts) {
    opts = opts || {};
    var rows = (data && data.recommendations) || [];
    host.innerHTML = '';
    host.hidden = !rows.length;
    if (!rows.length) return;
    var head = el('div', 'rec-head');
    // Clients get one clear action per card; the operator keeps copy and bulk tools.
    var simple = !isOwner(state.user);
    var title = el('div');
    title.innerHTML = (simple ? '<h3>Your next step</h3>' : '<h3>Recommended next steps</h3>') +
      '<p class="muted">' + (simple
        ? 'The most useful thing to do now. Nothing changes until you say so.'
        : 'Evidence from this workspace' + (data.source === 'ai' ? ', ranked by AI' : '') +
          '. Nothing changes until you ask.') + '</p>';
    head.appendChild(title);
    var refresh = el('button', 'btn btn-ghost btn-sm', 'Refresh');
    // A client's list refreshes itself on load; the button is only worth showing when
    // the facts have moved on.
    if (simple && !data.stale) refresh.style.display = 'none';
    refresh.onclick = function () {
      refresh.disabled = true;
      api('POST', '/api/recommendations/refresh').then(function (next) {
        renderRecommendations(host, next, opts);
        if (opts.onRefresh) opts.onRefresh();
      }).catch(function (e) { toast(e.message, false); })
        .finally(function () { refresh.disabled = false; });
    };
    head.appendChild(refresh);
    host.appendChild(head);
    if (data.refreshing) {
      host.appendChild(el('p', 'fine-print', 'Updating the wording with AI...'));
    }
    if (data.stale) {
      host.appendChild(el('p', 'fine-print',
        'The underlying facts changed. Press Refresh for a fresh batch.'));
    }

    var selected = {};
    var list = el('div', 'rec-list');
    var toolbar = el('div', 'rec-toolbar');
    var copySelected = el('button', 'btn btn-ghost btn-sm', 'Copy selected');
    var askSelected = el('button', 'btn btn-primary btn-sm', 'Ask AI with selected');
    function picked() {
      return rows.filter(function (item) { return selected[item.key]; });
    }
    function syncToolbar() {
      var count = picked().length;
      copySelected.disabled = !count;
      askSelected.disabled = !count;
      copySelected.textContent = count ? 'Copy selected (' + count + ')' : 'Copy selected';
    }
    rows.forEach(function (item) {
      var row = el('div', 'rec-row');
      if (!simple) {
        var check = el('input');
        check.type = 'checkbox';
        check.className = 'rec-check';
        check.setAttribute('aria-label', 'Select ' + (item.title || 'recommendation'));
        check.onchange = function () {
          selected[item.key] = check.checked;
          syncToolbar();
        };
        row.appendChild(check);
      }
      var main = el('div', 'rec-main');
      main.appendChild(el('div', 'rec-title', item.title || 'Next step'));
      if (item.why) main.appendChild(el('div', 'rec-why', item.why));
      // The reason line already says it in words; the evidence line is for the operator.
      var evidence = simple ? [] : (item.evidence || []).map(String).filter(Boolean);
      if (evidence.length) {
        main.appendChild(el('div', 'rec-evidence', evidence.join(' - ')));
      }
      var actions = el('div', 'rec-actions');
      var ask = el('button', 'btn btn-primary btn-sm', simple ? 'Do this with AI' : 'Ask AI');
      ask.onclick = function () { openStudioWithPrompt(item.action_text || item.title, true); };
      if (!simple) {
        var copy = el('button', 'btn btn-ghost btn-sm', 'Copy');
        copy.onclick = function () { recommendationCopy(item.action_text || item.title, copy); };
        actions.appendChild(copy);
      }
      actions.appendChild(ask);
      function dismissItem() {
        api('POST', '/api/recommendations/' + encodeURIComponent(item.key) + '/dismiss')
          .then(function (next) {
            renderRecommendations(host, next, opts);
            if (next.refreshing && opts.onRefresh) opts.onRefresh();
          })
          .catch(function (e) { toast(e.message, false); });
      }
      if (simple) {
        // One clear action per card. Four cards with three buttons each was a wall of
        // twelve buttons; "show me" and "not now" are a click away.
        var more = [];
        if (item.href) {
          more.push({ label: 'Show me where', run: function () { location.hash = item.href; } });
        }
        more.push({ label: 'Not now', run: dismissItem });
        actions.appendChild(rowMenu(more));
      } else {
        if (item.href) {
          var open = el('button', 'btn btn-ghost btn-sm', 'Open');
          open.onclick = function () { location.hash = item.href; };
          actions.appendChild(open);
        }
        var dismiss = el('button', 'btn btn-ghost btn-sm', 'Not useful');
        dismiss.onclick = dismissItem;
        actions.appendChild(dismiss);
      }
      main.appendChild(actions);
      row.appendChild(main);
      list.appendChild(row);
    });
    // A client sees one next step; a list of five reads like a to-do list. The rest are
    // one click away.
    if (simple && rows.length > 1) {
      var extraRows = Array.prototype.slice.call(list.children, 1);
      extraRows.forEach(function (row) { row.hidden = true; });
      var showAll = el('button', 'btn btn-ghost btn-sm rec-more',
        'See all suggestions (' + rows.length + ')');
      showAll.type = 'button';
      showAll.setAttribute('aria-expanded', 'false');
      showAll.onclick = function () {
        var open = showAll.getAttribute('aria-expanded') !== 'true';
        extraRows.forEach(function (row) { row.hidden = !open; });
        showAll.setAttribute('aria-expanded', open ? 'true' : 'false');
        showAll.textContent = open ? 'Show fewer' : 'See all suggestions (' + rows.length + ')';
      };
      host.appendChild(list);
      host.appendChild(showAll);
      syncToolbar();
      return;
    }
    copySelected.onclick = function () {
      var text = picked().map(function (item) { return '- ' + (item.action_text || item.title); })
        .join('\n');
      recommendationCopy(text, copySelected);
    };
    askSelected.onclick = function () {
      var text = picked().map(function (item) { return '- ' + (item.action_text || item.title); })
        .join('\n');
      openStudioWithPrompt('Please help me with these next steps:\n' + text, true);
    };
    toolbar.appendChild(copySelected);
    toolbar.appendChild(askSelected);
    if (!simple) host.appendChild(toolbar);
    host.appendChild(list);
    syncToolbar();
  }

  // Recommendation evidence is written for the model and the operator ("Site status:
  // pending_dns"). A client reads the same fact in plain words; unknown lines pass
  // through unchanged, and the raw storage values never reach the client.
  var EVIDENCE_STATUS = {
    pending_dns: 'not connected yet', dns_ok: 'almost live',
    live: 'live', error: 'needs attention', draft: 'not published yet',
    published: 'published', scheduled: 'scheduled', unknown: 'not checked yet'
  };
  function friendlyEvidence(line) {
    var text = String(line || '');
    var match = /^(Site|Form|Draft) status:\s*([a-z_]+)$/i.exec(text);
    if (match) {
      var noun = { site: 'Website', form: 'Form', draft: 'Draft' }[match[1].toLowerCase()];
      return noun + ' is ' + (EVIDENCE_STATUS[match[2]] || match[2].replace(/_/g, ' '));
    }
    if (/^Insight severity:/i.test(text)) return '';
    return text.replace(/\b[a-z]+_[a-z_]+\b/g, function (word) {
      return EVIDENCE_STATUS[word] || word.replace(/_/g, ' ');
    });
  }

  function loadDashboardRecommendations(host, onData) {
    var timer = 0;
    function tick() {
      api('GET', '/api/recommendations').then(function (data) {
        if (onData) onData(data.recommendations || []);
        renderRecommendations(host, data, { onRefresh: tick });
        if (data.refreshing) {
          timer = setTimeout(tick, 3000);
        }
      }).catch(function () {
        host.hidden = true;
        if (onData) onData([]);
      });
    }
    tick();
    onCleanup(function () { if (timer) clearTimeout(timer); });
  }

  function viewDashboard() {
    var container = el('div', 'container');
    var owner = isOwner(state.user);
    var head = el('div', 'page-head');
    head.innerHTML = owner
      ? '<div><h2>Dashboard</h2><p>Your platform at a glance.</p></div>'
      : '<div><h2>' + esc(homeGreeting()) + '</h2><p>Here is how your week is going, ' +
        'and what to do next.</p></div>';
    if (!owner && window.AscendWalkthrough) head.appendChild(walkthroughButton());
    container.appendChild(head);

    var grid = el('div', 'stats-grid');
    container.appendChild(grid);

    var recHost = el('div', 'panel-card mt');
    recHost.setAttribute('data-tour', 'home-next');
    recHost.hidden = true;
    container.appendChild(recHost);
    // The checklist waits for both its own data and the recommendation keys, so it can
    // leave out a step a recommendation card already asks for.
    var recKeys = null;
    var checklistArgs = null;
    var checklist = null;
    function paintChecklist() {
      if (recKeys && checklistArgs && checklist) {
        renderChecklist.apply(null, [checklist].concat(checklistArgs, [recKeys]));
      }
    }
    var setupHost = null;
    loadDashboardRecommendations(recHost, function (rows) {
      recKeys = rows.map(function (row) { return row.key || ''; });
      if (setupHost && recKeys.some(function (key) {
        return String(key).indexOf('complete_profile') === 0;
      })) {
        setupHost.setAttribute('data-covered', 'yes');
        setupHost.hidden = true;
      }
      paintChecklist();
    });

    if (!owner && canAdmin(state.user)) {
      setupHost = el('div', 'panel-card mt setup-callout');
      setupHost.hidden = true;
      container.appendChild(setupHost);
      loadSetupCard(setupHost);
    }

    if (!owner) {
      checklist = el('div', 'panel-card mt');
      checklist.hidden = true;
      container.appendChild(checklist);
    }

    // What the team and the website did lately, in plain words: the same feed as the
    // bell, so a client can see the work happening without asking.
    if (activityAvailable()) {
      var recentCard = el('div', 'panel-card mt feed-card');
      recentCard.setAttribute('data-tour', 'home-recent');
      recentCard.appendChild(el('h3', null, 'Recent activity'));
      var recentList = el('div');
      recentList.appendChild(el('p', 'muted', 'Loading\u2026'));
      recentCard.appendChild(recentList);
      container.appendChild(recentCard);
      loadActivity().then(function (d) {
        recentList.innerHTML = '';
        var items = (d.items || []).slice(0, 6);
        if (!items.length) {
          recentList.appendChild(el('p', 'muted',
            'Nothing yet. New contacts, form answers, chatbot conversations and drafts ' +
            'from your AI team will be listed here as they happen.'));
          return;
        }
        items.forEach(function (item) { recentList.appendChild(activityRow(item, true)); });
      }).catch(function () { recentCard.hidden = true; });
    }

    var panel = el('div', 'panel-card');
    panel.innerHTML = '<h3>Recent jobs</h3>';
    var recent = el('div');
    panel.appendChild(recent);
    if (owner) container.appendChild(panel);

    var extras = owner
      ? [Promise.resolve({}), Promise.resolve({}), Promise.resolve({})]
      : [api('GET', '/api/sites?summary=1'), api('GET', '/api/deliverables?summary=1'),
         api('GET', '/api/activity/summary').catch(function () { return {}; })];
    Promise.all([api('GET', '/api/bots'), api('GET', '/api/jobs'),
                 api('GET', '/api/profile')].concat(extras))
      .then(function (results) {
        var bots = results[0].bots || [];
        var jobs = results[1].jobs || [];
        var prof = results[2].profile || {};
        var sites = (results[3] || {}).sites || [];
        var content = (results[4] || {}).deliverables || [];
        var messages = bots.reduce(function (sum, b) { return sum + (b.message_count || 0); }, 0);

        grid.innerHTML = '';
        if (owner) {
          grid.appendChild(statCard(bots.length, 'Chatbots'));
          grid.appendChild(statCard(messages, 'Messages'));
          grid.appendChild(statCard(jobs.length, 'Agent jobs'));
          grid.appendChild(statCard(prof.name && prof.description ? 'Ready' : 'Empty',
                                    'Business Profile'));
        } else {
          // What a business owner checks first: are people reaching out, and is my
          // content out there? Chatbot counts and profile state are setup details.
          // Each number is this week against last week, so a client can tell whether
          // things are going up without opening Analytics.
          var week = (results[5] || {}).this_week || {};
          var prior = (results[5] || {}).last_week || {};
          var live = content.filter(function (row) { return row.status === 'published'; });
          // Each tile opens the list behind its number.
          grid.appendChild(statCard(week.leads || 0, 'New leads this week',
            { now: week.leads, prev: prior.leads },
            { href: '#/app/contacts', icon: 'user' }));
          grid.appendChild(statCard(week.conversations || 0, 'Chatbot conversations this week',
            { now: week.conversations, prev: prior.conversations },
            { href: '#/app/conversations', icon: 'chat' }));
          grid.appendChild(statCard(week.answers || 0, 'Form answers this week',
            { now: week.answers, prev: prior.answers },
            { href: canAdmin(state.user) ? '#/app/forms' : '#/app/contacts', icon: 'form' }));
          grid.appendChild(statCard(live.length, 'Published pages & posts', null,
            { href: '#/app/library', icon: 'globe',
              hint: live.length ? 'Live for your customers' : 'Nothing is live yet' }));
        }

        if (!owner) {
          checklistArgs = [prof, sites, content, bots];
          paintChecklist();
          return;
        }
        recent.innerHTML = '';
        if (!jobs.length) {
          recent.appendChild(el('div', 'muted', 'No agent jobs yet.'));
          return;
        }
        jobs.slice(0, 5).forEach(function (job) {
          var row = el('div', 'top-item');
          row.innerHTML = '<span>#' + job.id + ' ' + esc(job.title) + '</span>' +
            '<span class="count">' + statusBadge(job.status) + '</span>';
          row.style.cursor = 'pointer';
          row.onclick = function () { location.hash = '#/jobs/' + job.id; };
          recent.appendChild(row);
        });
      })
      .catch(function (e) { toast(e.message, false); });

    return container;
  }

  // ---------- Chatbots ----------
  function viewBots() {
    var container = el('div', 'container');
    var manager = canAdmin(state.user);
    var head = el('div', 'page-head');
    var hwrap = el('div');
    hwrap.innerHTML = '<h2>' + (isOwner(state.user) ? 'Chatbots' : 'Your chatbot') + '</h2><p>' +
      (isOwner(state.user)
        ? 'Create and manage chatbots for your clients.'
        : 'A chatbot answers visitors on your website day and night, in your voice, ' +
          'and passes you their details.') + '</p>';
    head.appendChild(hwrap);
    var newBtn = null;
    if (manager) {
      newBtn = el('button', isOwner(state.user) ? 'btn btn-primary' : 'btn btn-ghost',
        isOwner(state.user) ? '+ New Chatbot' : '+ Add another chatbot');
      newBtn.onclick = function () { location.hash = '#/bot/new'; };
      head.appendChild(newBtn);
    }
    container.appendChild(head);

    var grid = el('div', 'grid');
    container.appendChild(grid);

    api('GET', '/api/bots').then(function (d) {
      var bots = d.bots || [];
      if (!bots.length) {
        grid.innerHTML = '<div class="empty-state" style="grid-column:1/-1"><div class="big">' + icon('bot') + '</div><strong>' +
          (isOwner(state.user) ? 'No chatbots yet' : 'You do not have a chatbot yet') + '</strong><p>' +
          (isOwner(state.user)
            ? 'Create one to put an assistant on your site or in your DMs.'
            : (manager
              ? 'Set one up in a couple of minutes. It already knows your business details, ' +
                'and you can try it before it goes on your website.'
              : 'Ask an admin on your team to set one up.')) +
          '</p><div class="empty-actions"></div></div>';
        if (manager && !isOwner(state.user) && newBtn) newBtn.hidden = true;
        if (manager) {
          var firstBot = el('button', 'btn btn-primary',
            isOwner(state.user) ? 'New chatbot' : 'Set up my chatbot');
          firstBot.type = 'button';
          firstBot.onclick = function () { location.hash = '#/bot/new'; };
          grid.querySelector('.empty-actions').appendChild(firstBot);
        }
        return;
      }
      bots.forEach(function (bot) {
        var card = el('div', 'bot-card');
        var top = el('div', 'bot-card-top');
        var av = el('div', 'bot-avatar');
        av.style.background = bot.brand_color || '#4f46e5';
        av.innerHTML = avatarHTML(bot);
        top.appendChild(av);
        var names = el('div');
        names.innerHTML = '<div class="bot-card-name">' + esc(bot.name) + '</div><div class="bot-card-assistant">' + esc(bot.assistant_name) + '</div>';
        top.appendChild(names);
        card.appendChild(top);
        var meta = el('div', 'bot-card-meta');
        var count = bot.message_count || 0;
        // The id is what the operator greps for; a client sees the conversation count.
        meta.innerHTML = '<span>' + (!isOwner(state.user) && !count
          ? 'No conversations yet'
          : count + (count === 1 ? ' message' : ' messages')) +
          '</span>' + (isOwner(state.user)
            ? '<span>ID ' + esc(bot.id.slice(0, 10)) + '</span>' : '');
        card.appendChild(meta);
        var actions = el('div', 'card-actions');
        if (!isOwner(state.user)) {
          // A client's card: the next thing to do, then the two things they come back
          // for. Numbers and deleting wait in the menu.
          if (manager) {
            var put = el('button', 'btn btn-primary btn-sm', 'Put it on my website');
            put.onclick = function () { showPutOnWebsite(bot); };
            actions.appendChild(put);
            var change = el('button', 'btn btn-ghost btn-sm', 'Change it');
            change.onclick = function () { location.hash = '#/app/bot/' + bot.id; };
            actions.appendChild(change);
          }
          var chats = el('button', 'btn btn-ghost btn-sm', 'Conversations');
          chats.onclick = function () { location.hash = '#/app/bot/' + bot.id + '/conversations'; };
          actions.appendChild(chats);
          var extra = [{ label: 'How busy it has been', run: function () {
            location.hash = '#/app/bot/' + bot.id + '/stats'; } }];
          if (manager) {
            extra.push({ label: 'Delete this chatbot', danger: true, run: function () {
              if (!confirm('Delete this chatbot and all its conversations? This cannot be undone.')) return;
              api('DELETE', '/api/bots/' + bot.id).then(function () {
                toast('Chatbot deleted', true); render();
              }).catch(function (e) { toast(e.message, false); });
            } });
          }
          actions.appendChild(rowMenu(extra));
          card.appendChild(actions);
          grid.appendChild(card);
          return;
        }
        var embed = el('button', 'btn btn-ghost btn-sm', 'Embed');
        embed.onclick = function () { showEmbed(bot); };
        actions.appendChild(embed);
        if (manager) {
          var edit = el('button', 'btn btn-ghost btn-sm', 'Edit');
          edit.onclick = function () { location.hash = '#/bot/' + bot.id; };
          actions.appendChild(edit);
        }
        var stats = el('button', 'btn btn-ghost btn-sm', 'Stats');
        stats.onclick = function () { location.hash = '#/bot/' + bot.id + '/stats'; };
        var conv = el('button', 'btn btn-ghost btn-sm', 'Chats');
        conv.onclick = function () { location.hash = '#/bot/' + bot.id + '/conversations'; };
        actions.appendChild(stats);
        actions.appendChild(conv);
        if (manager) {
          var del = el('button', 'btn btn-danger btn-sm', 'Delete');
          del.onclick = function () {
            if (confirm('Delete "' + bot.name + '" and all its messages?')) {
              api('DELETE', '/api/bots/' + bot.id).then(function () { toast('Deleted', true); render(); }).catch(function (e) { toast(e.message, false); });
            }
          };
          actions.appendChild(del);
        }
        card.appendChild(actions);
        grid.appendChild(card);
      });
    }).catch(function (e) { toast(e.message, false); });

    return container;
  }

  // ---------- Meta channels ----------
  var PLATFORM_LABELS = { messenger: 'Messenger', instagram: 'Instagram', whatsapp: 'WhatsApp' };

  function buildChannelsPanel(botId) {
    var owner = isOwner(state.user);
    var card = el('div', 'panel-card');
    card.style.marginTop = '20px';
    if (owner) {
      card.appendChild(el('h3', null, 'Meta channels (Messenger / Instagram / WhatsApp)'));
      card.appendChild(el('div', 'muted', 'Route DMs from a Facebook Page, Instagram professional account, or WhatsApp Business number to this bot.'));
    } else {
      card.appendChild(el('h3', null, 'Instagram, Messenger and WhatsApp'));
      card.appendChild(el('div', 'muted', 'Your chatbot can also answer the messages ' +
        'people send you there. An Ascend specialist connects your accounts for you.'));
      var channelAsk = el('div', 'card-actions mt');
      channelAsk.appendChild(askAgencyButton('other', 'Ask an Ascend specialist to connect them',
        'Connect my chatbot to Instagram, Messenger and WhatsApp',
        'Please connect my chatbot to: '));
      card.appendChild(channelAsk);
    }

    // Channel credentials are developer setup. Keep them one disclosure away from a
    // client; the operator can have them open while working.
    var advanced = el('details', 'channel-advanced');
    var summary = el('summary', null, owner ? 'Advanced channel setup'
                                            : 'Technical setup (for a specialist)');
    advanced.appendChild(summary);
    if (owner) advanced.open = true;

    var cbField = el('div', 'field');
    cbField.style.marginTop = '14px';
    cbField.innerHTML = '<label>Webhook callback URL</label>';
    var cbRow = el('div', 'chip-input');
    var cbInput = el('input'); cbInput.readOnly = true; cbInput.value = location.origin + '/webhooks/meta';
    var cbCopy = el('button', 'btn btn-ghost btn-sm', 'Copy');
    cbCopy.onclick = function () {
      navigator.clipboard.writeText(cbInput.value).then(function () { toast('Copied', true); }).catch(function () { toast('Copy failed', false); });
    };
    cbRow.appendChild(cbInput); cbRow.appendChild(cbCopy);
    cbField.appendChild(cbRow);
    cbField.appendChild(el('div', 'hint', 'Paste this as the Callback URL in your Meta app webhook settings, then subscribe to the "messages" field.'));
    advanced.appendChild(cbField);

    var list = el('div');
    card.appendChild(list);

    var form = el('div', 'form-card');
    form.style.marginTop = '16px';
    form.style.background = '#f9fafb';
    form.innerHTML = '<h3>Add channel</h3>';
    function fieldRow(label, input, hint) {
      var f = el('div', 'field');
      f.innerHTML = '<label>' + esc(label) + '</label>';
      f.appendChild(input);
      if (hint) f.appendChild(el('div', 'hint', hint));
      return f;
    }

    var platform = el('select');
    platform.innerHTML = '<option value="messenger">Messenger (Facebook Page)</option>' +
      '<option value="instagram">Instagram</option>' +
      '<option value="whatsapp">WhatsApp</option>';
    var extId = el('input'); extId.placeholder = 'Page ID / IG account ID / Phone number ID';
    var token = el('input'); token.type = 'password'; token.placeholder = 'Access token';
    var appSecret = el('input'); appSecret.type = 'password'; appSecret.placeholder = 'App secret (for webhook signature checks)';
    var verifyToken = el('input'); verifyToken.placeholder = 'Verify token (leave blank to auto-generate)';

    form.appendChild(fieldRow('Platform', platform));
    form.appendChild(fieldRow('Page / Instagram / Phone ID', extId, 'Found in the Meta app dashboard.'));
    form.appendChild(fieldRow('Access token', token, 'Long-lived Page / System User token, or WhatsApp permanent token.'));
    form.appendChild(fieldRow('App secret', appSecret, 'Meta app secret — required to verify incoming webhooks.'));
    form.appendChild(fieldRow('Verify token', verifyToken, "The token you enter in Meta's webhook setup. Auto-generated if left blank."));

    var editingId = null;
    var saveBtn = el('button', 'btn btn-primary', 'Add channel');
    var cancelBtn = el('button', 'btn btn-ghost', 'Cancel');
    cancelBtn.style.display = 'none';
    cancelBtn.onclick = resetForm;
    var actions = el('div', 'card-actions');
    actions.appendChild(saveBtn);
    actions.appendChild(cancelBtn);
    form.appendChild(actions);
    advanced.appendChild(form);
    card.appendChild(advanced);

    function resetForm() {
      editingId = null;
      extId.value = ''; token.value = ''; appSecret.value = ''; verifyToken.value = '';
      platform.value = 'messenger';
      token.placeholder = 'Access token';
      appSecret.placeholder = 'App secret (for webhook signature checks)';
      saveBtn.textContent = 'Add channel';
      cancelBtn.style.display = 'none';
      form.querySelector('h3').textContent = 'Add channel';
    }

    saveBtn.onclick = function () {
      var payload = {
        platform: platform.value,
        external_id: extId.value.trim(),
        access_token: token.value.trim(),
        app_secret: appSecret.value.trim(),
        verify_token: verifyToken.value.trim()
      };
      if (!payload.external_id) { toast('Page / Instagram / Phone ID is required', false); return; }
      saveBtn.disabled = true;
      var req = editingId
        ? api('PUT', '/api/bots/' + botId + '/channels/' + editingId, payload)
        : api('POST', '/api/bots/' + botId + '/channels', payload);
      req.then(function () {
        toast(editingId ? 'Channel updated' : 'Channel added', true);
        resetForm();
        loadList();
      }).catch(function (e) { toast(e.message, false); }).finally(function () { saveBtn.disabled = false; });
    };

    function loadList() {
      api('GET', '/api/bots/' + botId + '/channels').then(function (d) {
        renderList(d.channels || []);
      }).catch(function (e) { toast(e.message, false); });
    }

    function renderList(channels) {
      list.innerHTML = '';
      if (!channels.length) {
        list.appendChild(el('div', 'muted', owner ? 'No channels linked yet.' : 'None connected yet.'));
        return;
      }
      channels.forEach(function (ch) {
        var row = el('div', 'bot-card');
        row.style.marginTop = '12px';
        var head = el('div', 'bot-card-meta');
        head.innerHTML = '<span><b>' + esc(PLATFORM_LABELS[ch.platform] || ch.platform) + '</b></span>' +
          (owner ? '<span>ID ' + esc(ch.external_id) + '</span>' : '') +
          '<span class="badge ' + (ch.enabled ? 'badge-admin' : 'badge-member') + '">' + (ch.enabled ? 'enabled' : 'disabled') + '</span>';
        row.appendChild(head);
        if (owner) {
          var creds = el('div', 'bot-card-assistant');
          creds.textContent = 'Token: ' + (ch.has_token ? 'set' : 'missing') + ' · App secret: ' + (ch.has_app_secret ? 'set' : 'missing');
          row.appendChild(creds);
          var vt = el('div', 'bot-card-assistant');
          vt.innerHTML = 'Verify token: <code>' + esc(ch.verify_token) + '</code>';
          row.appendChild(vt);
        }
        var acts = el('div', 'card-actions');
        acts.style.marginTop = '8px';
        var edit = el('button', 'btn btn-ghost btn-sm', 'Edit');
        edit.onclick = function () {
          editingId = ch.id;
          advanced.open = true;
          platform.value = ch.platform;
          extId.value = ch.external_id;
          token.value = ''; appSecret.value = '';
          token.placeholder = ch.has_token ? 'Leave blank to keep current' : 'Access token';
          appSecret.placeholder = ch.has_app_secret ? 'Leave blank to keep current' : 'App secret';
          verifyToken.value = ch.verify_token || '';
          saveBtn.textContent = 'Save changes';
          cancelBtn.style.display = 'inline-flex';
          form.querySelector('h3').textContent = 'Edit channel';
          form.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
        };
        var toggle = el('button', 'btn btn-ghost btn-sm', ch.enabled ? 'Disable' : 'Enable');
        toggle.onclick = function () {
          api('PUT', '/api/bots/' + botId + '/channels/' + ch.id, { enabled: !ch.enabled })
            .then(function () { toast('Updated', true); loadList(); })
            .catch(function (e) { toast(e.message, false); });
        };
        var del = el('button', 'btn btn-danger btn-sm', 'Delete');
        del.onclick = function () {
          if (confirm('Remove this ' + (PLATFORM_LABELS[ch.platform] || ch.platform) + ' channel?')) {
            api('DELETE', '/api/bots/' + botId + '/channels/' + ch.id)
              .then(function () { toast('Removed', true); loadList(); })
              .catch(function (e) { toast(e.message, false); });
          }
        };
        acts.appendChild(edit); acts.appendChild(toggle); acts.appendChild(del);
        row.appendChild(acts);
        list.appendChild(row);
      });
    }

    loadList();
    return card;
  }

  // ---------- Editor ----------
  function viewEditor(botId) {
    var isNew = !botId;
    if (!canAdmin(state.user)) {
      var denied = el('div', 'container');
      var card = el('div', 'panel-card empty-state');
      card.innerHTML = '<strong>Only an admin on your team can change the chatbot.</strong>' +
        '<p>Ask them to make the change, or to make you an admin.</p>';
      denied.appendChild(card);
      return denied;
    }
    var container = el('div', 'container');
    var head = el('div', 'page-head');
    var hwrap = el('div');
    hwrap.innerHTML = '<h2>' + (isNew ? (isOwner(state.user) ? 'New Chatbot' : 'Set up your chatbot')
                                      : (isOwner(state.user) ? 'Edit Chatbot' : 'Your chatbot')) + '</h2>' +
      (isOwner(state.user) ? '' : '<p>It already knows your business details. Choose what ' +
        'it is called and how it says hello; the picture on the right shows what visitors see.</p>');
    head.appendChild(hwrap);
    var back = el('button', 'btn btn-ghost', '← Back');
    // "#/" dropped a client on Create, not back on the chatbot page they came from.
    back.onclick = function () { location.hash = '#/app/bots'; };
    head.appendChild(back);
    container.appendChild(head);

    var layout = el('div', 'editor-layout');
    var form = el('div', 'form-card');
    form.innerHTML = '<h3>Settings</h3>';

    function field(labelText, inputEl, hint) {
      var f = el('div', 'field');
      f.innerHTML = '<label>' + esc(labelText) + '</label>';
      f.appendChild(inputEl);
      if (hint) f.appendChild(el('div', 'hint', hint));
      return f;
    }

    var name = el('input');
    name.placeholder = isOwner(state.user) ? 'Client / business name' : 'e.g. Website chatbot';
    var assistant = el('input'); assistant.placeholder = 'e.g. Sunny';
    var brandRow = el('div', 'color-row');
    // A bot without its own colour inherits the Business details brand colour (the
    // public widget does this). The editor used to put that empty value into a colour
    // input, which shows black - and Save then stored #000000 over the inheritance.
    var colorSet = false;
    var inheritedColor = '#4f46e5';
    var color = el('input'); color.type = 'color'; color.value = inheritedColor;
    color.setAttribute('aria-label', 'Brand colour');
    var colorText = el('input'); colorText.placeholder = 'Uses your brand colour';
    colorText.setAttribute('aria-label', 'Brand colour code');
    colorText.style.maxWidth = '190px';
    color.oninput = function () { colorSet = true; colorText.value = color.value; syncPreview(); };
    colorText.oninput = function () {
      if (!colorText.value.trim()) { colorSet = false; color.value = inheritedColor; syncPreview(); return; }
      if (/^#[0-9a-fA-F]{6}$/.test(colorText.value)) {
        colorSet = true; color.value = colorText.value; syncPreview();
      }
    };
    api('GET', '/api/profile').then(function (d) {
      var brandColor = ((d && d.profile) || {}).brand_color;
      if (brandColor && /^#[0-9a-fA-F]{6}$/.test(brandColor)) {
        inheritedColor = brandColor;
        if (!colorSet) { color.value = inheritedColor; syncPreview(); }
      }
    }).catch(function () { /* keep the default */ });
    brandRow.appendChild(color); brandRow.appendChild(colorText);
    var logo = el('input'); logo.type = 'url'; logo.placeholder = 'https://… (optional)';
    var welcome = el('textarea'); welcome.placeholder = 'Hi! How can I help you today?'; welcome.style.minHeight = '64px';
    var kb = el('textarea');
    kb.placeholder = isOwner(state.user) ? 'Paste the knowledge base here…'
      : 'e.g. This month\u2019s offer, parking, how to book. Leave empty if your ' +
        'business details already cover it.';
    kb.style.minHeight = isOwner(state.user) ? '200px' : '120px';
    var prompt = el('textarea');
    prompt.placeholder = isOwner(state.user) ? 'Optional: custom AI instructions (leave blank for default)'
                                             : 'Leave empty unless you want it to sound a certain way';
    prompt.style.minHeight = '80px';
    var webhook = el('input'); webhook.type = 'url'; webhook.placeholder = 'https://hooks.zapier.com/… (optional)';

    var quickReplies = [];
    var chipList = el('div', 'chip-list');
    var chipInput = el('div', 'chip-input');
    var chipText = el('input'); chipText.placeholder = isOwner(state.user)
      ? 'Add a suggested question and press Enter' : 'e.g. What are your opening hours?';
    chipText.setAttribute('aria-label', 'Add a question visitors can tap');
    var chipAdd = el('button', 'btn btn-ghost btn-sm', 'Add');
    function renderChips() {
      chipList.innerHTML = '';
      quickReplies.forEach(function (q, i) {
        var c = el('div', 'chip');
        c.appendChild(document.createTextNode(q));
        var x = el('button', null, '×');
        x.onclick = function () { quickReplies.splice(i, 1); renderChips(); };
        c.appendChild(x);
        chipList.appendChild(c);
      });
    }
    function addChip(text) {
      var t = (text || '').trim();
      if (!t) return;
      quickReplies.push(t);
      renderChips();
      syncPreview();
    }
    chipAdd.onclick = function () { addChip(chipText.value); chipText.value = ''; };
    chipText.onkeydown = function (e) { if (e.key === 'Enter') { e.preventDefault(); addChip(chipText.value); chipText.value = ''; } };
    chipInput.appendChild(chipText); chipInput.appendChild(chipAdd);

    var plainBot = !isOwner(state.user);
    form.appendChild(field(plainBot ? 'What visitors call it' : 'Assistant name', assistant,
      plainBot ? 'Shown at the top of the chat. A first name feels friendly.' : ''));
    form.appendChild(field(plainBot ? 'Your own name for it (visitors never see this)' : 'Name', name));
    form.appendChild(field(plainBot ? 'Colour' : 'Brand color', brandRow));
    if (!plainBot) {
      form.appendChild(field('Logo URL', logo, 'Optional — otherwise initials are shown'));
    }
    form.appendChild(field(plainBot ? 'First message' : 'Welcome message', welcome));
    form.appendChild(field(plainBot ? 'Questions visitors can tap (optional)' : 'Suggested questions', chipList));
    form.appendChild(chipInput);
    if (isOwner(state.user)) {
      form.appendChild(field('Knowledge base', kb, 'The AI answers ONLY from this text.'));
      form.appendChild(field('AI personality (optional)', prompt));
      form.appendChild(field('Webhook URL', webhook, 'Optional — the AI posts its WEBHOOK_PAYLOAD here (instruct it via the knowledge base)'));
    } else {
      form.appendChild(field('Anything extra it should know? (optional)', kb,
        'It already answers from your business details. Add only what is not in them.'));
      var advancedBot = moreOptions('More options',
        'Picture, personality and connecting to other apps', null);
      advancedBot.body.appendChild(field('Picture (optional)', logo,
        'A web address of an image. Leave blank to show initials.'));
      advancedBot.body.appendChild(field('Personality (optional)', prompt,
        'For example: friendly and short, always offers to book a call.'));
      advancedBot.body.appendChild(field('Send conversations to another app (optional)', webhook,
        'A web address from a tool like Zapier. Leave blank if you are not sure.'));
      form.appendChild(advancedBot.node);
    }

    var save = el('button', 'btn btn-primary', plainBot
      ? (isNew ? 'Create my chatbot' : 'Save changes')
      : (isNew ? 'Create Chatbot' : 'Save Changes'));
    save.onclick = saveFn;
    form.appendChild(save);
    layout.appendChild(form);

    var pane = el('div', 'preview-pane');
    var frame = el('div', 'preview-frame');
    pane.appendChild(frame);
    pane.appendChild(el('div', 'preview-note', 'How it looks on your website'));
    layout.appendChild(pane);
    container.appendChild(layout);

    if (!isNew) {
      container.appendChild(buildChannelsPanel(botId));
    } else {
      var channelNote = el('div', 'muted');
      channelNote.style.marginTop = '16px';
      channelNote.textContent = plainBot
        ? 'After you create it, you can put it on your website and have Instagram, ' +
          'Messenger and WhatsApp connected.'
        : 'Save this chatbot first, then you can connect Meta channels.';
      container.appendChild(channelNote);
    }

    var currentBot = { name: '', assistant_name: 'Assistant', brand_color: '#4f46e5', logo_url: '', welcome_message: '', quick_replies: [], knowledge_base: '', system_prompt: '' };

    function syncPreview() {
      currentBot.name = name.value;
      currentBot.assistant_name = assistant.value;
      currentBot.brand_color = colorSet ? color.value : inheritedColor;
      currentBot.logo_url = logo.value;
      currentBot.welcome_message = welcome.value;
      currentBot.quick_replies = quickReplies;
      renderPreview();
    }

    function renderPreview() {
      var b = currentBot;
      var c = b.brand_color || '#4f46e5';
      frame.innerHTML =
        '<div style="position:absolute;right:16px;bottom:16px;width:60px;height:60px;border-radius:50%;background:' + esc(c) + ';box-shadow:0 8px 24px rgba(0,0,0,.25)"></div>' +
        '<div style="position:absolute;right:16px;bottom:92px;width:320px;max-width:calc(100% - 32px);background:#fff;border-radius:14px;overflow:hidden;box-shadow:0 20px 50px rgba(0,0,0,.25);font-size:13px">' +
          '<div style="background:' + esc(c) + ';color:#fff;padding:12px 14px;font-weight:600">' + esc(b.assistant_name || 'Assistant') + '</div>' +
          '<div style="padding:14px;background:#f8fafc;min-height:120px">' +
            '<div style="background:#fff;border:1px solid #e5e7eb;border-radius:10px;padding:8px 10px;max-width:88%">' + esc(b.welcome_message || 'Hi! How can I help you?') + '</div>' +
            (b.quick_replies && b.quick_replies.length ? '<div style="margin-top:10px;display:flex;flex-wrap:wrap;gap:6px">' + b.quick_replies.map(function (q) { return '<span style="background:#eef2ff;color:#4338ca;padding:4px 9px;border-radius:999px;font-size:11px">' + esc(q) + '</span>'; }).join('') + '</div>' : '') +
          '</div>' +
          '<div style="padding:10px;border-top:1px solid #e5e7eb"><div style="border:1px solid #e5e7eb;border-radius:8px;padding:8px 10px;color:#6b7280">Type your message…</div></div>' +
        '</div>';
    }

    if (isNew) {
      // A client's first chatbot starts filled in: their business name, a hello that
      // works. They can press Create straight away or change anything first.
      if (plainBot) {
        var business = (state.user.org && state.user.org.name) || '';
        name.value = business ? business + ' website chatbot' : 'Website chatbot';
        welcome.value = 'Hi! How can I help you today?';
        currentBot.name = name.value;
        currentBot.welcome_message = welcome.value;
      }
      renderPreview();
    } else {
      api('GET', '/api/bots/' + botId).then(function (d) {
        var b = d.bot;
        name.value = b.name; assistant.value = b.assistant_name;
        colorSet = !!(b.brand_color || '').trim();
        color.value = colorSet ? b.brand_color : inheritedColor;
        colorText.value = colorSet ? b.brand_color : '';
        logo.value = b.logo_url; welcome.value = b.welcome_message; kb.value = b.knowledge_base; prompt.value = b.system_prompt;
        webhook.value = b.webhook_url || '';
        quickReplies = (b.quick_replies || []).slice(); renderChips();
        currentBot = b;
        currentBot.brand_color = colorSet ? b.brand_color : inheritedColor;
        renderPreview();
      }).catch(function (e) { toast(e.message, false); location.hash = '#/app/bots'; });
    }

    [name, assistant, logo, welcome, kb, prompt].forEach(function (i) { i.oninput = syncPreview; });

    function saveFn() {
      var payload = {
        name: name.value.trim(),
        assistant_name: assistant.value.trim(),
        // Empty keeps inheriting the business brand colour.
        brand_color: colorSet ? color.value : '',
        logo_url: logo.value.trim(),
        welcome_message: welcome.value.trim(),
        quick_replies: quickReplies,
        knowledge_base: kb.value,
        system_prompt: prompt.value.trim(),
        webhook_url: webhook.value.trim()
      };
      if (plainBot && !payload.name) payload.name = payload.assistant_name || 'Website chatbot';
      if (!payload.name) { toast('Name is required', false); return; }
      save.disabled = true;
      var req = isNew ? api('POST', '/api/bots', payload) : api('PUT', '/api/bots/' + botId, payload);
      req.then(function (d) {
        toast(isNew ? (plainBot ? 'Your chatbot is ready' : 'Chatbot created') : 'Saved', true);
        // A client's next step is on the chatbot card: put it on the website.
        if (isNew) location.hash = plainBot ? '#/app/bots' : '#/bot/' + d.bot.id;
        else render();
      }).catch(function (e) { toast(e.message, false); }).finally(function () { save.disabled = false; });
    }

    return container;
  }

  // ---------- Stats ----------
  function viewStats(botId) {
    var container = el('div', 'container');
    var head = el('div', 'page-head');
    head.innerHTML = isOwner(state.user) ? '<div><h2>Bot stats</h2></div>'
      : '<div><h2>How busy your chatbot has been</h2><p>How many people it talked to, ' +
        'and what they ask most.</p></div>';
    var back = el('button', 'btn btn-ghost', '← Back');
    back.onclick = function () {
      location.hash = isOwner(state.user) ? '#/bot/' + botId : '#/app/bots';
    };
    head.appendChild(back);
    container.appendChild(head);

    var loading = el('div', 'empty-state', 'Loading…');
    container.appendChild(loading);

    api('GET', '/api/bots/' + botId + '/stats').then(function (d) {
      loading.remove();
      var grid = el('div', 'stats-grid');
      grid.innerHTML =
        '<div class="stat-card"><div class="stat-value">' + d.total_messages + '</div><div class="stat-label">Total messages</div></div>' +
        '<div class="stat-card"><div class="stat-value">' + d.total_conversations + '</div><div class="stat-label">Conversations</div></div>';
      container.appendChild(grid);

      var chartCard = el('div', 'panel-card');
      chartCard.appendChild(el('h3', null, 'Messages — last 14 days'));
      var bars = el('div', 'bars');
      if (!d.messages_per_day.length) {
        chartCard.appendChild(el('div', 'muted', 'No messages yet.'));
      } else {
        var max = 1;
        d.messages_per_day.forEach(function (r) { if (r.count > max) max = r.count; });
        d.messages_per_day.forEach(function (r) {
          var bar = el('div', 'bar');
          bar.style.height = Math.max(2, Math.round((r.count / max) * 100)) + '%';
          bar.title = r.date + ': ' + r.count;
          bar.appendChild(el('span', null, (r.date || '').slice(5)));
          bars.appendChild(bar);
        });
        chartCard.appendChild(bars);
      }
      container.appendChild(chartCard);

      var topCard = el('div', 'panel-card');
      topCard.appendChild(el('h3', null, 'Most-asked questions'));
      if (!d.top_questions.length) {
        topCard.appendChild(el('div', 'muted', 'No questions recorded yet.'));
      } else {
        d.top_questions.forEach(function (q) {
          var row = el('div', 'top-item');
          row.innerHTML = '<span>' + esc(q.question) + '</span><span class="count">' + q.count + '×</span>';
          topCard.appendChild(row);
        });
      }
      container.appendChild(topCard);
    }).catch(function (e) { loading.textContent = e.message; });

    return container;
  }

  // ---------- People ----------
  // The same table serves the agency directory and a client's Team page. The only
  // difference is whether the row carries a client and whether the owner role is an
  // option. The server enforces the same split; this is not the security boundary.
  function personRoleLabel(role) {
    if (role === 'owner' || role === 'admin') return 'Agency owner';
    var client = !!state.user && !isOwner(state.user);
    if (role === 'client_admin') return client ? 'Admin' : 'Client admin';
    if (role === 'member' || role === 'client_member') return client ? 'Team member' : 'Member';
    return String(role || '').replace(/_/g, ' ');
  }

  function personRoleBadge(role) {
    return '<span class="badge ' + (role === 'member' || role === 'client_member'
      ? 'badge-member' : 'badge-admin') + '">' + esc(personRoleLabel(role)) + '</span>';
  }

  function personStatusBadge(status) {
    var paused = status === 'suspended';
    return '<span class="badge ' + (paused ? 'badge-danger' : 'badge-success') + '">' +
      (paused ? 'Suspended' : 'Active') + '</span>';
  }

  function linkModal(title, message, link, failed) {
    var backdrop = el('div', 'modal-backdrop');
    var modal = el('div', 'modal');
    modal.appendChild(el('h3', null, title));
    modal.appendChild(el('p', failed ? 'form-error' : 'muted', message));
    if (link) {
      // The database only keeps a hash, so this is the only moment the link exists.
      var input = el('input');
      input.value = link;
      input.readOnly = true;
      modal.appendChild(input);
      var copy = el('button', 'btn btn-primary', 'Copy link');
      copy.onclick = function () { copyText(link, copy); };
      modal.appendChild(copy);
    }
    var close = el('button', 'btn btn-ghost', 'Close');
    close.onclick = function () { backdrop.remove(); };
    modal.appendChild(close);
    backdrop.appendChild(modal);
    backdrop.onclick = function (e) { if (e.target === backdrop) backdrop.remove(); };
    document.body.appendChild(backdrop);
  }

  function personModal(person, platformMode, orgs, onSaved, fixedOrgId) {
    var isEdit = !!(person && person.id);
    var fixedOrg = fixedOrgId !== undefined && fixedOrgId !== null && fixedOrgId !== '';
    var roleOptions = platformMode && !fixedOrg
      ? [{ value: 'owner', label: 'Agency owner' },
         { value: 'client_admin', label: 'Client admin' },
         { value: 'member', label: 'Member' }]
      : (isOwner(state.user)
        ? [{ value: 'client_admin', label: 'Client admin' },
           { value: 'member', label: 'Member' }]
        : [{ value: 'client_admin', label: 'Admin (can change everything)' },
           { value: 'member', label: 'Team member (can create and view)' }]);
    var fields = [
      { name: 'name', label: 'Name', value: isEdit ? person.name : '' },
      { name: 'email', label: 'Email', type: 'email', value: isEdit ? person.email : '' }
    ];
    if (!isEdit) {
      fields.push({ name: 'password', label: 'Initial password', type: 'password',
        help: 'At least 8 characters. They can change it after signing in.' });
    }
    fields.push({ name: 'role', label: 'Role', type: 'select', options: roleOptions,
      value: isEdit ? person.role : 'member' });
    if (platformMode && !fixedOrg) {
      fields.push({
        name: 'org_id', label: 'Client', type: 'select',
        options: [{ value: '', label: 'No client (agency)' }].concat(
          (orgs || []).map(function (o) { return { value: String(o.id), label: o.name }; })
        ),
        value: isEdit && person.org_id ? String(person.org_id) : '',
        help: 'Agency owners have no client. Client roles need a workspace.'
      });
    }
    formModal(isEdit ? 'Edit person' : 'Add person', fields, function (data, fail, ok) {
      var payload = { name: data.name, email: data.email, role: data.role };
      if (!isEdit) payload.password = data.password;
      if (platformMode) {
        if (fixedOrg) {
          payload.org_id = fixedOrgId;
        } else {
          if (data.role !== 'owner' && !data.org_id) {
            fail('Choose a client for a client-admin or member account.');
            return;
          }
          payload.org_id = data.role === 'owner' ? null : (data.org_id || null);
        }
      }
      var url = platformMode ? '/api/platform/users' : '/api/users';
      if (isEdit) url += '/' + person.id;
      api(isEdit ? 'PUT' : 'POST', url, payload).then(function () {
        ok();
        toast(isEdit ? 'Person updated' : 'Person added', true);
        onSaved();
      }).catch(function (e) { fail(e.message); });
    }, isEdit ? 'Save changes' : 'Add person');
  }

  function passwordModal(person, platformMode, onSaved) {
    formModal('Reset password for ' + person.name, [
      { name: 'new_password', label: 'New password', type: 'password',
        help: 'At least 8 characters. They will use it the next time they sign in.' }
    ], function (data, fail, ok) {
      var url = (platformMode ? '/api/platform/users/' : '/api/users/') +
        person.id + '/password';
      api('POST', url, { new_password: data.new_password }).then(function () {
        ok();
        toast('Password reset', true);
        if (onSaved) onSaved();
      }).catch(function (e) { fail(e.message); });
    }, 'Reset password');
  }

  function changePersonStatus(person, platformMode, onSaved) {
    var next = person.status === 'active' ? 'suspended' : 'active';
    if (next === 'suspended' && !confirm('Suspend ' + person.email +
        '? They will be signed out and cannot sign in until re-enabled.')) return;
    var base = platformMode ? '/api/platform/users/' : '/api/users/';
    api('POST', base + person.id + '/status', { status: next }).then(function () {
      toast(next === 'active' ? 'Person re-enabled' : 'Person suspended', true);
      onSaved();
    }).catch(function (e) { toast(e.message, false); });
  }

  function removePerson(person, platformMode, onSaved) {
    if (!confirm('Remove ' + person.email + '? This cannot be undone.')) return;
    var base = platformMode ? '/api/platform/users/' : '/api/users/';
    api('DELETE', base + person.id).then(function () {
      toast('Person removed', true);
      onSaved();
    }).catch(function (e) { toast(e.message, false); });
  }

  function peopleTable(users, platformMode, orgs, onChanged, fixedOrgId) {
    var fixedOrg = fixedOrgId !== undefined && fixedOrgId !== null && fixedOrgId !== '';
    var showClient = platformMode && !fixedOrg;
    var table = el('table', 'table people-table');
    table.innerHTML = '<thead><tr><th>Name</th><th>Email</th><th>Role</th>' +
      (showClient ? '<th>Client</th>' : '') +
      '<th>Status</th><th>Last login</th><th></th></tr></thead>';
    var tbody = el('tbody');
    if (!users.length) {
      var empty = el('tr');
      empty.innerHTML = '<td colspan="' + (showClient ? 7 : 6) +
        '" class="muted">No people match this view.</td>';
      tbody.appendChild(empty);
    }
    users.forEach(function (u) {
      var tr = el('tr');
      var isSelf = !!state.user && u.id === state.user.id;
      tr.innerHTML = '<td><strong>' + esc(u.name) + '</strong>' +
        (isSelf ? ' <span class="muted">(you)</span>' : '') + '</td>' +
        '<td>' + esc(u.email) + '</td>' +
        '<td>' + personRoleBadge(u.role) + '</td>' +
        (showClient ? '<td class="muted">' + esc(u.org_name || 'Agency') + '</td>' : '') +
        '<td>' + personStatusBadge(u.status) + '</td>' +
        '<td class="muted">' + (u.last_login_at ? esc(shortTime(u.last_login_at)) : 'Never') + '</td>';
      var td = el('td', 'row-actions');
      var edit = el('button', 'btn btn-ghost btn-sm', 'Edit');
      edit.onclick = function () {
        personModal(u, platformMode, orgs || [], onChanged, fixedOrgId);
      };
      td.appendChild(edit);
      var pw = el('button', 'btn btn-ghost btn-sm', 'Reset password');
      pw.onclick = function () { passwordModal(u, platformMode, onChanged); };
      td.appendChild(pw);
      var toggle = el('button', 'btn btn-ghost btn-sm',
        u.status === 'active' ? 'Disable' : 'Enable');
      toggle.onclick = function () { changePersonStatus(u, platformMode, onChanged); };
      // Nobody means to lock themselves out with one click on their own row.
      if (!isSelf) td.appendChild(toggle);
      if (!state.user || u.id !== state.user.id) {
        var del = el('button', 'btn btn-danger btn-sm', 'Remove');
        del.onclick = function () { removePerson(u, platformMode, onChanged); };
        td.appendChild(del);
      }
      tr.appendChild(td);
      tbody.appendChild(tr);
    });
    table.appendChild(tbody);
    return table;
  }

  function inviteRows(invites, orgs, onChanged) {
    var wrap = el('div');
    if (!invites.length) {
      wrap.appendChild(el('p', 'muted', 'No pending invitations.'));
      return wrap;
    }
    var table = el('table', 'table');
    table.innerHTML = '<thead><tr><th>Email</th><th>Role</th>' +
      (orgs ? '<th>Client</th>' : '') + '<th>Status</th><th>Expires</th><th></th></tr></thead>';
    var tbody = el('tbody');
    var names = {};
    (orgs || []).forEach(function (o) { names[o.id] = o.name; });
    invites.forEach(function (invite) {
      var tr = el('tr');
      tr.innerHTML = '<td>' + esc(invite.email) + '</td>' +
        '<td>' + personRoleBadge(invite.role) + '</td>' +
        (orgs ? '<td class="muted">' + esc(names[invite.org_id] || '—') + '</td>' : '') +
        '<td><span class="badge">' + esc(invite.status) + '</span></td>' +
        '<td class="muted">' + esc((invite.expires_at || '').slice(0, 10)) + '</td>';
      var td = el('td', 'row-actions');
      if (invite.status !== 'accepted') {
        var resend = el('button', 'btn btn-ghost btn-sm', 'Resend');
        resend.onclick = function () {
          resend.disabled = true;
          api('POST', '/api/invites/' + invite.id + '/resend', {}).then(function (res) {
            linkModal('New link', 'Emailed to ' + res.invite.email + '.', res.link, false);
            onChanged();
          }).catch(function (e) {
            var body = e.data || {};
            if (body.link) {
              linkModal('Email not sent', e.message, body.link, true);
              onChanged();
            } else {
              toast(e.message, false);
              resend.disabled = false;
            }
          });
        };
        td.appendChild(resend);
        if (invite.status === 'pending') {
          var revoke = el('button', 'btn btn-danger btn-sm', 'Revoke');
          revoke.onclick = function () {
            api('POST', '/api/invites/' + invite.id + '/revoke', {}).then(onChanged)
              .catch(function (e) { toast(e.message, false); });
          };
          td.appendChild(revoke);
        }
      } else {
        td.appendChild(el('span', 'muted',
          'accepted ' + (invite.accepted_at || '').slice(0, 10)));
      }
      tr.appendChild(td);
      tbody.appendChild(tr);
    });
    table.appendChild(tbody);
    wrap.appendChild(table);
    return wrap;
  }

  function invitePersonModal(platformMode, orgs, defaultOrgId, onSaved) {
    var fields = [
      { name: 'email', label: 'Email address', type: 'email' },
      { name: 'name', label: 'Their name (optional)' },
      { name: 'role', label: 'Role', type: 'select',
        options: isOwner(state.user)
          ? [{ value: 'client_admin', label: 'Client admin' },
             { value: 'member', label: 'Member' }]
          : [{ value: 'client_admin', label: 'Admin (can change everything)' },
             { value: 'member', label: 'Team member (can create and view)' }] }
    ];
    if (platformMode) {
      fields.push({
        name: 'org_id', label: 'Client', type: 'select',
        options: [{ value: '', label: 'Choose a client…' }].concat(
          (orgs || []).map(function (o) {
            return { value: String(o.id), label: o.name };
          })
        ),
        value: defaultOrgId ? String(defaultOrgId) : ''
      });
    }
    formModal('Invite someone', fields, function (data, fail, ok) {
      var payload = { email: data.email, name: data.name, role: data.role };
      if (platformMode) {
        if (!data.org_id) { fail('Choose a client to invite.'); return; }
        payload.org_id = data.org_id;
      }
      api('POST', '/api/invites', payload).then(function (res) {
        ok();
        linkModal('Invitation sent', 'Emailed to ' + res.invite.email + '.', res.link, false);
        onSaved();
      }).catch(function (e) {
        var body = e.data || {};
        if (body.invite) {
          ok();
          linkModal('Invitation created, email not sent', e.message, body.link, true);
          onSaved();
        } else {
          fail(e.message);
        }
      });
    }, 'Send invitation');
  }

  function viewUsers() {
    var container = el('div', 'container');
    var head = el('div', 'page-head');
    head.innerHTML = '<div><h2>Team</h2><p>' + (isOwner(state.user)
      ? 'People who can sign in to this workspace.'
      : 'The people who can sign in and work on your account.') + '</p></div>';
    var actions = el('div', 'page-actions');
    // A client invites people: the person picks their own password from the email link.
    // Typing a password for somebody else (and then telling it to them) is the operator's
    // support path, so "+ Add person" stays on the agency side only.
    if (isOwner(state.user)) {
      var add = el('button', 'btn btn-primary', '+ Add person');
      add.onclick = function () { personModal(null, false, [], load); };
      actions.appendChild(add);
    }
    var invite = el('button', isOwner(state.user) ? 'btn btn-ghost' : 'btn btn-primary',
      isOwner(state.user) ? 'Invite someone' : '+ Invite someone');
    invite.onclick = function () { invitePersonModal(false, [], null, load); };
    actions.appendChild(invite);
    head.appendChild(actions);
    container.appendChild(head);

    var people = [];
    var invites = [];
    var search = el('input');
    search.type = 'search';
    search.placeholder = 'Search team by name or email';
    search.className = 'search-input';
    var role = el('select');
    role.innerHTML = '<option value="">All roles</option>' +
      '<option value="client_admin">Admins</option><option value="member">Team members</option>';
    var status = el('select');
    status.innerHTML = '<option value="">All statuses</option>' +
      '<option value="active">Active</option><option value="suspended">Suspended</option>';
    var bar = el('div', 'chip-input filter-bar');
    bar.appendChild(search); bar.appendChild(role); bar.appendChild(status);
    // Search and filters earn their row once the list is long; over two people they
    // were three empty boxes above one name.
    bar.hidden = true;
    container.appendChild(bar);

    var body = el('div', 'mt');
    var inviteBox = el('div', 'mt');
    container.appendChild(body);
    container.appendChild(inviteBox);

    function draw() {
      var needle = (search.value || '').trim().toLowerCase();
      var shown = people.filter(function (u) {
        if (needle && (u.name + ' ' + u.email).toLowerCase().indexOf(needle) === -1) return false;
        if (role.value && u.role !== role.value) return false;
        if (status.value && u.status !== status.value) return false;
        return true;
      });
      body.innerHTML = '';
      body.appendChild(peopleTable(shown, false, [], load));
      inviteBox.innerHTML = '';
      // A client with nobody invited does not need an empty section about invitations.
      if (!invites.length && !isOwner(state.user)) {
        if (people.length < 2) {
          inviteBox.appendChild(el('p', 'muted', 'Working with someone else? Invite them ' +
            'and they get their own sign-in. You choose whether they can change ' +
            'everything or only create and view.'));
        }
        return;
      }
      var heading = el('div', 'page-head');
      heading.innerHTML = '<div><h3>' + (isOwner(state.user) ? 'Pending invitations'
        : 'Invitations waiting for an answer') + '</h3><p class="muted">' +
        (isOwner(state.user) ? 'Each link works once. Resending retires the previous link.'
          : 'Each invitation link works once. Send it again if it got lost.') + '</p></div>';
      inviteBox.appendChild(heading);
      inviteBox.appendChild(inviteRows(invites, null, load));
    }

    function load() {
      api('GET', '/api/users').then(function (d) {
        people = d.users || [];
        bar.hidden = people.length < 6;
        draw();
      }).catch(function (e) { toast(e.message, false); });
      api('GET', '/api/invites').then(function (d) {
        invites = d.invites || [];
        draw();
      }).catch(function () { /* Team still works if invitations are unavailable */ });
    }
    search.oninput = draw;
    role.onchange = draw;
    status.onchange = draw;
    load();
    return container;
  }

  // ---------- Conversations ----------
  function fmtDate(s) {
    if (!s) return '';
    var d = new Date(s.replace(' ', 'T') + 'Z');
    return isNaN(d.getTime()) ? s : d.toLocaleString();
  }

  // A server timestamp ("YYYY-MM-DD HH:MM:SS", UTC) as a Date, or null.
  function parseStamp(value) {
    if (!value) return null;
    var text = String(value).trim().replace(' ', 'T');
    var d = new Date(/[zZ]|[+-]\d\d:?\d\d$/.test(text) ? text : text + 'Z');
    return isNaN(d.getTime()) ? null : d;
  }

  // Short, human time in the viewer's own time zone: "just now", "3h ago",
  // "Yesterday", "4d ago", then a local date such as "3 Dec" or "3 Dec 2025".
  function shortTime(value) {
    if (!value) return '';
    var d = parseStamp(value);
    if (!d) return String(value).slice(0, 10);
    var minutes = Math.floor((Date.now() - d.getTime()) / 60000);
    if (minutes < 1) return 'just now';
    if (minutes < 60) return minutes + 'm ago';
    var hours = Math.floor(minutes / 60);
    if (hours < 24) return hours + 'h ago';
    var days = Math.floor(hours / 24);
    if (days === 1) return 'Yesterday';
    if (days < 7) return days + 'd ago';
    try {
      var sameYear = d.getFullYear() === new Date().getFullYear();
      return d.toLocaleDateString(undefined, sameYear
        ? { day: 'numeric', month: 'short' }
        : { day: 'numeric', month: 'short', year: 'numeric' });
    } catch (e) {
      return String(value).slice(0, 10);
    }
  }

  function viewConversations(botId) {
    var container = el('div', 'container');
    var head = el('div', 'page-head');
    head.innerHTML = '<div><h2>' + (isOwner(state.user) ? 'Conversations' : 'Chatbot conversations') +
      '</h2><p>What visitors asked your chatbot, newest first.</p></div>';
    // Back to the list of chatbots - unless there is only one, in which case that list
    // is skipped entirely, so "back" means the chatbot itself.
    var back = el('button', 'btn btn-ghost', isOwner(state.user) ? '\u2190 Chatbots' : 'Chatbot settings');
    back.onclick = function () { location.hash = '#/app/bots'; };
    head.appendChild(back);
    container.appendChild(head);

    var allBtn = el('button', 'btn btn-primary btn-sm', 'All');
    var leadsBtn = el('button', 'btn btn-ghost btn-sm',
      isOwner(state.user) ? 'Leads only' : 'Left their details');
    var showLeadsOnly = false;
    var filterBar = el('div');
    filterBar.style.cssText = 'display:flex;gap:8px;margin-bottom:16px;';
    function setFilter(leads) {
      showLeadsOnly = leads;
      allBtn.className = 'btn ' + (leads ? 'btn-ghost' : 'btn-primary') + ' btn-sm';
      leadsBtn.className = 'btn ' + (leads ? 'btn-primary' : 'btn-ghost') + ' btn-sm';
      renderList();
    }
    allBtn.onclick = function () { setFilter(false); };
    leadsBtn.onclick = function () { setFilter(true); };
    filterBar.appendChild(allBtn);
    filterBar.appendChild(leadsBtn);
    container.appendChild(filterBar);

    var listEl = el('div');
    container.appendChild(listEl);
    var conversations = [];

    function renderList() {
      listEl.innerHTML = '';
      var shown = showLeadsOnly ? conversations.filter(function (c) { return c.lead; }) : conversations;
      if (!shown.length) {
        var empty = el('div', 'empty-state');
        empty.innerHTML = '<div class="big">' + icon('chat') + '</div>' +
          '<strong>' + (showLeadsOnly ? 'No leads captured yet.' : 'No conversations yet.') +
          '</strong>' +
          '<p>' + (showLeadsOnly
            ? 'When someone shares their details in a chat, they will appear here.'
            : (isOwner(state.user)
              ? 'They appear here as soon as someone talks to one of your chatbots.'
              : 'Every chat a visitor has with your chatbot is saved here, so you can ' +
                'see what people ask and who left their details.')) + '</p>';
        listEl.appendChild(empty);
        return;
      }
      shown.forEach(function (c) {
        var card = el('div', 'bot-card');
        var meta = el('div', 'bot-card-meta');
        meta.innerHTML = '<span>' + esc(shortTime(c.last_at)) + '</span><span>' +
          c.message_count + (c.message_count === 1 ? ' message' : ' messages') + '</span>';
        card.appendChild(meta);
        if (c.lead) {
          var lead = el('div', 'bot-card-assistant');
          lead.innerHTML = '<b>Lead:</b> ' + esc(c.lead.name || '(no name)') + ' &middot; ' + esc(c.lead.email);
          card.appendChild(lead);
        }
        var leadInfo = c.lead;
        var preview = el('div', 'muted');
        preview.textContent = c.preview || '(no message)';
        preview.style.fontSize = '13px';
        card.appendChild(preview);
        var actions = el('div', 'card-actions');
        var view = el('button', 'btn btn-ghost btn-sm', 'Read conversation');
        view.onclick = function () { showTranscript(botId, c.conversation_id); };
        actions.appendChild(view);
        // A lead found in a chat is only useful once it is in Contacts.
        if (leadInfo && leadInfo.email && knownEmails[String(leadInfo.email).toLowerCase()]) {
          var known = el('button', 'btn btn-ghost btn-sm', 'In contacts');
          known.disabled = true;
          actions.appendChild(known);
        } else if (leadInfo && leadInfo.email) {
          var keep = el('button', 'btn btn-primary btn-sm', 'Add to contacts');
          keep.onclick = function () {
            keep.disabled = true;
            api('POST', '/api/contacts', {
              name: leadInfo.name || '', email: leadInfo.email,
              notes: 'From a chatbot conversation: ' + (c.preview || '').slice(0, 200)
            }).then(function () {
              knownEmails[String(leadInfo.email).toLowerCase()] = true;
              keep.textContent = 'In contacts';
              toast((leadInfo.name || leadInfo.email) + ' added to Contacts', true);
            }).catch(function (e) { keep.disabled = false; toast(e.message, false); });
          };
          actions.appendChild(keep);
        }
        card.appendChild(actions);
        listEl.appendChild(card);
      });
    }

    // Contacts has no duplicate check, so the list knows which leads are already in it.
    var knownEmails = {};
    Promise.all([
      api('GET', '/api/bots/' + botId + '/conversations'),
      api('GET', '/api/contacts?limit=500').catch(function () { return {}; })
    ]).then(function (results) {
      ((results[1] || {}).contacts || []).forEach(function (row) {
        if (row.email) knownEmails[String(row.email).toLowerCase()] = true;
      });
      conversations = results[0].conversations || [];
      renderList();
    }).catch(function (e) { toast(e.message, false); });

    return container;
  }

  function showTranscript(botId, convId) {
    var backdrop = el('div', 'modal-backdrop');
    var modal = el('div', 'modal');
    modal.style.maxWidth = '640px';
    modal.appendChild(el('h3', null, 'Conversation'));
    var body = el('div');
    body.style.cssText = 'max-height:60vh;overflow-y:auto;padding:8px 0;';
    body.appendChild(el('div', 'muted', 'Loading…'));
    modal.appendChild(body);
    var actions = el('div', 'modal-actions');
    var close = el('button', 'btn btn-ghost', 'Close');
    close.onclick = function () { backdrop.remove(); };
    actions.appendChild(close);
    modal.appendChild(actions);
    backdrop.appendChild(modal);
    backdrop.onclick = function (e) { if (e.target === backdrop) backdrop.remove(); };
    document.body.appendChild(backdrop);

    api('GET', '/api/bots/' + botId + '/conversations/' + convId).then(function (d) {
      body.innerHTML = '';
      (d.messages || []).forEach(function (m) {
        var row = el('div');
        row.style.marginBottom = '10px';
        var label = el('div', 'bot-card-assistant', (m.role === 'user' ? 'Visitor' : 'Bot') + ' · ' + fmtDate(m.created_at));
        label.style.fontSize = '11px';
        var content = el('div');
        content.textContent = m.content;
        content.style.cssText = 'margin-top:3px;padding:8px 11px;border-radius:10px;font-size:14px;line-height:1.45;white-space:pre-wrap;' + (m.role === 'user' ? 'background:#eef2ff;color:#3730a3;' : 'background:#f3f4f6;color:#1f2937;');
        row.appendChild(label);
        row.appendChild(content);
        body.appendChild(row);
      });
    }).catch(function (e) {
      body.innerHTML = '';
      body.appendChild(el('div', 'muted', e.message));
    });
  }

  // ---------- Settings (operator-managed configuration) ----------
  function sourceBadge(field) {
    if (field.readonly) return '<span class="badge badge-status">.env</span>';
    if (field.source === 'panel') return '<span class="badge badge-done">panel</span>';
    if (field.source === 'environment') return '<span class="badge badge-status">environment</span>';
    return '<span class="badge badge-status">unset</span>';
  }

  function boolFrom(value) {
    var low = String(value == null ? '' : value).trim().toLowerCase();
    return low === '1' || low === 'true' || low === 'yes' || low === 'on';
  }

  function fieldInput(field) {
    var input;
    if (field.kind === 'choice') {
      input = el('select');
      (field.choices || []).forEach(function (value) {
        var opt = el('option', null, value);
        opt.value = value;
        if (value === field.value) opt.selected = true;
        input.appendChild(opt);
      });
    } else if (field.kind === 'bool') {
      input = el('input');
      input.type = 'checkbox';
      // A switch nobody has touched shows what is really in effect. Showing it as off meant
      // that saving anything else in the group silently turned it off.
      input.checked = boolFrom(field.source === 'unset' ? field.default : field.value);
      input.setAttribute('data-initial', input.checked ? '1' : '0');
    } else {
      input = el('input');
      if (field.kind === 'int') { input.type = 'number'; input.min = '0'; }
      else input.type = field.secret ? 'password' : 'text';
      if (field.secret) {
        // Never pre-fill a secret: a blank box means "leave it as it is".
        input.placeholder = field.set ? ('saved ' + (field.preview || '')) : 'not set';
        input.autocomplete = 'new-password';
      } else {
        input.value = field.value == null ? '' : field.value;
      }
    }
    if (field.readonly) input.disabled = true;
    return input;
  }

  function clientSettingsCard(group, orgId, refresh) {
    var card = el('div', 'panel-card settings-group');
    var head = el('div', 'settings-group-head');
    head.innerHTML = '<span class="settings-icon">' + icon(group.icon || 'mail') +
      '</span><div><h3>' + esc(group.label) + '</h3><div class="muted">' +
      esc(group.blurb || '') + '</div></div>';
    card.appendChild(head);

    var inputs = {};
    (group.fields || []).forEach(function (field) {
      var row = el('div', 'settings-row');
      var label = el('label', 'settings-label');
      label.setAttribute('for', 'set-' + field.key);
      label.innerHTML = '<span class="settings-name">' + esc(field.label) + '</span>';
      row.appendChild(label);

      var right = el('div', 'settings-input');
      var input = fieldInput(field);
      input.id = 'set-' + field.key;
      inputs[field.key] = input;
      right.appendChild(input);
      row.appendChild(right);
      if (field.help) row.appendChild(el('div', 'hint', field.help));
      card.appendChild(row);
    });

    var actions = el('div', 'card-actions');
    var save = el('button', 'btn btn-primary btn-sm', 'Save');
    save.type = 'button';
    save.onclick = function () { saveGroup(group, inputs, refresh, orgId); };
    actions.appendChild(save);
    if (group.test) {
      var test = el('button', 'btn btn-ghost btn-sm', 'Test connection');
      test.type = 'button';
      test.onclick = function () {
        test.disabled = true;
        api('POST', '/api/settings/test/' + group.id,
            orgId ? { org_id: orgId } : undefined).then(function (r) {
          toast(r.output, !!r.ok);
        }).catch(function (e) { toast(e.message, false); })
          .finally(function () { test.disabled = false; });
      };
      actions.appendChild(test);
    }
    card.appendChild(actions);
    return card;
  }

  // Advanced controls a client rarely needs, closed by default. The power is still
  // there; it just does not sit in front of everyone.
  function moreOptions(title, hint, content, open) {
    var box = el('details', 'more-options');
    if (open) box.open = true;
    var summary = el('summary');
    summary.appendChild(el('span', 'more-options-title', title));
    if (hint) summary.appendChild(el('span', 'more-options-hint', hint));
    box.appendChild(summary);
    var body = el('div', 'more-options-body');
    if (content) body.appendChild(content);
    box.appendChild(body);
    return { node: box, body: body };
  }

  function clientSettingsCards(host, orgId, refresh, emptyText, collapse) {
    var url = '/api/settings' + (orgId ? '?org_id=' + encodeURIComponent(orgId) : '');
    api('GET', url).then(function (d) {
      host.innerHTML = '';
      var groups = d.groups || [];
      if (!groups.length) {
        host.appendChild(el('p', 'muted',
          emptyText || 'Email settings are managed by Ascend.'));
        return;
      }
      groups.forEach(function (group) {
        var card = clientSettingsCard(group, orgId, refresh);
        if (!collapse) { host.appendChild(card); return; }
        // A client opens a setting when they want it; each is optional.
        var wrap = moreOptions(group.label, group.blurb || '', card);
        card.querySelector('.settings-group-head').hidden = true;
        host.appendChild(wrap.node);
      });
    }).catch(function (e) {
      host.innerHTML = '<p class="form-error">' + esc(e.message) + '</p>';
    });
  }

  function viewClientSettings() {
    var container = el('div', 'container');
    var head = el('div', 'page-head');
    head.innerHTML = '<div><h2>Email and more</h2><p>Everything here is optional. If ' +
      'you leave it alone, everything still works.</p></div>';
    container.appendChild(head);

    var note = el('div', 'panel-card');
    note.innerHTML = '<p class="muted">Not sure what to enter? An Ascend specialist can set this ' +
      'up for you.</p>';
    note.appendChild(askAgencyButton('email', 'Ask an Ascend specialist to set up email',
      'Ask an Ascend specialist to set up email', 'Please set up email so messages come from my own address.'));
    container.appendChild(note);

    var groupsWrap = el('div', 'mt');
    container.appendChild(groupsWrap);

    function refresh() {
      clientSettingsCards(groupsWrap, null, refresh,
        'Workspace settings are managed by Ascend.', true);
    }

    refresh();
    return container;
  }

  function viewSettings() {
    // A client only ever sees the email account they control. The operator keeps the
    // full platform catalogue: model credentials, voice, hosting, safety and audit
    // history belong on the backend screen, not in a client's workspace.
    if (!isOwner(state.user)) return viewClientSettings();

    var container = el('div', 'container');
    var head = el('div', 'page-head');
    head.innerHTML = '<div><h2>Settings</h2><p>Configuration for every subsystem. A value saved ' +
      'here is stored in the database and takes effect immediately; environment variables remain ' +
      'the fallback.</p></div>';
    container.appendChild(head);

    // What build is this? Listed first, because the first question about any oddity below
    // is whether you are looking at the code you think you are.
    var buildCard = el('div', 'panel-card');
    container.appendChild(buildCard);
    buildInfo().then(function (v) {
      buildCard.innerHTML = '<h3 class="card-title">Build</h3>' +
        '<p><strong>Version ' + esc(v.version || 'unknown') + '</strong></p>' +
        '<p class="fine-print">commit <code>' + esc(v.commit || 'unknown') + '</code>' +
        ' · built ' + esc(v.build_time || 'unknown') +
        ' · this process started ' + esc(v.started_at || 'unknown') +
        ' · python ' + esc(v.python || '?') + '</p>' +
        '<p class="fine-print">If that commit is not the one you deployed, the container was ' +
        'not recreated - run <code>./deploy.sh</code>, which recreates it and then checks the ' +
        'site answers.</p>';
    });

    var banner = el('div', 'panel-card');
    container.appendChild(banner);
    var groupsWrap = el('div', 'mt');
    container.appendChild(groupsWrap);
    var historyCard = el('div', 'panel-card mt');
    container.appendChild(historyCard);

    function refresh() {
      api('GET', '/api/settings').then(function (d) {
        banner.innerHTML = '<h3>How this works</h3><div class="muted">' +
          (d.dry_run
            ? 'Safety is set to <b>dry-run</b>: writes, SSH and publishing are simulated.'
            : 'Safety is set to <b>live</b>: side effects are real, and each one still asks for your approval.') +
          '<br>Values saved here <b>override</b> environment variables; use <b>Clear</b> to fall ' +
          'back to <code>.env</code>. Secrets are write-only - once saved they are never shown again.' +
          '</div>';
        groupsWrap.innerHTML = '';
        (d.groups || []).forEach(function (group) {
          if (group.id === 'client_email_ghl') {
            group.blurb = 'Shared by every client that has no value of its own. To connect ' +
              'one client, open Clients, pick the client, then Settings.';
          }
          groupsWrap.appendChild(groupCard(group, refresh));
        });
        renderHistory(historyCard, d.history || []);
      }).catch(function (e) { toast(e.message, false); });
    }

    refresh();
    return container;
  }

  function groupCard(group, refresh) {
    var card = el('div', 'panel-card settings-group');
    var head = el('div', 'settings-group-head');
    head.innerHTML = '<span class="settings-icon">' + icon(group.icon || 'sliders') + '</span>' +
      '<div><h3>' + esc(group.label) + '</h3>' +
      '<div class="muted">' + esc(group.blurb || '') + '</div></div>';
    card.appendChild(head);

    var inputs = {};
    (group.fields || []).forEach(function (field) {
      var row = el('div', 'settings-row');
      var label = el('label', 'settings-label');
      label.setAttribute('for', 'set-' + field.key);
      label.innerHTML = '<span class="settings-name">' + esc(field.label) + '</span>' +
        sourceBadge(field) +
        (field.applies === 'restart' ? '<span class="badge badge-warn">restart</span>' : '');
      row.appendChild(label);

      var right = el('div', 'settings-input');
      var input = fieldInput(field);
      input.id = 'set-' + field.key;
      inputs[field.key] = input;
      right.appendChild(input);
      if (field.source === 'panel' && !field.readonly) {
        var clear = el('button', 'btn btn-ghost btn-sm', 'Clear');
        clear.type = 'button';
        clear.title = 'Remove this value and fall back to .env';
        clear.onclick = function () { clearOne(field.key, refresh); };
        right.appendChild(clear);
      }
      row.appendChild(right);
      if (field.help) row.appendChild(el('div', 'hint', field.help));
      if (field.effective !== undefined) {
        // The exact value to copy into Google Cloud, also when the box is blank.
        var used = el('div', 'hint', field.effective ? 'In use: ' : 'Not known yet: set PLATFORM_URL.');
        if (field.effective) used.appendChild(el('code', null, field.effective));
        row.appendChild(used);
      }
      card.appendChild(row);
    });

    var actions = el('div', 'card-actions');
    var save = el('button', 'btn btn-primary btn-sm', 'Save');
    save.type = 'button';
    save.onclick = function () { saveGroup(group, inputs, refresh); };
    actions.appendChild(save);

    if (group.test) {
      var test = el('button', 'btn btn-ghost btn-sm', 'Test');
      test.type = 'button';
      test.onclick = function () {
        test.disabled = true;
        api('POST', '/api/settings/test/' + group.id).then(function (r) {
          toast(r.output, !!r.ok);
        }).catch(function (e) { toast(e.message, false); });
        test.disabled = false;
      };
      actions.appendChild(test);
    }
    card.appendChild(actions);
    return card;
  }

  function saveGroup(group, inputs, refresh, orgId) {
    var values = {};
    var risky = null;
    (group.fields || []).forEach(function (field) {
      if (field.readonly) return;
      var input = inputs[field.key];
      var value = field.kind === 'bool' ? (input.checked ? '1' : '0') : input.value;
      // A blank secret means "keep what is stored" - the form never holds it.
      if (field.secret && !value) return;
      if (field.kind === 'bool' && value === input.getAttribute('data-initial')) return;
      if (!field.secret && String(value) === String(field.value == null ? '' : field.value)) return;
      if (field.risky) risky = field;
      values[field.key] = value;
    });
    if (!Object.keys(values).length) { toast('Nothing changed', true); return; }

    if (risky) {
      var turningOn = boolFrom(values[risky.key]);
      var ask = risky.label + ' -> ' + (turningOn ? 'ON' : 'OFF') + '\n\n' +
        (risky.help || '') + '\n\nContinue?';
      if (!confirm(ask)) return;
    }

    var payload = { values: values };
    if (orgId) payload.org_id = orgId;
    api('PUT', '/api/settings', payload).then(function (r) {
      toast('Saved ' + ((r.changed || []).length) + ' setting(s)', true);
      refresh();
    }).catch(function (e) { toast(e.message, false); });
  }

  function clearOne(key, refresh, orgId) {
    if (!confirm(orgId ? 'Remove this saved value for this client?'
      : 'Clear ' + key + ' and fall back to the environment?')) return;
    var payload = { clear: [key] };
    if (orgId) payload.org_id = orgId;
    api('PUT', '/api/settings', payload).then(function () {
      toast('Cleared ' + key, true);
      refresh();
    }).catch(function (e) { toast(e.message, false); });
  }

  function renderHistory(card, rows) {
    var html = '<h3>Recent changes</h3>';
    if (!rows.length) {
      card.innerHTML = html + '<div class="muted">Nothing recorded yet.</div>';
      return;
    }
    html += '<table class="table"><thead><tr><th>When</th><th>Key</th><th>Action</th>' +
      '<th>By</th><th>Detail</th></tr></thead><tbody>';
    rows.forEach(function (row) {
      html += '<tr><td>' + esc(fmtDate(row.created_at)) + '</td>' +
        '<td><code>' + esc(row.key) + '</code></td>' +
        '<td>' + esc(row.action) + '</td>' +
        '<td>' + esc(row.actor) + '</td>' +
        '<td>' + esc(row.detail) + '</td></tr>';
    });
    card.innerHTML = html + '</tbody></table>';
  }

  // ---------- Placeholder & index views ----------
  function isSoonTab(id) {
    for (var i = 0; i < NAV.length; i++) {
      if (NAV[i].id === id && NAV[i].ready === false) return true;
    }
    return false;
  }

  function viewSoon(id) {
    var meta = null;
    NAV.forEach(function (item) { if (item.id === id) meta = item; });
    var container = el('div', 'container');
    var head = el('div', 'page-head');
    head.innerHTML = '<div><h2>' + esc(meta ? meta.label : id) + '</h2><p>Coming soon.</p></div>';
    container.appendChild(head);
    var panel = el('div', 'panel-card');
    // meta.icon is a sprite symbol name, not a glyph - rendering it as text was
    // the bug this replaces.
    panel.innerHTML = '<div class="empty-state"><div class="big">' +
      icon(meta && meta.icon ? meta.icon : 'alert') +
      '</div><strong>This section is planned</strong><p>See SYSTEM_PLAN.md for the roadmap.</p></div>';
    container.appendChild(panel);
    return container;
  }

  function viewConversationsIndex() {
    var container = el('div', 'container');
    var head = el('div', 'page-head');
    head.innerHTML = isOwner(state.user)
      ? '<div><h2>Conversations</h2><p>Pick a chatbot to review its visitor chats and captured leads.</p></div>'
      : '<div><h2>Chatbot conversations</h2><p>What visitors asked your chatbot, and the details they left.</p></div>';
    container.appendChild(head);

    var grid = el('div', 'grid');
    container.appendChild(grid);

    api('GET', '/api/bots').then(function (d) {
      var bots = d.bots || [];
      if (!bots.length) {
        grid.innerHTML = '<div class="empty-state" style="grid-column:1/-1"><div class="big">' + icon('chat') + '</div><strong>No conversations yet</strong><p>' +
          (isOwner(state.user)
            ? 'They appear here as soon as someone talks to one of your chatbots.'
            : 'Once your chatbot is on your website, every chat with a visitor is saved here.') +
          '</p><div class="empty-actions"></div></div>';
        if (!isOwner(state.user) && canAdmin(state.user)) {
          var toBot = el('a', 'btn btn-primary', 'Set up my chatbot');
          toBot.href = '#/app/bots';
          grid.querySelector('.empty-actions').appendChild(toBot);
        }
        return;
      }
      // Most clients have one chatbot; a picker with one choice is just an extra click.
      if (bots.length === 1) {
        location.replace('#/app/bot/' + bots[0].id + '/conversations');
        return;
      }
      bots.forEach(function (bot) {
        var card = el('div', 'bot-card');
        var top = el('div', 'bot-card-top');
        var av = el('div', 'bot-avatar');
        av.style.background = bot.brand_color || '#4f46e5';
        av.innerHTML = avatarHTML(bot);
        top.appendChild(av);
        var names = el('div');
        names.innerHTML = '<div class="bot-card-name">' + esc(bot.name) + '</div>' +
          '<div class="bot-card-assistant">' + (bot.message_count || 0) + ' messages</div>';
        top.appendChild(names);
        card.appendChild(top);
        var open = el('button', 'btn btn-primary btn-sm', 'View conversations');
        open.onclick = function () { location.hash = '#/bot/' + bot.id + '/conversations'; };
        card.appendChild(open);
        grid.appendChild(card);
      });
    }).catch(function (e) { toast(e.message, false); });

    return container;
  }

  // A compact logo picker shared by the setup wizard and Business details. It
  // uploads through the existing Media library so the file has a tenant-scoped
  // record, alt text and a thumbnail; the profile only stores the resulting path.
  function businessLogoPicker(initialUrl, onChange, businessName) {
    var wrap = el('div', 'logo-picker');
    var preview = el('div', 'logo-picker-preview');
    var status = el('div', 'muted logo-picker-status');
    var current = String(initialUrl || '');
    var fileInput = el('input');
    fileInput.type = 'file';
    fileInput.accept = 'image/png,image/jpeg,image/webp,image/gif';
    var drop = el('label', 'media-drop logo-picker-drop');
    drop.appendChild(el('strong', null, 'Upload logo'));
    drop.appendChild(el('span', 'muted', 'PNG, JPEG, WebP or GIF'));
    drop.appendChild(fileInput);
    var remove = el('button', 'btn btn-ghost btn-sm', 'Remove logo');
    remove.type = 'button';
    function render() {
      preview.innerHTML = '';
      if (current) {
        var image = el('img');
        image.src = current;
        image.alt = 'Current logo';
        preview.appendChild(image);
      } else {
        preview.appendChild(el('div', 'logo-picker-empty', 'No logo yet'));
      }
      remove.disabled = !current;
    }
    function setValue(value) {
      current = String(value || '');
      render();
      if (onChange) onChange(current);
    }
    fileInput.onchange = function () {
      var file = fileInput.files && fileInput.files[0];
      if (!file) return;
      var typeOk = /^image\/(png|jpeg|webp|gif)$/.test(file.type || '') ||
        /\.(png|jpe?g|webp|gif)$/i.test(file.name || '');
      if (!typeOk) {
        status.textContent = 'Choose a PNG, JPEG, WebP or GIF image.';
        fileInput.value = '';
        return;
      }
      var form = new FormData();
      form.append('file', file);
      form.append('alt_text', (businessName || 'Business') + ' logo');
      form.append('description', 'Business logo uploaded from the workspace.');
      status.textContent = 'Uploading…';
      var xhr = new XMLHttpRequest();
      xhr.open('POST', '/api/media');
      xhr.withCredentials = true;
      xhr.onload = function () {
        var data = {};
        try { data = JSON.parse(xhr.responseText || '{}'); } catch (e) { data = {}; }
        if (xhr.status >= 200 && xhr.status < 300) {
          var item = data.media || {};
          setValue(item.path || item.url || '');
          status.textContent = 'Logo saved to your media library.';
        } else {
          status.textContent = data.error || ('Upload failed (' + xhr.status + ')');
        }
        fileInput.value = '';
      };
      xhr.onerror = function () {
        status.textContent = 'Network error - try the upload again.';
        fileInput.value = '';
      };
      xhr.send(form);
    };
    remove.onclick = function () { setValue(''); };
    wrap.appendChild(preview);
    wrap.appendChild(drop);
    wrap.appendChild(remove);
    wrap.appendChild(status);
    render();
    wrap.setValue = setValue;
    return wrap;
  }

  // ---------- Business Profile ----------
  function viewProfile() {
    var container = el('div', 'container');
    var owner = isOwner(state.user);
    var head = el('div', 'page-head');
    head.innerHTML = '<div><h2>Business details</h2><p>Everything your AI team knows ' +
      'about your business. The more you fill in, the more what it writes sounds like ' +
      'you. Only the first section is essential; add the rest when you have time.</p></div>';
    container.appendChild(head);

    var pendingCard = el('div', 'panel-card');
    pendingCard.style.display = 'none';
    container.appendChild(pendingCard);

    var inputs = {};
    var services = [];
    var faq = [];
    var rules = [];
    var SOCIAL_KEYS = ['facebook', 'instagram', 'x', 'linkedin', 'tiktok'];

    function section(title, hint) {
      var card = el('div', 'panel-card');
      card.appendChild(el('h3', null, title));
      if (hint) card.appendChild(el('div', 'muted', hint));
      return card;
    }

    function field(label, name, opts) {
      opts = opts || {};
      var wrap = el('div', 'field');
      wrap.innerHTML = '<label>' + esc(label) + '</label>';
      var input = opts.multiline ? el('textarea', 'prompt-box') : el('input');
      if (opts.placeholder) input.placeholder = opts.placeholder;
      if (opts.type) input.type = opts.type;
      inputs[name] = input;
      wrap.appendChild(input);
      return wrap;
    }

    function row() {
      var r = el('div', 'form-row');
      for (var i = 0; i < arguments.length; i++) r.appendChild(arguments[i]);
      return r;
    }

    var identity = section('Your business',
      'The basics your team should never get wrong.');
    identity.appendChild(row(
      field('Business name', 'name', { placeholder: 'e.g. Rivera Plumbing' }),
      field('What kind of business is it?', 'industry', { placeholder: 'e.g. Bakery, plumber, dental practice' })
    ));
    identity.appendChild(field('Tagline (optional)', 'tagline', { placeholder: 'One line that sums you up' }));
    identity.appendChild(field('Website (if you already have one)', 'website', { placeholder: 'https://yourbusiness.com' }));
    identity.appendChild(field('About your business', 'description', {
      multiline: true, placeholder: 'What you do, who you help, and why you are different.'
    }));
    container.appendChild(identity);

    var branding = section('Your logo and colours (optional)',
      'Used on your chatbot and the pages your team makes.');
    branding.appendChild(row(
      field('Brand colour', 'brand_color', { type: 'color' }),
      field(owner ? 'Font family' : 'Font (leave empty if unsure)', 'brand_font',
        { placeholder: 'e.g. Inter, Poppins' })
    ));
    var logoUrlField = field('Logo URL', 'logo_url', { placeholder: 'https://example.com/logo.png' });
    // A client uploads a logo below; the web address of the file is ours to keep.
    if (!owner) logoUrlField.hidden = true;
    branding.appendChild(logoUrlField);
    var profileLogoPicker = businessLogoPicker('', function (url) {
      inputs['logo_url'].value = url;
    }, 'Business');
    branding.appendChild(profileLogoPicker);
    container.appendChild(branding);

    var voice = section('How your team should write',
      'Who you help, and the voice you want people to hear.');
    voice.appendChild(field('Who are your customers?', 'target_audience', {
      multiline: true, placeholder: 'e.g. Families and offices nearby who want fresh bread without the trip.'
    }));
    voice.appendChild(field('How should it sound?', 'tone_of_voice', {
      multiline: true, placeholder: 'e.g. Friendly, short sentences, never pushy.'
    }));
    voice.appendChild(field('How you sign off emails (optional)', 'signature', {
      multiline: true, placeholder: 'Your name\nOwner, Your Business\nyourbusiness.com'
    }));
    container.appendChild(voice);

    // Rules are instructions, not facts. The Manager can add a line automatically when it
    // learns a lasting preference; one row per rule makes that list reviewable by someone
    // who is not technical. A line deleted here stops being applied.
    var preferences = section('Rules your team has learned',
      'Your team adds a rule here when you tell it something lasting in chat or by voice, ' +
      'such as “keep emails short” or “never use exclamation marks.” Review or change ' +
      'anything.');
    var rulesWrap = el('div');
    function renderRules() {
      rulesWrap.innerHTML = '';
      rules.forEach(function (rule, index) {
        var row = el('div', 'repeat-row');
        var input = el('input');
        input.className = 'rule-input';
        input.value = rule || '';
        input.placeholder = 'A rule your team should follow';
        input.oninput = function () { rules[index] = input.value; };
        var del = el('button', 'btn btn-danger btn-sm', 'Remove');
        del.onclick = function () { rules.splice(index, 1); renderRules(); };
        row.appendChild(input);
        row.appendChild(del);
        rulesWrap.appendChild(row);
      });
      if (!rules.length) {
        rulesWrap.appendChild(el('div', 'muted',
          'No rules yet. When you tell your team something lasting in chat or by voice, ' +
          'it will appear here.'));
      }
      var add = el('button', 'btn btn-ghost btn-sm', '+ Add a rule yourself');
      add.onclick = function () { rules.push(''); renderRules(); };
      rulesWrap.appendChild(add);
    }
    preferences.appendChild(rulesWrap);
    container.appendChild(preferences);

    // Offerings
    var offerings = section('What you offer',
      'Services, products or packages your team can mention accurately.');
    var servicesWrap = el('div');
    function renderServices() {
      servicesWrap.innerHTML = '';
      services.forEach(function (item, index) {
        var r = el('div', 'repeat-row');
        var sName = el('input'); sName.placeholder = 'Service or product'; sName.value = item.name || '';
        var sPrice = el('input'); sPrice.placeholder = 'Price'; sPrice.value = item.price || '';
        var sDesc = el('input'); sDesc.placeholder = 'Short description'; sDesc.value = item.description || '';
        sName.setAttribute('aria-label', 'Service or product');
        sPrice.setAttribute('aria-label', 'Price');
        sDesc.setAttribute('aria-label', 'Short description');
        sName.oninput = function () { item.name = sName.value; };
        sPrice.oninput = function () { item.price = sPrice.value; };
        sDesc.oninput = function () { item.description = sDesc.value; };
        var del = el('button', 'btn btn-danger btn-sm', 'Remove');
        del.onclick = function () { services.splice(index, 1); renderServices(); };
        r.appendChild(sName); r.appendChild(sPrice); r.appendChild(sDesc); r.appendChild(del);
        servicesWrap.appendChild(r);
      });
      var add = el('button', 'btn btn-ghost btn-sm', '+ Add a service or product');
      add.onclick = function () { services.push({ name: '', price: '', description: '' }); renderServices(); };
      servicesWrap.appendChild(add);
    }
    offerings.appendChild(servicesWrap);
    offerings.appendChild(field('Anything to know about your prices? (optional)', 'pricing_notes', {
      multiline: true, placeholder: 'e.g. Free quotes, a deposit to book, prices include tax.'
    }));
    container.appendChild(offerings);

    var contact = section('How customers reach you');
    contact.appendChild(row(
      field('Email for customers', 'support_email', { placeholder: 'hello@yourbusiness.com', type: 'email' }),
      field('Phone for customers', 'support_phone', { placeholder: 'e.g. 555 010 0199', type: 'tel' })
    ));
    contact.appendChild(field('Address', 'address', { placeholder: 'e.g. 123 High Street, Springfield' }));
    contact.appendChild(field('Opening hours', 'business_hours', { placeholder: 'e.g. Mon to Fri 9 to 5, Sat 9 to 1' }));
    container.appendChild(contact);

    var socialCard = section('Your social media pages (optional)');
    var socialRow = el('div', 'form-row');
    SOCIAL_KEYS.forEach(function (key) {
      var socialName = { linkedin: 'LinkedIn', tiktok: 'TikTok', x: 'X (Twitter)' }[key] ||
        (key.charAt(0).toUpperCase() + key.slice(1));
      socialRow.appendChild(field(socialName, 'soc_' + key, { placeholder: 'https://' }));
    });
    socialCard.appendChild(socialRow);
    container.appendChild(socialCard);

    var policiesCard = section('Your policies (optional)');
    policiesCard.appendChild(field('Refunds, delivery, guarantees', 'policies', {
      multiline: true, placeholder: 'e.g. Full refund within 14 days. Free delivery over $30.' }));
    container.appendChild(policiesCard);

    var faqCard = section('Common questions',
      'The questions customers ask most, with the answers you want them to hear.');
    var faqWrap = el('div');
    function renderFaq() {
      faqWrap.innerHTML = '';
      faq.forEach(function (item, index) {
        var box = el('div', 'repeat-block');
        var q = el('input'); q.placeholder = 'Question'; q.value = item.q || '';
        var a = el('textarea', 'prompt-box'); a.placeholder = 'Answer'; a.value = item.a || '';
        q.oninput = function () { item.q = q.value; };
        a.oninput = function () { item.a = a.value; };
        var del = el('button', 'btn btn-danger btn-sm', 'Remove');
        del.onclick = function () { faq.splice(index, 1); renderFaq(); };
        box.appendChild(q); box.appendChild(a); box.appendChild(del);
        faqWrap.appendChild(box);
      });
      var add = el('button', 'btn btn-ghost btn-sm', '+ Add question');
      add.onclick = function () { faq.push({ q: '', a: '' }); renderFaq(); };
      faqWrap.appendChild(add);
    }
    faqCard.appendChild(faqWrap);
    container.appendChild(faqCard);

    var notesCard = section('Anything else your team should know (optional)');
    var notesField = field('Anything else your team should know', 'extra_notes',
      { multiline: true, placeholder: 'e.g. We close for two weeks in August. Never mention competitors by name.' });
    // The card title already asks the question; the label stays for screen readers.
    notesField.querySelector('label').className = 'sr-only';
    notesCard.appendChild(notesField);
    container.appendChild(notesCard);

    var previewCard = section('What your team will read',
      'Everything above, put together the way your AI team reads it. There is nothing ' +
      'to fill in here.');
    previewCard.classList.add('profile-preview');
    var previewBody = el('pre', 'kb-preview');
    previewBody.style.display = 'none';
    var previewSummary = el('div', 'muted');
    var previewMeta = el('div', 'muted');
    var toggle = el('button', 'btn btn-ghost btn-sm', 'Show exact text');
    toggle.onclick = function () {
      var hidden = previewBody.style.display === 'none';
      previewBody.style.display = hidden ? 'block' : 'none';
      toggle.textContent = hidden ? 'Hide exact text' : 'Show exact text';
    };
    var refresh = el('button', 'btn btn-ghost btn-sm', 'Refresh');
    refresh.onclick = function () { refreshPreview(); };
    var previewBar = el('div', 'chip-input');
    previewBar.appendChild(toggle);
    previewBar.appendChild(refresh);
    previewCard.appendChild(previewBar);
    previewCard.appendChild(previewSummary);
    previewCard.appendChild(previewMeta);
    previewCard.appendChild(previewBody);
    container.appendChild(previewCard);

    // The page is long: Save follows you down it instead of waiting at the very end.
    var actions = el('div', 'save-bar');
    var saveBtn = el('button', 'btn btn-primary', 'Save changes');
    var sampleBtn = el('button', 'btn btn-ghost', 'Load example content');
    var savedMeta = el('span', 'muted');
    actions.appendChild(saveBtn);
    if (owner) actions.appendChild(sampleBtn);
    actions.appendChild(savedMeta);
    container.appendChild(actions);

    function refreshPreview() {
      api('GET', '/api/profile/knowledge').then(function (d) {
        previewBody.textContent = d.knowledge || '(empty - fill in some sections above)';
        previewMeta.textContent = owner ? d.chars + ' characters used' : '';
      }).catch(function (e) { previewMeta.textContent = e.message; });
    }

    function collect() {
      var payload = {};
      Object.keys(inputs).forEach(function (key) {
        if (key.indexOf('soc_') === 0) return;
        payload[key] = inputs[key].value;
      });
      payload.social = {};
      SOCIAL_KEYS.forEach(function (key) { payload.social[key] = inputs['soc_' + key].value; });
      payload.services = services;
      payload.faq = faq;
      payload.preferences = rules.map(function (rule) { return String(rule || '').trim(); })
        .filter(Boolean).join('\n');
      return payload;
    }

    function load(prof) {
      prof = prof || {};
      Object.keys(inputs).forEach(function (key) {
        if (key.indexOf('soc_') === 0) return;
        inputs[key].value = prof[key] == null ? '' : prof[key];
      });
      SOCIAL_KEYS.forEach(function (key) {
        inputs['soc_' + key].value = ((prof.social || {})[key]) || '';
      });
      services = (prof.services || []).slice();
      faq = (prof.faq || []).slice();
      if (profileLogoPicker && profileLogoPicker.setValue) {
        profileLogoPicker.setValue(prof.logo_url || '');
      }
      rules = String(prof.preferences || '').split('\n')
        .map(function (line) { return line.trim(); }).filter(Boolean);
      savedMeta.textContent = prof.updated_at
        ? 'Last saved ' + (shortTime(prof.updated_at) || '').replace(/^Yesterday$/, 'yesterday')
        : '';
      var known = [];
      if (prof.name) known.push('your business name');
      if (prof.description) known.push('what you do');
      if ((prof.services || []).length) known.push('what you offer');
      if (prof.support_email || prof.support_phone || prof.address) {
        known.push('how to reach you');
      }
      if ((prof.faq || []).length) known.push('common questions');
      if (rules.length) known.push('the rules you taught it');
      previewSummary.textContent = known.length
        ? 'This includes ' + known.join(', ') + '.'
        : 'Fill in the sections above and your team will use them here.';
      renderServices();
      renderFaq();
      renderRules();
    }

    saveBtn.onclick = function () {
      saveBtn.disabled = true;
      api('PUT', '/api/profile', collect())
        .then(function (d) {
          toast('Changes saved', true);
          load(d.profile);
          savedMeta.textContent = 'Saved just now';
          refreshPreview();
        })
        .catch(function (e) { toast(e.message, false); })
        .finally(function () { saveBtn.disabled = false; });
    };

    sampleBtn.onclick = function () {
      if (!confirm('Replace the current profile with example content?')) return;
      api('POST', '/api/profile/seed-sample')
        .then(function (d) { toast('Example loaded', true); load(d.profile); refreshPreview(); })
        .catch(function (e) { toast(e.message, false); });
    };

    function decidePending(id, decision) {
      api('POST', '/api/approvals/' + id + '/' + decision).then(function () {
        toast(decision === 'approve' ? 'Added to your business details' : 'Suggestion dismissed', true);
        api('GET', '/api/profile').then(function (d) {
          load(d.profile);
          refreshPreview();
        }).catch(function (e) { toast(e.message, false); });
        refreshPending();
      }).catch(function (e) { toast(e.message, false); });
    }

    function refreshPending() {
      api('GET', '/api/profile/suggestions').then(function (d) {
        var rows = d.suggestions || [];
        pendingCard.innerHTML = '';
        pendingCard.style.display = rows.length ? '' : 'none';
        if (!rows.length) return;
        pendingCard.innerHTML = '<h3>Waiting for your approval</h3>' +
          '<p class="muted">Your team suggested a change to these details. ' +
          'Nothing is saved until you approve it.</p>';
        rows.forEach(function (approval) {
          var row = el('div', 'approval-row');
          var summary = el('div');
          summary.appendChild(el('div', null, approval.summary || 'Business details update'));
          var proposed = '';
          try {
            proposed = String((JSON.parse(approval.args_json || '{}') || {}).value || '');
          } catch (e) { proposed = ''; }
          if (proposed) summary.appendChild(el('div', 'muted', 'New value: ' + proposed));
          row.appendChild(summary);
          var buttons = el('div', 'card-actions');
          var yes = el('button', 'btn btn-primary btn-sm', 'Add to my details');
          yes.onclick = function () { yes.disabled = true; decidePending(approval.id, 'approve'); };
          var no = el('button', 'btn btn-ghost btn-sm', 'Not now');
          no.onclick = function () { no.disabled = true; decidePending(approval.id, 'deny'); };
          buttons.appendChild(yes);
          buttons.appendChild(no);
          row.appendChild(buttons);
          pendingCard.appendChild(row);
        });
      }).catch(function () { pendingCard.style.display = 'none'; });
    }

    renderServices();
    renderFaq();
    renderRules();
    api('GET', '/api/profile')
      .then(function (d) { load(d.profile); refreshPreview(); })
      .catch(function (e) { toast(e.message, false); });
    refreshPending();

    // A team member can read the details but the server only lets an admin change
    // them: show that, instead of a Save button that answers with an error.
    if (!canAdmin(state.user)) {
      var readOnly = el('fieldset', 'plain-fieldset');
      readOnly.disabled = true;
      while (container.children.length > 1) readOnly.appendChild(container.children[1]);
      container.appendChild(el('p', 'panel-card muted',
        'You can read these details. Only an admin on your team can change them.'));
      container.appendChild(readOnly);
      actions.hidden = true;
    }



    return container;
  }


  // ---------- Guided setup ----------
  // A client's first login can be productive before the Studio tour: the wizard
  // fills the same Business Profile the AI reads, and a real logo upload lands in
  // Media instead of asking someone to host a file elsewhere. Each step saves on
  // Next, so leaving halfway through is resumable.
  function viewSetup() {
    var container = el('div', 'container setup-page');
    var head = el('div', 'page-head');
    head.innerHTML = '<div><h2>Tell us about your business</h2><p>A few minutes now ' +
      'means everything your AI team writes sounds like you. Only two answers are ' +
      'needed to start; you can skip the rest and come back whenever you like.</p></div>';
    container.appendChild(head);

    if (!canAdmin(state.user)) {
      var denied = el('div', 'panel-card empty-state');
      denied.innerHTML = '<div class="big">' + icon('alert') + '</div>' +
        '<strong>Only an admin on your team can do this.</strong>' +
        '<p>Ask them to fill in the business details.</p>';
      container.appendChild(denied);
      return container;
    }

    var steps = [
      { label: 'Your business', title: 'Your business' },
      { label: 'Logo and colours', title: 'Logo and brand' },
      { label: 'The details', title: 'What your team knows' },
      { label: 'Check and finish', title: 'Review and finish' }
    ];
    var profile = {};
    var services = [];
    var faq = [];
    var setup = {};
    var step = 0;
    var progress = el('nav', 'setup-progress');
    progress.setAttribute('aria-label', 'Setup steps');
    container.appendChild(progress);
    var body = el('div');
    container.appendChild(body);
    var error = el('div', 'form-error');
    error.hidden = true;
    container.appendChild(error);
    var nav = el('div', 'setup-nav');
    var back = el('button', 'btn btn-ghost', 'Back');
    var next = el('button', 'btn btn-primary', 'Save and continue');
    var skip = el('button', 'btn btn-ghost', 'Skip for now');
    nav.appendChild(back);
    nav.appendChild(skip);
    nav.appendChild(next);
    nav.hidden = true;
    container.appendChild(nav);
    var loading = el('p', 'muted', 'Loading your business details…');
    container.appendChild(loading);

    function p(key) {
      var value = profile[key];
      return value == null ? '' : value;
    }

    function field(labelText, key, opts) {
      opts = opts || {};
      var wrap = el('div', 'field');
      wrap.appendChild(el('label', null, labelText));
      var input = opts.multiline ? el('textarea') : el('input');
      if (opts.type) input.type = opts.type;
      if (opts.placeholder) input.placeholder = opts.placeholder;
      if (opts.rows) input.rows = opts.rows;
      input.value = p(key);
      input.oninput = function () { profile[key] = input.value; };
      wrap.appendChild(input);
      if (opts.help) wrap.appendChild(el('div', 'hint', opts.help));
      return wrap;
    }

    function row() {
      var line = el('div', 'form-row');
      for (var i = 0; i < arguments.length; i += 1) line.appendChild(arguments[i]);
      return line;
    }

    function card(title, hint) {
      var box = el('div', 'panel-card setup-card');
      box.appendChild(el('h3', null, title));
      if (hint) box.appendChild(el('p', 'muted', hint));
      return box;
    }

    function showError(message) {
      error.textContent = message || 'Something went wrong. Try again.';
      error.hidden = false;
      try { error.scrollIntoView({ block: 'nearest' }); } catch (e) { /* older browser */ }
    }

    function renderProgress() {
      progress.innerHTML = '';
      steps.forEach(function (item, index) {
        var node = el('div', 'setup-progress-step' + (index === step ? ' active' : '') +
          (index < step ? ' done' : ''));
        node.innerHTML = '<span class="setup-progress-number">' +
          (index < step ? '✓' : String(index + 1)) + '</span>' +
          '<span>' + esc(item.label) + '</span>';
        progress.appendChild(node);
      });
    }

    function basicsStep() {
      var box = card('Your business', 'The basics your team should never get wrong. ' +
        'The two marked * are all you need to start.');
      box.appendChild(field('Business name *', 'name', { placeholder: 'e.g. Rivera Plumbing' }));
      box.appendChild(field('About your business *', 'description', {
        multiline: true, rows: 5,
        placeholder: 'What you do, who you help and why you are different. Two or three ' +
          'sentences is plenty.'
      }));
      box.appendChild(row(
        field('What kind of business is it?', 'industry', { placeholder: 'e.g. Bakery, plumber, dental practice' }),
        field('Website (if you already have one)', 'website', { placeholder: 'https://yourbusiness.com' })
      ));
      box.appendChild(field('Tagline (optional)', 'tagline', { placeholder: 'One line that sums you up' }));
      return box;
    }

    function brandStep() {
      var box = card('Logo and colours', 'Used on your pages and in your chatbot. ' +
        'No logo to hand? Skip this step and add it later.');
      var logoField = field('Logo URL', 'logo_url', {
        placeholder: 'https://example.com/logo.png or upload below'
      });
      // A client uploads the file; the address it is stored at is not theirs to type.
      if (!isOwner(state.user)) logoField.hidden = true;
      var picker = businessLogoPicker(p('logo_url'), function (url) {
        profile.logo_url = url;
        var input = logoField.querySelector('input');
        if (input) input.value = url;
      }, p('name') || 'Business');
      box.appendChild(picker);
      box.appendChild(logoField);
      box.appendChild(row(
        field('Brand colour', 'brand_color', { type: 'color' }),
        field('Font (leave empty if unsure)', 'brand_font', { placeholder: 'e.g. Inter, Poppins' })
      ));
      box.appendChild(el('p', 'fine-print',
        'Your logo is also kept with your images, under Create.'));
      return box;
    }

    function knowledgeStep() {
      var box = card('The details',
        'What you sell, who you sell to and how to reach you. Fill in what you can; ' +
        'empty boxes are fine.');
      var servicesWrap = el('div');
      function renderServices() {
        servicesWrap.innerHTML = '';
        services.forEach(function (item, index) {
          var line = el('div', 'repeat-row setup-repeat-row');
          var name = el('input'); name.placeholder = 'Service or product'; name.value = item.name || '';
          var price = el('input'); price.placeholder = 'Price'; price.value = item.price || '';
          var desc = el('input'); desc.placeholder = 'Short description'; desc.value = item.description || '';
          name.oninput = function () { item.name = name.value; };
          price.oninput = function () { item.price = price.value; };
          desc.oninput = function () { item.description = desc.value; };
          var remove = el('button', 'btn btn-danger btn-sm', 'Remove');
          remove.onclick = function () { services.splice(index, 1); renderServices(); };
          line.appendChild(name); line.appendChild(price); line.appendChild(desc);
          line.appendChild(remove);
          servicesWrap.appendChild(line);
        });
        var add = el('button', 'btn btn-ghost btn-sm', '+ Add a service or product');
        add.onclick = function () {
          services.push({ name: '', price: '', description: '' });
          renderServices();
        };
        servicesWrap.appendChild(add);
      }
      renderServices();
      box.appendChild(el('div', 'setup-section-label', 'What you sell'));
      box.appendChild(servicesWrap);
      box.appendChild(row(
        field('Anything to know about your prices?', 'pricing_notes', {
          multiline: true, rows: 3, placeholder: 'e.g. Free quotes, a deposit to book.'
        }),
        field('Who are your customers?', 'target_audience', {
          multiline: true, rows: 3, placeholder: 'e.g. Families and offices nearby.'
        })
      ));
      box.appendChild(field('How should it sound?', 'tone_of_voice', {
        multiline: true, rows: 3, placeholder: 'e.g. Friendly, short sentences, never pushy.'
      }));

      var faqWrap = el('div');
      function renderFaq() {
        faqWrap.innerHTML = '';
        faq.forEach(function (item, index) {
          var block = el('div', 'repeat-block');
          var question = el('input'); question.placeholder = 'Question'; question.value = item.q || '';
          var answer = el('textarea'); answer.placeholder = 'Answer'; answer.value = item.a || '';
          question.oninput = function () { item.q = question.value; };
          answer.oninput = function () { item.a = answer.value; };
          var remove = el('button', 'btn btn-danger btn-sm', 'Remove');
          remove.onclick = function () { faq.splice(index, 1); renderFaq(); };
          block.appendChild(question); block.appendChild(answer); block.appendChild(remove);
          faqWrap.appendChild(block);
        });
        var add = el('button', 'btn btn-ghost btn-sm', '+ Add common question');
        add.onclick = function () { faq.push({ q: '', a: '' }); renderFaq(); };
        faqWrap.appendChild(add);
      }
      renderFaq();
      box.appendChild(el('div', 'setup-section-label', 'Common questions'));
      box.appendChild(faqWrap);

      box.appendChild(row(
        field('Email for customers', 'support_email', { placeholder: 'hello@yourbusiness.com', type: 'email' }),
        field('Phone for customers', 'support_phone', { placeholder: 'e.g. 555 010 0199', type: 'tel' })
      ));
      box.appendChild(field('Address', 'address', { placeholder: 'e.g. 123 High Street, Springfield' }));
      box.appendChild(field('Opening hours', 'business_hours', { placeholder: 'e.g. Mon to Fri 9 to 5, Sat 9 to 1' }));
      box.appendChild(field('Your policies', 'policies', {
        multiline: true, rows: 3, placeholder: 'Refunds, delivery, guarantees…'
      }));
      box.appendChild(field('Anything else your team should know', 'extra_notes', {
        multiline: true, rows: 4,
        placeholder: 'A useful fact, a rule, or a detail that does not fit above.'
      }));
      return box;
    }

    var REVIEW_LABELS = {
      industry: 'the kind of business', website: 'your website', logo_url: 'a logo',
      target_audience: 'who your customers are', tone_of_voice: 'how it should sound',
      services: 'what you sell', faq: 'common questions', support_email: 'an email for customers'
    };

    function recommendedMissing() {
      var missing = [];
      ['industry', 'website', 'logo_url', 'target_audience', 'tone_of_voice',
       'support_email'].forEach(function (key) {
        if (!String(profile[key] || '').trim()) missing.push(REVIEW_LABELS[key]);
      });
      if (!services.length) missing.push(REVIEW_LABELS.services);
      if (!faq.length) missing.push(REVIEW_LABELS.faq);
      return missing;
    }

    function reviewStep() {
      var box = card('Review and finish',
        'Here is what your AI team will know about your business. You can change it ' +
        'later in Business details.');
      var missing = recommendedMissing();
      if (missing.length) {
        box.appendChild(el('p', 'fine-print',
          'Worth adding when you have a moment: ' + missing.join(', ') + '.'));
      } else {
        box.appendChild(el('p', 'fine-print',
          'Your recommended details are filled in. You can still change them later.'));
      }
      // A readable summary first. The raw text the model reads is still one click away
      // for anyone who wants to see exactly what it is told.
      var summary = el('dl', 'setup-summary');
      [['name', 'Business name'], ['tagline', 'Tagline'], ['industry', 'Kind of business'],
       ['website', 'Website'], ['description', 'About'], ['target_audience', 'Your customers'],
       ['tone_of_voice', 'How it should sound'], ['pricing_notes', 'Pricing'],
       ['support_email', 'Email for customers'], ['support_phone', 'Phone for customers'],
       ['address', 'Address'], ['business_hours', 'Opening hours'], ['policies', 'Policies'],
       ['extra_notes', 'Anything else']].forEach(function (pair) {
        var value = String(p(pair[0]) || '').trim();
        if (!value) return;
        summary.appendChild(el('dt', null, pair[1]));
        summary.appendChild(el('dd', null, value));
      });
      var named = services.filter(function (item) { return item && String(item.name || '').trim(); });
      if (named.length) {
        summary.appendChild(el('dt', null, 'Services and offers'));
        summary.appendChild(el('dd', null, named.map(function (item) {
          return String(item.name).trim() + (item.price ? ' (' + String(item.price).trim() + ')' : '');
        }).join(', ')));
      }
      var answered = faq.filter(function (item) { return item && String(item.q || '').trim(); });
      if (answered.length) {
        summary.appendChild(el('dt', null, 'Common questions'));
        summary.appendChild(el('dd', null, answered.length === 1 ? '1 question answered'
          : answered.length + ' questions answered'));
      }
      if (!summary.childNodes.length) {
        box.appendChild(el('p', 'muted', 'Nothing filled in yet. Go back a step to add a few details.'));
      } else {
        box.appendChild(summary);
      }
      var raw = el('details', 'setup-raw');
      raw.appendChild(el('summary', null, 'See exactly what your AI team reads'));
      var preview = el('pre', 'kb-preview');
      preview.textContent = 'Loading\u2026';
      raw.appendChild(preview);
      raw.addEventListener('toggle', function () {
        if (!raw.open || raw.dataset.loaded) return;
        raw.dataset.loaded = '1';
        api('GET', '/api/profile/knowledge').then(function (d) {
          preview.textContent = d.knowledge || '(empty - fill in a few details above)';
        }).catch(function (e) { preview.textContent = e.message; });
      });
      box.appendChild(raw);
      return box;
    }

    function saveProfile() {
      var payload = {};
      ['name', 'tagline', 'description', 'industry', 'website', 'brand_color',
       'brand_font', 'logo_url', 'tone_of_voice', 'target_audience', 'pricing_notes',
       'support_email', 'support_phone', 'address', 'business_hours', 'policies',
       'extra_notes'].forEach(function (key) {
        payload[key] = p(key);
      });
      payload.services = services;
      payload.faq = faq;
      return api('PUT', '/api/profile', payload).then(function (d) {
        profile = d.profile || profile;
        services = (profile.services || services).slice();
        faq = (profile.faq || faq).slice();
        return d;
      });
    }

    function leaveSetup() {
      var after = state.afterSetup;
      state.afterSetup = null;
      if (after) { after(); return; }
      location.hash = '#/app/dashboard';
    }

    function nextStep() {
      error.hidden = true;
      if (step === 0 && (!p('name').trim() || !p('description').trim())) {
        showError('Add your business name and a sentence or two about your business to continue.');
        return;
      }
      next.disabled = true;
      saveProfile().then(function () {
        step += 1;
        render();
      }).catch(function (e) { showError(e.message); })
        .finally(function () { next.disabled = false; });
    }

    function finishSetup() {
      error.hidden = true;
      next.disabled = true;
      saveProfile().then(function () {
        return api('POST', '/api/onboarding/complete', {});
      }).then(function (d) {
        setup = d.setup || setup;
        toast('All set. Your AI team knows your business now.', true);
        leaveSetup();
      }).catch(function (e) { showError(e.message); })
        .finally(function () { next.disabled = false; });
    }

    function skipSetup() {
      skip.disabled = true;
      api('POST', '/api/onboarding/dismiss', {}).then(function () {
        toast('No problem. You can finish this any time from Home.', true);
        leaveSetup();
      }).catch(function (e) {
        skip.disabled = false;
        showError(e.message);
      });
    }

    function render() {
      renderProgress();
      body.innerHTML = '';
      error.hidden = true;
      if (step === 0) body.appendChild(basicsStep());
      else if (step === 1) body.appendChild(brandStep());
      else if (step === 2) body.appendChild(knowledgeStep());
      else body.appendChild(reviewStep());
      back.disabled = step === 0;
      next.textContent = step === 3 ? 'Finish setup' : 'Save and continue';
      nav.hidden = false;
    }

    back.onclick = function () {
      if (step === 0) return;
      step -= 1;
      render();
    };
    next.onclick = function () {
      if (step === 3) finishSetup();
      else nextStep();
    };
    skip.onclick = skipSetup;

    api('GET', '/api/onboarding').then(function (d) {
      setup = d.setup || {};
      profile = d.profile || {};
      if (!profile.name && d.org_name) profile.name = d.org_name;
      if (!profile.brand_color) profile.brand_color = '#4f46e5';
      services = (profile.services || []).slice();
      faq = (profile.faq || []).slice();
      loading.remove();
      if (!setup.can_edit) {
        var denied = el('div', 'panel-card empty-state');
        denied.innerHTML = '<div class="big">' + icon('alert') + '</div>' +
          '<strong>Only an admin on your team can change this.</strong>' +
          '<p>You can read the business details under Settings.</p>';
        container.appendChild(denied);
        return;
      }
      render();
    }).catch(function (e) {
      loading.textContent = e.message || 'Setup could not be loaded.';
      if (isOwner(state.user)) {
        var choose = el('a', 'btn btn-ghost', 'Choose a client');
        choose.href = '#/platform/clients';
        container.appendChild(choose);
      }
    });

    return container;
  }

  // ---------- Agents (designatable roster) ----------
  var PROVIDER_INFO = {};
  var ALL_TOOLS = [];

  function providerLabel(name) {
    var info = PROVIDER_INFO[name];
    return info ? info.label : name;
  }

  function viewAgents() {
    var container = el('div', 'container');
    var head = el('div', 'page-head');
    head.innerHTML = '<div><h2>Agents</h2><p>Designate a role, provider, model and tools for each member of the team.</p></div>';
    var addBtn = el('button', 'btn btn-primary', '+ New agent');
    addBtn.onclick = function () { agentEditor(null, refresh); };
    head.appendChild(addBtn);
    container.appendChild(head);

    var intro = el('div', 'panel-card');
    intro.innerHTML = '<h3>Team routing</h3>';
    var meta = el('div', 'muted');
    intro.appendChild(meta);
    container.appendChild(intro);

    var grid = el('div', 'grid');
    container.appendChild(grid);

    function refresh() {
      api('GET', '/api/agents').then(function (d) {
        ALL_TOOLS = d.tools || [];
        PROVIDER_INFO = {};
        (d.providers || []).forEach(function (p) { PROVIDER_INFO[p.name] = p; });
        var configured = (d.providers || []).filter(function (p) { return p.configured; }).length;
        meta.innerHTML = 'Router: <b>' + esc(d.router.provider) + '</b>' +
          (d.router.model ? ' (' + esc(d.router.model) + ')' : ' (default model)') +
          ' · stops after ' + d.max_messages + ' messages or on APPROVE' +
          ' · ' + configured + '/' + (d.providers || []).length + ' providers configured';
        grid.innerHTML = '';
        var agentsList = d.agents || [];
        if (!agentsList.length) {
          grid.innerHTML = '<div class="empty-state" style="grid-column:1/-1"><div class="big">' + icon('cpu') + '</div><strong>No agents yet</strong><p>The roster is the team that writes and publishes your content.</p></div>';
          return;
        }
        agentsList.forEach(function (agent) { grid.appendChild(agentCard(agent, refresh)); });
      }).catch(function (e) { toast(e.message, false); });
    }

    refresh();
    return container;
  }

  function agentCard(agent, refresh) {
    var card = el('div', 'bot-card');
    var top = el('div', 'bot-card-top');
    var av = el('div', 'bot-avatar');
    av.style.background = agent.enabled ? '#4f46e5' : '#9ca3af';
    av.innerHTML = esc(initials(agent.name));
    top.appendChild(av);

    var names = el('div');
    names.innerHTML = '<div class="bot-card-name">' + esc(agent.name) +
      (agent.enabled ? '' : ' <span class="badge badge-status">off</span>') + '</div>' +
      '<div class="bot-card-assistant">' + esc(agent.role || '') + '</div>';
    top.appendChild(names);
    card.appendChild(top);

    var info = PROVIDER_INFO[agent.provider] || {};
    var infoRow = el('div', 'bot-card-meta');
    infoRow.innerHTML = '<span>' + esc(providerLabel(agent.provider)) + '</span>' +
      '<span>' + esc(agent.model || info.model || 'default') + '</span>' +
      '<span class="' + (info.configured ? '' : 'warn') + '">' + (info.configured ? 'ready' : 'no key') + '</span>';
    card.appendChild(infoRow);

    if (agent.tools && agent.tools.length) {
      var toolsRow = el('div', 'bot-card-meta muted');
      toolsRow.textContent = 'tools: ' + agent.tools.join(', ');
      card.appendChild(toolsRow);
    }

    var actions = el('div', 'card-actions');
    var edit = el('button', 'btn btn-ghost btn-sm', 'Edit');
    edit.onclick = function () { agentEditor(agent, refresh); };
    var toggle = el('button', 'btn btn-ghost btn-sm', agent.enabled ? 'Disable' : 'Enable');
    toggle.onclick = function () {
      api('PUT', '/api/agents/' + agent.id, { enabled: !agent.enabled })
        .then(refresh)
        .catch(function (e) { toast(e.message, false); });
    };
    var del = el('button', 'btn btn-danger btn-sm', 'Delete');
    del.onclick = function () {
      if (!confirm('Delete agent "' + agent.name + '"?')) return;
      api('DELETE', '/api/agents/' + agent.id)
        .then(function () { toast('Deleted', true); refresh(); })
        .catch(function (e) { toast(e.message, false); });
    };
    actions.appendChild(edit);
    actions.appendChild(toggle);
    actions.appendChild(del);
    card.appendChild(actions);
    return card;
  }

  function agentEditor(agent, onSaved) {
    agent = agent || {};
    var isNew = !agent.id;
    var backdrop = el('div', 'modal-backdrop');
    var modal = el('div', 'modal modal-wide');
    modal.innerHTML = '<h3>' + (isNew ? 'New agent' : 'Edit ' + esc(agent.name)) + '</h3>' +
      '<p class="muted">Each agent becomes one AutoGen AssistantAgent with its own model and tools.</p>';

    function field(label, input) {
      var wrap = el('div', 'field');
      wrap.innerHTML = '<label>' + esc(label) + '</label>';
      wrap.appendChild(input);
      return wrap;
    }

    var name = el('input'); name.value = agent.name || ''; name.placeholder = 'e.g. Image Artist';
    var role = el('input'); role.value = agent.role || ''; role.placeholder = 'What this agent is for';
    var provider = el('select');
    var providerNames = Object.keys(PROVIDER_INFO);
    if (!providerNames.length) providerNames = ['deepseek'];
    provider.innerHTML = providerNames.map(function (p) {
      var info = PROVIDER_INFO[p] || {};
      return '<option value="' + p + '"' + (agent.provider === p ? ' selected' : '') + '>' +
        esc(info.label || p) + (info.configured === false ? ' (no key)' : '') + '</option>';
    }).join('');
    var model = el('input'); model.value = agent.model || ''; model.placeholder = 'blank = provider default';
    var order = el('input'); order.type = 'number'; order.value = (agent.turn_order != null ? agent.turn_order : 0);
    var temp = el('input'); temp.type = 'number'; temp.step = '0.1';
    temp.value = (agent.temperature != null ? agent.temperature : '');
    temp.placeholder = 'e.g. 0.2';
    var prompt = el('textarea', 'prompt-box');
    prompt.value = agent.system_prompt || '';
    prompt.placeholder = 'Instructions for this agent.';

    var selectedTools = (agent.tools || []).slice();
    var toolsBox = el('div', 'chip-list');
    if (!ALL_TOOLS.length) {
      toolsBox.appendChild(el('div', 'muted', 'No tools registered.'));
    }
    ALL_TOOLS.forEach(function (tool) {
      var label = el('label', 'tool-toggle');
      label.title = tool.description || '';
      var box = el('input');
      box.type = 'checkbox';
      box.checked = selectedTools.indexOf(tool.name) >= 0;
      box.onchange = function () {
        var index = selectedTools.indexOf(tool.name);
        if (box.checked && index < 0) selectedTools.push(tool.name);
        if (!box.checked && index >= 0) selectedTools.splice(index, 1);
      };
      label.appendChild(box);
      label.appendChild(document.createTextNode(tool.name));
      toolsBox.appendChild(label);
    });

    modal.appendChild(field('Name', name));
    modal.appendChild(field('Role', role));
    modal.appendChild(field('Provider', provider));
    modal.appendChild(field('Model', model));
    modal.appendChild(field('Turn order', order));
    modal.appendChild(field('Temperature (optional)', temp));
    modal.appendChild(field('System prompt', prompt));
    modal.appendChild(field('Tools', toolsBox));

    var actions = el('div', 'modal-actions');
    var cancel = el('button', 'btn btn-ghost', 'Cancel');
    cancel.onclick = function () { backdrop.remove(); };
    var save = el('button', 'btn btn-primary', 'Save');
    save.onclick = function () {
      var payload = {
        name: name.value,
        role: role.value,
        provider: provider.value,
        model: model.value,
        system_prompt: prompt.value,
        tools: selectedTools,
        turn_order: parseInt(order.value, 10) || 0,
        temperature: temp.value
      };
      save.disabled = true;
      var request = isNew
        ? api('POST', '/api/agents', payload)
        : api('PUT', '/api/agents/' + agent.id, payload);
      request
        .then(function () { toast('Saved', true); backdrop.remove(); if (onSaved) onSaved(); })
        .catch(function (e) { toast(e.message, false); })
        .finally(function () { save.disabled = false; });
    };
    actions.appendChild(cancel);
    actions.appendChild(save);
    modal.appendChild(actions);

    backdrop.appendChild(modal);
    backdrop.onclick = function (e) { if (e.target === backdrop) backdrop.remove(); };
    document.body.appendChild(backdrop);
  }


  // ---------- The narrated walkthrough ----------
  // admin/walkthrough.js holds the script and plays it; this only starts it.
  function startWalkthrough() {
    if (!window.AscendWalkthrough || window.AscendWalkthrough.running()) return;
    window.AscendWalkthrough.start({ canAdmin: canAdmin(state.user) });
  }

  function walkthroughButton(cls) {
    var button = el('button', cls || 'btn btn-ghost', '\u25B6 Watch the tour');
    button.type = 'button';
    button.onclick = startWalkthrough;
    return button;
  }

  // ---------- Ask an Ascend specialist ----------
  // The way out of anything technical: the request lands in the agency's tracker, tagged
  // with this client, and the agency is emailed. The topic is one of a fixed list.
  function askAgency(topic, heading, suggestion) {
    formModal(heading || 'Ask an Ascend specialist for help', [
      { name: 'message', label: 'Anything they should know?', type: 'textarea',
        value: suggestion || '',
        help: 'Optional. The specialist sees which business this is from.' }
    ], function (data, fail, ok) {
      api('POST', '/api/help/request', {
        topic: topic, message: data.message, page: location.hash
      }).then(function () {
        ok();
        toast('Sent. An Ascend specialist will be in touch.', true);
      }).catch(function (e) { fail(e.message); });
    }, 'Send request');
  }

  function askAgencyButton(topic, label, heading, suggestion, cls) {
    var button = el('button', cls || 'btn btn-ghost', label || 'Ask an Ascend specialist to do this');
    button.type = 'button';
    button.onclick = function () { askAgency(topic, heading, suggestion); };
    return button;
  }

  // ---------- Sites (hosting) ----------
  var SITE_STATUS_CLASS = {
    pending_dns: 'badge-queued', dns_ok: 'badge-running', live: 'badge-done', error: 'badge-failed'
  };
  var SITE_TARGETS = [];

  // One client-facing word per site state, used by Website, Domains and the
  // recommendation cards so the same domain never has two different labels.
  var SITE_STATUS_WORDS = { pending_dns: 'Not connected yet', dns_ok: 'Almost live',
                            live: 'Live', error: 'Needs attention' };
  function friendlySiteStatus(status) {
    return SITE_STATUS_WORDS[status] || 'Not connected yet';
  }

  function siteStatusBadge(status, friendly) {
    var label = status;
    if (friendly) label = friendlySiteStatus(status);
    return '<span class="badge ' + (SITE_STATUS_CLASS[status] || 'badge-status') + '">' +
      esc(label) + '</span>';
  }

  // A client's site card says what state the website is in and offers the one thing
  // to do next. Checking, refreshing the chat button and removing live in a menu.
  function simpleSiteCard(site, refresh, card) {
    var manager = canAdmin(state.user);
    var live = site.status === 'live';
    var almost = site.status === 'dns_ok';
    card.appendChild(el('p', 'muted', live
      ? (site.ssl_status === 'issued' ? 'Your website is online and secure.'
                                      : 'Your website is online. We are finishing the secure connection.')
      : (almost ? 'Almost there: your address is connected and we are getting the website ready.'
                : 'Your address is saved but not connected yet. It takes a few minutes with ' +
                  'the steps we give you.')));
    var actions = el('div', 'card-actions');
    if (!manager) {
      card.appendChild(actions);
      return card;
    }
    function check() {
      api('POST', '/api/sites/' + site.id + '/check').then(function (d) {
        toast(d.check.ok ? 'Your address is connected' : 'Not connected yet. It can take ' +
              'up to an hour after you change the settings.', d.check.ok);
        refresh();
      }).catch(function (e) { toast(e.message, false); });
    }
    function publish(button) {
      if (button) button.disabled = true;
      api('POST', '/api/sites/' + site.id + '/provision').then(function () {
        toast('We are updating your website. This can take a moment.', true);
        refresh();
      }).catch(function (e) { toast(e.message, false); })
        .finally(function () { if (button) button.disabled = false; });
    }
    if (live || almost) {
      var update = el('button', 'btn btn-primary btn-sm', 'Update my website');
      update.onclick = function () { publish(update); };
      actions.appendChild(update);
      if (live) {
        var visit = el('a', 'btn btn-ghost btn-sm', 'View my website');
        visit.href = 'https://' + site.domain;
        visit.target = '_blank';
        visit.rel = 'noopener';
        actions.appendChild(visit);
      }
    } else {
      var connect = el('button', 'btn btn-primary btn-sm', 'Connect it');
      connect.onclick = function () { location.hash = '#/app/domains/' + site.id; };
      actions.appendChild(connect);
      actions.appendChild(askAgencyButton('domain', 'Ask a specialist', 'Ask an Ascend specialist to connect ' +
        site.domain, 'Please connect ' + site.domain + ' for me.', 'btn btn-ghost btn-sm'));
    }
    var more = [{ label: 'Check the connection', run: check },
                { label: 'Connection settings', run: function () {
                  location.hash = '#/app/domains/' + site.id; } }];
    if (site.linked_bot_id) {
      more.push({ label: 'Refresh the chat button', run: function () {
        api('POST', '/api/sites/' + site.id + '/widget').then(function (d) {
          toast(d.message || 'Chat button updated', true);
          refresh();
        }).catch(function (e) { toast(e.message, false); });
      } });
    }
    more.push({ label: 'Remove this address', danger: true, run: function () {
      if (!confirm('Remove ' + site.domain + '? Your website stops showing at this ' +
                   'address. Your pages are kept.')) return;
      api('DELETE', '/api/sites/' + site.id).then(function (res) {
        // "Could not" with a green tick read as done.
        toast(res.dry_run ? 'We could not remove the address right now. Please ask an Ascend specialist.'
                          : (res.message || 'Removed ' + site.domain), !res.dry_run);
        refresh();
      }).catch(function (e) { toast(e.message, false); });
    } });
    actions.appendChild(rowMenu(more));
    card.appendChild(actions);
    return card;
  }

  function viewSites() {
    var owner = isOwner(state.user);
    var container = el('div', 'container');
    var head = el('div', 'page-head');
    head.innerHTML = owner
      ? '<div><h2>Sites</h2><p>Point a domain at this server and the platform serves it over HTTPS.</p></div>'
      : '<div><h2>My website</h2><p>Your web address and the pages on your website.</p></div>';
    var manager = canAdmin(state.user);
    var addBtn = null;
    if (manager) {
      addBtn = el('button', 'btn btn-primary',
        owner ? '+ New site' : '+ Add my web address');
      addBtn.onclick = function () { siteEditor(null, refresh); };
      head.appendChild(addBtn);
    }
    container.appendChild(head);

    var banner = el('div', 'panel-card');
    container.appendChild(banner);
    var grid = el('div', 'grid');
    container.appendChild(grid);

    function refresh() {
      api('GET', '/api/sites?summary=1').then(function (d) {
        SITE_TARGETS = d.targets || [];
        banner.innerHTML = owner
          ? '<h3>How this works</h3><div class="muted">' +
            (d.dry_run
              ? 'Dry-run: nothing is written to disk or the web server until you set <code>ALLOW_LIVE_ACTIONS=1</code>.'
              : 'Live: provisioning runs the real commands and may ask for approval.') +
            (d.server_ip
              ? '<br>Server IP: <b>' + esc(d.server_ip) + '</b>'
              : '<br>Set <code>SERVER_IP</code> so the DNS hints are accurate.') +
            '</div>'
          : '<h3>Your web address</h3><div class="muted">This is where people find your ' +
            'website, like yourbusiness.com. We guide you through connecting it, or an ' +
            'Ascend specialist can do it for you.</div><div class="card-actions mt"></div>';
        grid.innerHTML = '';
        var sites = d.sites || [];
        banner.hidden = false;
        if (addBtn) addBtn.hidden = false;
        if (!sites.length) {
          if (manager && !owner) {
            (banner.querySelector('.card-actions') || banner).appendChild(
              askAgencyButton('domain', null, 'Ask an Ascend specialist to connect your web address',
                'My web address is: '));
          }
          grid.innerHTML = '<div class="empty-state" style="grid-column:1/-1"><div class="big">' +
            icon('globe') + '</div><strong>' +
            (owner ? 'No websites yet' : 'Your website is not online yet') + '</strong><p>' +
            (owner
              ? 'Add a domain and point its DNS at this server to go live.'
              : (manager ? 'Add the web address you own, like yourbusiness.com, and we ' +
                           'walk you through putting your website on it.'
                         : 'Ask an admin on your team to connect your website.')) +
            '</p><div class="empty-actions"></div></div>';
          if (manager && !owner) {
            var addFirst = el('button', 'btn btn-primary', 'Add my web address');
            addFirst.type = 'button';
            addFirst.onclick = function () { siteEditor(null, refresh); };
            grid.querySelector('.empty-actions').appendChild(addFirst);
          }
          // One action on the page: with nothing connected it is the button in the
          // middle of the screen, so the one in the corner steps aside.
          if (addBtn && !owner) addBtn.hidden = true;
          return;
        }
        if (addBtn && owner) addBtn.className = 'btn btn-primary';
        if (!owner) {
          // The address card says it all once there is one; the explainer above it and
          // a second primary button would only compete with "Connect it".
          banner.hidden = true;
          if (addBtn) {
            addBtn.className = 'btn btn-ghost';
            addBtn.textContent = '+ Add another address';
          }
        }
        sites.forEach(function (site) { grid.appendChild(siteCard(site, refresh)); });
      }).catch(function (e) { toast(e.message, false); });
    }

    refresh();
    container.appendChild(pagesCard());
    return container;
  }

  function siteCard(site, refresh) {
    var owner = isOwner(state.user);
    var manager = canAdmin(state.user);
    var card = el('div', 'bot-card');
    var top = el('div', 'bot-card-top');
    var av = el('div', 'bot-avatar');
    av.style.background = site.status === 'live' ? '#16a34a' : (site.status === 'error' ? '#dc2626' : '#4f46e5');
    av.innerHTML = icon('globe');
    top.appendChild(av);
    var names = el('div');
    names.innerHTML = '<div class="bot-card-name">' + esc(site.domain) + '</div>' +
      (owner ? '<div class="bot-card-assistant">' + esc(site.target) + ' target</div>' : '');
    top.appendChild(names);
    card.appendChild(top);

    var meta = el('div', 'bot-card-meta');
    meta.innerHTML = '<span>' + siteStatusBadge(site.status, !owner) + '</span>' +
      (owner ? '<span>ssl: ' + esc(site.ssl_status) + '</span>' : '');
    card.appendChild(meta);

    if (site.url) {
      var link = el('div');
      link.innerHTML = '<a href="' + esc(site.url) + '" target="_blank" rel="noopener">' + esc(site.url) + '</a>';
      card.appendChild(link);
    }
    if (owner && site.last_error) card.appendChild(el('div', 'muted', site.last_error));
    if (owner && site.dns_last_ip) {
      card.appendChild(el('div', 'muted', 'resolves to ' + esc(site.dns_last_ip)));
    }

    if (!owner) return simpleSiteCard(site, refresh, card);

    var actions = el('div', 'card-actions');
    var dns = el('button', 'btn btn-ghost btn-sm', owner ? 'DNS & SSL' : 'Domain setup');
    // One implementation, in the Domains tab - this used to open a second, older modal.
    dns.onclick = function () { location.hash = '#/app/domains/' + site.id; };
    var check = el('button', 'btn btn-ghost btn-sm', owner ? 'Check DNS' : 'Check connection');
    check.onclick = function () {
      api('POST', '/api/sites/' + site.id + '/check').then(function (d) {
        toast(d.check.ok ? 'Your domain is connected'
                         : (owner ? 'DNS: ' + d.check.reason : 'The domain is not connected yet'),
              d.check.ok);
        refresh();
      }).catch(function (e) { toast(e.message, false); });
    };
    var provision = el('button', 'btn btn-primary btn-sm', owner ? 'Provision' : 'Publish website');
    provision.onclick = function () {
      provision.disabled = true;
      api('POST', '/api/sites/' + site.id + '/provision').then(function (d) {
        if (owner) {
          toast('Provisioning queued', true);
          location.hash = '#/jobs/' + d.job.id;
        } else {
          toast('We are preparing your website. This can take a moment.', true);
          refresh();
        }
      }).catch(function (e) { toast(e.message, false); })
        .finally(function () { provision.disabled = false; });
    };
    actions.appendChild(dns);
    actions.appendChild(check);
    if (manager && site.linked_bot_id) {
      var chatButton = el('button', 'btn btn-primary btn-sm', 'Refresh chat button');
      chatButton.onclick = function () {
        chatButton.disabled = true;
        api('POST', '/api/sites/' + site.id + '/widget').then(function (d) {
          toast(d.message || 'Chat button updated', true);
          refresh();
        }).catch(function (e) { toast(e.message, false); })
          .finally(function () { chatButton.disabled = false; });
      };
      actions.appendChild(chatButton);
    }
    if (manager) actions.appendChild(provision);
    if (owner) {
      var edit = el('button', 'btn btn-ghost btn-sm', 'Edit');
      edit.onclick = function () { siteEditor(site, refresh); };
      actions.appendChild(edit);
    }
    if (manager) {
      var del = el('button', 'btn btn-danger btn-sm', 'Remove domain');
      del.onclick = function () {
        if (!confirm('Remove ' + site.domain + '? ' +
                     'The website will stop being served. Your DNS records are ' +
                     'unchanged, and the website files and history are kept.')) return;
        del.disabled = true;
        api('DELETE', '/api/sites/' + site.id).then(function (res) {
          toast(res.dry_run
            ? (owner ? (res.message || 'Dry-run: nothing was removed')
                     : 'We could not remove the domain right now. Please ask an Ascend specialist.')
            : (res.message || 'Removed ' + site.domain), true);
          refresh();
        }).catch(function (e) {
          del.disabled = false;
          toast(e.message, false);
        });
      };
      actions.appendChild(del);
    }
    card.appendChild(actions);
    return card;
  }

  function showDns(site) {
    api('GET', '/api/sites/' + site.id + '/dns').then(function (d) {
      var backdrop = el('div', 'modal-backdrop');
      var modal = el('div', 'modal');
      modal.innerHTML = '<h3>DNS for ' + esc(site.domain) + '</h3>' +
        '<p class="muted">Create these records at your DNS provider. Caddy issues the TLS certificate ' +
        'automatically once they resolve to this server.</p>';
      var table = el('table', 'table dns-table');
      table.innerHTML = '<thead><tr><th>Type</th><th>Name</th><th>Value</th><th>TTL</th></tr></thead>';
      var tbody = el('tbody');
      (d.records || []).forEach(function (record) {
        var tr = el('tr');
        tr.innerHTML = '<td>' + esc(record.type) + '</td><td><code>' + esc(record.name) + '</code></td>' +
          '<td><code>' + esc(record.value) + '</code></td><td>' + record.ttl + '</td>';
        tbody.appendChild(tr);
      });
      table.appendChild(tbody);
      modal.appendChild(table);
      var status = el('div', 'muted');
      status.textContent = d.check.ok
        ? 'This domain already resolves here.'
        : 'Currently resolves to: ' + ((d.check.resolved || []).join(', ') || 'nothing');
      modal.appendChild(status);
      var actions = el('div', 'modal-actions');
      var close = el('button', 'btn btn-ghost', 'Close');
      close.onclick = function () { backdrop.remove(); };
      actions.appendChild(close);
      modal.appendChild(actions);
      backdrop.appendChild(modal);
      backdrop.onclick = function (e) { if (e.target === backdrop) backdrop.remove(); };
      document.body.appendChild(backdrop);
    }).catch(function (e) { toast(e.message, false); });
  }

  function siteEditor(site, onSaved) {
    if (site && site.id && site.content_html === undefined) {
      // The list is a summary now; load the full site before editing its HTML.
      api('GET', '/api/sites/' + site.id).then(function (d) {
        siteEditor(d.site || site, onSaved);
      }).catch(function (e) { toast(e.message, false); });
      return;
    }
    site = site || {};
    var owner = isOwner(state.user);
    var isNew = !site.id;
    var mayLinkBot = !isNew && !!site.org_id && (owner || canAdmin(state.user));
    var backdrop = el('div', 'modal-backdrop');
    var modal = el('div', owner ? 'modal modal-wide' : 'modal');
    modal.innerHTML = owner
      ? '<h3>' + (isNew ? 'New site' : 'Edit ' + esc(site.domain)) + '</h3>' +
        '<p class="muted">The domain must already be pointed here (or be pointed after you save).</p>'
      : '<h3>' + (isNew ? 'Add your web address' : esc(site.domain)) + '</h3>' +
        (isNew
          ? '<p class="muted">Type the address you own, like yourbusiness.com. Next we ' +
            'show you, step by step, how to point it at your new website. Nothing ' +
            'changes on your current site until you finish those steps.</p>'
          : '');

    function field(label, input) {
      var wrap = el('div', 'field');
      wrap.innerHTML = '<label>' + esc(label) + '</label>';
      wrap.appendChild(input);
      return wrap;
    }

    var domain = el('input');
    domain.value = site.domain || '';
    domain.placeholder = owner ? 'example.com' : 'yourbusiness.com';
    domain.disabled = !isNew;
    domain.setAttribute('autocapitalize', 'none');
    domain.setAttribute('autocorrect', 'off');
    domain.setAttribute('spellcheck', 'false');
    domain.inputMode = 'url';
    // People paste what is in their browser bar: "https://www.mybakery.com/home".
    // Keep the name, drop the rest, instead of answering with a format error.
    function cleanDomain(value) {
      return String(value || '').trim().toLowerCase()
        .replace(/^[a-z]+:\/\//, '').replace(/[\/?#].*$/, '').replace(/\s+/g, '')
        .replace(/\.+$/, '')
        // "www.mybakery.com" is the same website as "mybakery.com", and www is set up
        // with it. Kept as typed, it was treated as a separate sub-address and the
        // steps on the next screen pointed the wrong name.
        .replace(/^www\./, '');
    }
    var siteError = el('div', 'form-error');

    var target = el('select');
    target.innerHTML = SITE_TARGETS.map(function (t) {
      return '<option value="' + esc(t.value) + '"' + (site.target === t.value ? ' selected' : '') + '>' +
        esc(t.label) + '</option>';
    }).join('') || '<option value="local">This server (local)</option>';

    var aliases = el('input');
    aliases.value = (site.aliases || []).join(', ');
    aliases.placeholder = 'www.example.com, blog.example.com';

    var docroot = el('input');
    docroot.value = site.docroot || '';
    docroot.placeholder = 'blank = automatic (/srv/sites/<domain>/public_html)';

    var content = el('textarea', 'prompt-box');
    content.value = site.content_html || '';
    content.placeholder = 'Leave blank to generate a landing page from your Business Profile.';

    var linkedBot = el('select');
    linkedBot.setAttribute('aria-label', 'Linked chatbot');
    var noBot = el('option', null, 'No chat assistant');
    noBot.value = '';
    linkedBot.appendChild(noBot);
    var currentBot = site.linked_bot_id || '';
    if (currentBot) {
      var currentOption = el('option', null, currentBot);
      currentOption.value = currentBot;
      linkedBot.appendChild(currentOption);
    }
    linkedBot.value = currentBot;
    api('GET', '/api/bots').then(function (d) {
      var seen = {};
      if (currentBot) seen[currentBot] = true;
      (d.bots || []).forEach(function (bot) {
        if (!bot || !bot.id) return;
        if (site.org_id && bot.org_id && bot.org_id !== site.org_id) return;
        if (seen[bot.id]) return;
        seen[bot.id] = true;
        var option = el('option', null, bot.name || bot.id);
        option.value = bot.id;
        linkedBot.appendChild(option);
      });
      linkedBot.value = currentBot;
    }).catch(function () { /* leave the current value visible */ });

    modal.appendChild(field(owner ? 'Domain' : 'Your web address', domain));
    if (!owner && isNew) {
      modal.appendChild(el('p', 'fine-print',
        'Do not have one yet? Press Cancel, then ask an Ascend specialist to get one for you.'));
    }
    modal.appendChild(siteError);
    if (owner) {
      modal.appendChild(field('Target', target));
      modal.appendChild(field('Aliases', aliases));
      modal.appendChild(field('Docroot', docroot));
      modal.appendChild(field('Content HTML', content));
    }
    if (mayLinkBot) {
      modal.appendChild(field('Linked chatbot', linkedBot));
      modal.appendChild(el('p', 'fine-print',
        'If the chat button is missing from the live page, press Refresh chat button. ' +
        'It updates the page directly and does not wait for a queued job.'));
    }

    var actions = el('div', 'modal-actions');
    var cancel = el('button', 'btn btn-ghost', 'Cancel');
    cancel.onclick = function () { backdrop.remove(); };
    var repair = el('button', 'btn btn-ghost', 'Refresh chat button');
    repair.onclick = function () {
      if (!site.id) { toast('Save the domain first', false); return; }
      repair.disabled = true;
      api('POST', '/api/sites/' + site.id + '/widget').then(function (d) {
        toast(d.message || 'Chat button updated', true);
        if (d.site) site = d.site;
        if (onSaved) onSaved();
      }).catch(function (e) { toast(e.message, false); })
        .finally(function () { repair.disabled = false; });
    };
    var save = el('button', 'btn btn-primary', owner ? 'Save' : 'Continue');
    save.onclick = function () {
      var payload = owner
        ? {
            domain: domain.value.trim().toLowerCase(),
            target: target.value,
            aliases: aliases.value.split(',').map(function (a) { return a.trim(); }).filter(Boolean),
            docroot: docroot.value,
            content_html: content.value
          }
        : { domain: cleanDomain(domain.value), target: 'local' };
      if (mayLinkBot) payload.linked_bot_id = linkedBot.value;
      siteError.textContent = '';
      if (!owner && isNew && !payload.domain) {
        siteError.textContent = 'Type your web address first, like yourbusiness.com.';
        domain.focus();
        return;
      }
      if (!owner && isNew && !/^[a-z0-9-]+(\.[a-z0-9-]+)+$/.test(payload.domain)) {
        siteError.textContent = 'That does not look like a web address. It should look ' +
          'like yourbusiness.com, with no spaces.';
        domain.focus();
        return;
      }
      if (!owner && isNew) domain.value = payload.domain;
      save.disabled = true;
      var request = isNew ? api('POST', '/api/sites', payload) : api('PUT', '/api/sites/' + site.id, payload);
      request
        .then(function (res) {
          toast(owner || !isNew ? 'Saved' : 'Added. Here is how to connect it.', true);
          backdrop.remove();
          if (onSaved) onSaved();
          // A client who just added a domain needs its records next, not a list.
          var created = (res && res.site) || {};
          if (isNew && !isOwner(state.user) && created.id) {
            location.hash = '#/app/domains/' + created.id;
          }
        })
        .catch(function (e) {
          // Beside the box it is about, where it stays until it is fixed.
          if (owner) toast(e.message, false);
          else siteError.textContent = e.message;
        })
        .finally(function () { save.disabled = false; });
    };
    domain.addEventListener('keydown', function (ev) {
      if (ev.key === 'Enter') { ev.preventDefault(); save.click(); }
    });
    actions.appendChild(cancel);
    if (!isNew) actions.appendChild(repair);

    actions.appendChild(save);
    modal.appendChild(actions);

    backdrop.appendChild(modal);
    backdrop.onclick = function (e) { if (e.target === backdrop) backdrop.remove(); };
    backdrop.addEventListener('keydown', function (ev) {
      if (ev.key === 'Escape') backdrop.remove();
    });
    document.body.appendChild(backdrop);
    if (isNew) { try { domain.focus(); } catch (e) { /* not focusable */ } }
  }

  // ---------- Servers (SSH targets) ----------
  function viewServers() {
    var container = el('div', 'container');
    var head = el('div', 'page-head');
    head.innerHTML = '<div><h2>Servers</h2><p>Remote hosts the Operator agent may deploy to. Nothing runs without the policy check and your approval.</p></div>';
    var addBtn = el('button', 'btn btn-primary', '+ New server');
    addBtn.onclick = function () { hostEditor(null, refresh); };
    head.appendChild(addBtn);
    container.appendChild(head);

    var banner = el('div', 'panel-card');
    container.appendChild(banner);
    var tableWrap = el('div', 'mt');
    container.appendChild(tableWrap);

    function refresh() {
      api('GET', '/api/ssh-hosts').then(function (d) {
        banner.innerHTML = '<h3>Safety</h3><div class="muted">' +
          (d.dry_run
            ? 'Dry-run: no SSH connection is opened until you set <code>ALLOW_LIVE_ACTIONS=1</code>.'
            : 'Live: commands and uploads require your approval.') +
          '<br>Key-based auth only, host keys are pinned, and every command must pass the policy allowlist.' +
          '</div>';
        var hosts = d.hosts || [];
        if (!hosts.length) {
          tableWrap.innerHTML = '<div class="empty-state"><div class="big">' + icon('server') + '</div><strong>No servers yet</strong><p>Add an SSH target only if you deploy to hardware other than this one.</p></div>';
          return;
        }
        var table = el('table', 'table');
        table.innerHTML = '<thead><tr><th>Label</th><th>Host</th><th>User</th><th>Root</th><th>State</th><th></th></tr></thead>';
        var tbody = el('tbody');
        hosts.forEach(function (host) {
          var tr = el('tr');
          tr.innerHTML = '<td>' + esc(host.label) + '</td>' +
            '<td><code>' + esc(host.host) + ':' + host.port + '</code></td>' +
            '<td>' + esc(host.username) + '</td>' +
            '<td><code>' + esc(host.sites_root || host.allowed_root) + '</code></td>' +
            '<td>' + (host.enabled ? '<span class="badge badge-done">enabled</span>'
                                   : '<span class="badge badge-status">off</span>') + '</td>';
          var td = el('td');
          var actions = el('div', 'card-actions');
          var test = el('button', 'btn btn-ghost btn-sm', 'Test');
          test.onclick = function () {
            api('POST', '/api/ssh-hosts/' + host.id + '/test').then(function (r) {
              toast(r.ok ? 'Connected: ' + r.output : (r.dry_run ? r.output : 'Failed: ' + r.output), r.ok);
            }).catch(function (e) { toast(e.message, false); });
          };
          var toggle = el('button', 'btn btn-ghost btn-sm', host.enabled ? 'Disable' : 'Enable');
          toggle.onclick = function () {
            api('PUT', '/api/ssh-hosts/' + host.id, { enabled: !host.enabled })
              .then(refresh).catch(function (e) { toast(e.message, false); });
          };
          var edit = el('button', 'btn btn-ghost btn-sm', 'Edit');
          edit.onclick = function () { hostEditor(host, refresh); };
          var del = el('button', 'btn btn-danger btn-sm', 'Delete');
          del.onclick = function () {
            if (!confirm('Delete server ' + host.label + '?')) return;
            api('DELETE', '/api/ssh-hosts/' + host.id)
              .then(function () { toast('Deleted', true); refresh(); })
              .catch(function (e) { toast(e.message, false); });
          };
          actions.appendChild(test);
          actions.appendChild(toggle);
          actions.appendChild(edit);
          actions.appendChild(del);
          td.appendChild(actions);
          tr.appendChild(td);
          tbody.appendChild(tr);
        });
        table.appendChild(tbody);
        tableWrap.innerHTML = '';
        tableWrap.appendChild(table);
      }).catch(function (e) { toast(e.message, false); });
    }

    refresh();
    return container;
  }

  function hostEditor(host, onSaved) {
    host = host || {};
    var isNew = !host.id;
    var backdrop = el('div', 'modal-backdrop');
    var modal = el('div', 'modal modal-wide');
    modal.innerHTML = '<h3>' + (isNew ? 'New server' : 'Edit ' + esc(host.label)) + '</h3>' +
      '<p class="muted">Use a dedicated unprivileged deploy user. The private key stays on this server ' +
      'and is never sent to a model.</p>';

    function field(label, input) {
      var wrap = el('div', 'field');
      wrap.innerHTML = '<label>' + esc(label) + '</label>';
      wrap.appendChild(input);
      return wrap;
    }

    var label = el('input'); label.value = host.label || ''; label.placeholder = 'web1';
    var hostname = el('input'); hostname.value = host.host || ''; hostname.placeholder = '203.0.113.10';
    var port = el('input'); port.type = 'number'; port.value = host.port || 22;
    var username = el('input'); username.value = host.username || 'deploy'; username.placeholder = 'deploy';
    var keyPath = el('input'); keyPath.value = host.private_key_path || '';
    keyPath.placeholder = '/opt/ascendplatform/.ssh/id_deploy';
    var fingerprint = el('input'); fingerprint.value = host.host_key_fingerprint || '';
    fingerprint.placeholder = 'SHA256:... (from ssh-keyscan | ssh-keygen -lf -)';
    var sitesRoot = el('input'); sitesRoot.value = host.sites_root || host.allowed_root || '';
    sitesRoot.placeholder = '/home/deploy/sites';

    modal.appendChild(field('Label', label));
    modal.appendChild(field('Host', hostname));
    modal.appendChild(field('Port', port));
    modal.appendChild(field('Username', username));
    modal.appendChild(field('Private key path', keyPath));
    modal.appendChild(field('Host key fingerprint', fingerprint));
    modal.appendChild(field('Sites root (all writes are confined here)', sitesRoot));

    var actions = el('div', 'modal-actions');
    var cancel = el('button', 'btn btn-ghost', 'Cancel');
    cancel.onclick = function () { backdrop.remove(); };
    var save = el('button', 'btn btn-primary', 'Save');
    save.onclick = function () {
      var payload = {
        label: label.value,
        host: hostname.value,
        port: parseInt(port.value, 10) || 22,
        username: username.value,
        private_key_path: keyPath.value,
        host_key_fingerprint: fingerprint.value,
        allowed_root: sitesRoot.value,
        sites_root: sitesRoot.value
      };
      save.disabled = true;
      var request = isNew
        ? api('POST', '/api/ssh-hosts', payload)
        : api('PUT', '/api/ssh-hosts/' + host.id, payload);
      request
        .then(function () { toast('Saved', true); backdrop.remove(); if (onSaved) onSaved(); })
        .catch(function (e) { toast(e.message, false); })
        .finally(function () { save.disabled = false; });
    };
    actions.appendChild(cancel);
    actions.appendChild(save);
    modal.appendChild(actions);

    backdrop.appendChild(modal);
    backdrop.onclick = function (e) { if (e.target === backdrop) backdrop.remove(); };
    document.body.appendChild(backdrop);
  }



  // ---------- Agent jobs ----------
  // Tasks registered on the server (jobs.TASKS).
  var JOB_TASKS = ['agent_team', 'site_provision', 'echo'];
  var STATUS_CLASS = {
    queued: 'badge-queued',
    running: 'badge-running',
    done: 'badge-done',
    failed: 'badge-failed',
    cancelled: 'badge-cancelled'
  };

  function statusBadge(status) {
    return '<span class="badge ' + (STATUS_CLASS[status] || 'badge-status') + '">' + esc(status) + '</span>';
  }

  // "published" must never describe content the live page does not have. A draft with a
  // URL is the honest state after an edit: the old version is still live, and this one
  // needs Publish.
  function deliverableBadge(item) {
    if (!isOwner(state.user)) {
      // Green for live or sent, grey for not yet, red for a problem.
      var tone = item.status === 'draft' && item.url ? 'badge-warn'
        : ({ published: 'badge-done', scheduled: 'badge-running', failed: 'badge-failed' }[
            item.status] || 'badge-status');
      return '<span class="badge ' + tone + '">' + esc(plainStatus(item)) + '</span>';
    }
    if (item.status === 'draft' && item.url) {
      return '<span class="badge badge-warn">draft changes</span>';
    }
    return statusBadge(item.status);
  }

  // A business owner asks "is it live?", not "what is its status?".
  function plainStatus(item) {
    var email = item.kind === 'email';
    if (item.status === 'draft' && item.url) return 'Changes not live yet';
    return {
      draft: email ? 'Not sent yet' : 'Not live yet',
      published: email ? 'Sent' : 'Live',
      scheduled: 'Scheduled',
      failed: email ? 'Did not send' : 'Needs attention'
    }[item.status] || String(item.status || '').replace(/_/g, ' ');
  }

  function viewJobs() {
    var container = el('div', 'container');
    var head = el('div', 'page-head');
    head.innerHTML = '<div><h2>Agent jobs</h2><p>Long-running AutoGen runs with a live transcript.</p></div>';
    container.appendChild(head);

    var form = el('div', 'form-card');
    form.innerHTML = '<h3>New job</h3>';
    function f(label, input) { var d = el('div', 'field'); d.innerHTML = '<label>' + label + '</label>'; d.appendChild(input); return d; }

    var prompt = el('textarea', 'prompt-box');
    prompt.placeholder = 'Describe the task, e.g. "Build a landing page for client X with a logo and a launch email"';
    form.appendChild(f('Prompt', prompt));

    var task = el('select');
    task.innerHTML = JOB_TASKS.map(function (t) { return '<option value="' + t + '">' + t + '</option>'; }).join('');
    form.appendChild(f('Task', task));

    var mode = el('select');
    mode.innerHTML = '<option value="selector">selector - a router picks who speaks</option>' +
      '<option value="round_robin">round_robin - fixed turn order</option>';
    form.appendChild(f('Team mode', mode));

    var runBtn = el('button', 'btn btn-primary', 'Run job');
    runBtn.onclick = function () {
      if (!prompt.value.trim()) { toast('Prompt is required', false); return; }
      runBtn.disabled = true;
      api('POST', '/api/jobs', { prompt: prompt.value.trim(), task: task.value, team_mode: mode.value })
        .then(function (d) { location.hash = '#/jobs/' + d.job.id; })
        .catch(function (e) { toast(e.message, false); })
        .finally(function () { runBtn.disabled = false; });
    };
    form.appendChild(runBtn);
    container.appendChild(form);

    var tableWrap = el('div', 'mt');
    container.appendChild(tableWrap);

    function refresh() {
      api('GET', '/api/jobs').then(function (d) {
        var jobs = d.jobs || [];
        if (!jobs.length) {
          tableWrap.innerHTML = '<div class="empty-state"><div class="big">' + icon('cog') + '</div><strong>No jobs yet</strong><p>Jobs are what the agent team runs; start one from the box above.</p></div>';
          return;
        }
        var table = el('table', 'table');
        table.innerHTML = '<thead><tr><th>ID</th><th>Title</th><th>Task</th><th>Status</th><th>Created</th><th></th></tr></thead>';
        var tbody = el('tbody');
        jobs.forEach(function (j) {
          var tr = el('tr');
          tr.innerHTML = '<td>' + j.id + '</td><td>' + esc(j.title) + '</td><td>' + esc(j.task) + '</td>' +
            '<td>' + statusBadge(j.status) + '</td><td>' + esc(fmtDate(j.created_at)) + '</td>';
          var td = el('td');
          var open = el('button', 'btn btn-ghost btn-sm', 'Open');
          open.onclick = function () { location.hash = '#/jobs/' + j.id; };
          td.appendChild(open);
          tr.appendChild(td);
          tbody.appendChild(tr);
        });
        table.appendChild(tbody);
        tableWrap.innerHTML = '';
        tableWrap.appendChild(table);
      }).catch(function (e) { toast(e.message, false); });
    }

    refresh();
    var timer = setInterval(refresh, 3000);
    onCleanup(function () { clearInterval(timer); });

    return container;
  }

  // One destination for "work on this with the canvas open". The hash is the only way in:
  // the Studio owns its own thread and voice host, so a link is a fresh page, and an
  // in-page switch never touches location.hash (that would re-render the shell).
  function openInStudio(kind, id) {
    location.hash = '#/app/studio/' + kind + '/' + id;
  }

  function viewJob(jobId) {
    var container = el('div', 'container');
    var head = el('div', 'page-head');
    head.innerHTML = '<div><h2>Job #' + esc(jobId) + '</h2><p class="muted">Live transcript</p></div>';
    var back = el('button', 'btn btn-ghost', '← Back');
    back.onclick = function () { location.hash = '#/jobs'; };
    head.appendChild(back);
    var studio = el('button', 'btn btn-primary', 'Change with AI');
    studio.onclick = function () { openInStudio('job', jobId); };
    head.appendChild(studio);
    container.appendChild(head);

    var meta = el('div', 'panel-card');
    container.appendChild(meta);

    var log = el('div', 'panel-card');
    log.innerHTML = '<h3>Transcript</h3>';
    var transcript = el('div', 'transcript');
    log.appendChild(transcript);
    container.appendChild(log);

    var actions = el('div');
    actions.style.cssText = 'display:flex;gap:8px;';
    var cancel = el('button', 'btn btn-danger btn-sm', 'Cancel job');
    cancel.onclick = function () {
      api('POST', '/api/jobs/' + jobId + '/cancel')
        .then(function () { toast('Cancellation requested', true); poll(); })
        .catch(function (e) { toast(e.message, false); });
    };
    actions.appendChild(cancel);
    container.appendChild(actions);

    var approvalsCard = el('div', 'panel-card');
    approvalsCard.innerHTML = '<h3>Approvals</h3>';
    var approvalsBody = el('div');
    approvalsCard.appendChild(approvalsBody);
    container.appendChild(approvalsCard);

    var approvalTimer = null;

    function decide(id, decision) {
      api('POST', '/api/approvals/' + id + '/' + decision)
        .then(function () { toast('Recorded', true); refreshApprovals(); })
        .catch(function (e) { toast(e.message, false); });
    }

    function refreshApprovals() {
      api('GET', '/api/approvals?status=pending').then(function (d) {
        approvalsBody.innerHTML = '';
        if (d.dry_run) {
          approvalsBody.appendChild(el('div', 'muted',
            'Dry-run mode: write and exec actions are simulated, so nothing needs approval.'));
          return;
        }
        var rows = (d.approvals || []).filter(function (a) {
          return a.job_id == null || Number(a.job_id) === Number(jobId);
        });
        if (!rows.length) {
          approvalsBody.appendChild(el('div', 'muted', 'Nothing waiting for approval.'));
          return;
        }
        rows.forEach(function (approval) {
          var row = el('div', 'approval-row');
          row.appendChild(el('div', null, approval.tool + ' - ' + approval.summary));
          var buttons = el('div', 'card-actions');
          var ok = el('button', 'btn btn-primary btn-sm', 'Approve');
          ok.onclick = function () { decide(approval.id, 'approve'); };
          var no = el('button', 'btn btn-danger btn-sm', 'Deny');
          no.onclick = function () { decide(approval.id, 'deny'); };
          buttons.appendChild(ok);
          buttons.appendChild(no);
          row.appendChild(buttons);
          approvalsBody.appendChild(row);
        });
      }).catch(function () {});
    }

    refreshApprovals();
    approvalTimer = setInterval(refreshApprovals, 3000);
    onCleanup(function () { if (approvalTimer) clearInterval(approvalTimer); });

    var lastSeq = 0;
    var timer = null;
    var source = null;

    function renderMeta(job, artifacts) {
      meta.innerHTML = '<div class="event-head"><span>Status: ' + statusBadge(job.status) +
        '</span><span>Task: ' + esc(job.task) + '</span></div>' +
        '<div class="muted" style="font-size:13px;margin-top:8px;">' + esc(job.prompt) + '</div>' +
        (job.result ? '<div class="mt"><b>Result:</b> ' + esc(job.result) + '</div>' : '') +
        (job.error ? '<div class="mt" style="color:#991b1b;"><b>Error:</b> ' + esc(job.error) + '</div>' : '') +
        (artifacts && artifacts.length ? '<div class="mt"><b>Artifacts:</b> ' + artifacts.length + '</div>' : '');
    }

    function appendEvents(events) {
      events.forEach(function (ev) {
        lastSeq = Math.max(lastSeq, ev.seq);
        var node = el('div', 'event type-' + ev.type);
        var eh = el('div', 'event-head');
        eh.innerHTML = '<span>#' + ev.seq + ' · ' + esc(ev.source) + '</span><span>' + esc(ev.type) + '</span>';
        node.appendChild(eh);
        node.appendChild(el('div', 'event-body', ev.content));
        transcript.appendChild(node);
      });
      transcript.scrollTop = transcript.scrollHeight;
    }

    function poll() {
      api('GET', '/api/jobs/' + jobId + '/events?after=' + lastSeq).then(function (d) {
        renderMeta(d.job, d.artifacts);
        appendEvents(d.events || []);
      }).catch(function (e) { toast(e.message, false); });
    }

    function closeStream() {
      if (source) { source.close(); source = null; }
      if (timer) { clearInterval(timer); timer = null; }
    }

    // Live transcript over Server-Sent Events, with a polling fallback.
    function startStream() {
      if (typeof EventSource === 'undefined') {
        timer = setInterval(poll, 1500);
        return;
      }
      source = new EventSource('/api/jobs/' + jobId + '/stream?after=' + lastSeq);
      ['message', 'system', 'error', 'tool_call', 'tool_result'].forEach(function (kind) {
        source.addEventListener(kind, function (evt) {
          try { appendEvents([JSON.parse(evt.data)]); } catch (e) {}
        });
      });
      source.addEventListener('end', function () {
        closeStream();
        poll();
      });
      source.onerror = function () {
        closeStream();
        toast('Live stream interrupted - polling instead', false);
        timer = setInterval(poll, 1500);
      };
    }

    // Catch up on existing events, then stream anything new.
    api('GET', '/api/jobs/' + jobId + '/events?after=0').then(function (d) {
      renderMeta(d.job, d.artifacts);
      appendEvents(d.events || []);
      if (['done', 'failed', 'cancelled'].indexOf(d.job.status) === -1) startStream();
    }).catch(function (e) { toast(e.message, false); });

    onCleanup(closeStream);

    return container;
  }

  // ---------- Shared form modal ----------
  // fields: [{name, label, type, value, options, placeholder, help}]. onSubmit gets
  // (data, fail, ok), so a rejected save shows the server's message in place.
  function formModal(title, fields, onSubmit, submitLabel) {
    var backdrop = el('div', 'modal-backdrop');
    var modal = el('div', 'modal');
    modal.appendChild(el('h3', null, title));
    var form = el('form', 'form');
    var inputs = {};
    fields.forEach(function (f) {
      var wrap = el('label', 'field');
      wrap.appendChild(el('span', null, f.label));
      var input;
      if (f.type === 'select') {
        input = el('select');
        (f.options || []).forEach(function (opt) {
          var isObj = opt && typeof opt === 'object';
          var option = el('option', null, isObj ? (opt.label || opt.value) : opt);
          option.value = isObj ? opt.value : opt;
          input.appendChild(option);
        });
        // Setting a value no option has leaves the box blank and submits an empty
        // answer (the invite dialog's Role did exactly that). Only a given value is
        // applied; otherwise the first choice stays selected.
        if (f.value != null && f.value !== '') input.value = f.value;
        if (input.selectedIndex < 0 && input.options.length) input.selectedIndex = 0;
      } else if (f.type === 'textarea') {
        input = el('textarea');
        input.value = f.value || '';
      } else {
        input = el('input');
        input.type = f.type || 'text';
        input.value = f.value || '';
      }
      if (f.placeholder) input.placeholder = f.placeholder;
      inputs[f.name] = input;
      wrap.appendChild(input);
      if (f.help) wrap.appendChild(el('small', 'muted', f.help));
      form.appendChild(wrap);
    });
    var error = el('div', 'form-error');
    form.appendChild(error);
    var actions = el('div', 'modal-actions');
    var cancel = el('button', 'btn btn-ghost', 'Cancel');
    cancel.type = 'button';
    cancel.onclick = function () { backdrop.remove(); };
    var save = el('button', 'btn btn-primary', submitLabel || 'Save');
    save.type = 'submit';
    actions.appendChild(cancel);
    actions.appendChild(save);
    form.appendChild(actions);
    form.onsubmit = function (ev) {
      ev.preventDefault();
      var data = {};
      Object.keys(inputs).forEach(function (key) { data[key] = inputs[key].value; });
      save.disabled = true;
      error.textContent = '';
      onSubmit(data, function (message) {
        save.disabled = false;
        error.textContent = message || 'That did not work';
      }, function () {
        backdrop.remove();
      });
    };
    modal.appendChild(form);
    backdrop.appendChild(modal);
    document.body.appendChild(backdrop);
    modal.setAttribute('role', 'dialog');
    modal.setAttribute('aria-modal', 'true');
    modal.setAttribute('aria-label', title);
    // Escape closes it, and the first box is ready to type in.
    backdrop.addEventListener('keydown', function (ev) {
      if (ev.key === 'Escape') { ev.stopPropagation(); backdrop.remove(); }
    });
    var firstKey = Object.keys(inputs)[0];
    if (firstKey && inputs[firstKey].type !== 'color') {
      try { inputs[firstKey].focus(); } catch (e) { /* not focusable */ }
    }
    return backdrop;
  }

  // ---------- Platform: every connected domain, including deleted clients ----------
  function viewPlatformDomains() {
    var container = el('div', 'container');
    var head = el('div', 'page-head');
    head.innerHTML = '<div><h2>Domains</h2><p class="muted">Every connected domain, ' +
      'who owns it, and whether it is still being served. Domains whose client was ' +
      'deleted stay here so their web-server config can be cleaned up.</p></div>';
    var reload = el('button', 'btn btn-ghost', 'Refresh');
    reload.onclick = function () { load(); };
    head.appendChild(reload);
    container.appendChild(head);

    var banner = el('div', 'panel-card mt');
    container.appendChild(banner);
    var search = el('input');
    search.type = 'search';
    search.placeholder = 'Search domain or client';
    search.className = 'search-input';
    var bar = el('div', 'chip-input');
    bar.appendChild(search);
    container.appendChild(bar);
    var body = el('div', 'mt');
    container.appendChild(body);
    var all = [];

    function remove(site, button) {
      if (!confirm('Remove ' + site.domain + '? ' +
                   'The website will stop being served. DNS records at the registrar are ' +
                   'unchanged, and website files and history are kept.')) return;
      button.disabled = true;
      api('DELETE', '/api/sites/' + site.id).then(function (res) {
        toast(res.dry_run ? (res.message || 'Dry-run: nothing was removed')
                          : (res.message || 'Removed ' + site.domain), true);
        load();
      }).catch(function (e) {
        button.disabled = false;
        toast(e.message, false);
      });
    }

    function render() {
      body.innerHTML = '';
      var needle = (search.value || '').trim().toLowerCase();
      var rows = all.filter(function (site) {
        if (!needle) return true;
        return (site.domain || '').toLowerCase().indexOf(needle) >= 0 ||
          (site.org_name || '').toLowerCase().indexOf(needle) >= 0;
      });
      if (!rows.length) {
        body.appendChild(el('p', 'muted', all.length
          ? 'No domains match that search.'
          : 'No domains are connected yet.'));
        return;
      }
      var table = el('table', 'table');
      table.innerHTML = '<thead><tr><th>Domain</th><th>Client</th><th>Status</th>' +
        '<th>SSL</th><th>Target</th><th>Points at</th><th>Website</th><th></th></tr></thead>';
      var tbody = el('tbody');
      rows.forEach(function (site) {
        var tr = el('tr');
        var client = site.orphaned
          ? '<span class="badge badge-failed">Deleted client</span>' +
            '<div class="muted">org #' + esc(site.org_id == null ? '-' : site.org_id) + '</div>'
          : '<a href="#/platform/clients/' + site.org_id + '">' + esc(site.org_name) +
            '</a>';
        var url = site.url
          ? '<a href="' + esc(site.url) + '" target="_blank" rel="noopener">Open</a>'
          : '<span class="muted">not live</span>';
        tr.innerHTML = '<td><strong>' + esc(site.domain || '(missing)') + '</strong></td>' +
          '<td>' + client + '</td>' +
          '<td>' + siteStatusBadge(site.status) + '</td>' +
          '<td class="fine-print">' + esc(site.ssl_status || 'not issued') + '</td>' +
          '<td><code>' + esc(site.target || 'local') + '</code></td>' +
          '<td><code>' + esc(site.dns_last_ip || 'not checked') + '</code></td>' +
          '<td>' + url + '</td>';
        var actions = el('td', 'row-actions');
        if (!site.orphaned) {
          var openClient = el('a', 'btn btn-ghost btn-sm', 'Open client');
          openClient.href = '#/platform/clients/' + site.org_id;
          actions.appendChild(openClient);
        }
        var records = el('a', 'btn btn-ghost btn-sm', 'Records');
        records.href = '#/app/domains/' + site.id;
        actions.appendChild(records);
        var removeButton = el('button', 'btn btn-danger btn-sm', 'Remove domain');
        removeButton.onclick = function () { remove(site, removeButton); };
        actions.appendChild(removeButton);
        tr.appendChild(actions);
        tbody.appendChild(tr);
      });
      table.appendChild(tbody);
      body.appendChild(table);
    }

    function load() {
      api('GET', '/api/platform/domains').then(function (d) {
        all = d.domains || [];
        var counts = d.counts || {};
        banner.innerHTML = '<h3 class="card-title">' + (counts.total || 0) + ' domain' +
          (counts.total === 1 ? '' : 's') + '</h3>' +
          '<p class="muted">' + (counts.live || 0) + ' live · ' +
          (counts.pending || 0) + ' waiting · ' + (counts.error || 0) + ' with errors · ' +
          '<strong>' + (counts.orphaned || 0) + ' deleted-client</strong></p>' +
          (d.dry_run ? '<p><span class="badge badge-queued">dry run</span> ' +
            'Removing a domain will only pretend to write the web-server config.</p>' : '') +
          '<p class="fine-print">Server address ' + esc(d.server_ip || 'unknown') +
          '. Removing a domain stops the site; it does not change DNS at the registrar.</p>';
        render();
      }).catch(function (e) { toast(e.message, false); });
    }

    search.oninput = render;
    load();
    return container;
  }

  // ---------- Clients (platform console: onboarding) ----------
  var PLANS = ['trial', 'standard', 'pro', 'enterprise'];
  var ORG_STATUSES = ['active', 'suspended', 'cancelled'];

  function deleteClient(org, done) {
    if (!confirm('Delete "' + org.name + '"? Their logins must be removed first. ' +
                 'Connected domains must be disconnected in Platform → Domains ' +
                 'before the client can be deleted.')) return;
    api('DELETE', '/api/orgs/' + org.id)
      .then(function () { toast('Deleted', true); if (done) done(); })
      .catch(function (e) { toast(e.message, false); });
  }

  function viewClients() {
    var container = el('div', 'container');
    var head = el('div', 'page-head');
    head.appendChild(el('h1', null, 'Clients'));
    var add = el('button', 'btn btn-primary', '+ New client');
    add.onclick = function () { showClientForm(null, refresh); };
    head.appendChild(add);
    container.appendChild(head);
    container.appendChild(el('p', 'muted',
      'Each client gets their own workspace: their sites, content, chatbots and team. ' +
      'Creating one also creates the first admin login, so a client is never left unable to sign in.'));
    // Finding one client in a long list: type part of the name. Shown once the list is
    // long enough to need it.
    var search = el('input', 'search-input');
    search.type = 'search';
    search.placeholder = 'Search clients by name';
    search.setAttribute('aria-label', 'Search clients');
    var searchBar = el('div', 'chip-input');
    searchBar.style.marginTop = '12px';
    searchBar.hidden = true;
    searchBar.appendChild(search);
    container.appendChild(searchBar);
    var body = el('div');
    container.appendChild(body);
    var allOrgs = [];
    search.oninput = function () { draw(); };

    function refresh() {
      api('GET', '/api/orgs').then(function (d) {
        allOrgs = d.orgs || [];
        searchBar.hidden = allOrgs.length < 9;
        draw();
      }).catch(function (e) { toast(e.message, false); });
    }

    function draw() {
        body.innerHTML = '';
        var needle = (search.value || '').trim().toLowerCase();
        var orgs = allOrgs.filter(function (org) {
          return !needle || (String(org.name) + ' ' + String(org.slug)).toLowerCase().indexOf(needle) !== -1;
        });
        if (!allOrgs.length) {
          body.appendChild(el('p', 'muted', 'No clients yet. Create the first one.'));
          return;
        }
        if (!orgs.length) {
          body.appendChild(el('p', 'muted', 'No client matches \u201c' + search.value.trim() + '\u201d.'));
          return;
        }
        var table = el('table', 'table');
        table.innerHTML = '<thead><tr><th>Client</th><th>Plan</th><th>Status</th>' +
          '<th>Created</th><th></th></tr></thead>';
        var tbody = el('tbody');
        orgs.forEach(function (org) {
          var tr = el('tr');
          tr.innerHTML = '<td><a href="#/platform/clients/' + org.id + '">' + esc(org.name) +
            '</a><div class="muted">' + esc(org.slug) + '</div></td>' +
            '<td><span class="badge">' + esc(org.plan) + '</span></td>' +
            '<td><span class="badge badge-' + (org.status === 'active' ? 'admin' : 'member') + '">' +
            esc(org.status) + '</span></td>' +
            '<td class="muted">' + esc((org.created_at || '').slice(0, 10)) + '</td>';
          var td = el('td', 'row-actions');
          // The thing an operator does most: step into the client's workspace.
          var openWs = el('button', 'btn btn-ghost btn-sm', 'Open workspace');
          openWs.onclick = function () { openClientWorkspace(org); };
          td.appendChild(openWs);
          var edit = el('button', 'btn btn-ghost btn-sm', 'Edit');
          edit.onclick = function () { showClientForm(org, refresh); };
          td.appendChild(edit);
          var del = el('button', 'btn btn-danger btn-sm', 'Delete');
          del.onclick = function () { deleteClient(org, refresh); };
          td.appendChild(del);
          tr.appendChild(td);
          tbody.appendChild(tr);
        });
        table.appendChild(tbody);
        body.appendChild(table);
    }
    refresh();
    return container;
  }

  function showClientForm(org, done) {
    var isNew = !org;
    var fields = [
      { name: 'name', label: 'Client name', value: org ? org.name : '', placeholder: 'Acme Ltd' }
    ];
    if (isNew) {
      fields.push({ name: 'slug', label: 'Workspace ID', value: '',
        help: 'A short identifier used by support. Generated from the name when blank.' });
    }
    fields.push(
      { name: 'plan', label: 'Plan', type: 'select', options: PLANS, value: org ? org.plan : 'standard' },
      { name: 'status', label: 'Status', type: 'select', options: ORG_STATUSES, value: org ? org.status : 'active' },
      { name: 'notes', label: 'Notes', type: 'textarea', value: org ? org.notes : '' }
    );
    if (isNew) {
      fields.push({ name: 'email', label: 'First admin email', type: 'email', placeholder: 'owner@acme.com' });
      fields.push({ name: 'password', label: 'First admin password', type: 'password',
        help: 'At least 8 characters. They can change it once signed in.' });
      fields.push({ name: 'contact_name', label: 'Their name', placeholder: 'Jane Doe' });
    }
    formModal(isNew ? 'New client' : 'Edit ' + org.name, fields, function (data, fail, ok) {
      var request = isNew
        ? api('POST', '/api/orgs', data)
        : api('PUT', '/api/orgs/' + org.id, data);
      request.then(function () {
        ok();
        toast(isNew ? 'Client created' : 'Client saved', true);
        done();
      }).catch(function (e) { fail(e.message); });
    });
  }

  var CLIENT_TABS = [
    { id: 'overview', label: 'Overview' },
    { id: 'team', label: 'Team' },
    { id: 'websites', label: 'Websites' },
    { id: 'usage', label: 'Usage' },
    { id: 'support', label: 'Support' },
    { id: 'settings', label: 'Settings' }
  ];

  function clientStatusBadge(status) {
    var cls = status === 'active' ? 'badge-success'
      : (status === 'suspended' ? 'badge-warn' : 'badge-cancelled');
    var label = String(status || 'unknown').replace(/^[a-z]/, function (c) {
      return c.toUpperCase();
    });
    return '<span class="badge ' + cls + '">' + esc(label) + '</span>';
  }

  function clientEmptyState(iconName, title, text) {
    var box = el('div', 'panel-card empty-state');
    box.innerHTML = '<div class="big">' + icon(iconName || 'alert') + '</div>' +
      '<strong>' + esc(title) + '</strong><p>' + esc(text) + '</p>';
    return box;
  }

  function clientStat(value, label) {
    var card = el('div', 'client-stat');
    card.innerHTML = '<strong>' + esc(value) + '</strong><span>' + esc(label) + '</span>';
    return card;
  }

  function openClientWorkspace(org) {
    api('POST', '/api/session/org', { org_id: Number(org.id) }).then(function () {
      if (state.user) state.user.acting_org = Number(org.id);
      creditCache.at = 0;
      discardStudio();
      toast('Now working in ' + org.name + "'s workspace", true);
      location.hash = '#/app/dashboard';
    }).catch(function (e) { toast(e.message, false); });
  }

  function openClientSetup(org) {
    api('POST', '/api/session/org', { org_id: Number(org.id) }).then(function () {
      if (state.user) state.user.acting_org = Number(org.id);
      creditCache.at = 0;
      discardStudio();
      location.hash = '#/app/setup';
    }).catch(function (e) { toast(e.message, false); });
  }


  function viewClient(orgId, tab) {
    var container = el('div', 'container');
    var head = el('div', 'page-head client-page-head');
    var tabs = el('nav', 'client-tabs');
    tabs.setAttribute('aria-label', 'Client sections');
    var body = el('div', 'client-tab-body');
    var active = (CLIENT_TABS.filter(function (item) {
      return item.id === tab;
    })[0] || CLIENT_TABS[0]).id;
    container.appendChild(head);
    container.appendChild(tabs);
    container.appendChild(body);

    function paintHead(org) {
      head.innerHTML = '<div>' +
        '<div class="client-back"><a href="#/platform/clients">← All clients</a></div>' +
        '<div class="client-title-row"><h1>' + esc(org.name) + '</h1>' +
        clientStatusBadge(org.status) +
        '<span class="badge">' + esc(org.plan) + '</span></div>' +
        '<p>Workspace ID <code>' + esc(org.slug) + '</code>' +
        (org.created_at ? ' · added ' + esc(String(org.created_at).slice(0, 10)) : '') +
        '</p></div>';
      var actions = el('div', 'page-actions');
      var open = el('button', 'btn btn-primary', 'Open workspace');
      open.onclick = function () { openClientWorkspace(org); };
      var setup = el('button', 'btn btn-ghost', 'Set up workspace');
      setup.onclick = function () { openClientSetup(org); };
      var edit = el('button', 'btn btn-ghost', 'Edit client');
      edit.onclick = function () { showClientForm(org, load); };
      actions.appendChild(open);
      actions.appendChild(setup);
      actions.appendChild(edit);
      head.appendChild(actions);
    }

    function paintTabs() {
      tabs.innerHTML = CLIENT_TABS.map(function (item) {
        var current = item.id === active;
        return '<a class="client-tab' + (current ? ' active' : '') + '" href="' +
          '#/platform/clients/' + encodeURIComponent(orgId) + '/' + item.id + '"' +
          (current ? ' aria-current="page"' : '') + '>' + esc(item.label) + '</a>';
      }).join('');
    }

    function paintActive(org, users) {
      body.innerHTML = '';
      var painters = {
        overview: paintClientOverview,
        team: paintClientTeam,
        websites: paintClientWebsites,
        usage: paintClientUsage,
        support: paintClientSupport,
        settings: paintClientSettings
      };
      painters[active](body, org, users, load);
    }

    function load() {
      api('GET', '/api/orgs/' + orgId).then(function (d) {
        var org = d.org;
        paintHead(org);
        paintTabs();
        paintActive(org, d.users || []);
      }).catch(function (e) {
        head.innerHTML = '<div><div class="client-back">' +
          '<a href="#/platform/clients">← All clients</a></div>' +
          '<h1>Client not found</h1><p>' + esc(e.message) + '</p></div>';
        tabs.innerHTML = '';
        body.innerHTML = '';
        body.appendChild(clientEmptyState('store', 'That client could not be opened.',
          'Return to the client list and try again.'));
      });
    }

    head.innerHTML = '<div><div class="client-back">' +
      '<a href="#/platform/clients">← All clients</a></div>' +
      '<h1>Client</h1><p>Loading client details…</p></div>';
    paintTabs();
    body.appendChild(el('p', 'muted', 'Loading client details…'));
    load();
    return container;
  }

  function paintClientOverview(host, org, users, reload) {
    host.appendChild(el('p', 'muted', 'Loading overview…'));
    function quiet(promise) {
      return promise.catch(function () { return null; });
    }
    Promise.all([
      quiet(api('GET', '/api/orgs/' + org.id + '/usage')),
      quiet(api('GET', '/api/platform/domains?org_id=' + encodeURIComponent(org.id))),
      quiet(api('GET', '/api/platform/bugs?org_id=' + encodeURIComponent(org.id)))
    ]).then(function (rows) {
      var usage = rows[0] || {};
      var domainData = rows[1] || {};
      var bugData = rows[2] || {};
      var bugs = bugData.bugs || [];
      var assignees = bugData.assignees || [];
      var domains = domainData.domains || [];
      var openIssues = bugs.filter(function (bug) {
        return bug.status === 'open' || bug.status === 'in_progress';
      }).length;
      var admin = users.filter(function (user) {
        return user.role === 'client_admin';
      })[0];

      host.innerHTML = '';
      var stats = el('div', 'client-stats');
      stats.appendChild(clientStat(users.length, 'Team logins'));
      stats.appendChild(clientStat(rows[1] ? domains.length : '—', 'Websites'));
      stats.appendChild(clientStat(rows[2] ? openIssues : '—', 'Open support issues'));
      stats.appendChild(clientStat(
        usage.balance === null || usage.balance === undefined
          ? '—' : fmtCredits(usage.balance) + ' credits', 'Credits available'));
      host.appendChild(stats);

      var grid = el('div', 'client-overview-grid');
      var details = el('div', 'panel-card');
      details.innerHTML = '<h3>Client details</h3>' +
        '<div class="client-facts">' +
        '<div><span>Plan</span><strong>' + esc(org.plan) + '</strong></div>' +
        '<div><span>Status</span><strong>' + esc(org.status) + '</strong></div>' +
        '<div><span>Primary admin</span><strong>' +
        (admin ? esc(admin.name) + '<small>' + esc(admin.email) + '</small>'
          : 'No login yet') + '</strong></div>' +
        '<div><span>Notes</span><strong>' + esc(org.notes || 'No notes yet.') +
        '</strong></div></div>';
      var edit = el('button', 'btn btn-ghost btn-sm', 'Edit client details');
      edit.onclick = function () { showClientForm(org, reload); };
      details.appendChild(edit);
      grid.appendChild(details);

      var support = el('div', 'panel-card');
      var supportHead = el('div', 'panel-head');
      supportHead.appendChild(el('h3', null, 'Recent support'));
      var supportLink = el('a', 'btn btn-ghost btn-sm', 'Open Support');
      supportLink.href = '#/platform/clients/' + org.id + '/support';
      supportHead.appendChild(supportLink);
      support.appendChild(supportHead);
      if (!bugs.length) {
        support.appendChild(el('p', 'muted', 'No support issues for this client yet.'));
      } else {
        var mini = el('div', 'client-mini-list');
        bugs.slice(0, 4).forEach(function (bug) {
          var row = el('button', 'client-mini-row');
          row.type = 'button';
          row.innerHTML = '<span><strong>#' + esc(String(bug.id)) + ' ' +
            esc(bug.title) + '</strong><small>' + esc(shortTime(bug.updated_at)) +
            '</small></span>' + bugStatusBadge(bug.status);
          row.onclick = function () {
            openBugDetail(bug.id, {
              orgs: [org], assignees: assignees, defaultOrgId: org.id,
              lockClient: true, onSaved: reload
            });
          };
          mini.appendChild(row);
        });
        support.appendChild(mini);
      }
      grid.appendChild(support);
      host.appendChild(grid);

      var quick = el('div', 'panel-card client-quick-actions');
      quick.appendChild(el('h3', null, 'Quick actions'));
      var actions = el('div', 'card-actions');
      var addLogin = el('button', 'btn btn-ghost btn-sm', 'Add a login');
      addLogin.onclick = function () { showOrgUserForm(org, reload); };
      var report = el('button', 'btn btn-ghost btn-sm', 'Report a support issue');
      report.onclick = function () {
        openBugModal(null, [], {
          orgs: [org], assignees: assignees, defaultOrgId: org.id,
          lockClient: true, onSaved: reload, openAfterSave: true
        });
      };
      var credits = el('button', 'btn btn-ghost btn-sm', 'Add credits');
      credits.onclick = function () { grantCreditsModal(org, reload); };
      actions.appendChild(addLogin);
      actions.appendChild(report);
      actions.appendChild(credits);
      quick.appendChild(actions);
      host.appendChild(quick);
    });
  }


  function paintClientTeam(host, org, users, reload) {
    var card = el('div', 'panel-card');
    var head = el('div', 'panel-head');
    head.appendChild(el('h3', null, 'Team'));
    var actions = el('div', 'page-actions');
    var add = el('button', 'btn btn-primary btn-sm', '+ Add login');
    add.onclick = function () { showOrgUserForm(org, reload); };
    var invite = el('button', 'btn btn-ghost btn-sm', 'Send invitation');
    invite.onclick = function () { invitePersonModal(true, [org], org.id, reload); };
    actions.appendChild(add);
    actions.appendChild(invite);
    head.appendChild(actions);
    card.appendChild(head);
    var body = el('div');
    card.appendChild(body);
    host.appendChild(card);
    body.appendChild(el('p', 'muted', 'Loading team…'));

    api('GET', '/api/platform/users?org_id=' + encodeURIComponent(org.id)).then(function (d) {
      body.innerHTML = '';
      var people = d.users || [];
      if (!people.length) {
        body.appendChild(clientEmptyState('user', 'No one can sign in yet.',
          'Add the first login so this client can use their workspace.'));
        return;
      }
      body.appendChild(peopleTable(people, true, [org], reload, org.id));
    }).catch(function (e) {
      body.innerHTML = '<p class="form-error">' + esc(e.message) + '</p>';
    });
  }


  function paintClientWebsites(host, org, users, reload) {
    var card = el('div', 'panel-card');
    var head = el('div', 'panel-head');
    head.appendChild(el('h3', null, 'Websites'));
    var manage = el('a', 'btn btn-ghost btn-sm', 'Manage all domains');
    manage.href = '#/platform/domains';
    head.appendChild(manage);
    card.appendChild(head);
    card.appendChild(el('p', 'muted',
      'Connected websites and their DNS status. Domain removal stays in Platform → Domains.'));
    var body = el('div');
    card.appendChild(body);
    host.appendChild(card);
    body.appendChild(el('p', 'muted', 'Loading websites…'));

    api('GET', '/api/platform/domains?org_id=' + encodeURIComponent(org.id))
      .then(function (d) {
        body.innerHTML = '';
        var rows = d.domains || [];
        if (!rows.length) {
          body.appendChild(clientEmptyState('globe', 'No website is connected yet.',
            'The client can connect one from their Website tab.'));
          return;
        }
        var table = el('table', 'table');
        table.innerHTML = '<thead><tr><th>Website</th><th>Status</th><th>SSL</th>' +
          '<th>Points at</th><th>Target</th><th></th></tr></thead>';
        var tbody = el('tbody');
        rows.forEach(function (site) {
          var tr = el('tr');
          tr.innerHTML = '<td><strong>' + esc(site.domain || '(missing)') +
            '</strong><div class="muted">' + esc(site.org_name || org.name) + '</div></td>' +
            '<td>' + siteStatusBadge(site.status) + '</td>' +
            '<td class="fine-print">' + esc(site.ssl_status || 'not issued') + '</td>' +
            '<td><code>' + esc(site.dns_last_ip || 'not checked') + '</code></td>' +
            '<td><code>' + esc(site.target || 'local') + '</code></td>';
          var td = el('td', 'row-actions');
          if (site.url) {
            var open = el('a', 'btn btn-ghost btn-sm', 'Open');
            open.href = site.url;
            open.target = '_blank';
            open.rel = 'noopener';
            td.appendChild(open);
          }
          var records = el('a', 'btn btn-ghost btn-sm', 'Records');
          records.href = '#/app/domains/' + site.id;
          td.appendChild(records);
          tr.appendChild(td);
          tbody.appendChild(tr);
        });
        table.appendChild(tbody);
        body.appendChild(table);
      }).catch(function (e) {
        body.innerHTML = '<p class="form-error">' + esc(e.message) + '</p>';
      });
  }


  function paintClientUsage(host, org, users, reload) {
    var card = el('div', 'panel-card');
    var head = el('div', 'panel-head');
    head.appendChild(el('h3', null, 'Credits and usage'));
    var actions = el('div', 'page-actions');
    var add = el('button', 'btn btn-primary btn-sm', 'Add credits');
    add.onclick = function () { grantCreditsModal(org, reload); };
    var all = el('a', 'btn btn-ghost btn-sm', 'All client usage');
    all.href = '#/platform/usage';
    actions.appendChild(add);
    actions.appendChild(all);
    head.appendChild(actions);
    card.appendChild(head);
    var body = el('div');
    card.appendChild(body);
    host.appendChild(card);
    body.appendChild(el('p', 'muted', 'Loading usage…'));

    api('GET', '/api/orgs/' + org.id + '/usage').then(function (d) {
      body.innerHTML = '';
      var stats = el('div', 'client-stats');
      stats.appendChild(clientStat(
        d.balance === null || d.balance === undefined ? '—' : fmtCredits(d.balance),
        'Credits available'));
      stats.appendChild(clientStat(
        d.allowance ? fmtCredits(d.allowance) : '—', 'Monthly allowance'));
      stats.appendChild(clientStat(fmtCredits(d.spent || 0), 'Used this month'));
      stats.appendChild(clientStat(fmtCredits(d.added || 0), 'Added this month'));
      body.appendChild(stats);
      if (d.low) {
        body.appendChild(el('p', 'form-error',
          'This client is below the low-balance threshold.'));
      }

      var recent = el('div', 'panel-card');
      recent.appendChild(el('h3', null, 'Recent activity'));
      var items = d.recent || [];
      if (!items.length) {
        recent.appendChild(el('p', 'muted', 'No usage recorded for this client yet.'));
      } else {
        var table = el('table', 'table');
        table.innerHTML = '<thead><tr><th>When</th><th>Activity</th>' +
          '<th>Team</th><th>Credits</th></tr></thead>';
        var tbody = el('tbody');
        items.slice(0, 12).forEach(function (item) {
          var tr = el('tr');
          tr.innerHTML = '<td class="muted">' + esc((item.created_at || '').slice(0, 16)) +
            '</td><td>' + esc(usageKind(item.kind)) + '</td>' +
            '<td>' + esc(item.label || '—') + '</td>' +
            '<td>' + (item.credits_milli === null
              ? '<span class="badge badge-queued">unpriced</span>'
              : esc(fmtCredits((item.credits_milli || 0) / 1000))) + '</td>';
          tbody.appendChild(tr);
        });
        table.appendChild(tbody);
        recent.appendChild(table);
      }
      host.appendChild(recent);
    }).catch(function (e) {
      body.innerHTML = '<p class="form-error">' + esc(e.message) + '</p>';
    });
  }


  function paintClientSupport(host, org, users, reload) {
    var card = el('div', 'panel-card');
    var head = el('div', 'panel-head');
    head.appendChild(el('h3', null, 'Support issues'));
    var actions = el('div', 'page-actions');
    var report = el('button', 'btn btn-primary btn-sm', '+ Report issue');
    report.onclick = function () {
      openBugModal(null, [], {
        orgs: [org], assignees: supportAssignees, defaultOrgId: org.id,
        lockClient: true, onSaved: reload, openAfterSave: true
      });
    };
    var tracker = el('a', 'btn btn-ghost btn-sm', 'Open bug tracker');
    tracker.href = '#/platform/bugs';
    actions.appendChild(report);
    actions.appendChild(tracker);
    head.appendChild(actions);
    card.appendChild(head);
    card.appendChild(el('p', 'muted',
      'Internal support issues for this client. The client never sees this tab.'));
    var summary = el('div', 'bug-summary');
    var body = el('div');
    card.appendChild(summary);
    card.appendChild(body);
    host.appendChild(card);
    body.appendChild(el('p', 'muted', 'Loading support issues…'));

    var supportAssignees = [];
    api('GET', '/api/platform/bugs?org_id=' + encodeURIComponent(org.id))
      .then(function (d) {
        var bugs = d.bugs || [];
        supportAssignees = d.assignees || [];
        summary.innerHTML = '';
        var counts = { open: 0, in_progress: 0, resolved: 0, all: bugs.length };
        bugs.forEach(function (bug) {
          if (counts[bug.status] !== undefined) counts[bug.status] += 1;
        });
        [['Open', 'open'], ['In progress', 'in_progress'],
         ['Resolved', 'resolved'], ['Total', 'all']].forEach(function (pair) {
          var chip = el('div', 'bug-count');
          chip.innerHTML = '<strong>' + esc(String(counts[pair[1]] || 0)) + '</strong>' +
            '<span>' + pair[0] + '</span>';
          summary.appendChild(chip);
        });
        body.innerHTML = '';
        if (!bugs.length) {
          body.appendChild(clientEmptyState('alert', 'No support issues for this client.',
            'Report the first issue if something needs attention.'));
          return;
        }
        var table = el('table', 'table bug-table');
        table.innerHTML = '<thead><tr><th>Issue</th><th>Priority</th><th>Status</th>' +
          '<th>Assignee</th><th>Updated</th></tr></thead>';
        var tbody = el('tbody');
        bugs.forEach(function (bug) {
          var tr = el('tr');
          tr.className = 'bug-row';
          tr.title = 'Open issue #' + bug.id;
          tr.innerHTML = '<td><strong>#' + esc(String(bug.id)) + ' ' + esc(bug.title) +
            '</strong><div class="muted">' + esc(bug.reporter_name || 'Agency') +
            (bug.page ? ' · ' + esc(bug.page) : '') + '</div></td>' +
            '<td>' + bugPriorityBadge(bug.priority) + '</td>' +
            '<td>' + bugStatusBadge(bug.status) + '</td>' +
            '<td class="muted">' + esc(bug.assignee_name || 'Unassigned') + '</td>' +
            '<td class="muted">' + esc(shortTime(bug.updated_at)) + '</td>';
          tr.onclick = function () {
            openBugDetail(bug.id, {
              orgs: [org], assignees: supportAssignees,
              defaultOrgId: org.id, lockClient: true, onSaved: reload
            });
          };
          tbody.appendChild(tr);
        });
        table.appendChild(tbody);
        body.appendChild(table);
      }).catch(function (e) {
        body.innerHTML = '<p class="form-error">' + esc(e.message) + '</p>';
      });
  }


  // One client's own GoHighLevel sub-account. Agency-only: the server sends this group
  // to the operator alone, and it never appears in the client's workspace.
  var GHL_MAIN_FIELDS = ['GHL_CLIENT_API_TOKEN', 'GHL_CLIENT_LOCATION_ID',
    'GHL_CLIENT_FROM_NAME', 'GHL_CLIENT_FROM_EMAIL', 'GHL_CLIENT_REPLY_TO'];

  function ghlStatus(fields) {
    var token = fields.GHL_CLIENT_API_TOKEN || {};
    var location = fields.GHL_CLIENT_LOCATION_ID || {};
    var from = fields.GHL_CLIENT_FROM_EMAIL || {};
    if (!token.set && !location.set) {
      return { cls: 'badge-status', label: 'Not connected',
        text: 'Add the token and location ID to turn on scheduled posts.' };
    }
    if (!token.set || !location.set) {
      return { cls: 'badge-warn', label: 'Incomplete',
        text: 'Add the ' + (token.set ? 'location ID' : 'token') + ' to finish connecting.' };
    }
    if (token.source !== 'client' || location.source !== 'client') {
      return { cls: 'badge-warn', label: 'Shared value in use',
        text: 'The token or location ID comes from the shared Platform settings, so this ' +
          'client may post to the wrong account. Save their own here.' };
    }
    if (!from.set) {
      return { cls: 'badge-warn', label: 'From address missing',
        text: 'This client\u2019s email now goes through GoHighLevel and will fail until ' +
          'you add a From address.' };
    }
    return { cls: 'badge-success', label: 'Saved',
      text: 'Press Test connection to check that it works.' };
  }

  var GHL_EXTRA_FIELDS = ['GHL_CLIENT_LEAD_WORKFLOW_ID', 'GHL_CLIENT_BOOKING_CALENDAR_ID',
    'GHL_CLIENT_MESSAGES_ENABLED'];

  // Swap a typed id for a list of what the sub-account really has. The typed box stays
  // when the list could not be read, with the reason under it.
  function ghlPicker(inputs, field, options, error, offLabel) {
    if (!field) return;
    var input = inputs[field.key];
    if (!input || !input.parentNode) return;
    var row = input.parentNode.parentNode;
    if (error) {
      row.appendChild(el('div', 'hint form-error', error));
      return;
    }
    var current = field.value == null ? '' : String(field.value);
    var select = el('select');
    select.id = input.id;
    var off = el('option', null, offLabel);
    off.value = '';
    select.appendChild(off);
    var found = !current;
    (options || []).forEach(function (item) {
      var label = item.name || item.id;
      if (item.published === false) label += ' (draft, will not run)';
      if (item.active === false) label += ' (inactive)';
      var opt = el('option', null, label);
      opt.value = item.id;
      if (item.id === current) found = true;
      select.appendChild(opt);
    });
    if (!found) {
      var gone = el('option', null, 'Saved id ' + current + ' (no longer in the sub-account)');
      gone.value = current;
      select.appendChild(gone);
    }
    select.value = current;
    input.parentNode.replaceChild(select, input);
    inputs[field.key] = select;
  }

  function paintGhlActivity(host, state) {
    host.innerHTML = '';
    if (!state.live) {
      host.appendChild(el('p', 'fine-print', 'Live actions are off, so no lead is sent to a ' +
        'workflow and the chatbot does not offer times yet. Turn them on in Platform ' +
        'settings when you are ready.'));
    }
    function list(title, rows, line) {
      if (!rows || !rows.length) return;
      host.appendChild(el('h5', null, title));
      var ul = el('ul', 'client-ghl-list');
      rows.forEach(function (row) {
        var li = el('li');
        var parts = line(row);
        li.appendChild(el('span', null, parts[0]));
        li.appendChild(el('span', parts[2] ? 'form-error' : 'muted', parts[1]));
        ul.appendChild(li);
      });
      host.appendChild(ul);
    }
    list('Latest follow-ups', state.followups, function (row) {
      return [row.who, row.error ? 'Failed: ' + row.error
        : 'Started ' + fmtDate(row.when), !!row.error];
    });
    list('Latest chatbot bookings', state.appointments, function (row) {
      return [row.name || row.email, row.when || row.start_time, false];
    });
  }

  function clientGhlCard(group, org, reload) {
    var card = el('div', 'panel-card client-ghl');
    var byKey = {};
    (group.fields || []).forEach(function (field) { byKey[field.key] = field; });
    var status = ghlStatus(byKey);

    var head = el('div', 'panel-head');
    head.appendChild(el('h3', null, 'GoHighLevel connection'));
    head.appendChild(el('span', 'badge ' + status.cls, status.label));
    card.appendChild(head);
    card.appendChild(el('p', 'muted', 'Connects this client\u2019s own sub-account for ' +
      'scheduled social posts, contacts, email, lead follow-up, chatbot booking, ' +
      'messages, reviews and ad results. Once saved, their email is sent through it ' +
      'instead of SMTP. The client never sees this.'));
    card.appendChild(el('p', 'fine-print', status.text));

    var inputs = {};
    function addRow(host, field) {
      var own = field.source === 'client';
      var shown = field;
      if (!own && field.kind !== 'bool' && !field.secret) {
        // Leave a shared or default value as a hint, so typing the same one still saves it.
        shown = Object.assign({}, field, { value: '' });
      }
      var row = el('div', 'settings-row');
      var label = el('label', 'settings-label');
      label.setAttribute('for', 'set-' + field.key);
      label.appendChild(el('span', 'settings-name', field.label));
      row.appendChild(label);
      var right = el('div', 'settings-input');
      var input = fieldInput(shown);
      input.id = 'set-' + field.key;
      if (!own && field.kind !== 'bool') {
        input.placeholder = field.set ? 'using the shared value'
          : (field.default ? 'default: ' + field.default : 'not set');
      }
      inputs[field.key] = input;
      right.appendChild(input);
      if (own) {
        var clear = el('button', 'btn btn-ghost btn-sm', 'Remove');
        clear.type = 'button';
        clear.setAttribute('aria-label', 'Remove ' + field.label);
        clear.onclick = function () { clearOne(field.key, reload, org.id); };
        right.appendChild(clear);
      }
      row.appendChild(right);
      if (field.help) row.appendChild(el('div', 'hint', field.help));
      host.appendChild(row);
    }

    GHL_MAIN_FIELDS.forEach(function (key) { if (byKey[key]) addRow(card, byKey[key]); });

    // What the connection does beyond posts and email: one row each, and pickers filled
    // from the client's own sub-account once it is connected.
    var extras = el('div', 'client-ghl-extras');
    extras.appendChild(el('h4', null, 'Follow-up, booking and messages'));
    GHL_EXTRA_FIELDS.forEach(function (key) { if (byKey[key]) addRow(extras, byKey[key]); });
    var activity = el('div', 'client-ghl-activity');
    extras.appendChild(activity);
    card.appendChild(extras);
    var token = byKey.GHL_CLIENT_API_TOKEN || {};
    var place = byKey.GHL_CLIENT_LOCATION_ID || {};
    if (token.set && place.set) {
      api('GET', '/api/orgs/' + org.id + '/connection').then(function (state) {
        ghlPicker(inputs, byKey.GHL_CLIENT_LEAD_WORKFLOW_ID, state.workflows,
          state.workflows_error, 'No follow-up');
        ghlPicker(inputs, byKey.GHL_CLIENT_BOOKING_CALENDAR_ID, state.calendars,
          state.calendars_error, 'No booking');
        paintGhlActivity(activity, state);
      }).catch(function () { /* the typed ids still work without the lists */ });
    }

    var more = moreOptions('More options', 'Social posts, opportunities and API details');
    (group.fields || []).forEach(function (field) {
      if (GHL_MAIN_FIELDS.indexOf(field.key) < 0 && GHL_EXTRA_FIELDS.indexOf(field.key) < 0) {
        addRow(more.body, field);
      }
    });
    card.appendChild(more.node);

    var actions = el('div', 'card-actions');
    var save = el('button', 'btn btn-primary btn-sm', 'Save');
    save.type = 'button';
    save.onclick = function () { saveGroup(group, inputs, reload, org.id); };
    actions.appendChild(save);
    var test = el('button', 'btn btn-ghost btn-sm', 'Test connection');
    test.type = 'button';
    var result = el('p', 'fine-print');
    result.setAttribute('role', 'status');
    test.onclick = function () {
      test.disabled = true;
      result.className = 'fine-print';
      result.textContent = 'Checking the saved details…';
      api('POST', '/api/settings/test/' + group.id, { org_id: org.id }).then(function (r) {
        result.className = r.ok ? 'fine-print' : 'form-error';
        result.textContent = r.output;
      }).catch(function (e) {
        result.className = 'form-error';
        result.textContent = e.message;
      }).finally(function () { test.disabled = false; });
    };
    actions.appendChild(test);
    card.appendChild(actions);
    card.appendChild(result);
    return card;
  }

  function paintClientSettings(host, org, users, reload) {
    var profile = el('div', 'panel-card');
    var profileHead = el('div', 'panel-head');
    profileHead.appendChild(el('h3', null, 'Client details'));
    var edit = el('button', 'btn btn-ghost btn-sm', 'Edit client');
    edit.onclick = function () { showClientForm(org, reload); };
    profileHead.appendChild(edit);
    profile.appendChild(profileHead);
    var facts = el('div', 'client-facts');
    facts.innerHTML = '<div><span>Workspace ID</span><strong><code>' + esc(org.slug) +
      '</code></strong></div>' +
      '<div><span>Plan</span><strong>' + esc(org.plan) + '</strong></div>' +
      '<div><span>Status</span><strong>' + esc(org.status) + '</strong></div>' +
      '<div><span>Notes</span><strong>' + esc(org.notes || 'No notes yet.') +
      '</strong></div>';
    profile.appendChild(facts);
    host.appendChild(profile);

    var ghl = el('div');
    host.appendChild(ghl);
    api('GET', '/api/settings?org_id=' + encodeURIComponent(org.id)).then(function (d) {
      (d.managed_groups || []).forEach(function (group) {
        if (group.id === 'client_email_ghl') ghl.appendChild(clientGhlCard(group, org, reload));
      });
    }).catch(function (e) { ghl.appendChild(el('p', 'form-error', e.message)); });

    var email = el('div', 'panel-card');
    email.appendChild(el('h3', null, 'Email sending'));
    email.appendChild(el('p', 'muted',
      'Optional. Leave these blank to use the agency default. Passwords are stored ' +
      'securely and are never shown again.'));
    var emailBody = el('div');
    email.appendChild(emailBody);
    host.appendChild(email);
    clientSettingsCards(emailBody, org.id, reload,
      'Using the agency default. Add this client’s mailbox only if they should send ' +
      'from their own address.');

    var danger = el('div', 'panel-card client-danger');
    danger.appendChild(el('h3', null, 'Danger zone'));
    danger.appendChild(el('p', 'muted',
      'Deleting a client is permanent. Their logins must be removed first, and every ' +
      'connected domain must be disconnected in Platform → Domains.'));
    if (users.length) {
      danger.appendChild(el('p', 'fine-print',
        users.length + ' login(s) still attached. Remove them in the Team tab first.'));
    }
    var remove = el('button', 'btn btn-danger', 'Delete client permanently');
    remove.onclick = function () {
      deleteClient(org, function () { location.hash = '#/platform/clients'; });
    };
    danger.appendChild(remove);
    host.appendChild(danger);
  }


  function showOrgUserForm(org, done) {
    formModal('Add a login to ' + org.name, [
      { name: 'name', label: 'Name' },
      { name: 'email', label: 'Email', type: 'email' },
      { name: 'password', label: 'Password', type: 'password', help: 'At least 8 characters.' },
      { name: 'role', label: 'Role', type: 'select', options: ['client_admin', 'member'], value: 'member' }
    ], function (data, fail, ok) {
      api('POST', '/api/orgs/' + org.id + '/users', data)
        .then(function () { ok(); toast('Login added', true); done(); })
        .catch(function (e) { fail(e.message); });
    });
  }

  function showPasswordForm(user, done) {
    formModal('Set a password for ' + user.name, [
      { name: 'new_password', label: 'New password', type: 'password', help: 'At least 8 characters.' }
    ], function (data, fail, ok) {
      api('POST', '/api/users/' + user.id + '/password', data)
        .then(function () { ok(); toast('Password set', true); if (done) done(); })
        .catch(function (e) { fail(e.message); });
    });
  }

  // ---------- Content: Websites, Blogs, Funnels, Emails, Library ----------
  // Websites is the existing sites view. The other four are one table filtered by
  // kind; the Library is the same list unfiltered, because "everything the team
  // produced" is exactly the union of them.
  var CONTENT_TABS = {
    blogs: { kind: 'blog', title: 'Blog posts', blurb: 'Articles for your website.' },
    funnels: { kind: 'funnel', title: 'Offer pages', blurb: 'Single pages for one offer, with a way to sign up or buy.' },
    emails: { kind: 'email', title: 'Emails', blurb: 'Emails to send to your customers.' },
    library: { kind: null, title: 'My content', blurb: 'Everything made for you, in one place.' }
  };

  // ---------- AI inside the builder tabs ----------
  // The output has to land in the tab it belongs to, so each content view carries its
  // own prompt box - otherwise people run a job, read the transcript, and copy the
  // result back by hand, which is what "it generates it but doesn't add it in" meant.
  var KIND_BRIEF = {
    email: 'Write an email. When it is finished, save it with save_deliverable using kind "email".',
    blog: 'Write a blog post. When it is finished, save it with save_deliverable using kind "blog".',
    funnel: 'Write a funnel page. When it is finished, save it with save_deliverable using kind "funnel".',
    website: 'Build a website page as one complete HTML document. When it is finished, save it with save_deliverable using kind "website".'
  };

  var QUOTES = [
    'Herding the ducks…',
    'Negotiating with the cows…',
    'Teaching the pixels to behave…',
    'Untangling semicolons…',
    'Feeding the hamsters that power this…',
    'Asking the reviewer to be nice…',
    'Counting to three, twice…',
    'Polishing the buttons…'
  ];

  // The artifact's own loading state: a skeleton shaped like the document, with the
  // activity strip underneath. Mounted over the region the result will occupy, so the
  // page stays usable and the overlay never traps the cursor.
  function documentCurtain(host, jobId, onDone) {
    if (!host) return null;
    host.classList.add('curtain-host');
    var curtain = el('div', 'doc-curtain');
    curtain.innerHTML =
      '<div class="doc-skel" aria-hidden="true">' +
      '<i class="h"></i><i class="t"></i><i class="t t2"></i><i class="t t3"></i>' +
      '<i class="img"></i><i class="t"></i><i class="t t2"></i><i class="f"></i></div>';
    var strip = el('span', 'activity running');
    curtain.appendChild(strip);
    host.appendChild(curtain);

    watchJob(jobId, strip, function () {
      curtain.classList.add('leaving');
      setTimeout(function () {
        if (curtain.parentNode) curtain.parentNode.removeChild(curtain);
        if (onDone) onDone();
      }, 220);
    });
    return curtain;
  }

  // A failed job already carries the reason in its transcript. Saying "No answer" while
  // the actual error sits one click away is how a missing provider looked like silence.
  function jobFailure(events) {
    var failed = (events || []).filter(function (ev) { return ev.type === 'error'; }).pop();
    if (!failed) return '';
    var lines = String(failed.content || '').split('\n').filter(function (line) {
      return line.trim();
    });
    return lines.length ? lines[lines.length - 1].trim() : '';
  }

  function watchJob(jobId, statusEl, onFinish) {
    var lastSeq = 0;
    var lastText = '';
    var ticks = 0;
    var timer = setInterval(function () {
      api('GET', '/api/jobs/' + jobId + '/events?after=' + lastSeq).then(function (d) {
        (d.events || []).forEach(function (ev) {
          lastSeq = Math.max(lastSeq, ev.seq);
          if (ev.content) lastText = String(ev.content).replace(/\s+/g, ' ').slice(0, 100);
        });
        ticks += 1;
        var job = d.job || {};
        var quip = QUOTES[Math.floor(ticks / 2) % QUOTES.length];
        var running = ['done', 'failed', 'cancelled'].indexOf(job.status) === -1;
        var stuck = job.status === 'queued' && ticks > 45;
        statusEl.className = running ? 'activity running' : 'activity';
        statusEl.innerHTML =
          '<i class="activity-dot"></i>' +
          '<span class="activity-text">' +
            esc(stuck
              ? 'Still queued after 90s - is the worker running? (job #' + jobId + ')'
              : (job.status || 'running') + ' · job #' + jobId +
                (lastText ? ' · ' + lastText : ' · ' + quip)) +
          '</span>' +
          (running ? '<span class="activity-bar"><b></b></span>' : '');
        if (['done', 'failed', 'cancelled'].indexOf(job.status) !== -1) {
          clearInterval(timer);          // stop before onFinish, so a re-render cannot
          if (job.status === 'done') {   // leave this timer polling a finished job
            toast('Finished - the new draft is listed below', true);
          } else {
            toast((job.error || ('Job ' + job.status)).slice(0, 200), false);
          }
          onFinish();
        }
      }).catch(function () { /* keep polling through a blip */ });
    }, 2000);
    onCleanup(function () { clearInterval(timer); });
  }

  function aiComposer(kind, blurb, onFinish, host) {
    var card = el('div', 'form-card ai-composer');
    card.appendChild(el('h3', null, 'Ask the team'));
    card.appendChild(el('p', 'muted', blurb));
    var prompt = el('textarea', 'prompt-box');
    prompt.placeholder = kind === 'website'
      ? 'e.g. a one-page site for the spring offer: headline, three benefits, a sign-up form'
      : 'e.g. a launch email for our new pricing, warm tone, one clear call to action';
    card.appendChild(prompt);
    var actions = el('div', 'row-actions');
    var btn = el('button', 'btn btn-primary', 'Generate');
    var status = el('span', 'muted', '');
    btn.onclick = function () {
      var text = prompt.value.trim();
      if (!text) { toast('Describe what you want first', false); return; }
      btn.disabled = true;
      status.textContent = 'Starting…';
      var brief = KIND_BRIEF[kind];
      api('POST', '/api/jobs', {
        prompt: (brief ? brief + '\n\n' : '') + text,
        task: 'agent_team',
        team_mode: 'selector'
      }).then(function (d) {
        status.textContent = 'Running as job #' + d.job.id + '…';
        var finish = function () {
          btn.disabled = false;
          prompt.value = '';
          onFinish();
        };
        var target = typeof host === 'function' ? host() : host;
        if (target) documentCurtain(target, d.job.id, finish);
        else watchJob(d.job.id, status, finish);
      }).catch(function (e) {
        btn.disabled = false;
        status.textContent = '';
        toast(e.message, false);
      });
    };
    actions.appendChild(btn);
    actions.appendChild(status);
    card.appendChild(actions);
    return card;
  }

  function copyText(text, button) {
    if (!(navigator.clipboard && navigator.clipboard.writeText)) {
      toast('Clipboard is not available here', false);
      return;
    }
    navigator.clipboard.writeText(text || '').then(function () {
      toast('HTML copied', true);
      if (button) button.textContent = 'Copied';
    }).catch(function () { toast('Could not copy', false); });
  }

  function previewDeliverable(item) {
    if (item && item.id && item.content === undefined) {
      // A summary list omits the document; load the one draft being previewed.
      api('GET', '/api/deliverables/' + item.id).then(function (d) {
        previewDeliverable(d.deliverable || item);
      }).catch(function (e) { toast(e.message, false); });
      return;
    }
    var backdrop = el('div', 'modal-backdrop');
    var modal = el('div', 'modal modal-wide');
    modal.appendChild(el('h3', null, item.title || 'Preview'));
    if (item.status === 'draft' && item.url) {
      var banner = el('p', 'fine-print');
      banner.textContent = 'Unpublished changes. The live page at ' + item.url +
        ' still has the previous version until you Publish.';
      modal.appendChild(banner);
    }
    // sandbox="" - no scripts, no forms, no same-origin access. This markup came from
    // a model, so the console renders it without trusting or executing any of it.
    var frame = el('iframe', 'preview-frame');
    frame.setAttribute('sandbox', '');
    frame.srcdoc = item.content ||
      '<p style="font-family:system-ui;padding:24px;color:#667">Nothing to preview yet.</p>';
    modal.appendChild(frame);
    var actions = el('div', 'row-actions');
    // Copying raw HTML is a developer's move; the operator keeps it, a client does not
    // need it in the main row.
    var copy = null;
    if (isOwner(state.user)) {
      copy = el('button', 'btn btn-ghost', 'Copy HTML');
      copy.onclick = function () { copyText(item.content, copy); };
    }
    var history = el('button', 'btn btn-ghost', 'Earlier versions');
    history.onclick = function () { showDeliverableHistory(item, frame); };
    var studio = el('button', 'btn btn-ghost', 'Change with AI');
    studio.onclick = function () {
      document.body.removeChild(backdrop);
      openInStudio('deliverable', item.id);
    };
    var close = el('button', 'btn btn-ghost', 'Close');
    close.onclick = function () { document.body.removeChild(backdrop); };
    if (copy) actions.appendChild(copy);
    actions.appendChild(history);
    actions.appendChild(studio);
    // Publishing from the preview: the person is looking at exactly what will go live.
    if ((item.kind === 'website' || item.kind === 'blog') && canAdmin(state.user)) {
      var pub = el('button', 'btn btn-primary', 'Publish');
      pub.onclick = function () {
        publishDeliverable(item, function () {
          if (backdrop.parentNode) document.body.removeChild(backdrop);
        }, pub);
      };
      actions.appendChild(pub);
    }
    actions.appendChild(close);
    modal.appendChild(actions);

    // Refine in place: the job updates this same draft, so the preview reloads rather
    // than spawning a second version to compare by hand.
    var refineBox = el('div', 'refine-box');
    var say = el('input');
    // The example fits what is open: an email has a subject, a page has a headline.
    say.placeholder = item.kind === 'email'
      ? 'Ask for a change - "make the subject shorter", "warmer tone"\u2026'
      : 'Ask for a change - "shorter headline", "add a photo of our team"\u2026';
    say.setAttribute('aria-label', 'Describe a change to this draft');
    var go = el('button', 'btn btn-primary', 'Refine');
    var note = el('div', 'muted', '');
    go.onclick = function () {
      var text = (say.value || '').trim();
      if (!text) { toast('Say what to change', false); return; }
      go.disabled = true;
      note.textContent = 'Sending to the team…';
      api('POST', '/api/deliverables/' + item.id + '/refine', { instruction: text })
        .then(function (d) {
          watchJob(d.job_id, note, function () {
            api('GET', '/api/deliverables/' + item.id).then(function (fresh) {
              var updated = fresh.deliverable || {};
              frame.srcdoc = updated.content || frame.srcdoc;
              item.content = updated.content || item.content;
              say.value = '';
              go.disabled = false;
              toast('Draft updated', true);
            }).catch(function () { go.disabled = false; });
          });
        })
        .catch(function (e) { go.disabled = false; note.textContent = e.message; });
    };
    refineBox.appendChild(say);
    refineBox.appendChild(go);
    modal.appendChild(refineBox);
    modal.appendChild(note);

    backdrop.appendChild(modal);
    backdrop.onclick = function (e) { if (e.target === backdrop) document.body.removeChild(backdrop); };
    document.body.appendChild(backdrop);
  }

  // The undo a review job cannot bypass. Every content change is snapshotted server-side;
  // this is the human way to put one back without touching a database.
  function showDeliverableHistory(item, frame) {
    api('GET', '/api/deliverables/' + item.id + '/versions').then(function (d) {
      var versions = d.versions || [];
      var backdrop = el('div', 'modal-backdrop');
      var modal = el('div', 'modal modal-wide');
      modal.appendChild(el('h3', null, 'History - ' + (item.title || 'page')));
      if (!versions.length) {
        modal.appendChild(el('p', 'muted',
          'No earlier versions yet. Every change from now on is kept here.'));
      } else {
        modal.appendChild(el('p', 'fine-print',
          'Restoring keeps the current content in this list too, so the undo is itself undoable.'));
        var table = el('table', 'table');
        table.innerHTML = '<thead><tr><th>Saved</th><th>Status</th><th>Job</th><th>Size</th><th></th></tr></thead>';
        var tbody = el('tbody');
        versions.forEach(function (version) {
          var tr = el('tr');
          tr.innerHTML = '<td>' + esc(fmtDate(version.created_at)) + '</td>' +
            '<td>' + esc(version.status || '') + '</td>' +
            '<td class="muted">' + (version.job_id ? '#' + esc(version.job_id) : '') + '</td>' +
            '<td class="muted">' + esc(version.bytes || 0) + ' chars</td>';
          var td = el('td', 'row-actions');
          var restore = el('button', 'btn btn-ghost btn-sm', 'Restore');
          restore.onclick = function () {
            if (!confirm('Restore the version from ' + (version.created_at || 'that save') +
                         '? The current content is kept in History first.')) return;
            restore.disabled = true;
            api('POST', '/api/deliverables/' + item.id + '/versions/' + version.id + '/restore', {})
              .then(function (res) {
                var restored = res.deliverable || {};
                item.content = restored.content || item.content;
                item.status = restored.status || 'draft';
                if (frame) frame.srcdoc = item.content;
                backdrop.remove();
                toast('Restored. The page is a draft until you publish it.', true);
              })
              .catch(function (e) { restore.disabled = false; toast(e.message, false); });
          };
          td.appendChild(restore);
          tr.appendChild(td);
          tbody.appendChild(tr);
        });
        table.appendChild(tbody);
        modal.appendChild(table);
      }
      var actions = el('div', 'row-actions');
      var close = el('button', 'btn btn-primary', 'Close');
      close.onclick = function () { backdrop.remove(); };
      actions.appendChild(close);
      modal.appendChild(actions);
      backdrop.appendChild(modal);
      backdrop.onclick = function (e) { if (e.target === backdrop) backdrop.remove(); };
      document.body.appendChild(backdrop);
    }).catch(function (e) { toast(e.message, false); });
  }

  function sendPublish(item, siteId, onDone, button, asHome, path) {
    if (button) button.disabled = true;
    api('POST', '/api/deliverables/' + item.id + '/publish', {
      site_id: siteId,
      as_home: !!asHome,
      // The explicit subpage target is independent of the draft's slug. A home-slug
      // draft can be published to /about.html without replacing the live front page.
      path: asHome ? '' : (path || ''),
      // The publish dialog names the exact target and is the confirmation. The server
      // still refuses a replacement that no dialog confirmed.
      replace: true
    })
      .then(function (res) {
        if (res.dry_run) {
          toast('Dry-run: would write ' + res.path + ' (set ALLOW_LIVE_ACTIONS=1)', true);
        } else {
          toast('Published to ' + res.url + (res.warning ? ' - ' + res.warning : ''),
                !res.warning);
        }
        if (onDone) onDone(res);
      })
      .catch(function (e) { toast(e.message, false); })
      .finally(function () { if (button) button.disabled = false; });
  }

  function publishDeliverable(item, onDone, button) {
    api('GET', '/api/sites?summary=1').then(function (d) {
      var sites = d.sites || [];
      if (!sites.length) {
        if (button) button.disabled = false;
        toast('Add a domain in the Website tab first - a page needs somewhere to live', false);
        return;
      }
      var slug = (item.slug || 'page').trim();
      var slugIsHome = !slug || slug === 'home' || slug === 'index';
      var defaultPath = slugIsHome ? 'about.html' : (slug + '.html');
      var first = sites[0];
      var starter = first.starter !== undefined
        ? !!first.starter
        : /This site is ready/i.test(first.content_html || '');
      var defaultWhere = (slugIsHome || starter) ? 'home' : 'subpage';
      var fields = [];
      if (sites.length > 1) {
        fields.push({
          name: 'site', label: 'Site', type: 'select',
          options: sites.map(function (s) { return { label: s.domain, value: String(s.id) }; })
        });
      }
      fields.push({
        name: 'where', label: 'Where should it go?', type: 'select', value: defaultWhere,
        options: [{ label: 'Home page (/) - the site front page', value: 'home' },
                  { label: 'Subpage (for example /about.html)', value: 'subpage' }],
        help: 'Publishes to ' + first.domain + '. The exact URL appears in the toast. ' +
              'A live page with different content is replaced only after this confirmation.'
      });
      fields.push({
        name: 'path', label: 'Subpage path', value: defaultPath,
        help: 'Used when you choose Subpage. A home-slug draft can go to /about.html ' +
              'without replacing the live home page. Use one name, such as about.'
      });
      // One publish, not two: this used to POST here and again inside sendPublish, which
      // wrote the page twice and asked for two approvals.
      formModal('Publish "' + (item.title || 'page') + '"', fields, function (data, fail, ok) {
        var chosen = sites.filter(function (s) {
          return String(s.id) === String(data.site || first.id);
        })[0] || first;
        if (data.where === 'subpage' && !(data.path || '').trim()) {
          fail('Give the subpage a name, such as about.');
          return;
        }
        ok();
        sendPublish(item, chosen.id, onDone, button, data.where === 'home', data.path);
      }, 'Publish');
    }).catch(function (e) {
      if (button) button.disabled = false;
      toast(e.message, false);
    });
  }

  function pagesCard() {
    var simple = !isOwner(state.user);
    var card = el('div', 'mt');
    var head = el('div', 'page-head');
    head.innerHTML = simple
      ? '<div><h2>Your pages</h2><p>The pages of your website. Open one to see it or put it live.</p></div>'
      : '<div><h2>Pages</h2><p>Full pages the team has written. Preview one, then publish it to a site above.</p></div>';
    // A client makes a page the same way they make anything: on the Create page.
    var newBtn = el('button', 'btn btn-ghost', simple ? '+ Add a page' : '+ New page');
    newBtn.onclick = simple
      ? function () { openStudioWithPrompt('Add a new page to my website: ', false); }
      : function () { showDeliverableForm('website', null, load); };
    head.appendChild(newBtn);
    card.appendChild(head);
    if (!simple) {
      card.appendChild(aiComposer('website',
        'Describe the page you want. It is saved as a draft here, and you choose when to publish it.',
        load));
    }
    var body = el('div');
    card.appendChild(body);

    function load() {
      api('GET', '/api/deliverables?kind=website&summary=1').then(function (d) {
        var items = d.deliverables || [];
        // The endpoint returns at most 200. Say so, because a list that stops without
        // saying so is how someone concludes a draft was never saved.
        if (items.length >= 200) {
          body.appendChild(el('p', 'fine-print',
            'Showing the 200 most recent. Older drafts are in the client Library view.'));
        }
        body.innerHTML = '';
        if (!items.length) {
          if (!simple) {
            body.appendChild(el('p', 'muted', 'No pages yet. Ask the team above.'));
            return;
          }
          var none = el('div', 'empty-state');
          none.innerHTML = '<div class="big">' + icon('pen') + '</div>' +
            '<strong>No pages yet</strong>' +
            '<p>Describe the page you want, like \u201ca home page that says what we do ' +
            'and how to book\u201d, and your AI team writes it. You see it before ' +
            'anything goes live.</p><div class="empty-actions"></div>';
          var firstPage = el('button', 'btn btn-ghost', 'Make my first page');
          firstPage.type = 'button';
          firstPage.onclick = function () { newBtn.click(); };
          none.querySelector('.empty-actions').appendChild(firstPage);
          body.appendChild(none);
          return;
        }
        var table = el('table', 'table');
        // Same row pattern as the content lists: Preview, Edit with AI, Publish, and the
        // rarely used actions behind the row menu.
        var owner = isOwner(state.user);
        table.innerHTML = '<thead><tr><th>Page</th><th>Status</th><th>Updated</th>' +
          '<th></th></tr></thead>';
        var tbody = el('tbody');
        items.forEach(function (item) {
          var tr = el('tr');
          tr.innerHTML = '<td>' + esc(item.title) +
            (simple ? '' : '<div class="muted">' + esc(item.url || ('/' + (item.slug || ''))) +
              '</div>') + '</td>' +
            '<td>' + deliverableBadge(item) + '</td>' +
            '<td class="muted">' + esc(shortTime(item.updated_at)) + '</td>';
          var td = el('td', 'row-actions');
          if (simple) {
            var openIt = el('button', 'btn btn-primary btn-sm', 'Open');
            openIt.onclick = function () { previewDeliverable(item); };
            td.appendChild(openIt);
            var extra = [
              { label: 'Change it with AI', run: function () { openInStudio('deliverable', item.id); } },
              { label: 'Put it live', run: function () { publishDeliverable(item, load, null); } },
              { label: 'Rename', run: function () { showDeliverableForm('website', item, load); } }
            ];
            if (item.url) {
              extra.splice(2, 0, { label: 'See it on my website', run: function () {
                window.open(item.url, '_blank', 'noopener');
              } });
            }
            td.appendChild(rowMenu(extra));
            tr.appendChild(td);
            tbody.appendChild(tr);
            return;
          }
          var prev = el('button', 'btn btn-ghost btn-sm', 'Preview');
          prev.onclick = function () { previewDeliverable(item); };
          var studio = el('button', 'btn btn-primary btn-sm', 'Edit with AI');
          studio.onclick = function () { openInStudio('deliverable', item.id); };
          td.appendChild(prev);
          td.appendChild(studio);
          // Only a website page has somewhere to be published. The button used to sit on
          // every kind and answered "Only website pages can be published".
          if (item.kind === 'website') {
            var pub = el('button', 'btn btn-ghost btn-sm', 'Publish');
            pub.onclick = function () { publishDeliverable(item, load, pub); };
            td.appendChild(pub);
          }
          var menu = [{ label: 'Edit details', run: function () {
            showDeliverableForm('website', item, load);
          } }];
          if (owner && item.slug) {
            menu.push({ label: 'Copy page address', run: function () {
              navigator.clipboard.writeText('/' + item.slug)
                .then(function () { toast('Copied', true); });
            } });
          }
          td.appendChild(rowMenu(menu));
          tr.appendChild(td);
          tbody.appendChild(tr);
        });
        table.appendChild(tbody);
        body.appendChild(table);
      }).catch(function (e) { toast(e.message, false); });
    }

    load();
    return card;
  }

  // Older drafts can have no client: they were saved before the client switcher was
  // required, so they appear in no client's tab. This is the operator's way to put them
  // where their owner will find them, without needing the repair_orphans.py script.
  function unownedDraftsCard(onAssigned) {
    if (!isOwner(state.user)) return null;
    var host = el('div');

    function load() {
      host.innerHTML = '';
      api('GET', '/api/deliverables/unowned').then(function (d) {
        var rows = d.deliverables || [];
        if (!rows.length) return;
        var card = el('div', 'panel-card mt');
        card.appendChild(el('h3', 'card-title', 'Unowned drafts (' + rows.length + ')'));
        card.appendChild(el('p', 'muted',
          'These were saved while no client was selected, so they appear in no ' +
          'client\'s tab. Assign them to the client they belong to, then switch to ' +
          'that client in the workspace switcher to see them in its tabs.'));
        var table = el('table', 'table');
        table.innerHTML = '<thead><tr><th class="check"></th><th>Title</th><th>Kind</th>' +
          '<th>Created</th></tr></thead>';
        var tbody = el('tbody');
        var boxes = [];
        rows.forEach(function (item) {
          var tr = el('tr');
          var tick = el('td', 'check');
          var box = el('input');
          box.type = 'checkbox';
          box.value = String(item.id);
          boxes.push(box);
          tick.appendChild(box);
          tr.appendChild(tick);
          tr.appendChild(el('td', null, item.title || '(untitled)'));
          tr.appendChild(el('td', null, item.kind));
          tr.appendChild(el('td', 'muted', (item.created_at || '').slice(0, 16)));
          tbody.appendChild(tr);
        });
        table.appendChild(tbody);
        card.appendChild(table);

        var actions = el('div', 'row-actions');
        var pick = el('select');
        pick.style.width = '220px';
        pick.style.minHeight = '36px';
        var blank = el('option', null, 'Choose a client…');
        blank.value = '';
        pick.appendChild(blank);
        api('GET', '/api/orgs').then(function (o) {
          (o.orgs || []).forEach(function (org) {
            var opt = el('option', null, org.name);
            opt.value = String(org.id);
            pick.appendChild(opt);
          });
        }).catch(function () { /* the picker stays empty */ });
        var go = el('button', 'btn btn-primary btn-sm', 'Assign selected');
        go.onclick = function () {
          var ids = boxes.filter(function (box) { return box.checked; }).map(function (box) {
            return Number(box.value);
          });
          if (!ids.length) { toast('Select at least one draft', false); return; }
          if (!pick.value) { toast('Choose the client they belong to', false); return; }
          go.disabled = true;
          api('POST', '/api/deliverables/unowned/assign', {
            org_id: Number(pick.value), ids: ids
          }).then(function (r) {
            var n = r.assigned || 0;
            var name = pick.options[pick.selectedIndex].text;
            toast(n ? 'Assigned ' + n + ' draft(s) to ' + name
                    : 'Those drafts were already assigned', !!n);
            load();
            if (onAssigned) onAssigned();
          }).catch(function (e) { go.disabled = false; toast(e.message, false); });
        };
        actions.appendChild(pick);
        actions.appendChild(go);
        card.appendChild(actions);
        host.appendChild(card);
      }).catch(function () { /* the tab still works */ });
    }

    load();
    return host;
  }

  function viewDeliverables(tab) {
    var meta = CONTENT_TABS[tab] || CONTENT_TABS.library;
    var container = el('div', 'container');
    var head = el('div', 'page-head');
    head.innerHTML = '<div><h2>' + esc(meta.title) + '</h2>' +
      '<p class="muted">' + esc(meta.blurb) + '</p></div>';
    // A client has one way to make something: the Create page. The operator keeps the
    // build picker, blank drafts and the inline composer.
    var simple = !isOwner(state.user);
    var createBuild = el('button', 'btn btn-primary', simple ? '+ Create new' : 'Create with AI');
    createBuild.type = 'button';
    createBuild.onclick = simple
      ? function () { location.hash = '#/app/studio'; }
      : function () { openBuildPicker(); };
    head.appendChild(createBuild);
    var add = el('button', 'btn btn-ghost', '+ Blank draft');
    add.onclick = function () { showDeliverableForm(meta.kind || 'blog', null, refresh); };
    add.disabled = true;         // enabled once we know there is a client to own the draft
    if (!simple) head.appendChild(add);
    container.appendChild(head);
    if (simple) {
      // The content types as filters on one list, instead of four menu entries.
      var filters = el('div', 'filter-chips');
      filters.setAttribute('aria-label', 'Show');
      [['library', 'Everything'], ['blogs', 'Blog posts'], ['funnels', 'Offer pages'],
       ['emails', 'Emails']].forEach(function (pair) {
        var chip = el('a', 'filter-chip' + (pair[0] === tab ? ' active' : ''), pair[1]);
        chip.href = '#/app/' + pair[0];
        if (pair[0] === tab) chip.setAttribute('aria-current', 'page');
        filters.appendChild(chip);
      });
      container.appendChild(filters);
    }
    var unowned = unownedDraftsCard(refresh);
    if (unowned) container.appendChild(unowned);
    var composerHost = el('div');
    container.appendChild(composerHost);
    var templatesHost = el('div');
    container.appendChild(templatesHost);

    // Templates live with the Emails tab because that is where someone thinks of them: the
    // wording a send step points at, so an automation never carries an email inside itself.
    function loadTemplates() {
      api('GET', '/api/templates').then(function (d) {
        templatesHost.innerHTML = '';
        var card = el('div', 'panel-card');
        card.appendChild(el('h3', 'card-title', 'Reusable emails'));
        card.appendChild(el('p', 'fine-print', 'Emails your automations can send again and ' +
          'again, such as a welcome or a thank-you. Write {{contact.name}} where the ' +
          'person’s name should go.'));
        var rows = d.templates || [];
        if (!rows.length) {
          card.appendChild(el('p', 'muted', 'None yet. Add one for messages you send ' +
            'often, like a welcome email for new contacts.'));
        }
        rows.forEach(function (t) {
          var row = el('div', 'auto-proposal');
          var label = el('div');
          label.innerHTML = '<strong>' + esc(t.name) + '</strong>' +
            '<div class="fine-print">' + esc(t.subject || '(no subject)') + '</div>';
          row.appendChild(label);
          // A template you cannot read is a template you cannot trust: preview renders it
          // through the same function a send uses, with a sample contact in the placeholders.
          var peek = el('button', 'btn btn-ghost btn-sm', 'Preview');
          peek.onclick = function () {
            api('GET', '/api/templates/' + t.id + '/preview').then(function (d) {
              var modal = el('div', 'auto-modal');
              var panel = el('div', 'auto-panel');
              panel.appendChild(el('h3', 'card-title', d.template.subject || '(no subject)'));
              var frame = el('iframe', 'preview-frame');
              frame.setAttribute('sandbox', '');
              frame.setAttribute('title', 'Template preview');
              frame.srcdoc = d.html;
              panel.appendChild(frame);
              panel.appendChild(el('p', 'fine-print', 'Rendered with ' + d.sample +
                ' in the placeholders. Nothing was sent.'));
              var close = el('button', 'btn', 'Close');
              close.onclick = function () { if (modal.parentNode) modal.parentNode.removeChild(modal); };
              panel.appendChild(close);
              modal.appendChild(panel);
              document.body.appendChild(modal);
            }).catch(function (e) { toast(e.message, false); });
          };
          row.appendChild(peek);
          var drop = el('button', 'btn btn-ghost btn-sm', 'Delete');
          drop.onclick = function () {
            api('DELETE', '/api/templates/' + t.id).then(function () {
              toast('Template deleted', true);
              loadTemplates();
            }).catch(function (e) { toast(e.message, false); });
          };
          row.appendChild(drop);
          card.appendChild(row);
        });
        var add = el('button', 'btn btn-ghost btn-sm', '+ New reusable email');
        add.onclick = function () {
          formModal('New reusable email', [
            { name: 'name', label: 'Name', help: 'Just for you, e.g. "Welcome email"' },
            { name: 'subject', label: 'Subject', help: 'You can use {{contact.name}} here' },
            { name: 'body', label: 'Message', type: 'textarea',
              help: '{{contact.name}} and {{contact.email}} are filled in for each person' }
          ], function (data, fail, ok) {
            api('POST', '/api/templates', data).then(function () {
              ok();
              toast('Template saved', true);
              loadTemplates();
            }).catch(function (e) { fail(e.message); });
          });
        };
        card.appendChild(add);
        templatesHost.appendChild(card);
      }).catch(function () { templatesHost.style.display = 'none'; });
    }
    // Reusable emails feed automations, which a client does not see; keep them for the
    // operator.
    if (meta.kind === 'email' && !simple) loadTemplates();
    var body = el('div');
    container.appendChild(body);

    // A draft needs a client, or it lands in nobody's tab. Say that up front instead of
    // letting the save fail with a toast the user has to interpret.
    api('GET', '/api/session/org').then(function (state) {
      if (state && state.acting_org) {
        add.disabled = false;
        if (meta.kind && !simple) {
          composerHost.appendChild(aiComposer(meta.kind,
            'Describe what you want. The team saves it straight into this tab as a draft, ' +
            'so you can read and edit it without leaving the page.',
            refresh, function () { return body; }));
        }
        return;
      }
      add.disabled = true;
      var hint = el('div', 'panel-card empty-state');
      hint.innerHTML = '<p><strong>Pick a client to start a draft.</strong></p>' +
        '<p class="muted">Choose one in the workspace switcher under the logo. A draft ' +
        'with no client belongs to nobody, so it would never appear in a tab.</p>';
      composerHost.appendChild(hint);
    }).catch(function () { add.disabled = false; });

    function refresh() {
      var url = '/api/deliverables?summary=1' + (meta.kind ? '&kind=' + meta.kind : '');
      api('GET', url).then(function (d) {
        body.innerHTML = '';
        var items = d.deliverables || [];
        // The endpoint returns at most 200. Say so, because a list that stops without
        // saying so is how someone concludes a draft was never saved.
        if (items.length >= 200) {
          body.appendChild(el('p', 'fine-print',
            'Showing the 200 most recent. Older drafts are in the client Library view.'));
        }
        var counts = d.counts || {};
        var allKinds = !meta.kind;
        // The per-kind totals only help on the combined list; on Blog posts they repeat
        // the menu.
        if (allKinds && !simple) {
          body.appendChild(el('p', 'muted',
            'Blog posts ' + (counts.blog || 0) + ' · Landing pages ' + (counts.funnel || 0) +
            ' · Emails ' + (counts.email || 0) + ' · Web pages ' + (counts.website || 0) +
            ' · Everything ' + (counts.all || 0)));
        }
        if (!items.length) {
          var empty = el('div', 'empty-state');
          empty.innerHTML = '<div class="big">' + icon('library') + '</div>' +
            '<strong>' + (simple ? 'Nothing made yet' : 'Nothing here yet.') + '</strong>' +
            (simple ? '<p>Blog posts, offer pages and emails your AI team writes are kept ' +
                      'here, ready to check, change or put live.</p>'
                    : '<p>Describe what you want above and it appears here as a draft, or ' +
                      'start a blank one.</p>');
          if (simple) {
            var emptyRow = el('div', 'empty-actions');
            var firstThing = el('a', 'btn btn-primary', 'Make something');
            firstThing.href = '#/app/studio';
            emptyRow.appendChild(firstThing);
            empty.appendChild(emptyRow);
          }
          body.appendChild(empty);
          return;
        }
        var owner = isOwner(state.user);
        var table = el('table', 'table');
        table.innerHTML = '<thead><tr><th>Title</th>' + (allKinds ? '<th>Type</th>' : '') +
          '<th>Status</th><th>Updated</th><th></th></tr></thead>';
        var tbody = el('tbody');
        items.forEach(function (item) {
          var tr = el('tr');
          tr.innerHTML = '<td>' + esc(item.title) +
            (item.variant_label ? ' <span class="badge badge-variant">Version ' +
              esc(item.variant_label) + '</span>' : '') +
            (item.slug && item.kind !== 'email' && !simple
              ? '<div class="muted">/' + esc(item.slug) + '</div>' : '') +
            (item.kind === 'email' && item.status === 'scheduled' && item.send_at
              ? '<div class="muted">Sends ' + esc(fmtDate(item.send_at)) + '</div>' : '') +
            // The job id is an operator's debugging handle, not something a client acts on.
            (owner && item.job_id ? '<div class="muted">from job #' + esc(item.job_id) +
              '</div>' : '') + '</td>' +
            (allKinds ? '<td><span class="badge">' + esc(kindLabel(item.kind)) +
              '</span></td>' : '') +
            '<td>' + deliverableBadge(item) + '</td>' +
            '<td class="muted">' + esc(shortTime(item.updated_at)) + '</td>';
          var td = el('td', 'row-actions');
          if (simple) {
            // One button: Open shows it, with Change, Publish and Send inside.
            var openIt = el('button', 'btn btn-primary btn-sm', 'Open');
            openIt.onclick = function () { previewDeliverable(item); };
            td.appendChild(openIt);
            var extra = [{ label: 'Change it with AI', run: function () {
              openInStudio('deliverable', item.id);
            } }];
            if (item.kind === 'website' || item.kind === 'blog') {
              extra.push({ label: 'Put it live', run: function () {
                publishDeliverable(item, refresh, null);
              } });
            } else if (item.kind === 'email' && canAdmin(state.user)) {
              extra.push({ label: item.status === 'scheduled' ? 'Change send time' : 'Send it later',
                run: function () { scheduleEmailModal(item, refresh); } });
            }
            extra.push({ label: 'Rename', run: function () {
              showDeliverableForm(item.kind, item, refresh);
            } });
            extra.push({ label: 'Delete', danger: true, run: function () {
              if (!confirm('Delete "' + item.title + '"?')) return;
              api('DELETE', '/api/deliverables/' + item.id)
                .then(function () { toast('Deleted', true); refresh(); })
                .catch(function (e) { toast(e.message, false); });
            } });
            td.appendChild(rowMenu(extra));
            tr.appendChild(td);
            tbody.appendChild(tr);
            return;
          }
          var preview = el('button', 'btn btn-ghost btn-sm', 'Preview');
          preview.onclick = function () { previewDeliverable(item); };
          td.appendChild(preview);
          var studio = el('button', 'btn btn-primary btn-sm', 'Edit with AI');
          studio.title = 'Open in the Studio and describe the change';
          studio.onclick = function () { openInStudio('deliverable', item.id); };
          td.appendChild(studio);
          if (item.kind === 'website' || item.kind === 'blog') {
            var pub = el('button', 'btn btn-ghost btn-sm', 'Publish');
            pub.onclick = function () { publishDeliverable(item, refresh, pub); };
            td.appendChild(pub);
          } else if (item.kind === 'email' && canAdmin(state.user)) {
            var schedule = el('button', 'btn btn-ghost btn-sm',
              item.status === 'scheduled' ? 'Change send' : 'Schedule send');
            schedule.onclick = function () { scheduleEmailModal(item, refresh); };
            td.appendChild(schedule);
          }
          // Rarely used actions go behind one menu so each row has a clear main action.
          var more = rowMenu([
            { label: 'Edit details', run: function () {
              showDeliverableForm(item.kind, item, refresh);
            } },
            { label: 'Delete', danger: true, run: function () {
              if (!confirm('Delete "' + item.title + '"?')) return;
              api('DELETE', '/api/deliverables/' + item.id)
                .then(function () { toast('Deleted', true); refresh(); })
                .catch(function (e) { toast(e.message, false); });
            } }
          ]);
          td.appendChild(more);
          tr.appendChild(td);
          tbody.appendChild(tr);
        });
        table.appendChild(tbody);
        body.appendChild(table);
      }).catch(function (e) { toast(e.message, false); });
    }
    refresh();
    return container;
  }

  // What a client calls each content type. "funnel" and "website" are storage names.
  var KIND_LABELS = {
    blog: 'Blog post', funnel: 'Offer page', email: 'Email', website: 'Web page',
    proposal: 'Proposal', asset: 'Image'
  };
  function kindLabel(kind) { return KIND_LABELS[kind] || kind || ''; }

  // A small "⋯" menu for a table row's secondary actions. Closes on pick or outside click.
  function rowMenu(items) {
    var wrap = el('details', 'row-menu');
    var summary = el('summary', 'btn btn-ghost btn-sm', '⋯');
    summary.setAttribute('aria-label', 'More actions');
    summary.title = 'More actions';
    wrap.appendChild(summary);
    var list = el('div', 'row-menu-list');
    items.forEach(function (item) {
      var button = el('button', 'row-menu-item' + (item.danger ? ' is-danger' : ''), item.label);
      button.type = 'button';
      button.onclick = function () { wrap.open = false; item.run(); };
      list.appendChild(button);
    });
    wrap.appendChild(list);
    return wrap;
  }

  // One listener for every row menu: close any open menu the click was not inside.
  document.addEventListener('click', function (event) {
    var open = document.querySelectorAll('details.row-menu[open]');
    for (var i = 0; i < open.length; i++) {
      if (!open[i].contains(event.target)) open[i].open = false;
    }
  });

  // A stored UTC "YYYY-MM-DD HH:MM:SS" as the value a datetime-local input expects,
  // in the viewer's own time zone.
  function utcToLocalInput(stamp) {
    if (!stamp) return '';
    var when = new Date(String(stamp).replace(' ', 'T') + 'Z');
    if (isNaN(when.getTime())) return '';
    function pad(n) { return (n < 10 ? '0' : '') + n; }
    return when.getFullYear() + '-' + pad(when.getMonth() + 1) + '-' + pad(when.getDate()) +
      'T' + pad(when.getHours()) + ':' + pad(when.getMinutes());
  }

  // Scheduling an email asks for two things: when, and to whom. The full edit form
  // (kind, slug, raw HTML, a Status the person had to remember to change) was the
  // wrong tool for it. Saving here sets the status itself.
  function scheduleEmailModal(item, done) {
    var scheduled = item.status === 'scheduled' && item.send_at;
    var soon = new Date(Date.now() + 60 * 60 * 1000);
    soon.setMinutes(0, 0, 0);
    var fields = [
      { name: 'send_at', label: 'Send at', type: 'datetime-local',
        value: scheduled ? utcToLocalInput(item.send_at)
                         : utcToLocalInput(soon.toISOString().slice(0, 19).replace('T', ' ')),
        help: 'Your local time.' },
      { name: 'recipients', label: 'Send to', type: 'textarea',
        value: item.recipients || '', placeholder: 'ana@example.com, ben@example.com',
        help: 'Up to 50 email addresses, separated by commas.' }
    ];
    var backdrop = formModal(scheduled ? 'Change scheduled send' : 'Schedule "' +
        (item.title || 'email') + '"', fields, function (data, fail, ok) {
      var when = new Date(data.send_at);
      if (!data.send_at || isNaN(when.getTime())) { fail('Pick a date and time.'); return; }
      if (when.getTime() < Date.now() - 60000) { fail('Pick a time in the future.'); return; }
      if (!String(data.recipients || '').trim()) { fail('Add at least one email address.'); return; }
      api('PUT', '/api/deliverables/' + item.id, {
        status: 'scheduled', send_at: when.toISOString(), recipients: data.recipients
      }).then(function () {
        ok();
        toast('Scheduled for ' + when.toLocaleString(), true);
        done();
      }).catch(function (e) { fail(e.message); });
    }, scheduled ? 'Save changes' : 'Schedule');
    if (scheduled) {
      var stop = el('button', 'btn btn-ghost', 'Cancel scheduled send');
      stop.type = 'button';
      stop.onclick = function () {
        api('PUT', '/api/deliverables/' + item.id, { status: 'draft' }).then(function () {
          backdrop.remove();
          toast('Not scheduled any more - it is back in drafts', true);
          done();
        }).catch(function (e) { toast(e.message, false); });
      };
      var actions = backdrop.querySelector('.modal-actions');
      if (actions) actions.insertBefore(stop, actions.firstChild);
    }
    var note = el('p', 'fine-print', 'It goes out from your workspace email, and Ascend ' +
      'may need to approve it first.');
    var form = backdrop.querySelector('form');
    if (form) form.insertBefore(note, form.querySelector('.form-error'));
  }

  function showDeliverableForm(kind, item, done) {
    if (item && item.id && item.content === undefined) {
      // The edit form must start from the full document, never from a summary row.
      api('GET', '/api/deliverables/' + item.id).then(function (d) {
        showDeliverableForm(kind, d.deliverable || item, done);
      }).catch(function (e) { toast(e.message, false); });
      return;
    }
    var isNew = !item;
    var fields = [
      { name: 'title', label: 'Title', value: item ? item.title : '' },
      { name: 'kind', label: 'Kind', type: 'select', options: ['blog', 'funnel', 'email', 'website', 'asset'],
        value: item ? item.kind : kind }
    ];
    // A website page becomes published only through Publish, which writes the file and
    // records the approval. Letting the edit form set "published" on changed content
    // is how a draft report came to look live while the old page was still served.
    if (isNew || (item.kind !== 'website' && kind !== 'website')) {
      fields.push({
        name: 'status', label: 'Status', type: 'select',
        options: ['draft', 'scheduled', 'published', 'failed'],
        value: item ? item.status : 'draft'
      });
    }
    fields.push(
      { name: 'slug', label: 'Slug', value: item ? item.slug : '' },
      { name: 'summary', label: 'Summary', type: 'textarea', value: item ? item.summary : '' },
      { name: 'content', label: 'Content', type: 'textarea', value: item ? item.content : '' },
      { name: 'url', label: 'Published URL', value: item ? item.url : '',
        placeholder: 'https://acme.com/blog/post' }
    );
    // Scheduled email: with status "scheduled", the server sends it at this time to
    // these addresses (through the approval gate, like any outgoing email).
    var isEmail = (item ? item.kind : kind) === 'email';
    if (isEmail) {
      fields.push(
        { name: 'send_at', label: 'Send at', type: 'datetime-local',
          value: utcToLocalInput(item && item.send_at),
          help: 'Your local time. Set Status to "scheduled" to send it then.' },
        { name: 'recipients', label: 'Recipients', type: 'textarea',
          value: item ? (item.recipients || '') : '',
          placeholder: 'ana@example.com, ben@example.com',
          help: 'Up to 50 addresses, separated by commas.' +
            (item && item.send_result ? ' Last send: ' + item.send_result : '') }
      );
    }
    formModal(isNew ? 'New ' + kind : item.title, fields, function (data, fail, ok) {
      if (isEmail) {
        if (data.send_at) {
          var when = new Date(data.send_at);
          if (isNaN(when.getTime())) { fail('Pick a valid send time.'); return; }
          data.send_at = when.toISOString();
        } else {
          data.send_at = '';
        }
      }
      var request = isNew
        ? api('POST', '/api/deliverables', data)
        : api('PUT', '/api/deliverables/' + item.id, data);
      request.then(function () { ok(); toast('Saved', true); done(); })
        .catch(function (e) { fail(e.message); });
    });
  }

  // ---------- Media ----------
  // Uploaded images, video and PDFs. The server refuses an upload without alt text
  // and a description; these controls make that rule obvious before the request.
  function formatBytes(value) {
    var n = Number(value || 0);
    if (n >= 1048576) return (n / 1048576).toFixed(1) + ' MB';
    if (n >= 1024) return Math.round(n / 1024) + ' KB';
    return n + ' B';
  }

  function mediaKindLabel(kind) {
    if (kind === 'video') return 'Video';
    if (kind === 'document') return 'PDF';
    return 'Image';
  }

  function mediaMeta(item) {
    var parts = [mediaKindLabel(item.kind)];
    if (item.kind === 'image' && item.width && item.height) {
      parts.push(item.width + '×' + item.height);
    }
    if (item.kind === 'document' && item.pages) {
      parts.push(item.pages + ' page' + (item.pages === 1 ? '' : 's'));
    }
    parts.push(formatBytes(item.bytes));
    return parts.join(' · ');
  }

  function copyMedia(text, label) {
    if (!(navigator.clipboard && navigator.clipboard.writeText)) {
      toast('Clipboard is not available here', false);
      return;
    }
    navigator.clipboard.writeText(text || '').then(function () {
      toast(label + ' copied', true);
    }).catch(function () { toast('Could not copy', false); });
  }

  function mediaPreview(item) {
    var backdrop = el('div', 'modal-backdrop');
    var modal = el('div', 'modal modal-wide');
    modal.appendChild(el('h3', null, item.original_name || 'Media'));
    var frame = el('div', 'media-preview-full');
    if (item.kind === 'image') {
      var img = el('img');
      img.src = item.url;
      img.alt = item.alt_text;
      frame.appendChild(img);
    } else if (item.kind === 'video') {
      var video = el('video');
      video.src = item.url;
      video.controls = true;
      video.playsInline = true;
      video.preload = 'metadata';
      video.setAttribute('aria-label', item.alt_text);
      frame.appendChild(video);
    } else {
      var doc = el('div', 'media-document');
      doc.appendChild(el('div', 'media-doc-badge', 'PDF'));
      doc.appendChild(el('p', null, item.original_name || 'PDF'));
      doc.appendChild(el('p', 'muted', item.pages ? item.pages + ' page(s)' : 'PDF document'));
      var open = el('a', 'btn btn-primary', 'Open / download PDF');
      open.href = item.url;
      open.target = '_blank';
      open.rel = 'noopener';
      doc.appendChild(open);
      frame.appendChild(doc);
    }
    modal.appendChild(frame);
    modal.appendChild(el('p', 'media-alt', 'Alt: ' + (item.alt_text || '')));
    modal.appendChild(el('p', 'muted', item.description || ''));
    var actions = el('div', 'row-actions');
    var copyUrl = el('button', 'btn btn-ghost', 'Copy URL');
    copyUrl.onclick = function () { copyMedia(item.url, 'URL'); };
    actions.appendChild(copyUrl);
    if (item.kind === 'image') {
      var copyHtml = el('button', 'btn btn-ghost', 'Copy HTML');
      copyHtml.onclick = function () { copyMedia(item.site_html, 'HTML'); };
      actions.appendChild(copyHtml);
    } else if (item.kind === 'video') {
      var page = el('button', 'btn btn-ghost', 'Copy page HTML');
      page.onclick = function () { copyMedia(item.site_html, 'Page HTML'); };
      var email = el('button', 'btn btn-ghost', 'Copy email link');
      email.onclick = function () { copyMedia(item.email_html, 'Email link'); };
      actions.appendChild(page);
      actions.appendChild(email);
    } else {
      var link = el('button', 'btn btn-ghost', 'Copy link');
      link.onclick = function () { copyMedia(item.email_html, 'Link'); };
      actions.appendChild(link);
    }
    var close = el('button', 'btn btn-primary', 'Close');
    close.onclick = function () { backdrop.remove(); };
    actions.appendChild(close);
    modal.appendChild(actions);
    backdrop.appendChild(modal);
    backdrop.onclick = function (event) { if (event.target === backdrop) backdrop.remove(); };
    document.body.appendChild(backdrop);
  }

  function editMedia(item, refresh) {
    formModal('Edit media', [
      { name: 'alt_text', label: 'Alt text / accessible label', value: item.alt_text,
        help: 'Required. Read by screen readers and used in emails.' },
      { name: 'description', label: 'Description', type: 'textarea',
        value: item.description,
        help: 'Required. What it shows and where it can be used.' }
    ], function (data, fail, ok) {
      if (!String(data.alt_text || '').trim()) { fail('Alt text is required.'); return; }
      if (!String(data.description || '').trim()) { fail('Description is required.'); return; }
      api('PUT', '/api/media/' + item.id, {
        alt_text: data.alt_text,
        description: data.description
      }).then(function () {
        ok();
        toast('Media updated', true);
        refresh();
      }).catch(function (e) { fail(e.message); });
    });
  }

  function deleteMedia(item, refresh) {
    if (!confirm('Delete "' + (item.original_name || 'this media') + '"?\n\n' +
                 'Any email or page using it will show a broken image or link.')) return;
    api('DELETE', '/api/media/' + item.id).then(function () {
      toast('Media deleted', true);
      refresh();
    }).catch(function (e) { toast(e.message, false); });
  }

  function mediaUploadCard(getLimit, onUploaded) {
    var card = el('div', 'panel-card media-form');
    card.appendChild(el('h3', 'card-title', 'Add a photo or file'));
    card.appendChild(el('p', 'muted',
      'Photos, videos or PDFs for your pages, emails and posts. Tell us in a few words ' +
      'what each one shows, so your AI team picks the right one.'));
    var file = null;
    var objectUrl = '';
    var previewImg = null;
    var previewVideo = null;

    var pick = el('input');
    pick.type = 'file';
    pick.id = 'media-file';
    pick.accept = 'image/png,image/jpeg,image/webp,image/gif,video/mp4,video/webm,application/pdf';
    var drop = el('label', 'media-drop');
    drop.setAttribute('for', 'media-file');
    drop.appendChild(el('strong', null, 'Choose a file'));
    drop.appendChild(el('span', 'muted', 'A photo, a video or a PDF'));
    drop.appendChild(pick);
    card.appendChild(drop);

    var preview = el('div', 'media-preview');
    preview.hidden = true;
    card.appendChild(preview);

    var alt = el('input');
    alt.type = 'text';
    alt.placeholder = 'e.g. Our team outside the shop';
    alt.maxLength = 300;
    var altField = el('label', 'field media-required');
    altField.appendChild(el('span', null, 'What does it show?'));
    altField.appendChild(alt);
    altField.appendChild(el('small', 'muted',
      'A few words. Also read aloud to visitors who cannot see the picture.'));
    card.appendChild(altField);
    // Optional, on request only: a vision model reads a small copy of the image.
    var suggest = el('button', 'btn btn-ghost btn-sm', '✨ Suggest with AI');
    suggest.type = 'button';
    suggest.style.display = 'none';
    card.appendChild(suggest);

    var desc = el('textarea');
    desc.placeholder = 'e.g. Use on the About page and in the spring newsletter';
    desc.maxLength = 2000;
    var descField = el('label', 'field media-required');
    descField.appendChild(el('span', null, 'Anything else your team should know?'));
    descField.appendChild(desc);
    descField.appendChild(el('small', 'muted',
      'Where to use it, who is in it, when it was taken. Filled in for you if you ' +
      'leave it.'));
    card.appendChild(descField);
    // The description copies the label until the person writes their own, so one
    // field is enough for a quick upload.
    var descTouched = false;
    desc.addEventListener('input', function () { descTouched = true; });
    alt.addEventListener('input', function () {
      if (!descTouched) desc.value = alt.value;
    });
    function fileLabel(name) {
      var stem = String(name || '').replace(/\.[^.]+$/, '').replace(/[_\-.]+/g, ' ')
        .replace(/\s+/g, ' ').trim();
      if (!stem || /^(img|dsc|pxl|photo|image|screenshot|scan)?[\s\d]*$/i.test(stem)) return '';
      stem = stem.replace(/([a-z])([A-Z])/g, '$1 $2').toLowerCase();
      return stem.charAt(0).toUpperCase() + stem.slice(1);
    }
    suggest.onclick = function () {
      if (!file) return;
      var form = new FormData();
      form.append('file', file);
      suggest.disabled = true;
      suggest.textContent = 'Looking at the image…';
      fetch('/api/media/suggest-text', { method: 'POST', body: form, credentials: 'same-origin' })
        .then(function (res) {
          return res.json().catch(function () { return {}; }).then(function (data) {
            if (!res.ok) throw new Error(data.error || 'Could not suggest text.');
            return data;
          });
        })
        .then(function (data) {
          if (data.alt) alt.value = data.alt;
          if (data.description) { desc.value = data.description; descTouched = true; }
          sync();
          toast(data.source === 'ai' ? 'Suggested - check it reads right'
                                     : 'No AI available - filled in from the file name', true);
        })
        .catch(function (e) { toast(e.message, false); })
        .then(function () {
          suggest.disabled = false;
          suggest.textContent = '✨ Suggest with AI';
        });
    };

    var hint = el('p', 'fine-print', 'Up to ' + formatBytes(getLimit()) + '.');
    card.appendChild(hint);
    var error = el('div', 'form-error');
    card.appendChild(error);
    var bar = el('progress', 'media-progress');
    bar.max = 100;
    bar.value = 0;
    bar.hidden = true;
    card.appendChild(bar);
    var go = el('button', 'btn btn-primary', 'Add to my images');
    go.disabled = true;
    card.appendChild(go);

    function sync() {
      // The questions and the button appear once a file is chosen: before that the
      // card is one obvious thing to press.
      card.classList.toggle('is-empty', !file);
      go.disabled = !(file && alt.value.trim() && desc.value.trim());
      if (previewImg) previewImg.alt = alt.value.trim();
      if (previewVideo) previewVideo.setAttribute('aria-label', alt.value.trim());
    }
    function clearPreview() {
      if (objectUrl) {
        try { URL.revokeObjectURL(objectUrl); } catch (e) { /* already gone */ }
        objectUrl = '';
      }
      preview.innerHTML = '';
      preview.hidden = true;
      previewImg = null;
      previewVideo = null;
    }
    function showPreview(chosen) {
      clearPreview();
      objectUrl = URL.createObjectURL(chosen);
      preview.hidden = false;
      if (chosen.type.indexOf('image/') === 0) {
        previewImg = el('img');
        previewImg.src = objectUrl;
        previewImg.alt = alt.value.trim();
        preview.appendChild(previewImg);
      } else if (chosen.type.indexOf('video/') === 0) {
        previewVideo = el('video');
        previewVideo.src = objectUrl;
        previewVideo.controls = true;
        previewVideo.playsInline = true;
        previewVideo.setAttribute('aria-label', alt.value.trim());
        preview.appendChild(previewVideo);
      } else {
        preview.appendChild(el('div', 'media-doc-badge', 'PDF'));
        preview.appendChild(el('p', null, chosen.name));
      }
    }

    pick.onchange = function () {
      error.textContent = '';
      var chosen = pick.files && pick.files[0];
      if (!chosen) { file = null; clearPreview(); sync(); return; }
      var name = (chosen.name || '').toLowerCase();
      var typeOk = chosen.type.indexOf('image/') === 0 ||
        chosen.type.indexOf('video/') === 0 ||
        chosen.type === 'application/pdf' ||
        /\.(png|jpe?g|webp|gif|mp4|webm|pdf)$/.test(name);
      if (!typeOk) {
        error.textContent = 'Choose an image, video or PDF.';
        pick.value = '';
        file = null;
        clearPreview();
        sync();
        return;
      }
      var limit = getLimit();
      if (chosen.size > limit) {
        error.textContent = 'That file is ' + formatBytes(chosen.size) +
          '; the limit is ' + formatBytes(limit) + '.';
        pick.value = '';
        file = null;
        clearPreview();
        sync();
        return;
      }
      file = chosen;
      showPreview(chosen);
      if (!alt.value.trim()) {
        alt.value = fileLabel(chosen.name);
        if (!descTouched) desc.value = alt.value;
      }
      suggest.style.display = chosen.type.indexOf('image/') === 0 ? '' : 'none';
      sync();
    };
    alt.addEventListener('input', sync);
    desc.addEventListener('input', sync);
    sync();

    go.onclick = function () {
      if (!file) return;
      var form = new FormData();
      form.append('file', file);
      form.append('alt_text', alt.value.trim());
      form.append('description', desc.value.trim());
      go.disabled = true;
      error.textContent = '';
      bar.hidden = false;
      bar.value = 0;
      var xhr = new XMLHttpRequest();
      xhr.open('POST', '/api/media');
      xhr.withCredentials = true;
      xhr.upload.onprogress = function (event) {
        if (event.lengthComputable) {
          bar.value = Math.round((event.loaded / event.total) * 100);
        }
      };
      xhr.onload = function () {
        var data = {};
        try { data = JSON.parse(xhr.responseText || '{}'); } catch (e) { data = {}; }
        if (xhr.status >= 200 && xhr.status < 300) {
          toast(isOwner(state.user) ? 'Uploaded - it is in the Media library'
                                      : 'Added to your images', true);
          pick.value = '';
          file = null;
          alt.value = '';
          desc.value = '';
          descTouched = false;
          suggest.style.display = 'none';
          clearPreview();
          bar.hidden = true;
          sync();
          if (onUploaded) onUploaded();
        } else {
          error.textContent = data.error || ('Upload failed (' + xhr.status + ')');
          go.disabled = false;
          bar.hidden = true;
        }
      };
      xhr.onerror = function () {
        error.textContent = 'Network error - try again.';
        go.disabled = false;
        bar.hidden = true;
      };
      xhr.send(form);
    };
    return { card: card, hint: hint };
  }

  function mediaCard(item, refresh) {
    var card = el('article', 'media-card');
    var thumb = el('button', 'media-thumb');
    thumb.type = 'button';
    thumb.title = 'Preview ' + (item.original_name || 'media');
    if (item.kind === 'image') {
      var img = el('img');
      img.src = item.thumb_url || item.url;
      img.alt = item.alt_text;
      img.loading = 'lazy';
      thumb.appendChild(img);
    } else if (item.kind === 'video') {
      thumb.className += ' media-thumb-video';
      thumb.appendChild(el('span', 'media-play', '▶'));
      thumb.appendChild(el('span', 'media-tile-label', 'Video'));
    } else {
      thumb.className += ' media-thumb-doc';
      thumb.appendChild(el('span', 'media-doc-badge', 'PDF'));
      thumb.appendChild(el('span', 'media-tile-label',
        item.pages ? item.pages + ' page(s)' : 'PDF'));
    }
    thumb.onclick = function () { mediaPreview(item); };
    card.appendChild(thumb);

    var body = el('div', 'media-body');
    body.appendChild(el('h3', 'media-name', item.original_name || 'Untitled'));
    body.appendChild(el('p', 'media-meta', mediaMeta(item)));
    if (item.org_name) body.appendChild(el('p', 'fine-print', item.org_name));
    body.appendChild(el('p', 'media-alt', 'Alt: ' + (item.alt_text || '')));
    body.appendChild(el('p', 'media-desc', item.description || ''));

    var actions = el('div', 'media-actions');
    var copyUrl = el('button', 'btn btn-ghost btn-sm', 'Copy URL');
    copyUrl.onclick = function () { copyMedia(item.url, 'URL'); };
    actions.appendChild(copyUrl);
    if (item.kind === 'image') {
      var html = el('button', 'btn btn-ghost btn-sm', 'Copy HTML');
      html.onclick = function () { copyMedia(item.site_html, 'HTML'); };
      actions.appendChild(html);
    } else if (item.kind === 'video') {
      var page = el('button', 'btn btn-ghost btn-sm', 'Copy page HTML');
      page.onclick = function () { copyMedia(item.site_html, 'Page HTML'); };
      var email = el('button', 'btn btn-ghost btn-sm', 'Copy email link');
      email.onclick = function () { copyMedia(item.email_html, 'Email link'); };
      actions.appendChild(page);
      actions.appendChild(email);
    } else {
      var link = el('button', 'btn btn-ghost btn-sm', 'Copy link');
      link.onclick = function () { copyMedia(item.email_html, 'Link'); };
      actions.appendChild(link);
    }
    if (canAdmin(state.user)) {
      var edit = el('button', 'btn btn-ghost btn-sm', 'Edit');
      edit.onclick = function () { editMedia(item, refresh); };
      actions.appendChild(edit);
      var del = el('button', 'btn btn-danger btn-sm', 'Delete');
      del.onclick = function () { deleteMedia(item, refresh); };
      actions.appendChild(del);
    }
    body.appendChild(actions);
    card.appendChild(body);
    return card;
  }

  function viewMedia() {
    var container = el('div', 'container');
    var head = el('div', 'page-head');
    // A client's tab is called Images; the page under it carries the same name.
    head.innerHTML = '<div><h2>' + (isOwner(state.user) ? 'Media' : 'Images') +
      '</h2><p class="muted">Your photos, videos and PDFs, ' +
      'ready to use in emails, pages and posts.</p></div>';
    container.appendChild(head);

    var maxBytes = 50000000;
    var uploadHint = null;
    var uploadHost = el('div');
    container.appendChild(uploadHost);

    var toolbar = el('div', 'media-toolbar');
    var search = el('input', 'media-search');
    search.type = 'search';
    search.placeholder = 'Search your files…';
    search.setAttribute('aria-label', 'Search your files');
    var filter = el('select', 'media-filter');
    filter.setAttribute('aria-label', 'Show');
    [['', 'Everything'], ['image', 'Images'], ['video', 'Videos'], ['document', 'PDFs']]
      .forEach(function (pair) {
        var opt = el('option', null, pair[1]);
        opt.value = pair[0];
        filter.appendChild(opt);
      });
    var count = el('span', 'muted', '');
    toolbar.appendChild(search);
    toolbar.appendChild(filter);
    toolbar.appendChild(count);
    container.appendChild(toolbar);

    var grid = el('div', 'media-grid');
    container.appendChild(grid);

    var timer = 0;
    search.addEventListener('input', function () {
      clearTimeout(timer);
      timer = setTimeout(refresh, 250);
    });
    filter.onchange = refresh;

    function refresh() {
      var url = '/api/media?q=' + encodeURIComponent(search.value.trim()) +
        (filter.value ? '&kind=' + filter.value : '');
      api('GET', url).then(function (d) {
        maxBytes = Number(d.max_bytes || maxBytes);
        if (uploadHint) uploadHint.textContent = 'Up to ' + formatBytes(maxBytes) + '.';
        grid.innerHTML = '';
        var rows = d.media || [];
        count.textContent = rows.length === 1 ? '1 file' : rows.length + ' files';
        var searching = !!(search.value.trim() || filter.value);
        // Nothing to search through yet: the search row is just two empty boxes.
        toolbar.hidden = !rows.length && !searching;
        if (!rows.length) {
          var empty = el('div', 'panel-card empty-state');
          empty.innerHTML = '<div class="big">' + icon('image') + '</div>' +
            (searching
              ? '<strong>Nothing matches that search.</strong>' +
                '<p>Try another word, or show everything.</p>'
              : '<strong>No photos or files yet</strong>' +
                '<p>' + (canAdmin(state.user)
                  ? 'Add your logo, photos of your work or a PDF menu above. Your AI ' +
                    'team uses them in your pages, emails and posts.'
                  : 'Photos and files added by your admin appear here.') + '</p>');
          grid.appendChild(empty);
          return;
        }
        rows.forEach(function (item) { grid.appendChild(mediaCard(item, refresh)); });
      }).catch(function (e) { toast(e.message, false); });
    }

    if (canAdmin(state.user)) {
      api('GET', '/api/session/org').then(function (session) {
        if (!session || !session.acting_org) {
          var hint = el('div', 'panel-card empty-state');
          hint.innerHTML = '<p><strong>Pick a client to upload media.</strong></p>' +
            '<p class="muted">Choose one in the workspace switcher under the logo. ' +
            'Media belongs to a client, so it never lands where nobody can find it.</p>';
          uploadHost.appendChild(hint);
          return;
        }
        var built = mediaUploadCard(function () { return maxBytes; }, refresh);
        uploadHint = built.hint;
        uploadHint.textContent = 'Up to ' + formatBytes(maxBytes) + '.';
        uploadHost.appendChild(googleFiles.panel(refresh));
        uploadHost.appendChild(built.card);
      }).catch(function () {
        var built = mediaUploadCard(function () { return maxBytes; }, refresh);
        uploadHint = built.hint;
        uploadHost.appendChild(built.card);
      });
    } else {
      uploadHost.appendChild(el('p', 'muted',
        'You can look at and copy these files. Only an admin on your team can add, ' +
        'change or delete them.'));
    }

    refresh();
    return container;
  }

  // ---------- Public: accepting an invitation ----------
  // Rendered before the auth gate: the visitor has no session yet, and the whole point
  // of the link is to create one.
  function viewAccept(token) {
    var wrap = el('div', 'auth-wrap');
    var card = el('div', 'auth-card');
    card.innerHTML = '<img class="auth-logo" src="/admin/logo-trim.png" alt="' +
      esc(BRAND) + '" /><h1>Create your account</h1>' +
      '<p class="sub">Choose a password to finish joining your workspace.</p>';
    var who = el('p', 'muted', 'Checking your invitation\u2026');
    card.appendChild(who);

    var form = el('form', 'auth-form');
    var error = authError();
    var password = authPassword('Password', 'At least 8 characters');
    password.input.autocomplete = 'new-password';
    var confirm = authPassword('Confirm password', 'Repeat your password');
    var submit = el('button', 'btn btn-primary', 'Create password and sign in');
    submit.type = 'submit';
    submit.disabled = true;
    form.appendChild(error);
    form.appendChild(password.field);
    form.appendChild(confirm.field);
    form.appendChild(submit);
    form.appendChild(authBack('#/login', 'Already have an account? Sign in'));
    card.appendChild(form);

    var usable = false;
    function update() {
      var ready = usable && password.input.value.length >= 8 &&
        password.input.value === confirm.input.value;
      submit.disabled = !ready;
      if (password.input.value && password.input.value.length < 8) {
        error.textContent = 'Use at least 8 characters';
      } else if (confirm.input.value && password.input.value !== confirm.input.value) {
        error.textContent = 'The two passwords do not match';
      } else if (error.textContent === 'The two passwords do not match' ||
                 error.textContent === 'Use at least 8 characters') {
        error.textContent = '';
      }
    }
    password.input.oninput = update;
    confirm.input.oninput = update;

    api('GET', '/api/invites/' + encodeURIComponent(token)).then(function (d) {
      var inv = d.invite;
      // One sentence: which workspace, and which email signs in.
      who.textContent = (inv.org ? 'You are joining ' + inv.org : 'You are joining a workspace') +
        ' as ' + (inv.name ? inv.name + ' (' + inv.email + ')' : inv.email) + '.';
      if (inv.status !== 'pending') {
        error.textContent = inv.status === 'accepted'
          ? 'This invitation has already been used - sign in instead.'
          : 'This invitation is ' + inv.status + '. Ask for a new one.';
        return;
      }
      usable = true;
      update();
    }).catch(function (e) {
      who.textContent = '';
      error.textContent = e.message;
    });

    form.onsubmit = function (ev) {
      ev.preventDefault();
      if (!usable) return;
      if (password.input.value.length < 8) {
        error.textContent = 'Use at least 8 characters';
        return;
      }
      if (password.input.value !== confirm.input.value) {
        error.textContent = 'The two passwords do not match';
        return;
      }
      submit.disabled = true;
      api('POST', '/api/invites/accept', {
        token: token, password: password.input.value,
        confirm_password: confirm.input.value
      }).then(function () {
        location.replace('#/');
        location.reload();
      }).catch(function (e) {
        submit.disabled = false;
        error.textContent = e.message;
      });
    };

    wrap.appendChild(card);
    return wrap;
  }

  // The invitation template: a prebuilt HTML body with the merge values already in it,
  // edited as HTML beside a sandboxed live preview. The chips insert at the cursor, so
  // a value cannot be mistyped into a literal "{{name}}" that never gets replaced.
  function templateCard(data, onSaved) {
    var template = data.template || {};
    var tokens = data.tokens || [];
    var card = el('div', 'form-card');
    card.appendChild(el('h3', null, 'Invitation template'));
    card.appendChild(el('p', 'muted',
      'This is the email an invitation sends. Click a value to insert it at the cursor; ' +
      'the preview fills them with sample data.'));

    var subject = el('input');
    subject.value = template.subject || '';
    subject.placeholder = "You're invited to AscendPlatform";
    card.appendChild(el('p', 'muted', 'Subject'));
    card.appendChild(subject);

    var chips = el('div', 'token-list');
    tokens.forEach(function (token) {
      var chip = el('button', 'btn btn-ghost btn-sm', '{{' + token.key + '}}');
      chip.title = token.label + ' - e.g. ' + token.sample;
      chip.onclick = function (event) {
        event.preventDefault();
        insertToken(body, '{{' + token.key + '}}');
        draw();
      };
      chips.appendChild(chip);
    });
    card.appendChild(chips);

    var body = el('textarea', 'template-editor');
    body.value = template.body || '';
    var frame = el('iframe', 'preview-frame template-preview');
    frame.setAttribute('sandbox', '');
    var grid = el('div', 'template-grid');
    grid.appendChild(body);
    grid.appendChild(frame);
    card.appendChild(grid);

    function fill(text) {
      var out = text || '';
      tokens.forEach(function (token) {
        out = out.split('{{' + token.key + '}}').join(token.sample);
      });
      return out;
    }

    function draw() {
      frame.srcdoc = fill(body.value) || '<p style="padding:16px">Nothing yet.</p>';
    }

    body.addEventListener('input', draw);
    draw();

    var row = el('div', 'row-actions');
    var reset = el('button', 'btn btn-ghost', 'Reset to the built-in template');
    reset.onclick = function () {
      body.value = template.default_body || '';
      draw();
    };
    var save = el('button', 'btn btn-primary', 'Save template');
    save.onclick = function () {
      save.disabled = true;
      api('PUT', '/api/settings', {
        values: { INVITE_SUBJECT: subject.value, INVITE_BODY_HTML: body.value }
      }).then(function () {
        toast('Invitation template saved', true);
        onSaved();
      }).catch(function (e) { toast(e.message, false); })
        .finally(function () { save.disabled = false; });
    };
    row.appendChild(reset);
    row.appendChild(save);
    card.appendChild(row);
    return card;
  }

  function insertToken(field, text) {
    var start = field.selectionStart == null ? field.value.length : field.selectionStart;
    var end = field.selectionEnd == null ? start : field.selectionEnd;
    field.value = field.value.slice(0, start) + text + field.value.slice(end);
    field.selectionStart = field.selectionEnd = start + text.length;
    field.focus();
  }

  // ---------- Platform: every person in the agency ----------
  function viewPlatformPeople() {
    var container = el('div', 'container');
    var head = el('div', 'page-head');
    head.innerHTML = '<div><h2>People</h2><p class="muted">Agency staff and every ' +
      'client contact in one directory. Client admins manage their own Team page; ' +
      'this is the agency-wide view.</p></div>';
    var actions = el('div', 'page-actions');
    var add = el('button', 'btn btn-primary', '+ Add person');
    add.onclick = function () { personModal(null, true, orgs, loadAll); };
    var invite = el('button', 'btn btn-ghost', 'Invite someone');
    invite.onclick = function () { invitePersonModal(true, orgs, null, loadAll); };
    actions.appendChild(add);
    actions.appendChild(invite);
    head.appendChild(actions);
    container.appendChild(head);

    var orgs = [];
    var people = [];
    var invites = [];
    var search = el('input');
    search.type = 'search';
    search.placeholder = 'Search people by name or email';
    search.className = 'search-input';
    var orgFilter = el('select');
    orgFilter.innerHTML = '<option value="">All clients</option>' +
      '<option value="agency">Agency only</option>';
    var roleFilter = el('select');
    roleFilter.innerHTML = '<option value="">All roles</option>' +
      '<option value="owner">Agency owner</option>' +
      '<option value="client_admin">Client admin</option>' +
      '<option value="member">Member</option>';
    var statusFilter = el('select');
    statusFilter.innerHTML = '<option value="">All statuses</option>' +
      '<option value="active">Active</option><option value="suspended">Suspended</option>';
    var bar = el('div', 'chip-input');
    bar.appendChild(search); bar.appendChild(orgFilter);
    bar.appendChild(roleFilter); bar.appendChild(statusFilter);
    container.appendChild(bar);

    var body = el('div', 'mt');
    var inviteBox = el('div', 'mt');
    container.appendChild(body);
    container.appendChild(inviteBox);

    function drawOrgs() {
      orgFilter.innerHTML = '<option value="">All clients</option>' +
        '<option value="agency">Agency only</option>' +
        orgs.map(function (o) {
          return '<option value="' + esc(String(o.id)) + '">' + esc(o.name) + '</option>';
        }).join('');
    }

    function draw() {
      var needle = (search.value || '').trim().toLowerCase();
      var shown = people.filter(function (u) {
        if (needle && ((u.name || '') + ' ' + (u.email || '')).toLowerCase()
            .indexOf(needle) === -1) return false;
        if (orgFilter.value === 'agency' && u.org_id) return false;
        if (orgFilter.value && orgFilter.value !== 'agency' &&
            String(u.org_id || '') !== orgFilter.value) return false;
        if (roleFilter.value && u.role !== roleFilter.value) return false;
        if (statusFilter.value && u.status !== statusFilter.value) return false;
        return true;
      });
      body.innerHTML = '';
      body.appendChild(peopleTable(shown, true, orgs, loadAll));
      inviteBox.innerHTML = '';
      var heading = el('div', 'page-head');
      heading.innerHTML = '<div><h3>Pending invitations</h3><p class="muted">' +
        'Invitations only create client admins and members. Agency owners are added ' +
        'directly so a link can never grant platform access.</p></div>';
      inviteBox.appendChild(heading);
      inviteBox.appendChild(inviteRows(invites, orgs, loadAll));
    }

    function loadAll() {
      api('GET', '/api/platform/users').then(function (d) {
        people = d.users || [];
        draw();
      }).catch(function (e) { toast(e.message, false); });
      api('GET', '/api/invites').then(function (d) {
        invites = d.invites || [];
        draw();
      }).catch(function () { /* the directory still works without invites */ });
    }

    api('GET', '/api/orgs').then(function (d) {
      orgs = d.orgs || [];
      drawOrgs();
      loadAll();
    }).catch(function (e) { toast(e.message, false); });

    search.oninput = draw;
    orgFilter.onchange = draw;
    roleFilter.onchange = draw;
    statusFilter.onchange = draw;
    return container;
  }

  // ---------- Platform: internal agency bug tracker ----------
  // Bug tracker lives in admin/views/bugs.js (loaded before this file).
  var bugsView = window.AscendViews.bugs({
    api: api, el: el, esc: esc, icon: icon, shortTime: shortTime, state: state, toast: toast
  });
  var bugStatusBadge = bugsView.bugStatusBadge;
  var bugPriorityBadge = bugsView.bugPriorityBadge;
  var openBugDetail = bugsView.openBugDetail;
  var openBugModal = bugsView.openBugModal;
  var viewBugTracker = bugsView.viewBugTracker;

  // ---------- Workspace: Google listing ----------
  // Lives in admin/views/google.js (loaded before this file).
  var viewGoogle = window.AscendViews.google({
    api: api, el: el, esc: esc, toast: toast, state: state, canAdmin: canAdmin,
    isOwner: isOwner, formModal: formModal, shortTime: shortTime,
    askAgencyButton: askAgencyButton
  }).viewGoogle;

  // ---------- Sample data on empty pages ----------
  // A page with nothing collected yet shows what it becomes, so it is never a dead end.
  // The sample is always inside this labelled block, never mixed with real numbers, and
  // only drawn in the browser: no sample value is stored or read by the AI.
  function sampleBlock(what) {
    var box = el('div', 'sample-block');
    var note = el('div', 'sample-note');
    // Say it first and in bold: someone skimming must not take these for their own.
    note.innerHTML = '<span class="sample-tag">Sample</span><span><strong>Example numbers, ' +
      'not yours.</strong> ' + esc(what) + '</span>';
    box.appendChild(note);
    return box;
  }

  function sampleBusinessName() {
    return (state.user && state.user.org && state.user.org.name) || 'your business';
  }

  // ---------- Ideas from the numbers ----------
  // GET /api/ideas/stats turns the client's own statistics into content ideas, each
  // naming the number behind it. With nothing collected yet the panel shows these
  // labelled samples (they match the sample statistics on Analytics and Google search).
  // Samples live only here: they are never sent to or read by the AI as facts.
  var SAMPLE_IDEAS = [
    { source: 'Google search', title: 'Write a page for “services near me”',
      why: 'Seen 1240 times on Google, around position 11.4. A page written for this ' +
        'search can reach page one.',
      prompt: 'Write a website page that answers the search “services near me” ' +
        'for my business.' },
    { source: 'Analytics', title: 'Build on your /services page',
      why: 'One of your most visited pages (860 views this week). A follow-up post ' +
        'linked from it keeps visitors reading.',
      prompt: 'Write a blog post that follows on from my services page and links back ' +
        'to it.' },
    { source: 'Analytics', title: 'Turn Facebook visitors into enquiries',
      why: '14% of your visitors come from Facebook. Posts that link to one clear offer ' +
        'bring more of them in.',
      prompt: 'Plan two weeks of Facebook posts that link to an offer page on my ' +
        'website.' },
    { source: 'Website speed', title: 'Make your images smaller',
      why: 'The speed check says smaller images would show the page 0.4 s sooner.',
      prompt: 'Check my website speed and make the images smaller.' }
  ];

  function loadStatIdeas() {
    return api('GET', '/api/ideas/stats')
      .catch(function () { return { ideas: [], has_data: false }; });
  }

  // A list of ideas; ``onPick(prompt)`` decides what a click does (fill the composer,
  // or open Studio with it). Real ideas when there are any, otherwise labelled samples.
  function ideasPanel(data, onPick, opts) {
    opts = opts || {};
    var real = (data && data.ideas) || [];
    var sample = opts.sample || !real.length;
    var ideas = (sample ? SAMPLE_IDEAS : real).slice(0, opts.limit || 3);
    var box = el('div', 'ideas-panel' + (sample ? ' is-sample' : ''));
    var head = el('div', 'ideas-head');
    head.innerHTML = '<strong>' + esc(opts.title || 'Ideas from your numbers') + '</strong>' +
      (sample ? '<span class="sample-tag">Sample</span>' : '');
    box.appendChild(head);
    if (sample && !opts.sample) {
      box.appendChild(el('p', 'fine-print', data && data.has_data
        ? 'Nothing in your numbers needs action right now. These are examples of what ' +
          'shows up here.'
        : 'Examples of what your AI team suggests once your website and Google numbers ' +
          'come in.'));
    }
    ideas.forEach(function (idea) {
      var row = el('button', 'idea-row');
      row.type = 'button';
      row.innerHTML = '<span class="idea-source">' + esc(idea.source) + '</span>' +
        '<span class="idea-title">' + esc(idea.title) + '</span>' +
        '<span class="idea-why">' + esc(idea.why) + '</span>';
      row.onclick = function () { onPick(idea.prompt, idea); };
      box.appendChild(row);
    });
    return box;
  }

  // ---------- Workspace: Google search (Search Console and page speed) ----------
  // Lives in admin/views/seo.js (loaded before this file).
  var viewSeo = window.AscendViews.seo({
    api: api, el: el, esc: esc, toast: toast, state: state, canAdmin: canAdmin,
    isOwner: isOwner, shortTime: shortTime, askAgencyButton: askAgencyButton,
    openStudioWithPrompt: openStudioWithPrompt, sampleBlock: sampleBlock,
    sampleBusinessName: sampleBusinessName, ideasPanel: ideasPanel
  }).viewSeo;

  // ---------- Workspace: Social posts (AI-planned calendar and scheduling) ----------
  // Lives in admin/views/social.js (loaded before this file).
  var viewSocial = window.AscendViews.social({
    api: api, el: el, esc: esc, toast: toast, state: state, canAdmin: canAdmin,
    formModal: formModal, fmtDate: fmtDate, utcToLocalInput: utcToLocalInput,
    askAgencyButton: askAgencyButton, openStudioWithPrompt: openStudioWithPrompt
  }).viewSocial;

  // ---------- Workspace: customer messages, reviews and ad results ----------
  // Live in admin/views/messages.js, reviews.js and ads.js (loaded before this file).
  var viewMessages = window.AscendViews.messages({
    api: api, el: el, toast: toast, state: state, canAdmin: canAdmin, isOwner: isOwner,
    parseStamp: parseStamp, askAgencyButton: askAgencyButton
  }).viewMessages;
  var viewReviews = window.AscendViews.reviews({
    api: api, el: el, toast: toast, state: state, canAdmin: canAdmin, isOwner: isOwner,
    formModal: formModal, parseStamp: parseStamp, askAgencyButton: askAgencyButton
  }).viewReviews;
  var viewAds = window.AscendViews.ads({
    api: api, el: el, state: state, canAdmin: canAdmin, isOwner: isOwner,
    askAgencyButton: askAgencyButton
  }).viewAds;

  // ---------- Workspace: Google Drive and Google Photos on the Media page ----------
  // Lives in admin/views/google_files.js (loaded before this file).
  var googleFiles = window.AscendViews.googleFiles({
    api: api, el: el, esc: esc, toast: toast, formatBytes: formatBytes
  });

  // ---------- Platform: email and invitations ----------
  function viewPlatformEmail() {
    var container = el('div', 'container');
    var head = el('div', 'page-head');
    head.innerHTML = '<div><h2>Email &amp; invites</h2><p>The platform sends its own ' +
      'invitations through GoHighLevel. Clients keep their own SMTP.</p></div>';
    var inviteBtn = el('button', 'btn btn-primary', '+ Invite someone');
    head.appendChild(inviteBtn);
    container.appendChild(head);

    var connection = el('div', 'form-card');
    var senderBox = el('div', 'mt');
    var templateBox = el('div', 'mt');
    var invitesBox = el('div', 'mt');
    container.appendChild(connection);
    container.appendChild(senderBox);
    container.appendChild(templateBox);
    container.appendChild(invitesBox);

    var state = { senders: [], fields: [] };

    inviteBtn.onclick = function () { inviteForm(); };

    function linkModal(title, message, link, failed) {
      var backdrop = el('div', 'modal-backdrop');
      var modal = el('div', 'modal');
      modal.appendChild(el('h3', null, title));
      modal.appendChild(el('p', failed ? 'form-error' : 'muted', message));
      if (link) {
        // The database only keeps a hash, so this is the only moment the link exists.
        var input = el('input');
        input.value = link;
        input.readOnly = true;
        modal.appendChild(input);
        var copy = el('button', 'btn btn-primary', 'Copy link');
        copy.onclick = function () { copyText(link, copy); };
        modal.appendChild(copy);
      }
      var close = el('button', 'btn btn-ghost', 'Close');
      close.onclick = function () { document.body.removeChild(backdrop); };
      modal.appendChild(close);
      backdrop.appendChild(modal);
      backdrop.onclick = function (e) { if (e.target === backdrop) document.body.removeChild(backdrop); };
      document.body.appendChild(backdrop);
    }

    function inviteForm() {
      api('GET', '/api/orgs').then(function (d) {
        invitePersonModal(true, d.orgs || [], null, load);
      }).catch(function (e) { toast(e.message, false); });
    }

    function renderConnection(d) {
      connection.innerHTML = '';
      connection.appendChild(el('h3', null, 'GoHighLevel connection'));
      connection.appendChild(el('p', 'muted', d.configured
        ? 'Credentials saved. GHL only sends from an address verified in the sub-account.'
        : 'No API token yet - add one in Platform settings, group "Platform email".'));
      if (d.error) connection.appendChild(el('p', 'form-error', d.error));
      var row = el('div', 'row-actions');
      var test = el('button', 'btn btn-ghost', 'Test connection');
      test.onclick = function () {
        test.disabled = true;
        api('POST', '/api/platform/email/test', {}).then(function (r) {
          toast(r.output, r.ok);
        }).catch(function (e) { toast(e.message, false); }).finally(function () { test.disabled = false; });
      };
      var sendTest = el('button', 'btn btn-ghost', 'Send test email');
      sendTest.onclick = function () {
        sendTest.disabled = true;
        api('POST', '/api/platform/email/send-test', {}).then(function () {
          toast('Test email sent to your account address', true);
        }).catch(function (e) { toast(e.message, false); }).finally(function () { sendTest.disabled = false; });
      };
      var settingsLink = el('a', 'btn btn-ghost', 'Credentials & template');
      settingsLink.href = '#/platform/settings';
      row.appendChild(test);
      row.appendChild(sendTest);
      row.appendChild(settingsLink);
      connection.appendChild(row);
    }

    function senderForm(s) {
      var fields = [
        { name: 'name', label: 'Label', value: s ? s.name : 'AscendPlatform' },
        { name: 'from_name', label: 'From name', value: s ? s.from_name : '' },
        { name: 'from_email', label: 'From address', value: s ? s.from_email : '',
          placeholder: 'hello@yourdomain.com',
          help: 'Must be verified in GoHighLevel - use "Send test email" to prove it.' },
        { name: 'reply_to', label: 'Reply-to (optional)', value: s ? s.reply_to : '' }
      ];
      // These are the fields already in the GHL location: nothing here invents schema,
      // it only maps our values onto theirs.
      var stored = (s && s.custom_fields) || {};
      state.fields.forEach(function (field) {
        var key = field.fieldKey || field.id;
        fields.push({
          name: 'cf:' + key,
          label: field.name + ' (GHL custom field)',
          value: stored[key] || stored[field.id] || '',
          help: field.dataType
        });
      });
      formModal(s ? 'Edit sender' : 'New sender', fields, function (data, fail, ok) {
        var payload = {
          name: data.name,
          from_name: data.from_name,
          from_email: data.from_email,
          reply_to: data.reply_to,
          signature: s ? s.signature : '',
          logo_url: s ? s.logo_url : '',
          custom_fields: {},
          is_default: s ? s.is_default : state.senders.length === 0
        };
        if (s) payload.id = s.id;
        Object.keys(data).forEach(function (key) {
          if (key.indexOf('cf:') === 0) payload.custom_fields[key.slice(3)] = data[key];
        });
        api('POST', '/api/platform/email/senders', payload).then(function () {
          ok();
          toast('Sender saved', true);
          load();
        }).catch(function (e) { fail(e.message); });
      });
    }

    function renderSenders() {
      senderBox.innerHTML = '';
      var heading = el('div', 'page-head');
      heading.innerHTML = '<div><h3>Sender</h3><p class="muted">Who invitations come ' +
        'from: a label, a verified from-address, and the GHL custom fields to stamp on ' +
        'the contacts it creates.</p></div>';
      var add = el('button', 'btn btn-ghost', '+ Add sender');
      add.onclick = function () { senderForm(null); };
      heading.appendChild(add);
      senderBox.appendChild(heading);

      if (!state.senders.length) {
        senderBox.appendChild(el('p', 'muted',
          'No sender yet - invitations need a from-address, so add one.'));
        return;
      }
      state.senders.forEach(function (sender) {
        var card = el('div', 'panel-card');
        card.innerHTML = '<strong>' + esc(sender.name || sender.from_email) + '</strong>' +
          (sender.is_default ? ' <span class="badge badge-admin">default</span>' : '') +
          '<div class="muted">' +
          esc(sender.from_name ? sender.from_name + ' <' + sender.from_email + '>'
                               : sender.from_email) + '</div>' +
          (sender.reply_to ? '<div class="muted">reply-to ' + esc(sender.reply_to) + '</div>' : '');
        var row = el('div', 'row-actions');
        var edit = el('button', 'btn btn-ghost btn-sm', 'Edit');
        edit.onclick = function () { senderForm(sender); };
        row.appendChild(edit);
        if (!sender.is_default) {
          var makeDefault = el('button', 'btn btn-ghost btn-sm', 'Make default');
          makeDefault.onclick = function () {
            var payload = {
              id: sender.id,
              name: sender.name,
              from_name: sender.from_name,
              from_email: sender.from_email,
              reply_to: sender.reply_to,
              signature: sender.signature,
              logo_url: sender.logo_url,
              custom_fields: sender.custom_fields,
              is_default: true
            };
            api('POST', '/api/platform/email/senders', payload).then(load)
              .catch(function (e) { toast(e.message, false); });
          };
          row.appendChild(makeDefault);
        }
        card.appendChild(row);
        senderBox.appendChild(card);
      });
    }

    function renderInvites(list) {
      invitesBox.innerHTML = '';
      var heading = el('div', 'page-head');
      heading.innerHTML = '<div><h3>Invitations</h3><p class="muted">Each link is ' +
        'emailed once and works once. Resending retires the previous link.</p></div>';
      invitesBox.appendChild(heading);
      if (!list.length) {
        invitesBox.appendChild(el('p', 'muted', 'No invitations yet.'));
        return;
      }
      var table = el('table', 'table');
      table.innerHTML = '<thead><tr><th>Email</th><th>Role</th><th>Status</th>' +
        '<th>Expires</th><th></th></tr></thead>';
      var tbody = el('tbody');
      list.forEach(function (invite) {
        var tr = el('tr');
        tr.innerHTML = '<td>' + esc(invite.email) +
          (invite.name ? '<div class="muted">' + esc(invite.name) + '</div>' : '') + '</td>' +
          '<td>' + personRoleBadge(invite.role) + '</td>' +
          '<td><span class="badge">' + esc(invite.status) + '</span></td>' +
          '<td class="muted">' + esc((invite.expires_at || '').slice(0, 10)) + '</td>';
        var td = el('td', 'row-actions');
        if (invite.status !== 'accepted') {
          var resend = el('button', 'btn btn-ghost btn-sm', 'Resend');
          resend.onclick = function () {
            resend.disabled = true;
            api('POST', '/api/invites/' + invite.id + '/resend', {}).then(function (res) {
              linkModal('New link', 'Emailed to ' + res.invite.email + '.', res.link, false);
              load();
            }).catch(function (e) {
              var body = e.data || {};
              if (body.link) {
                linkModal('Email not sent', e.message, body.link, true);
                load();
              } else {
                toast(e.message, false);
                resend.disabled = false;
              }
            });
          };
          td.appendChild(resend);
          if (invite.status === 'pending') {
            var revoke = el('button', 'btn btn-danger btn-sm', 'Revoke');
            revoke.onclick = function () {
              api('POST', '/api/invites/' + invite.id + '/revoke', {}).then(load)
                .catch(function (e) { toast(e.message, false); });
            };
            td.appendChild(revoke);
          }
        } else {
          td.appendChild(el('span', 'muted', 'accepted ' + (invite.accepted_at || '').slice(0, 10)));
        }
        tr.appendChild(td);
        tbody.appendChild(tr);
      });
      table.appendChild(tbody);
      invitesBox.appendChild(table);
    }

    function load() {
      api('GET', '/api/platform/email').then(function (d) {
        state.senders = d.senders || [];
        state.fields = d.custom_fields || [];
        renderConnection(d);
        renderSenders();
        templateBox.innerHTML = '';
        templateBox.appendChild(templateCard(d, load));
        renderInvites(d.invites || []);
      }).catch(function (e) { toast(e.message, false); });
    }

    load();
    return container;
  }

  // Shared source editor for the operator's Platform page and the client's Analytics
  // page. A client connects with Google OAuth; the service-account path is a fallback
  // for agency-managed sources, so nobody is asked for a server file path.
  function analyticsSourceForm(source, kinds, orgId, operator, onSaved, ga4Email,
                               oauthReady) {
    var isEdit = !!(source && source.id);
    var fields = [];
    var sourceMode = source && source.auth_mode ? source.auth_mode : '';
    var serviceAvailable = !!ga4Email;
    var oauthAvailable = !!oauthReady || sourceMode === 'oauth';
    var method = 'service';
    if (!operator) {
      if (sourceMode === 'oauth') method = 'oauth';
      else if (sourceMode === 'service_account' && source) method = 'service';
      else if (oauthAvailable) method = 'oauth';
      else if (!serviceAvailable) method = 'oauth';
    }
    if (operator) {
      fields.push({
        name: 'kind', label: 'Source', type: 'select',
        options: (kinds || []).map(function (k) { return k.kind; }),
        value: source ? source.kind : ((kinds && kinds[0]) ? kinds[0].kind : 'ga4')
      });
    } else if (oauthAvailable && (serviceAvailable || sourceMode === 'service_account')) {
      fields.push({
        name: 'auth_method', label: 'Connection method', type: 'select',
        options: [
          { value: 'oauth', label: 'Connect with Google (recommended)' },
          { value: 'service', label: 'Use agency service account' }
        ],
        value: method,
        help: 'Google sign-in grants read-only access to this client’s GA4 property.'
      });
    }
    fields.push({
      name: 'external_id',
      label: operator ? 'Account / property / location ID' : 'Google Analytics property ID',
      value: source ? source.external_id : '',
      placeholder: operator ? 'Location, property or ad account ID' : 'e.g. 123456789',
      help: operator
        ? 'GHL: location id. GA4: properties/123456789. Meta: act_1234567890.'
        : (oauthReady
            ? 'Find this in Google Analytics under Admin → Property settings, then connect with Google.'
            : (ga4Email
                ? 'OAuth is not configured. The agency can connect this property with its service account: ' + ga4Email
                : 'Ask an Ascend specialist to connect Google Analytics for you.'))
    });
    fields.push({
      name: 'label',
      label: operator ? 'Label (optional)' : 'Name this connection (optional)',
      value: source ? source.label : '',
      placeholder: 'e.g. Main website'
    });
    if (operator) {
      fields.push({
        name: 'credential_ref', label: 'Credential reference (advanced)',
        value: source ? source.credential_ref : '',
        help: 'Optional path to a mounted key file. Leave blank to use the platform key.'
      });
    }
    formModal(isEdit ? 'Edit analytics source' : 'Connect analytics', fields,
      function (data, fail, ok) {
        var kind = operator ? data.kind : (source ? source.kind : 'ga4');
        var external_id = String(data.external_id || '').trim();
        // The GA4 API addresses a property as "properties/<id>". A client enters the
        // numeric ID from GA4 Admin; the operator can type the full resource name.
        if (!operator && kind === 'ga4' && external_id &&
            external_id.indexOf('properties/') !== 0) {
          external_id = 'properties/' + external_id.replace(/^\/+/, '');
        }
        var selectedMethod = operator ? 'service' : (data.auth_method || method);

        if (!operator && kind === 'ga4' && selectedMethod === 'oauth') {
          var start = {
            external_id: external_id,
            label: data.label
          };
          if (source && source.id) start.source_id = source.id;
          api('POST', '/api/analytics/oauth/google/start', start).then(function (r) {
            ok();
            window.location.assign(r.auth_url);
          }).catch(function (e) { fail(e.message); });
          return;
        }

        var payload = {
          kind: kind,
          external_id: external_id,
          label: data.label
        };
        if (operator) {
          payload.credential_ref = data.credential_ref || '';
        } else if (source && source.auth_mode === 'oauth') {
          // Choosing the service-account route is an explicit switch away from OAuth.
          payload.credential_ref = '';
        }
        if (source && source.id) payload.id = source.id;
        if (operator && orgId) payload.org_id = Number(orgId);
        api('POST', '/api/data-sources', payload).then(function () {
          ok();
          toast('Analytics connection saved', true);
          if (onSaved) onSaved();
        }).catch(function (e) { fail(e.message); });
      }, operator ? 'Save' : (isEdit ? 'Reconnect' : 'Connect'));
  }

  // Start a Google consent for a client or the agency grant. Read scopes first; the
  // write upgrade is a separate, explicit action when the user asks for setup/automation.
  function startGoogleAnalytics(scope, write, bigquery, autoSetup) {
    var payload = { connection_scope: scope, write: !!write,
                    bigquery: !!bigquery, auto_setup: !!autoSetup };
    if (scope === 'client') {
      var workspace = isOwner(state.user) ? state.user.acting_org
        : (state.user.org && state.user.org.id);
      if (!workspace) { toast('Choose a client first', false); return; }
      payload.org_id = workspace;
    }
    api('POST', '/api/analytics/oauth/google/start', payload).then(function (r) {
      window.location.assign(r.auth_url);
    }).catch(function (e) { toast(e.message, false); });
  }

  // After Google is connected, let the user pick the GA4 property and an optional GTM
  // web container. The property list is only properties this grant can actually see.
  function chooseGoogleProperty(scope, onDone) {
    function properties() {
      return api('GET', '/api/analytics/google/properties?connection_scope=' + scope);
    }
    function containers() {
      return api('GET', '/api/analytics/google/containers?connection_scope=' + scope)
        .catch(function () { return { containers: [] }; });
    }
    Promise.all([properties(), containers()]).then(function (results) {
      var propertyRows = (results[0] || {}).properties || [];
      var containerRows = (results[1] || {}).containers || [];
      if (!propertyRows.length) {
        openGoogleAccountHelp(scope, onDone);
        return;
      }
      var fields = [{
        name: 'property', label: 'GA4 property', type: 'select',
        options: propertyRows.map(function (p) {
          return { value: p.property,
                   label: (p.display_name || p.property) +
                          (p.account_name ? ' — ' + p.account_name : '') };
        })
      }, {
        name: 'container', label: 'Tag Manager container (optional)', type: 'select',
        options: [{ value: '', label: 'No container yet' }].concat(
          containerRows.map(function (c) {
            return { value: c.container_id,
                     label: (c.name || 'Container') +
                            (c.public_id ? ' (' + c.public_id + ')' : '') };
          }))
      }, {
        name: 'label', label: 'Name this connection (optional)', value: ''
      }];
      formModal('Choose a GA4 property', fields, function (data, fail, ok) {
        var property = propertyRows.filter(function (p) {
          return p.property === data.property;
        })[0] || {};
        var container = containerRows.filter(function (c) {
          return c.container_id === data.container;
        })[0] || null;
        var payload = {
          connection_scope: scope,
          external_id: property.property,
          label: data.label,
          account_name: property.account_name || ''
        };
        if (container) {
          payload.container_id = container.container_id;
          payload.container_account_id = container.account_id;
          payload.container_public_id = container.public_id;
          payload.container_name = container.name;
          payload.container_domain = container.domain_name;
        }
        api('POST', '/api/analytics/google/connect', payload).then(function (result) {
          ok();
          toast('GA4 property connected', true);
          syncAnalyticsSource((result.source || {}).id, onDone);
        }).catch(function (e) { fail(e.message); });
      }, 'Connect property');
    }).catch(function (e) { toast(e.message, false); });
  }

  // Create a GA4 property and, optionally, a GTM container with GA4 config/event tags,
  // publish it, and install the snippet on the site's live pages. One explicit button:
  // the person clicking it is the approval for the whole setup.
  function createGoogleSetup(scope, onDone) {
    Promise.all([
      api('GET', '/api/analytics/google/accounts?connection_scope=' + scope),
      api('GET', '/api/analytics/google/gtm-accounts?connection_scope=' + scope)
        .catch(function () { return { accounts: [] }; }),
      api('GET', '/api/sites?summary=1').catch(function () { return { sites: [] }; })
    ]).then(function (results) {
      var accounts = (results[0] || {}).accounts || [];
      var gtmAccounts = (results[1] || {}).accounts || [];
      var sites = (results[2] || {}).sites || [];
      if (!accounts.length) {
        openGoogleAccountHelp(scope, onDone);
        return;
      }
      var firstSite = sites[0] || null;
      var timezone = 'Etc/UTC';
      try { timezone = Intl.DateTimeFormat().resolvedOptions().timeZone || timezone; }
      catch (e) { /* older browsers */ }
      var fields = [{
        name: 'account', label: 'Google Analytics account', type: 'select',
        options: accounts.map(function (a) {
          return { value: a.account, label: a.display_name || a.account_id };
        })
      }];
      if (sites.length) {
        fields.push({
          name: 'site', label: 'Website to tag', type: 'select',
          options: [{ value: '', label: 'No website yet' }].concat(
            sites.map(function (s) {
              return { value: String(s.id), label: s.domain };
            })),
          value: firstSite ? String(firstSite.id) : '',
          help: 'The snippet is installed now and on every future publish.'
        });
      }
      fields.push({
        name: 'property_name', label: 'New GA4 property name',
        value: firstSite ? firstSite.domain : ''
      });
      fields.push({ name: 'time_zone', label: 'Time zone', value: timezone });
      fields.push({ name: 'currency_code', label: 'Currency code', value: 'USD' });
      fields.push({
        name: 'key_events', label: 'Key events', value: 'form_submit',
        help: 'Comma separated. Each one becomes a GA4 key event and a GTM event tag; ' +
              'the tag fires when the page pushes that event to dataLayer.'
      });
      fields.push({
        name: 'audience_event', label: 'Create an audience for', value: 'form_submit',
        help: 'Optional. Leave blank to skip the audience.'
      });
      if (gtmAccounts.length) {
        fields.push({
          name: 'make_container', label: 'Tag Manager', type: 'select',
          options: [
            { value: 'yes', label: 'Create and publish a new container' },
            { value: 'no', label: 'Create the property only' }
          ], value: 'yes'
        });
        fields.push({
          name: 'gtm_account_id', label: 'Tag Manager account', type: 'select',
          options: gtmAccounts.map(function (a) {
            return { value: a.account_id, label: a.display_name || a.account_id };
          })
        });
        fields.push({
          name: 'container_name', label: 'Container name',
          value: firstSite ? firstSite.domain : 'Website'
        });
      }
      formModal('Set up Google Analytics', fields, function (data, fail, ok) {
        var site = sites.filter(function (s) {
          return String(s.id) === String(data.site);
        })[0] || null;
        var account = accounts.filter(function (a) {
          return a.account === data.account;
        })[0] || {};
        var makeContainer = data.make_container === 'yes' && !!gtmAccounts.length;
        var payload = {
          connection_scope: scope,
          site_id: site ? site.id : null,
          account: data.account,
          account_name: account.display_name || '',
          property_name: data.property_name,
          time_zone: data.time_zone,
          currency_code: data.currency_code,
          key_events: data.key_events,
          audience_event: data.audience_event,
          make_container: makeContainer,
          gtm_account_id: makeContainer ? data.gtm_account_id : '',
          container_name: makeContainer ? data.container_name : ''
        };
        api('POST', '/api/analytics/google/setup', payload).then(function (result) {
          ok();
          var tag = result.tag || {};
          if (result.errors && result.errors.length) {
            toast('Property created, but ' + result.errors[0], false);
          } else if (tag.dry_run) {
            toast('Property and container created. Tag installation is dry-run; ' +
                  'enable live actions to write the pages.', false);
          } else if (tag.updated) {
            toast('GA4 and Tag Manager are set up; the snippet is on ' + tag.updated +
                  ' page(s).', true);
          } else {
            toast('GA4 and Tag Manager are set up. The snippet will be added on the ' +
                  'next publish.', true);
          }
          syncAnalyticsSource((result.source || {}).id, onDone);
        }).catch(function (e) { fail(e.message); });
      }, 'Create & publish');
    }).catch(function (e) { toast(e.message, false); });
  }


  function analyticsSetupStatus(scope, discover) {
    return api('GET', '/api/analytics/setup/status?connection_scope=' +
      encodeURIComponent(scope) + (discover ? '&discover=1' : ''));
  }

  // After a property is connected or created, pull its first reports without making the
  // person hunt for Refresh. A brand-new GA4 property may not have report rows yet; that
  // is a normal wait, not a setup failure.
  function syncAnalyticsSource(sourceId, onDone) {
    if (!sourceId) {
      if (onDone) onDone();
      return;
    }
    toast('Setup complete. Syncing the first Analytics reports…', true);
    api('POST', '/api/data-sources/' + sourceId + '/sync', {})
      .then(function (result) {
        if (result.rows) toast('Analytics synced: ' + result.rows + ' rows', true);
      })
      .catch(function () {
        toast('Setup is complete. The first GA4 reports will appear as Google ' +
              'collects data.', true);
      })
      .then(function () { if (onDone) onDone(); });
  }

  function setupModalShell(title, wide) {
    var backdrop = el('div', 'modal-backdrop');
    var modal = el('div', 'modal' + (wide ? ' modal-wide' : ''));
    var close = el('button', 'btn btn-ghost btn-sm', '\u00d7');
    close.type = 'button';
    close.setAttribute('aria-label', 'Close');
    close.onclick = function () { backdrop.remove(); };
    modal.appendChild(close);
    modal.appendChild(el('h3', null, title));
    backdrop.appendChild(modal);
    document.body.appendChild(backdrop);
    return { backdrop: backdrop, modal: modal, close: close };
  }

  // The OAuth grant says the platform may call Google; this modal is where the person
  // accepts that setup is recurring and that Google's terms, privacy and costs stay theirs.
  function openGoogleSetupConsent(scope, onDone) {
    analyticsSetupStatus(scope).then(function (status) {
      var consent = status.consent || {};
      var shell = setupModalShell('Grant full setup automation', true);
      var intro = el('p', 'muted',
        'This lets AscendPlatform finish Analytics setup now and keep it working later. ' +
        'It does not replace Google\'s own terms.');
      shell.modal.appendChild(intro);
      var list = el('div', 'consent-terms');
      (consent.disclaimer || []).forEach(function (line) {
        list.appendChild(el('p', null, line));
      });
      shell.modal.appendChild(list);
      var label = el('label', 'consent-check');
      var check = el('input');
      check.type = 'checkbox';
      label.appendChild(check);
      label.appendChild(document.createTextNode(
        ' I have read and accept these terms for this workspace.'));
      shell.modal.appendChild(label);
      var error = el('div', 'form-error');
      shell.modal.appendChild(error);
      var actions = el('div', 'modal-actions');
      var cancel = el('button', 'btn btn-ghost', 'Cancel');
      cancel.type = 'button';
      cancel.onclick = function () { shell.backdrop.remove(); };
      var agree = el('button', 'btn btn-primary', 'I agree — grant access');
      agree.type = 'button';
      agree.onclick = function () {
        if (!check.checked) {
          error.textContent = 'Tick the box to confirm you have read the terms.';
          return;
        }
        agree.disabled = true;
        api('POST', '/api/analytics/setup/consent', {
          accepted: true, version: consent.version, connection_scope: scope
        }).then(function (result) {
          shell.backdrop.remove();
          toast('Full setup automation granted', true);
          if (!result.write_ready) {
            toast('Now let Google grant setup access.', true);
            startGoogleAnalytics(scope, true, true, true);
          } else if (onDone) {
            onDone();
          }
        }).catch(function (e) {
          agree.disabled = false;
          error.textContent = e.message;
        });
      };
      actions.appendChild(cancel);
      actions.appendChild(agree);
      shell.modal.appendChild(actions);
    }).catch(function (e) { toast(e.message, false); });
  }

  function revokeGoogleSetup(scope, onDone) {
    if (!confirm('Stop future Analytics setup automation? Resources already created ' +
                 'and data already collected stay in place.')) return;
    api('POST', '/api/analytics/setup/revoke', { connection_scope: scope })
      .then(function () {
        toast('Future setup automation is off', true);
        if (onDone) onDone();
      }).catch(function (e) { toast(e.message, false); });
  }

  // No Analytics account is a normal first-run state, not an error. Google requires the
  // person to accept its terms, so the API creates a ticket and this modal sends them to
  // Google's form; "I created it" is the fallback if Google changes that browser route.
  function openGoogleAccountHelp(scope, onDone, autoSetup) {
    var shell = setupModalShell('Create a Google Analytics account', true);
    var body = el('div');
    body.innerHTML = '<p>A GA4 property has to belong to an Analytics account. None is ' +
      'visible to this Google connection yet.</p>' +
      '<p class="muted">Create one with Google below. Google will show its own terms; ' +
      'accepting them is yours. Then come back here and run setup again.</p>';
    shell.modal.appendChild(body);
    var nameWrap = el('label', 'field');
    nameWrap.appendChild(el('span', null, 'Account name (shown in Google Analytics)'));
    var name = el('input');
    name.type = 'text';
    name.value = 'AscendPlatform Analytics';
    nameWrap.appendChild(name);
    shell.modal.appendChild(nameWrap);
    var error = el('div', 'form-error');
    shell.modal.appendChild(error);
    var actions = el('div', 'modal-actions');
    var refresh = el('button', 'btn btn-ghost', 'I created it — refresh');
    refresh.type = 'button';
    refresh.onclick = function () {
      shell.backdrop.remove();
      if (onDone) onDone();
    };
    var open = el('button', 'btn btn-ghost', 'Open Google Analytics');
    open.type = 'button';
    open.onclick = function () {
      window.open('https://analytics.google.com/analytics/web/', '_blank', 'noopener');
    };
    var create = el('button', 'btn btn-primary', 'Create account with Google');
    create.type = 'button';
    create.onclick = function () {
      create.disabled = true;
      error.textContent = '';
      api('POST', '/api/analytics/google/account-ticket', {
        connection_scope: scope, display_name: name.value,
        auto_setup: !!autoSetup
      }).then(function (result) {
        // The ticket page is the only place Google accepts its Analytics terms.
        window.location.assign(result.tos_url || result.fallback_url);
      }).catch(function (e) {
        create.disabled = false;
        error.textContent = e.message;
        if (e.status === 403) {
          var consent = el('button', 'btn btn-ghost btn-sm', 'Grant setup consent');
          consent.type = 'button';
          consent.onclick = function () {
            shell.backdrop.remove();
            openGoogleSetupConsent(scope, onDone);
          };
          error.appendChild(document.createTextNode(' '));
          error.appendChild(consent);
        }
      });
    };
    var reconnect = el('button', 'btn btn-ghost', 'Reconnect Google');
    reconnect.type = 'button';
    reconnect.onclick = function () {
      shell.backdrop.remove();
      startGoogleAnalytics(scope, true, true, true);
    };
    actions.appendChild(refresh);
    actions.appendChild(open);
    actions.appendChild(reconnect);
    actions.appendChild(create);
    shell.modal.appendChild(actions);
    shell.modal.appendChild(el('p', 'fine-print',
      'If Google shows an error or the account form does not open, use Open Google ' +
      'Analytics, create the account there, then click I created it — refresh.'));
  }

  // Google exposes no API that creates a Tag Manager account. Be explicit rather than
  // promising automation Google does not allow.
  function openGoogleTagManagerHelp(onDone) {
    var shell = setupModalShell('Create a Tag Manager account', false);
    shell.modal.appendChild(el('p', null,
      'GA4 is ready. Google does not let apps create Tag Manager accounts, so create ' +
      'one in Tag Manager, then run Set up everything again to create and publish the ' +
      'container.'));
    shell.modal.appendChild(el('p', 'muted',
      'The GA4 property and any BigQuery link are already saved; setup will reuse them.'));
    var actions = el('div', 'modal-actions');
    var open = el('button', 'btn btn-primary', 'Open Tag Manager');
    open.type = 'button';
    open.onclick = function () {
      window.open('https://tagmanager.google.com/', '_blank', 'noopener');
    };
    var done = el('button', 'btn btn-ghost', 'I created it — refresh');
    done.type = 'button';
    done.onclick = function () {
      shell.backdrop.remove();
      if (onDone) onDone();
    };
    actions.appendChild(done);
    actions.appendChild(open);
    shell.modal.appendChild(actions);
  }

  // A dead Google grant looks connected here, so no Connect button shows. Offer the way
  // out where the failure appears instead of leaving a toast nobody can act on.
  function googleNeedsReconnect(e) {
    return /Reconnect (Google|the account)/.test((e && e.message) || '');
  }

  function offerGoogleReconnect(scope, e) {
    toast(e.message, false);
    if (confirm('Google no longer accepts the saved connection. Sign in with Google ' +
                'again now? Your properties and settings here are kept.')) {
      startGoogleAnalytics(scope, true, true, true);
    }
  }

  function startGoogleSetup(scope, onDone) {
    analyticsSetupStatus(scope).then(function (status) {
      var consent = status.consent || {};
      if (!consent.accepted) {
        openGoogleSetupConsent(scope, function () { startGoogleSetup(scope, onDone); });
        return;
      }
      if (!status.write_ready) {
        toast('Let Google grant setup access first.', true);
        startGoogleAnalytics(scope, true, true, true);
        return;
      }
      if (!status.live_actions) {
        toast('Live actions are off. An operator must enable ALLOW_LIVE_ACTIONS.',
              false);
        return;
      }
      Promise.all([
        api('GET', '/api/analytics/google/accounts?connection_scope=' + scope),
        api('GET', '/api/analytics/google/gtm-accounts?connection_scope=' + scope)
          .catch(function () { return { accounts: [] }; }),
        api('GET', '/api/sites?summary=1').catch(function () { return { sites: [] }; })
      ]).then(function (results) {
        var accounts = (results[0] || {}).accounts || [];
        var gtmAccounts = (results[1] || {}).accounts || [];
        var sites = (results[2] || {}).sites || [];
        if (!accounts.length) {
          openGoogleAccountHelp(scope, onDone, true);
          return;
        }
        var site = sites[0] || null;
        var timezone = 'Etc/UTC';
        try { timezone = Intl.DateTimeFormat().resolvedOptions().timeZone || timezone; }
        catch (e) { /* older browsers */ }
        var makeContainer = gtmAccounts.length > 0;
        var account = accounts[0];
        var gtm = gtmAccounts[0] || {};
        var payload = {
          connection_scope: scope,
          site_id: site ? site.id : null,
          account: account.account,
          account_name: account.display_name || '',
          property_name: site ? site.domain : 'Website',
          time_zone: timezone,
          currency_code: 'USD',
          key_events: 'form_submit',
          audience_event: 'form_submit',
          make_container: makeContainer,
          gtm_account_id: makeContainer ? gtm.account_id : '',
          container_name: site ? site.domain : 'Website'
        };
        api('POST', '/api/analytics/setup/bootstrap', payload).then(function (result) {
          var needs = result.needs || [];
          if (needs.indexOf('ga4_account') >= 0) {
            openGoogleAccountHelp(scope, onDone, true);
            return;
          }
          if (needs.indexOf('gtm_account') >= 0) {
            openGoogleTagManagerHelp(onDone);
            return;
          }
          if (result.errors && result.errors.length) {
            toast('Setup finished with a note: ' + result.errors[0], false);
          } else if ((result.tag || {}).updated) {
            toast('Google Analytics and Tag Manager are ready; the snippet is on ' +
                  result.tag.updated + ' page(s).', true);
          } else {
            toast(result.mode === 'existing'
              ? 'Google Analytics setup is already complete.'
              : 'Google Analytics and Tag Manager are ready.', true);
          }
          syncAnalyticsSource((result.source || {}).id, onDone);
        }).catch(function (e) {
          if (e.data && (e.data.needs || []).indexOf('ga4_account') >= 0) {
            openGoogleAccountHelp(scope, onDone, true);
            return;
          }
          if (googleNeedsReconnect(e)) { offerGoogleReconnect(scope, e); return; }
          toast(e.message, false);
        });
      }).catch(function (e) {
        if (googleNeedsReconnect(e)) { offerGoogleReconnect(scope, e); return; }
        toast(e.message, false);
      });
    }).catch(function (e) { toast(e.message, false); });
  }

  // Re-run tag installation for a client that has a container or a GA4 property.
  function installGoogleTag(onDone) {
    api('GET', '/api/sites?summary=1').then(function (d) {
      var sites = d.sites || [];
      if (!sites.length) {
        toast('Add a domain in the Website tab first - the snippet needs a site.', false);
        return;
      }
      formModal('Install Google tag', [{
        name: 'site', label: 'Website', type: 'select',
        options: sites.map(function (s) {
          return { value: String(s.id), label: s.domain };
        }),
        help: 'Rewrites the live pages in place. Publishing later also adds the tag. ' +
              'Uses the Tag Manager container, or the plain Google tag when there is none.'
      }], function (data, fail, ok) {
        var site = sites.filter(function (s) {
          return String(s.id) === String(data.site);
        })[0] || sites[0];
        api('POST', '/api/analytics/google/tag/install', { site_id: site.id })
          .then(function (result) {
            ok();
            if (result.dry_run) {
              toast('Dry-run: no pages changed. Enable live actions first.', false);
            } else if (result.errors && result.errors.length) {
              toast('Installed with issues: ' + result.errors[0], false);
            } else if (result.updated) {
              toast('Tag installed on ' + result.updated + ' page(s).', true);
            } else {
              toast('No published pages needed changing; the snippet will be added on ' +
                    'the next publish.', true);
            }
            if (onDone) onDone();
          }).catch(function (e) { fail(e.message); });
      }, 'Install snippet');
    }).catch(function (e) { toast(e.message, false); });
  }

  // ---------- Platform: data sources ----------
  // A page of its own rather than a card inside viewClient: sources are per-org data
  // with their own sync state, and this keeps the client detail view untouched.
  function viewDataSources() {
    var container = el('div', 'container');
    var head = el('div', 'page-head');
    head.innerHTML = '<div><h2>Data sources</h2><p>Where each client&apos;s numbers ' +
      'come from. Site logs are ours; GA4 and Meta belong to the client.</p></div>';
    container.appendChild(head);

    var picker = el('div', 'form-card');
    var body = el('div', 'mt');
    container.appendChild(picker);
    container.appendChild(body);

    var state = { orgs: [], org: '' };

    function loadOrgs() {
      return api('GET', '/api/orgs').then(function (d) {
        state.orgs = d.orgs || [];
        picker.innerHTML = '';
        picker.appendChild(el('h3', null, 'Client'));
        var select = el('select');
        select.innerHTML = state.orgs.map(function (org) {
          return '<option value="' + org.id + '">' + esc(org.name) + '</option>';
        }).join('');
        if (state.org) select.value = String(state.org);
        select.onchange = function () { state.org = select.value; loadSources(); };
        picker.appendChild(select);
        if (!state.org && state.orgs.length) state.org = String(state.orgs[0].id);
        var row = el('div', 'row-actions');
        var sync = el('button', 'btn btn-ghost', 'Sync site logs now');
        sync.onclick = function () {
          sync.disabled = true;
          api('POST', '/api/data-sources/sync', {}).then(function (r) {
            toast(r.ok ? 'Synced ' + r.rows + ' rows across ' + r.orgs + ' client(s)'
                       : r.error, r.ok);
            loadSources();
          }).catch(function (e) { toast(e.message, false); })
            .finally(function () { sync.disabled = false; });
        };
        row.appendChild(sync);
        picker.appendChild(row);
        loadSources();
      });
    }

    function loadSources() {
      api('GET', '/api/data-sources?org_id=' + encodeURIComponent(state.org))
        .then(function (d) {
          body.innerHTML = '';
          var sources = d.sources || [];
          var propertyRows = d.properties || [];
          var add = el('button', 'btn btn-primary', '+ Add source');
          add.onclick = function () {
            analyticsSourceForm(null, d.kinds, state.org, true, loadSources);
          };
          var addAgency = null;
          if (isOwner(state.user) && d.oauth_ready && !d.agency_oauth_connected) {
            addAgency = el('button', 'btn btn-ghost', 'Connect agency Google');
            addAgency.onclick = function () { startGoogleAnalytics('agency'); };
          }
          if (!sources.length) {
            var empty = el('div', 'empty-state');
            empty.innerHTML = '<div class="big">' + icon('trend') + '</div>' +
              '<strong>No analytics sources yet.</strong>' +
              '<p>Connect the client\'s GHL sub-account, their GA4 property, or read our ' +
              'own site logs.</p>';
            empty.appendChild(add);
            if (addAgency) empty.appendChild(addAgency);
            body.appendChild(empty);
            return;
          }
          body.appendChild(add);
          if (addAgency) body.appendChild(addAgency);
          var table = el('table', 'table');
          table.innerHTML = '<thead><tr><th>Kind</th><th>Account</th><th>Status</th>' +
            '<th>Last sync</th><th></th></tr></thead>';
          var tbody = el('tbody');
          sources.forEach(function (source) {
            var tr = el('tr');
            var property = propertyRows.filter(function (row) {
              return String(row.source_id) === String(source.id);
            })[0];
            var problem = source.last_error
              ? '<div class="form-error">' + esc(source.last_error.slice(0, 90)) + '</div>'
              : '';
            tr.innerHTML = '<td><span class="badge">' + esc(source.kind) + '</span>' +
              '<div class="muted">' + esc(source.label) + '</div></td>' +
              '<td class="muted">' +
              esc((property && (property.display_name || source.external_id)) ||
                  source.external_id || '—') + problem + '</td>' +
              '<td>' + (source.enabled ? 'enabled' : 'disabled') + '</td>' +
              '<td class="muted">' + esc((source.last_sync_at || 'never').slice(0, 16)) + '</td>';
            var td = el('td', 'row-actions');
            var edit = el('button', 'btn btn-ghost btn-sm', 'Edit');
            edit.onclick = function () {
              analyticsSourceForm(source, d.kinds, state.org, true, loadSources);
            };
            td.appendChild(edit);
            var del = el('button', 'btn btn-danger btn-sm', 'Remove');
            del.onclick = function () {
              api('DELETE', '/api/data-sources/' + source.id).then(loadSources)
                .catch(function (e) { toast(e.message, false); });
            };
            td.appendChild(del);
            tr.appendChild(td);
            tbody.appendChild(tr);
          });
          table.appendChild(tbody);
          body.appendChild(table);
        }).catch(function (e) { toast(e.message, false); });
    }

    // The shared editor lives above; this page is the operator's cross-client view.
    // Start on the client picked in the sidebar switcher, so this page and the rest of
    // the console agree. The picker stays: syncing and configuring sources is per client
    // and the operator may well want to look at a different one without leaving.
    api('GET', '/api/session/org').then(function (s) {
      if (s && s.acting_org) state.org = String(s.acting_org);
    }).catch(function () { /* fall back to the first client */ })
      .finally(loadOrgs);
    return container;
  }

  // ---------- Analytics: the brief, for humans ----------
  function viewAnalytics(notice) {
    var container = el('div', 'container');
    var owner = isOwner(state.user);
    var canManage = owner || canAdmin(state.user);
    var days = 7;
    var sources = [];
    var sourceKinds = [];
    var ga4Email = '';
    var oauthReady = false;
    var clientOauth = false;
    var agencyOauth = false;
    var clientWriteReady = false;
    var agencyWriteReady = false;
    var clientBigqueryReady = false;
    var agencyBigqueryReady = false;
    var liveReady = true;
    var properties = [];
    var containers = [];
    var reportData = { reports: {} };
    var actionLog = [];
    var insightsData = { insights: [] };
    var alerts = [];
    var alertRules = [];
    var setupStatus = {};
    var autoSetupPending = false;

    function maybeRunAutoSetup(scope) {
      if (!autoSetupPending || !canManage || !setupStatus.connected) return;
      autoSetupPending = false;
      startGoogleSetup(scope, load);
    }
    var head = el('div', 'page-head');
    head.innerHTML = '<div><h2>' + (owner ? 'Analytics' : 'Website visitors') +
      '</h2><p class="muted">' +
      (owner ? 'Traffic for this client, compared with the previous 7 days.'
             : 'How your website is doing, compared with the previous 7 days.') +
      '</p></div>';
    var refresh = el('button', 'btn btn-ghost', 'Refresh');
    refresh.onclick = function () { load(); };
    head.appendChild(refresh);
    container.appendChild(head);

    // The tenant comes from the session, like every other page: the sidebar switcher is
    // the one control, so this page can never disagree with it.
    var body = el('div');
    container.appendChild(body);

    var SOURCE_LABELS = {
      caddy: 'Website logs', ga4: 'Google Analytics 4',
      ghl: 'GoHighLevel', meta: 'Meta ads'
    };

    function sourceLabel(kind) {
      return SOURCE_LABELS[kind] || String(kind || 'Analytics source');
    }

    function shortNumber(n) {
      n = Number(n || 0);
      return n >= 10000 ? (n / 1000).toFixed(1) + 'k' : String(n);
    }

    function card(label, value, delta) {
      var box = el('div', 'panel-card kpi');
      var d = Number(delta || 0);
      var cls = d === 0 ? 'pill flat' : (d > 0 ? 'pill up' : 'pill down');
      box.innerHTML =
        '<div class="kpi-label">' + esc(label) + '</div>' +
        '<div class="kpi-value">' + esc(shortNumber(value)) + '</div>' +
        '<div class="' + cls + '">' + (d > 0 ? '▲ ' : (d < 0 ? '▼ ' : '')) +
          Math.abs(d) + '%</div>';
      return box;
    }

    function emptyPanel(title, text, action) {
      var panel = el('div', 'panel-card empty-state');
      panel.innerHTML = '<div class="big">' + icon('trend') + '</div>' +
        '<strong>' + esc(title) + '</strong><p>' + esc(text) + '</p>';
      var actions = el('div', 'empty-actions');
      if (action) actions.appendChild(action);
      panel.appendChild(actions);
      return panel;
    }

    function connectButton(label) {
      var button = el('button', 'btn btn-primary btn-sm',
        label || (oauthReady ? 'Connect Google Analytics' : 'Connect analytics'));
      button.onclick = function () {
        if (!oauthReady) {
          // Without the one-click Google sign-in the form asks for a property ID,
          // which is a specialist's job. A client hands it over instead.
          if (!owner) {
            askAgency('website', 'Ask an Ascend specialist to connect Google Analytics',
              'Please connect Google Analytics to my workspace.');
            return;
          }
          analyticsSourceForm(null, sourceKinds, null, owner, load, ga4Email, oauthReady);
          return;
        }
        if (clientOauth || agencyOauth) {
          chooseGoogleProperty(clientOauth ? 'client' : 'agency', load);
        } else {
          startGoogleAnalytics('client');
        }
      };
      return button;
    }

    function syncSource(source, button) {
      if (!source || !source.id) return;
      button.disabled = true;
      api('POST', '/api/data-sources/' + source.id + '/sync', {})
        .then(function (result) {
          toast(result.rows ? 'Refreshed ' + result.rows + ' rows' : 'Analytics refreshed', true);
          load();
        })
        .catch(function (e) { toast(e.message, false); })
        .finally(function () { button.disabled = false; });
    }

    function linkBigQuery(source, meta, scope, onDone) {
      if (!scope) {
        toast('Connect Google before linking BigQuery', false);
        return;
      }
      var ready = scope === 'client' ? clientBigqueryReady : agencyBigqueryReady;
      if (!ready) {
        if (!confirm('Google will ask for BigQuery read access and Analytics edit. ' +
                     'Continue?')) return;
        startGoogleAnalytics(scope, true, true);
        return;
      }
      var propertyId = String(meta.property_id || '').split('/').pop();
      formModal('Link GA4 to BigQuery', [{
        name: 'project', label: 'Google Cloud project ID',
        placeholder: 'my-project-123',
        help: 'The project that will own analytics_' + propertyId + '.'
      }, {
        name: 'location', label: 'BigQuery dataset location', type: 'select',
        options: ['US', 'EU', 'europe-west1', 'us-central1', 'asia-northeast1'],
        value: 'US',
        help: 'Must match the dataset GA4 creates; changing it later needs a new link.'
      }, {
        name: 'daily_export', label: 'Daily export', type: 'select',
        options: [{ value: 'yes', label: 'Yes - daily tables' },
                  { value: 'no', label: 'No' }], value: 'yes'
      }, {
        name: 'streaming_export', label: 'Streaming export', type: 'select',
        options: [{ value: 'no', label: 'No - lower cost' },
                  { value: 'yes', label: 'Yes - near real time' }], value: 'no',
        help: 'Streaming BigQuery export has extra Google Cloud cost.'
      }], function (data, fail, ok) {
        api('POST', '/api/analytics/google/bigquery-link', {
          connection_scope: scope,
          source_id: source.id,
          project: data.project,
          location: data.location,
          daily_export: data.daily_export === 'yes',
          streaming_export: data.streaming_export === 'yes'
        }).then(function (result) {
          ok();
          toast('BigQuery link created. GA4 may take up to 24 hours to export the first ' +
                'daily table.', true);
          if (onDone) onDone();
        }).catch(function (e) { fail(e.message); });
      }, 'Create link');
    }

    function syncBigQuery(source, button) {
      button.disabled = true;
      api('POST', '/api/analytics/bigquery/sync',
          { source_id: source.id, days: days })
        .then(function (result) {
          if (result.errors && result.errors.length) {
            toast('BigQuery partly refreshed: ' + result.errors[0], false);
          } else {
            toast(result.rows ? 'Refreshed ' + result.rows + ' BigQuery facts'
                              : 'BigQuery refreshed', true);
          }
          load();
        })
        .catch(function (e) { toast(e.message, false); })
        .finally(function () { button.disabled = false; });
    }

    function sourceCard(hasTraffic) {
      // With no traffic and no source, the empty state already owns the primary action;
      // a second "connect" card below it would compete with it.
      if (!sources.length && !hasTraffic) return null;
      if (!canManage && !sources.length) return null;
      var panel = el('div', 'panel-card');
      var headRow = el('div', 'panel-head');
      headRow.appendChild(el('h3', 'card-title', 'Traffic sources'));
      if (canManage) {
        var add = el('button', 'btn btn-ghost btn-sm', '+ Connect source');
        add.onclick = function () {
          analyticsSourceForm(null, sourceKinds, null, owner, load, ga4Email, oauthReady);
        };
        headRow.appendChild(add);
      }
      panel.appendChild(headRow);
      if (!sources.length) {
        panel.appendChild(el('p', 'muted', canManage
          ? 'Connect a source to start measuring traffic for this workspace.'
          : 'Your workspace admin can connect an analytics source.'));
        return panel;
      }
      // Google answers with a JSON body; show its sentence, not the braces.
      function sourceErrorText(raw) {
        var text = String(raw || '');
        var found = /"message"\s*:\s*"([^"]+)"/.exec(text);
        if (found) {
          text = text.split(/[:(]/)[0].trim() + ': ' + found[1];
          if (/sufficient permissions|permission/i.test(found[1])) {
            text += ' Press Reconnect Google and use the account that owns this ' +
                    'property, or Remove this source.';
          }
        }
        return text.slice(0, 260);
      }
      sources.forEach(function (source) {
        var row = el('div', 'source-row');
        var copy = el('div');
        var meta = properties.filter(function (p) {
          return String(p.source_id) === String(source.id);
        })[0];
        var container = meta ? containers.filter(function (c) {
          return String(c.id) === String(meta.tag_container_id);
        })[0] : null;
        var googleScope = clientOauth ? 'client' : (owner && agencyOauth ? 'agency' : '');
        var bigqueryReady = googleScope === 'client'
          ? clientBigqueryReady : agencyBigqueryReady;
        var writeReady = googleScope === 'client'
          ? clientWriteReady : agencyWriteReady;
        copy.innerHTML = '<strong>' + esc(source.label || sourceLabel(source.kind)) + '</strong>' +
          '<div class="muted">' + esc(sourceLabel(source.kind)) +
          (source.kind === 'ga4' && source.auth_mode === 'oauth' ? ' · Google sign-in' : '') +
          // The property number and its Analytics account tell apart sources that
          // share a website name.
          (source.kind === 'ga4' && meta
            ? ' · property ' + esc(meta.property_id || meta.display_name) +
              (meta.account_name ? ' in ' + esc(meta.account_name) : '')
            : (source.external_id ? ' · ' + esc(source.external_id) : '')) +
          (source.kind === 'ga4'
            ? (container ? ' · Tag Manager ' + esc(container.public_id || container.name)
                         : (meta && meta.measurement_id
                             ? ' · Google tag ' + esc(meta.measurement_id)
                             : ' · website not tagged yet'))
            : '') +
          (source.kind === 'ga4' && meta && meta.bigquery_project
            ? ' · BQ ' + esc(meta.bigquery_dataset || '') +
              (meta.bigquery_link_status
                ? ' · ' + esc(String(meta.bigquery_link_status).slice(0, 40))
                : '')
            : (source.kind === 'ga4' ? ' · no BigQuery export' : '')) +
          (source.last_sync_at ? ' · Updated ' + esc(String(source.last_sync_at).slice(0, 16))
                               : ' · Not synced yet') + '</div>' +
          (source.last_error
            ? '<div class="form-error">' +
              esc(owner ? sourceErrorText(source.last_error)
                        : (source.auth_mode === 'oauth'
                            ? 'This Google connection needs attention. Click Edit to reconnect.'
                            : 'This connection needs attention. Try Refresh or ask your admin.')) +
              '</div>'
            : '');
        row.appendChild(copy);
        var actions = el('div', 'row-actions');
        // Client admins manage the GA4 connection in this workspace; an older
        // platform-managed source (GHL/Meta/Caddy) stays visible but read-only.
        if (canManage && (owner || source.kind === 'ga4')) {
          if (source.kind === 'ga4') {
            var sync = el('button', 'btn btn-ghost btn-sm', 'Refresh');
            sync.onclick = function () { syncSource(source, sync); };
            actions.appendChild(sync);
            if (source.auth_mode === 'oauth' && (clientOauth || agencyOauth)) {
              var change = el('button', 'btn btn-ghost btn-sm', 'Change property');
              change.onclick = function () {
                chooseGoogleProperty(clientOauth ? 'client' : 'agency', load);
              };
              actions.appendChild(change);
            }
            if (meta && googleScope) {
              if (!bigqueryReady) {
                var enableBq = el('button', 'btn btn-ghost btn-sm', 'Enable BigQuery');
                enableBq.onclick = function () {
                  if (!confirm('Google will ask for BigQuery read access and Analytics ' +
                               'edit. Continue?')) return;
                  startGoogleAnalytics(googleScope, true, true);
                };
                actions.appendChild(enableBq);
              } else if (!meta.bigquery_project) {
                if (writeReady) {
                  var linkBq = el('button', 'btn btn-ghost btn-sm', 'Link BigQuery');
                  linkBq.disabled = !liveReady;
                  linkBq.title = liveReady ? '' : 'Live actions are off';
                  linkBq.onclick = function () {
                    linkBigQuery(source, meta, googleScope, load);
                  };
                  actions.appendChild(linkBq);
                } else {
                  var enableForLink = el('button', 'btn btn-ghost btn-sm',
                    'Enable setup for BigQuery');
                  enableForLink.onclick = function () {
                    startGoogleAnalytics(googleScope, true, true);
                  };
                  actions.appendChild(enableForLink);
                }
              } else {
                var syncBq = el('button', 'btn btn-ghost btn-sm', 'Sync BigQuery');
                syncBq.onclick = function () { syncBigQuery(source, syncBq); };
                actions.appendChild(syncBq);
              }
            }
          }
          var edit = el('button', 'btn btn-ghost btn-sm', 'Edit');
          edit.onclick = function () {
            analyticsSourceForm(source, sourceKinds, null, owner, load, ga4Email, oauthReady);
          };
          actions.appendChild(edit);
          var remove = el('button', 'btn btn-danger btn-sm', 'Remove');
          remove.onclick = function () {
            if (!confirm('Remove this analytics connection?')) return;
            api('DELETE', '/api/data-sources/' + source.id)
              .then(load).catch(function (e) { toast(e.message, false); });
          };
          actions.appendChild(remove);
        } else if (canManage) {
          actions.appendChild(el('span', 'muted', 'Managed by Ascend'));
        }
        row.appendChild(actions);
        panel.appendChild(row);
      });
      return panel;
    }

    function googleConnectionCard() {
      if (!canManage) return null;
      var card = el('div', 'panel-card');
      card.appendChild(el('h3', 'card-title', 'Google connection'));
      var status = el('p', 'fine-print');
      if (!oauthReady) {
        // The fix (OAuth client credentials) is a platform setting only the agency can
        // reach, so a client is told who acts, not which keys are missing.
        if (!owner) return null;
        status.textContent = 'Google sign-in is not configured. Add the OAuth client ID ' +
          'and secret in Settings, then connect this client.';
        card.appendChild(status);
        return card;
      }
      var activeScope = clientOauth ? 'client' : ((owner && agencyOauth) ? 'agency' : '');
      var activeWrite = activeScope === 'client' ? clientWriteReady : agencyWriteReady;
      var activeBigquery = activeScope === 'client'
        ? clientBigqueryReady : agencyBigqueryReady;
      var consent = setupStatus.consent || {};
      var setupProperties = setupStatus.properties || properties;
      var setupContainers = setupStatus.containers || containers;
      var gaAccounts = setupStatus.ga_accounts;
      var gtmAccounts = setupStatus.gtm_accounts;
      var bigQueryLinked = setupProperties.some(function (p) {
        return !!(p && p.bigquery_project);
      });
      var parts = [];
      parts.push(clientOauth ? 'This client has its own Google connection.'
                             : 'This client has no Google connection of its own.');
      if (activeScope && setupStatus.account_email) {
        parts.push('Signed in to Google as ' + setupStatus.account_email + '.');
      }
      if (owner) {
        parts.push(agencyOauth ? 'The agency Google connection is available.'
                               : 'The agency Google connection is not connected yet.');
      }
      parts.push(activeScope
        ? (activeWrite ? 'Setup and automation access are granted.'
                       : 'Read-only access is granted.')
        : 'Connect Google to choose a property.');
      if (activeScope && activeWrite) {
        parts.push(consent.accepted
          ? 'Full setup automation is on for this workspace.'
          : 'Full setup automation has not been granted yet.');
        if (consent.accepted) {
          parts.push(setupProperties.length + ' GA4 propert' +
            (setupProperties.length === 1 ? 'y' : 'ies') + ', ' +
            setupContainers.length + ' Tag Manager container' +
            (setupContainers.length === 1 ? '' : 's') + '.');
        }
      }
      if (activeScope) {
        if (gaAccounts === null || gaAccounts === undefined) {
          parts.push('Checking which Analytics accounts Google can see…');
        } else if (!gaAccounts.length) {
          parts.push('No Analytics account is visible to this Google connection.');
        } else {
          // Names, not a count: they are how someone spots the wrong Google sign-in.
          parts.push('Analytics account' + (gaAccounts.length === 1 ? '' : 's') +
                     ' this sign-in can use: ' +
                     gaAccounts.slice(0, 6).map(function (a) {
                       return a.display_name || a.account;
                     }).join(', ') +
                     (gaAccounts.length > 6 ? ' and ' + (gaAccounts.length - 6) + ' more' : '') +
                     '.');
        }
        if (gtmAccounts === null || gtmAccounts === undefined) {
          parts.push('Checking Tag Manager accounts…');
        } else if (!gtmAccounts.length) {
          parts.push('No Tag Manager account is visible; Google requires you to ' +
                     'create one there.');
        } else {
          parts.push(gtmAccounts.length + ' Tag Manager account' +
                     (gtmAccounts.length === 1 ? '' : 's') + ' available.');
        }
        parts.push(activeBigquery
          ? 'BigQuery read access is granted.'
          : 'BigQuery read access is not granted.');
        parts.push(bigQueryLinked
          ? 'A BigQuery export is linked to the stored property.'
          : 'BigQuery stays off until you link a Google Cloud project; creating that ' +
            'project is yours to do.');
      }
      if (setupStatus.discovery_error) {
        parts.push('Google account check: ' + setupStatus.discovery_error);
      }
      if (activeScope && activeWrite && !liveReady) {
        parts.push('Live actions are off; an operator must enable ' +
                   'ALLOW_LIVE_ACTIONS before setup can write.');
      }
      // One fact per line: the same facts as a single paragraph read as a grey block.
      var facts = el('ul', 'status-list');
      parts.forEach(function (part) { facts.appendChild(el('li', null, part)); });
      card.appendChild(facts);
      var actions = el('div', 'card-actions');
      if (!clientOauth) {
        var autoClient = el('button', 'btn btn-primary btn-sm',
          'Connect Google & set up');
        autoClient.onclick = function () { startGoogleSetup('client', load); };
        actions.appendChild(autoClient);
        var clientButton = el('button', 'btn btn-ghost btn-sm',
          "Connect read-only");
        clientButton.onclick = function () { startGoogleAnalytics('client'); };
        actions.appendChild(clientButton);
      }
      if (owner && !agencyOauth) {
        var agencyButton = el('button', 'btn btn-ghost btn-sm',
          'Connect agency Google');
        agencyButton.onclick = function () { startGoogleAnalytics('agency'); };
        actions.appendChild(agencyButton);
      }
      if (clientOauth) {
        var chooseClient = el('button', 'btn btn-primary btn-sm',
          'Choose GA4 property');
        chooseClient.onclick = function () { chooseGoogleProperty('client', load); };
        actions.appendChild(chooseClient);
      }
      if (owner && agencyOauth) {
        var chooseAgency = el('button', 'btn btn-ghost btn-sm',
          'Use agency GA4 property');
        chooseAgency.onclick = function () { chooseGoogleProperty('agency', load); };
        actions.appendChild(chooseAgency);
      }
      if (activeScope && gaAccounts && !gaAccounts.length) {
        var newAccount = el('button', 'btn btn-ghost btn-sm',
          'Create Analytics account');
        newAccount.onclick = function () { openGoogleAccountHelp(activeScope, load, true); };
        actions.appendChild(newAccount);
      }
      if (activeScope && gtmAccounts && !gtmAccounts.length) {
        var tagManager = el('button', 'btn btn-ghost btn-sm',
          'Open Tag Manager');
        tagManager.onclick = function () { openGoogleTagManagerHelp(load); };
        actions.appendChild(tagManager);
      }
      if (activeScope && !activeWrite) {
        var upgrade = el('button', 'btn btn-primary btn-sm',
          'Grant Google setup access');
        upgrade.onclick = function () {
          if (!confirm('Google will ask for write access to Analytics, Tag Manager ' +
                       'and BigQuery. Setup actions you start here can then create ' +
                       'and publish tags.')) return;
          startGoogleAnalytics(activeScope, true, true, true);
        };
        actions.appendChild(upgrade);
      }
      if (activeScope && activeWrite && !consent.accepted) {
        var grant = el('button', 'btn btn-primary btn-sm',
          'Grant full setup automation');
        grant.onclick = function () {
          openGoogleSetupConsent(activeScope, function () {
            startGoogleSetup(activeScope, load);
          });
        };
        actions.appendChild(grant);
      }
      if (activeScope && activeWrite && consent.accepted) {
        var setup = el('button', 'btn btn-primary btn-sm', 'Set up everything');
        setup.disabled = !liveReady;
        setup.title = liveReady ? '' : 'Live actions are off';
        setup.onclick = function () { startGoogleSetup(activeScope, load); };
        actions.appendChild(setup);
        var create = el('button', 'btn btn-ghost btn-sm',
          'Create property manually');
        create.disabled = !liveReady;
        create.title = liveReady ? '' : 'Live actions are off';
        create.onclick = function () { createGoogleSetup(activeScope, load); };
        actions.appendChild(create);
        var again = el('button', 'btn btn-ghost btn-sm', 'Reconnect Google');
        again.title = 'Sign in with Google again if setup says the connection expired';
        again.onclick = function () { startGoogleAnalytics(activeScope, true, true, true); };
        actions.appendChild(again);
        var stop = el('button', 'btn btn-ghost btn-sm', 'Stop automation');
        stop.onclick = function () { revokeGoogleSetup(activeScope, load); };
        actions.appendChild(stop);
      }
      // A property alone is enough: without a container the plain Google tag is used.
      if (containers.length || setupProperties.length) {
        var install = el('button', 'btn btn-ghost btn-sm', 'Install Google tag');
        install.onclick = function () { installGoogleTag(load); };
        actions.appendChild(install);
      }
      card.appendChild(actions);
      return card;
    }

    function pivotRows(rows, keys) {
      var out = {};
      (rows || []).forEach(function (row) {
        var dims = row.dimensions || {};
        var key = keys.map(function (name) { return dims[name] || ''; }).join('|');
        if (!out[key]) {
          out[key] = { dims: {}, metrics: {} };
          keys.forEach(function (name) { out[key].dims[name] = dims[name] || ''; });
        }
        out[key].metrics[row.metric] =
          (out[key].metrics[row.metric] || 0) + Number(row.value || 0);
      });
      return Object.keys(out).map(function (key) { return out[key]; });
    }

    function reportTable(definition, rows) {
      var labels = {
        sessions: 'Sessions', engagedSessions: 'Engaged',
        engagementRate: 'Engagement', keyEvents: 'Key events',
        screenPageViews: 'Views', eventCount: 'Events',
        totalUsers: 'Users', activeUsers: 'Active users',
        users: 'Users', views: 'Views'
      };
      rows.sort(function (a, b) {
        return (b.metrics[definition.sort] || 0) - (a.metrics[definition.sort] || 0);
      });
      var shown = rows.slice(0, 20);
      var table = el('table', 'table');
      var headers = definition.headers.concat(
        definition.metrics.map(function (metric) { return labels[metric] || metric; }));
      table.innerHTML = '<thead><tr>' + headers.map(function (header) {
        return '<th>' + esc(header) + '</th>';
      }).join('') + '</tr></thead>';
      var tbody = el('tbody');
      shown.forEach(function (row) {
        var tr = el('tr');
        var cells = definition.keys.map(function (key) {
          return '<td>' + esc(row.dims[key] || '—') + '</td>';
        }).concat(definition.metrics.map(function (metric) {
          var number = Number(row.metrics[metric] || 0);
          var text = metric === 'engagementRate'
            ? (number * 100).toFixed(1) + '%'
            : (number >= 10000 ? (number / 1000).toFixed(1) + 'k'
                               : String(Math.round(number * 100) / 100));
          return '<td>' + esc(text) + '</td>';
        }));
        tr.innerHTML = cells.join('');
        tbody.appendChild(tr);
      });
      table.appendChild(tbody);
      var wrap = el('div');
      wrap.appendChild(table);
      if (rows.length > shown.length) {
        wrap.appendChild(el('p', 'fine-print',
          'Showing the top ' + shown.length + ' of ' + rows.length + ' rows.'));
      }
      return wrap;
    }

    function reportCard() {
      var reports = (reportData && reportData.reports) || {};
      var nonEmpty = Object.keys(reports).filter(function (key) {
        return (reports[key] || []).length;
      });
      if (!nonEmpty.length) return null;
      var definitions = [{
        key: 'traffic', label: 'Acquisition',
        keys: ['sessionDefaultChannelGroup', 'sessionSource', 'sessionMedium'],
        headers: ['Channel', 'Source', 'Medium'],
        metrics: ['sessions', 'engagedSessions', 'engagementRate', 'keyEvents'],
        sort: 'sessions'
      }, {
        key: 'pages', label: 'Pages',
        keys: ['pagePath', 'pageTitle'], headers: ['Page', 'Title'],
        metrics: ['screenPageViews', 'sessions', 'keyEvents'], sort: 'screenPageViews'
      }, {
        key: 'events', label: 'Events', keys: ['eventName'], headers: ['Event'],
        metrics: ['eventCount', 'keyEvents', 'totalUsers'], sort: 'eventCount'
      }, {
        key: 'audience', label: 'Audience',
        keys: ['country', 'deviceCategory'], headers: ['Country', 'Device'],
        metrics: ['activeUsers', 'sessions', 'keyEvents'], sort: 'activeUsers'
      }, {
        key: 'bq_events', label: 'BQ events', keys: ['event_name'], headers: ['Event'],
        metrics: ['eventCount', 'users'], sort: 'eventCount'
      }, {
        key: 'bq_pages', label: 'BQ pages', keys: ['page_path'], headers: ['Page'],
        metrics: ['views', 'users'], sort: 'views'
      }, {
        key: 'bq_acquisition', label: 'BQ acquisition',
        keys: ['source', 'medium'], headers: ['Source', 'Medium'],
        metrics: ['sessions', 'users'], sort: 'sessions'
      }];
      var card = el('div', 'panel-card');
      card.appendChild(el('h3', 'card-title', 'Reports'));
      var tabs = el('div', 'row-actions');
      var host = el('div', 'mt');
      var buttons = {};
      function draw(definition) {
        Object.keys(buttons).forEach(function (key) {
          buttons[key].className = 'btn btn-ghost btn-sm' +
            (key === definition.key ? ' active' : '');
        });
        host.innerHTML = '';
        var rows = pivotRows(reports[definition.key], definition.keys);
        if (!rows.length) {
          host.appendChild(el('p', 'fine-print', 'No data for this period yet.'));
          return;
        }
        host.appendChild(reportTable(definition, rows));
      }
      definitions.forEach(function (definition) {
        var button = el('button', 'btn btn-ghost btn-sm', definition.label);
        button.type = 'button';
        button.onclick = function () { draw(definition); };
        buttons[definition.key] = button;
        tabs.appendChild(button);
      });
      card.appendChild(tabs);
      card.appendChild(host);
      draw(definitions[0]);
      return card;
    }

    function setupHistoryCard() {
      if (!canManage || !actionLog.length) return null;
      var labels = {
        ga4_create_property: 'Created GA4 property',
        ga4_create_stream: 'Created web stream',
        ga4_create_key_event: 'Marked key event',
        ga4_create_audience: 'Created audience',
        gtm_create_container: 'Created and published GTM container',
        gtm_install_snippet: 'Installed Google tag',
        bigquery_link: 'Linked GA4 to BigQuery',
        bigquery_sync: 'Synced BigQuery facts',
        alerts_evaluate: 'Evaluated analytics alerts'
      };
      var panel = el('div', 'panel-card');
      panel.appendChild(el('h3', 'card-title', 'Recent Google setup actions'));
      actionLog.slice(0, 6).forEach(function (row) {
        var item = el('div', 'source-row');
        var copy = el('div');
        var label = labels[row.action] || row.action || 'Google action';
        var meta = [row.target, String(row.created_at || '').slice(0, 16)]
          .filter(Boolean).map(esc).join(' · ');
        copy.innerHTML = '<strong>' + esc(label) + '</strong>' +
          '<div class="muted">' + meta + '</div>' +
          (row.result
            ? '<div class="muted">' + esc(String(row.result).slice(0, 400)) + '</div>'
            : '');
        item.appendChild(copy);
        item.appendChild(el('span', row.status === 'ok' ? 'pill up' : 'pill down',
          row.status === 'ok' ? 'Done' : 'Failed'));
        panel.appendChild(item);
      });
      return panel;
    }

    var ALERT_METRICS = { pageviews: 'Page views', sessions: 'Visits', errors: 'Website errors' };

    function intelligenceCard() {
      var insights = (insightsData && insightsData.insights) || [];
      if (!canManage && !insights.length && !alerts.length) return null;
      var card = el('div', 'panel-card');
      card.appendChild(el('h3', 'card-title', 'What changed'));
      if (insights.length) {
        insights.forEach(function (item) {
          var row = el('div', 'source-row');
          var copy = el('div');
          copy.innerHTML = '<strong>' + esc(item.title) + '</strong>' +
            '<div class="muted">' + esc(item.detail) + '</div>';
          row.appendChild(copy);
          var severity = item.severity || 'info';
          row.appendChild(el('span',
            'pill ' + (severity === 'info' ? 'flat' : 'down'),
            severity === 'critical' ? 'Critical'
              : (severity === 'warning' ? 'Watch' : 'Info')));
          card.appendChild(row);
        });
      } else {
        card.appendChild(el('p', 'muted', 'No notable change in this period yet.'));
      }

      if (alerts.length) {
        card.appendChild(el('h4', null, 'Open alerts'));
        alerts.slice(0, 6).forEach(function (alert) {
          var row = el('div', 'source-row');
          var copy = el('div');
          copy.innerHTML = '<strong>' + esc(alert.title || 'Analytics alert') +
            '</strong><div class="muted">' + esc(alert.detail || '') + '</div>';
          row.appendChild(copy);
          if (canManage) {
            var read = el('button', 'btn btn-ghost btn-sm', 'Got it');
            read.onclick = function () {
              read.disabled = true;
              api('POST', '/api/analytics/alerts/' + alert.id + '/read', {})
                .then(load).catch(function (e) {
                  read.disabled = false;
                  toast(e.message, false);
                });
            };
            row.appendChild(read);
          }
          card.appendChild(row);
        });
      } else if (canManage) {
        card.appendChild(el('p', 'fine-print', 'Nothing needs your attention.'));
      }

      if (canManage) {
        // Once alerts are on, a client does not need the rule list in front of them: it
        // folds into More options. Before that, the one button to turn them on stays out.
        var rulesHost = card;
        if (!isOwner(state.user) && alertRules.length) {
          var rulesFold = moreOptions('Your alerts', alertRules.length === 1
            ? '1 alert is on' : alertRules.length + ' alerts are on', null);
          card.appendChild(rulesFold.node);
          rulesHost = rulesFold.body;
        }
        var head = el('div', 'panel-head');
        head.appendChild(el('h4', null, 'Tell me when\u2026'));
        // Checking on demand is an operator's test; alerts run by themselves every day.
        var run = el('button', 'btn btn-ghost btn-sm', 'Check now');
        if (!isOwner(state.user)) run.style.display = 'none';
        run.onclick = function () {
          run.disabled = true;
          api('POST', '/api/analytics/alerts/evaluate', { days: days })
            .then(function (result) {
              toast(result.alerts ? 'Created ' + result.alerts + ' alert(s)'
                                  : 'No new alerts', true);
              load();
            })
            .catch(function (e) { toast(e.message, false); })
            .finally(function () { run.disabled = false; });
        };
        head.appendChild(run);
        var add = el('button', 'btn btn-ghost btn-sm', '+ Add an alert');
        add.onclick = addAlertRule;
        head.appendChild(add);
        rulesHost.appendChild(head);
        if (!alertRules.length) {
          card.appendChild(el('p', 'muted',
            'Get a heads-up when visits drop sharply or your website starts showing ' +
            'errors. Alerts are checked every day.'));
          var defaults = el('button', 'btn btn-primary btn-sm',
            'Turn on the recommended alerts');
          defaults.onclick = function () {
            defaults.disabled = true;
            api('POST', '/api/analytics/alert-rules/defaults', {})
              .then(function () {
                toast('Alerts are on. They show up here and in the bell.', true);
                load();
              })
              .catch(function (e) {
                defaults.disabled = false;
                toast(e.message, false);
              });
          };
          card.appendChild(defaults);
        }
        alertRules.forEach(function (rule) {
          var row = el('div', 'source-row');
          var copy = el('div');
          var metric = ALERT_METRICS[rule.metric] || rule.metric;
          // One sentence a business owner can check: "Tell me when visits fall by 30%".
          copy.innerHTML = '<strong>' + esc(rule.name) + '</strong>' +
            '<div class="muted">When ' + esc(metric.toLowerCase()) + ' ' +
            esc(rule.comparison === 'spike' ? 'rise' : 'fall') + ' by ' +
            esc(rule.threshold) + '% or more over ' + esc(rule.window_days) + ' days' +
            (rule.email ? ' \u00b7 by email and here' : ' \u00b7 shown here') + '</div>';
          row.appendChild(copy);
          var remove = el('button', 'btn btn-danger btn-sm', 'Delete');
          remove.onclick = function () {
            if (!confirm('Delete the alert rule "' + rule.name + '"?')) return;
            remove.disabled = true;
            api('DELETE', '/api/analytics/alert-rules/' + rule.id)
              .then(load)
              .catch(function (e) {
                remove.disabled = false;
                toast(e.message, false);
              });
          };
          row.appendChild(remove);
          rulesHost.appendChild(row);
        });
      }
      return card;
    }

    function addAlertRule() {
      formModal('Add an alert', [{
        name: 'name', label: 'Name', value: 'Visits falling',
        help: 'Just for you, e.g. "Visits falling"'
      }, {
        name: 'metric', label: 'Watch', type: 'select',
        options: [{ value: 'sessions', label: 'Visits' },
                  { value: 'pageviews', label: 'Page views' },
                  { value: 'errors', label: 'Website errors' }]
      }, {
        name: 'comparison', label: 'Tell me when it', type: 'select',
        options: [{ value: 'drop', label: 'Falls' },
                  { value: 'spike', label: 'Rises' }]
      }, {
        name: 'threshold', label: 'By at least (%)', type: 'number', value: '30'
      }, {
        name: 'window_days', label: 'Compared with the previous', type: 'select',
        options: [{ value: '7', label: '7 days' }, { value: '14', label: '14 days' },
                  { value: '30', label: '30 days' }], value: '7'
      }, {
        name: 'email', label: 'Also email', type: 'select',
        options: [{ value: 'no', label: 'No - show it here and in the bell' },
                  { value: 'yes', label: 'Yes - email the account admins too' }], value: 'no'
      }], function (data, fail, ok) {
        api('POST', '/api/analytics/alert-rules', {
          name: data.name,
          metric: data.metric,
          comparison: data.comparison,
          threshold: data.threshold,
          window_days: data.window_days,
          email: data.email === 'yes',
          enabled: true
        }).then(function () {
          ok();
          toast('Alert added', true);
          load();
        }).catch(function (e) { fail(e.message); });
      }, 'Add alert');
    }

    function rankCard(title, rows, suffix) {
      var top = Math.max.apply(null, rows.map(function (r) { return r[1] || 0; })) || 1;
      var box = el('div', 'panel-card');
      box.appendChild(el('h3', 'card-title', title));
      var list = el('div', 'rank-list');
      rows.forEach(function (r) {
        var row = el('div', 'rank-row');
        row.innerHTML = '<div class="rank-head"><span>' + esc(r[0]) +
          '</span><span class="muted">' + esc(String(r[1])) + (suffix || '') + '</span></div>' +
          '<div class="rank-track"><div class="rank-fill" style="width:' +
          Math.round((r[1] / top) * 100) + '%"></div></div>';
        list.appendChild(row);
      });
      box.appendChild(list);
      return box;
    }

    // The parts only Google Analytics can fill: website logs count visits, not who came.
    function sampleVisitorCards() {
      var split = el('div', 'sample-split');
      split.appendChild(rankCard('Where visitors come from', [['Google search', 46],
        ['Typed your address', 24], ['Facebook', 14], ['Instagram', 9], ['Other', 7]], '%'));
      split.appendChild(rankCard('Devices', [['Phone', 63], ['Computer', 32],
        ['Tablet', 5]], '%'));
      split.appendChild(rankCard('What visitors do', [['Sent a form', 38],
        ['Tapped the phone number', 27], ['Started a chat', 19]]));
      return split;
    }

    // Real visits are counted but no Google Analytics report has arrived yet.
    function sampleReports() {
      var linked = sources.some(function (source) { return source.kind === 'ga4'; });
      var box = sampleBlock(linked
        ? 'Google Analytics is connected. This is how its reports look once the first ' +
          'numbers arrive.'
        : 'The numbers above are real. This is what Google Analytics adds once it is ' +
          'connected.');
      box.appendChild(sampleVisitorCards());
      return box;
    }

    function hasReports() {
      var reports = (reportData && reportData.reports) || {};
      return Object.keys(reports).some(function (key) { return (reports[key] || []).length; });
    }

    // What this page looks like with a normal week of visitors (sample, labelled).
    function sampleAnalytics() {
      var box = sampleBlock('This is how this page looks once visitors arrive. Your real ' +
        'numbers replace it on their own.');
      var grid = el('div', 'kpi-grid');
      grid.appendChild(card('Page views', 3960, 8));
      grid.appendChild(card('Visits', 1284, 12));
      grid.appendChild(card('Website errors', 2, -50));
      box.appendChild(grid);
      var split = sampleVisitorCards();
      split.insertBefore(rankCard('Top pages', [['/', 1420], ['/services', 860],
        ['/about', 512], ['/contact', 388], ['/blog/how-to-choose', 274]]), split.firstChild);
      box.appendChild(split);
      box.appendChild(ideasPanel(null, function (prompt) {
        openStudioWithPrompt(prompt, false);
      }, { sample: true, title: 'What your AI team would suggest' }));
      return box;
    }

    function render(d) {
      body.innerHTML = '';
      var now = d.current || {};
      var change = d.change || {};
      var hasTraffic = !!(now.pageviews || now.sessions);
      if (!hasTraffic) {
        var hasSource = sources.length > 0;
        var action = canManage && !hasSource
          ? connectButton(owner ? 'Connect analytics'
            : (oauthReady ? 'Connect Google Analytics'
                          : 'Ask an Ascend specialist to connect Google Analytics'))
          : null;
        // Counting starts by itself; connecting Google Analytics is an extra, so for a
        // client it is a quiet button, not the thing the page shouts.
        if (action && !owner) action.className = 'btn btn-ghost';
        var empty = emptyPanel(
          hasSource ? 'No visitors in the last ' + days + ' days.'
            : (owner ? 'No traffic recorded yet.' : 'No visitors counted yet'),
          hasSource
            ? (owner ? 'Your analytics source is connected, but it has no visitors in this window.'
                     : 'Everything is connected. Nobody has visited in this period yet.')
            : (owner
               ? 'Connect Google Analytics, or let the automatic website logs do the work once your site is live.'
               : (canManage
                 ? 'We start counting visitors on our own as soon as your website is live. ' +
                   'Already use Google Analytics? Connect it and those numbers show here too.'
                 : 'Visitors are counted as soon as your website is live.')),
          action);
        body.appendChild(empty);
        if (canManage && hasSource && days === 7) {
          var wider = el('button', 'btn btn-ghost btn-sm', 'View 30 days');
          wider.onclick = function () { days = 30; load(); };
          empty.querySelector('.empty-actions').appendChild(wider);
        }
        body.appendChild(sampleAnalytics());
      } else {
        var grid = el('div', 'kpi-grid');
        grid.appendChild(card('Page views', now.pageviews, change.pageviews));
        grid.appendChild(card('Visits', now.sessions, change.sessions));
        grid.appendChild(card('Website errors', now.errors, change.errors));
        body.appendChild(grid);
        var ideaSlot = el('div');
        body.appendChild(ideaSlot);
        loadStatIdeas().then(function (data) {
          if (!ideaSlot.isConnected || !(data.ideas || []).length) return;
          var cardBox = el('div', 'panel-card');
          cardBox.appendChild(ideasPanel(data, function (prompt) {
            openStudioWithPrompt(prompt, false);
          }, { title: 'What your AI team suggests' }));
          ideaSlot.appendChild(cardBox);
        });
        var measured = (d.sources || []).map(sourceLabel).join(', ');
        body.appendChild(el('p', 'fine-print',
          'Measured from ' + (measured || 'no connected source') +
          ' · since ' + esc(d.since)));
        if (days === 7) {
          var toggle = el('button', 'btn btn-ghost btn-sm', 'View 30 days');
          toggle.onclick = function () { days = 30; load(); };
          body.appendChild(toggle);
        }
        var pages = now.top_pages || [];
        if (pages.length) {
          var top = Math.max.apply(null, pages.map(function (p) { return p.views || 0; })) || 1;
          var cardBox = el('div', 'panel-card');
          cardBox.appendChild(el('h3', 'card-title', 'Top pages'));
          var list = el('div', 'rank-list');
          pages.forEach(function (page) {
            var row = el('div', 'rank-row');
            var pct = Math.round(((page.views || 0) / top) * 100);
            row.innerHTML = '<div class="rank-head"><span>' + esc(page.path) +
              '</span><span class="muted">' + (page.views || 0) + '</span></div>' +
              '<div class="rank-track"><div class="rank-fill" style="width:' + pct + '%"></div></div>';
            list.appendChild(row);
          });
          cardBox.appendChild(list);
          body.appendChild(cardBox);
        }
        if (!hasReports()) body.appendChild(sampleReports());
      }
      var panel = sourceCard(hasTraffic);
      if (panel) body.appendChild(panel);
      var googleCard = googleConnectionCard();
      if (googleCard) body.appendChild(googleCard);
      var historyCard = setupHistoryCard();
      if (historyCard) body.appendChild(historyCard);
      var reportsPanel = reportCard();
      if (reportsPanel) body.appendChild(reportsPanel);
      var intelligence = intelligenceCard();
      if (intelligence) body.appendChild(intelligence);
    }

    function load() {
      var workspace = owner ? state.user.acting_org
                            : (state.user.org && state.user.org.id);
      if (!workspace) {
        body.innerHTML = '';
        body.appendChild(emptyPanel(
          owner ? 'Choose a client to see analytics.' : 'No workspace is attached.',
          owner ? 'Use the workspace switcher under the logo.'
                : 'Sign out and in again. If this stays, press Ask for help.'));
        body.appendChild(sampleAnalytics());
        return;
      }
      body.innerHTML = '<div class="muted" style="padding:16px">' +
        (owner ? 'Loading analytics…' : 'Loading your numbers…') + '</div>';
      Promise.all([
        api('GET', '/api/analytics/summary?days=' + days),
        api('GET', '/api/data-sources'),
        api('GET', '/api/analytics/reports?days=' + days)
          .catch(function () { return { reports: {} }; }),
        api('GET', '/api/analytics/actions')
          .catch(function () { return { actions: [] }; }),
        api('GET', '/api/analytics/insights?days=' + days)
          .catch(function () { return { insights: [] }; }),
        api('GET', '/api/analytics/alerts?status=open')
          .catch(function () { return { alerts: [] }; }),
        canManage
          ? api('GET', '/api/analytics/alert-rules').catch(function () { return { rules: [] }; })
          : Promise.resolve({ rules: [] })
      ]).then(function (results) {
        var data = results[0] || {};
        var sourceData = results[1] || {};
        sources = sourceData.sources || [];
        sourceKinds = sourceData.kinds || [];
        ga4Email = sourceData.ga4_email || '';
        oauthReady = !!sourceData.oauth_ready;
        clientOauth = !!sourceData.client_oauth_connected;
        agencyOauth = !!sourceData.agency_oauth_connected;
        clientWriteReady = !!sourceData.client_oauth_write_ready;
        agencyWriteReady = !!sourceData.agency_oauth_write_ready;
        clientBigqueryReady = !!sourceData.client_oauth_bigquery_ready;
        agencyBigqueryReady = !!sourceData.agency_oauth_bigquery_ready;
        liveReady = sourceData.dry_run === undefined ? true : !sourceData.dry_run;
        properties = sourceData.properties || [];
        containers = sourceData.containers || [];
        reportData = results[2] || { reports: {} };
        actionLog = (results[3] || {}).actions || [];
        insightsData = results[4] || { insights: [] };
        alerts = (results[5] || {}).alerts || [];
        alertRules = (results[6] || {}).rules || [];
        canManage = canManage || !!sourceData.can_manage;
        var activeScope = clientOauth ? 'client'
          : ((owner && agencyOauth) ? 'agency' : 'client');
        if (!canManage) {
          setupStatus = {};
          render(data);
          return;
        }
        analyticsSetupStatus(activeScope).then(function (status) {
          setupStatus = status || {};
          render(data);
          maybeRunAutoSetup(activeScope);
          if (setupStatus.connected) {
            // Account discovery is a second, opt-in call: Google being slow must not
            // stop the traffic page from loading.
            analyticsSetupStatus(activeScope, true).then(function (full) {
              setupStatus = full || setupStatus;
              render(data);
              maybeRunAutoSetup(activeScope);
            }).catch(function () { /* keep the first status */ });
          }
        }).catch(function () {
          // An older server may not have the setup endpoint yet; the connection card
          // still works, it just cannot show consent/one-click state.
          setupStatus = {};
          render(data);
        });
      }).catch(function (e) {
        body.innerHTML = '';
        body.appendChild(emptyPanel(owner ? 'Analytics is unavailable.'
                                          : 'We could not load your visitor numbers',
          e.message || 'Please try again in a moment.'));
      });
    }

    if (notice === 'oauth-ok' || notice === 'oauth-error') {
      api('GET', '/api/analytics/oauth/notice').then(function (d) {
        var note = d.notice || {};
        if (note.message) toast(note.message, note.kind === 'ok');
        if (note.auto_setup) {
          autoSetupPending = true;
          var scope = clientOauth ? 'client'
            : ((owner && agencyOauth) ? 'agency' : 'client');
          if (setupStatus.connected) maybeRunAutoSetup(scope);
          else load();
        }
      }).catch(function () {
        toast(notice === 'oauth-ok' ? 'Google Analytics connected.'
                                    : 'Google Analytics was not connected.', false);
      });
      // The notice is one-shot; keep the visible page URL clean.
      try { history.replaceState(null, '', '#/app/analytics'); } catch (e) { /* older browsers */ }
    }
    load();
    return container;
  }

  // What the Studio is editing, and which chat it is continuing, remembered per user and
  // acting client. The operator works across clients from one login, so `user.org` is the
  // wrong scope: every client shared one key, and switching workspaces looked like the
  // Studio had forgotten the thread and the page.
  function studioOrgKey() {
    var user = (state && state.user) || {};
    if (user.acting_org) return String(user.acting_org);
    if (user.org && user.org.id) return String(user.org.id);
    return 'op';
  }

  function studioDraftKey() {
    return 'studio:draft:' + studioOrgKey() + ':' + ((state.user && state.user.id) || 0);
  }

  function readStudioDraft() {
    try {
      var raw = JSON.parse(localStorage.getItem(studioDraftKey()) || 'null');
      var id = raw && parseInt(raw.id, 10);
      return id > 0 ? { kind: 'deliverable', id: id } : null;
    } catch (e) { return null; }
  }

  function writeStudioDraft(item) {
    try {
      if (item && item.id) {
        localStorage.setItem(studioDraftKey(),
          JSON.stringify({ kind: 'deliverable', id: item.id }));
      } else {
        localStorage.removeItem(studioDraftKey());
      }
    } catch (e) { /* private mode: the chat session still remembers it */ }
  }

  // The active conversation is shared by every chat door: the Studio, the floating Ask
  // sheet, and their voices. Only "New chat" clears it. The key was previously local to
  // the Studio view, which is why the sheet and voice could not continue its thread.
  function studioSessionKey() {
    return 'studio:session:' + studioOrgKey() + ':' + ((state.user && state.user.id) || 0);
  }

  function readStudioSession() {
    try {
      return parseInt(localStorage.getItem(studioSessionKey()), 10) || null;
    } catch (e) {
      return null;
    }
  }

  function writeStudioSession(value) {
    var id = parseInt(value, 10) || null;
    try {
      if (id) localStorage.setItem(studioSessionKey(), String(id));
      else localStorage.removeItem(studioSessionKey());
    } catch (e) { /* private mode: the session still works for this visit */ }
    // The first-run welcome and the tour can create the first session while the
    // Studio is already mounted. A light event lets the mounted thread adopt it.
    try {
      if (typeof window !== 'undefined' && typeof CustomEvent === 'function' &&
          window.dispatchEvent) {
        window.dispatchEvent(new CustomEvent('ascend:chat-session', { detail: id }));
      }
    } catch (e) { /* the store is still the source of truth */ }
    return id;
  }

  var chatSessionPending = null;

  function ensureChatSession() {
    var stored = readStudioSession();
    if (stored) return Promise.resolve(stored);
    if (!state.user) return Promise.resolve(null);
    if (chatSessionPending) return chatSessionPending;
    chatSessionPending = api('POST', '/api/assistant/sessions', {})
      .then(function (d) {
        var created = (d && d.session) || {};
        return created.id ? writeStudioSession(created.id) : null;
      })
      .catch(function () { return null; })
      .then(function (id) {
        chatSessionPending = null;
        return id;
      });
    return chatSessionPending;
  }

  // ---------- Studio: chats on the left, the conversation, the artifact ----------
  // The workspace's main tool: one conversation per job, the page it is changing beside
  // it, and the draft named on every turn. The old Assistant page was the same manager
  // without a canvas, so its session rail lives here now.
  // The business profile, fetched once per page load for the Studio's starter ideas.
  var studioProfileCache = null;
  function studioProfile() {
    if (!studioProfileCache) {
      studioProfileCache = api('GET', '/api/profile').then(function (d) {
        return d.profile || {};
      }, function () {
        studioProfileCache = null;
        return {};
      });
    }
    return studioProfileCache;
  }

  // What a business might want to make this month. Occasions are broad on purpose:
  // the team writes the specifics, these only start the conversation.
  var SEASONAL = [
    'New Year', "Valentine\u2019s Day", 'spring', 'Easter', 'spring', 'summer',
    'summer', 'end-of-summer', 'autumn', 'Halloween', 'Black Friday', 'Christmas'
  ];
  var MONTHS = ['January', 'February', 'March', 'April', 'May', 'June', 'July',
                'August', 'September', 'October', 'November', 'December'];
  function starterIdeas(profile, now) {
    var name = String((profile && profile.name) || '').trim();
    var when = now || new Date();
    if (!name) {
      return ['Write a blog post for my customers', 'Create a landing page for an offer',
              'Draft a newsletter email'];
    }
    var occasion = SEASONAL[when.getMonth()];
    var a = /^[aeiou]/i.test(occasion) ? 'an ' : 'a ';   // "an Easter", "an autumn"
    return [
      'Write ' + a + occasion + ' blog post for ' + name + ' customers',
      'Create ' + a + occasion + ' offer page for ' + name,
      'Draft a ' + MONTHS[when.getMonth()] + ' newsletter for ' + name + ' customers'
    ];
  }

  function viewStudio(kind, id) {
    // A client gets the simple Create page: one question, picture cards to start from,
    // the result appearing beside the chat only once there is one, and past chats behind
    // a History button. The operator keeps the full three-pane Studio.
    var simple = !isOwner(state.user);
    var container = el('div', 'container');
    var head = el('div', 'page-head');
    head.innerHTML = simple
      ? '<div><h2>Create</h2><p class="muted">Tell us what you need in your own words. ' +
        'Nothing goes live until you say so.</p></div>'
      : '<div><h2>Studio</h2><p class="muted">Ask for anything in plain ' +
        'words: a new page, an email, a change to your website. You see the result update ' +
        'as it is made, and nothing goes live until you say so.</p></div>';
    container.appendChild(head);

    var createBuild = el('button', 'btn btn-primary', 'Create something');
    createBuild.type = 'button';
    createBuild.setAttribute('data-tour', 'studio-create');
    createBuild.onclick = function () { openBuildPicker(); };
    if (!simple) head.appendChild(createBuild);
    var headActions = el('div', 'page-head-actions');
    var historyBtn = el('button', 'btn btn-ghost', 'History');
    historyBtn.type = 'button';
    historyBtn.setAttribute('data-tour', 'studio-history');
    historyBtn.setAttribute('aria-expanded', 'false');
    historyBtn.onclick = function () {
      var open = !layout.classList.contains('show-history');
      layout.classList.toggle('show-history', open);
      historyBtn.setAttribute('aria-expanded', open ? 'true' : 'false');
      historyBtn.textContent = open ? 'Hide history' : 'History';
    };
    // In simple mode the chat list (and its own new-chat button) is folded behind
    // History, so the way to start over has to sit in the header where it is seen.
    // Send is the main button on this page; starting over is a side door.
    var headNewChat = el('button', simple ? 'btn btn-ghost' : 'btn btn-primary', 'New chat');
    headNewChat.type = 'button';
    headNewChat.setAttribute('data-tour', 'studio-new-chat');
    headNewChat.title = 'Start a new conversation, with a blank canvas';
    headNewChat.onclick = function () { startNewChat(); };
    if (simple) headActions.appendChild(headNewChat);
    if (simple) headActions.appendChild(historyBtn);
    var studioHelp = el('button', 'btn btn-ghost', simple ? 'How it works' : 'How Studio works');
    studioHelp.type = 'button';
    studioHelp.onclick = function () { startStudioTour(true, null, false); };
    headActions.appendChild(studioHelp);
    head.appendChild(headActions);

    var layout = el('div', 'studio-layout' + (simple ? ' is-simple canvas-empty' : ''));
    layout.setAttribute('data-pane', 'chat');
    container.appendChild(layout);

    // ----- far left: the chats, one per job, newest first -----
    // A new chat is created on its first message, so a blank row never sits there
    // pretending to be work.
    var rail = el('aside', 'asst-rail studio-rail');
    rail.setAttribute('data-tour', 'studio-chats');
    var railHead = el('div', 'asst-rail-head');
    railHead.appendChild(el('h3', 'asst-rail-title', simple ? 'Your past requests' : 'Chats'));
    var newChat = el('button', 'btn btn-primary btn-sm', simple ? 'New chat' : '+ New chat');
    newChat.type = 'button';
    newChat.title = 'Start a new conversation, with a blank canvas';
    railHead.appendChild(newChat);
    rail.appendChild(railHead);
    var sessionList = el('div', 'asst-session-list');
    rail.appendChild(sessionList);
    layout.appendChild(rail);

    // ----- middle: the conversation, the same thread voice and typing share -----
    var chat = el('section', 'studio-chat');
    var chatHead = el('div', 'studio-chat-head');
    var chip = el('button', 'studio-chip empty', 'Working on: nothing yet');
    chip.type = 'button';
    chip.setAttribute('data-tour', 'studio-working-on');
    chip.title = 'Choose the draft this conversation edits';
    chatHead.appendChild(chip);
    var pick = el('button', 'btn btn-ghost btn-sm', simple ? 'Open something else' : 'Choose…');
    pick.type = 'button';
    chatHead.appendChild(pick);
    chat.appendChild(chatHead);

    var thread = el('div', 'asst-thread studio-thread');
    chat.appendChild(thread);

    var box = el('textarea', 'prompt-box');
    box.placeholder = 'Describe what you want…';
    var send = el('button', 'btn btn-primary', 'Send');
    var composer = el('div', 'asst-composer');
    composer.setAttribute('data-tour', 'studio-composer');
    composer.appendChild(box);
    composer.appendChild(send);
    var suggestionBar = el('div', 'asst-suggest asst-suggest-bar');
    suggestionBar.hidden = true;
    chat.appendChild(suggestionBar);
    function refreshSuggestionBar(jobId) {
      var artifact = activeArtifact || {};
      assistantChoices(suggestionBar, function (text) {
        box.value = text;
        box.focus();
      }, {
        jobId: jobId,
        surface: 'studio',
        siteId: artifact.site_id || '',
        deliverableId: artifact.id || '',
        sessionId: sessionId || ''
      });
    }
    if (!simple) {
      assistantChoices(suggestionBar, function (text) {
        box.value = text;
        box.focus();
      });
    }
    chat.appendChild(composer);
    if (pendingStudioPrompt) {
      box.value = pendingStudioPrompt;
      pendingStudioPrompt = '';
      box.focus();
    }
    if (pendingStudioSend) {
      pendingStudioSend = false;
      // Wait until the rest of the Studio view, its session and its send handler are
      // initialized. This is an explicit Ask AI turn, not a recommendation chip click.
      setTimeout(function () { sendTurn(); }, 0);
    }

    var answerHint = el('p', 'asst-hint');
    answerHint.hidden = true;
    var answerText = el('span');
    answerHint.appendChild(answerText);
    var typeInstead = el('button', 'btn btn-ghost btn-sm', 'Type the answer');
    typeInstead.type = 'button';
    typeInstead.hidden = true;
    typeInstead.onclick = function () {
      typedAnswer = true;
      updateComposerState();
      try { box.focus(); } catch (e) { /* not focusable yet */ }
    };
    answerHint.appendChild(typeInstead);
    chat.appendChild(answerHint);

    var voiceRow = el('div', 'studio-voice-row');
    var talk = el('button', 'btn btn-ghost', 'Talk');
    talk.style.display = 'none';
    var voiceNote = el('p', 'asst-hint');
    voiceNote.setAttribute('role', 'status');
    voiceRow.appendChild(talk);
    voiceRow.appendChild(voiceNote);
    chat.appendChild(voiceRow);
    var voiceHost = el('div', 'studio-voice-host');
    voiceHost.hidden = true;
    chat.appendChild(voiceHost);
    layout.appendChild(chat);

    // ----- right: the canvas -----
    var canvas = el('section', 'studio-canvas');
    canvas.setAttribute('data-tour', 'studio-canvas');
    var canvasHead = el('div', 'studio-canvas-head');
    var tabs = el('div', 'studio-tabs');
    var liveTab = el('button', 'studio-tab active', 'Progress');
    var previewTab = el('button', 'studio-tab', 'Preview');
    liveTab.type = 'button';
    previewTab.type = 'button';
    liveTab.setAttribute('data-tour', 'studio-live');
    previewTab.setAttribute('data-tour', 'studio-preview');
    tabs.appendChild(liveTab);
    tabs.appendChild(previewTab);
    canvasHead.appendChild(tabs);

    var tools = el('div', 'studio-tools');
    // On a phone the preview already is the phone view, so the toggle hides there.
    var widthToggle = el('button', 'btn btn-ghost btn-sm studio-width-toggle',
      simple ? 'Phone view' : 'Mobile');
    var refresh = el('button', 'btn btn-ghost btn-sm', 'Refresh');
    var openFull = el('button', 'btn btn-ghost btn-sm', simple ? 'Full screen' : 'Open full');
    if (simple) refresh.hidden = true;
    widthToggle.type = 'button';
    refresh.type = 'button';
    openFull.type = 'button';
    // Asks the team for alternatives of the open draft; the composer is filled, not sent,
    // so the person can say what should differ.
    var tryVersions = el('button', 'btn btn-ghost btn-sm', 'Try other versions');
    tryVersions.type = 'button';
    tryVersions.hidden = true;
    tryVersions.setAttribute('data-tour', 'studio-versions');
    tools.appendChild(tryVersions);
    tools.appendChild(widthToggle);
    tools.appendChild(refresh);
    tools.appendChild(openFull);
    canvasHead.appendChild(tools);
    canvas.appendChild(canvasHead);

    // Mobile: one pane at a time, chosen by hand. The desktop layout ignores this.
    var mobileTabs = el('div', 'studio-mobile-tabs');
    var mobileButtons = {};
    function markMobileTab(label) {
      Object.keys(mobileButtons).forEach(function (key) {
        mobileButtons[key].className = 'studio-tab' + (key === label ? ' active' : '');
      });
    }
    ['Chat', 'Live', 'Preview'].forEach(function (label) {
      var button = el('button', 'studio-tab' + (label === 'Chat' ? ' active' : ''), label);
      button.type = 'button';
      button.setAttribute('data-tour', 'studio-mobile-' + label.toLowerCase());
      button.onclick = function () {
        markMobileTab(label);
        if (label === 'Chat') { layout.setAttribute('data-pane', 'chat'); return; }
        layout.setAttribute('data-pane', 'canvas');
        setTab(label === 'Live' ? 'live' : 'preview');
      };
      mobileButtons[label] = button;
      mobileTabs.appendChild(button);
    });
    mobileTabs.setAttribute('data-tour', 'studio-mobile-tabs');
    mobileTabs.setAttribute('role', 'tablist');
    mobileTabs.setAttribute('aria-label', 'Studio view');
    // Above the chat, not inside the canvas: inside it, the switch disappeared with the
    // canvas and a phone could never get from Chat to Live or Preview.
    layout.insertBefore(mobileTabs, chat);

    var livePane = el('div', 'studio-live');
    var liveSummary = el('p', 'fine-print',
      'Nothing in progress. Ask for something and you can watch it being made here.');
    livePane.appendChild(liveSummary);
    var approvalsHost = el('div');
    livePane.appendChild(approvalsHost);
    var liveLog = el('div', 'studio-log');
    livePane.appendChild(liveLog);
    canvas.appendChild(livePane);

    var previewPane = el('div', 'studio-preview');
    previewPane.hidden = true;
    var previewHead = el('div', 'studio-preview-head');
    var previewTitle = el('strong', null, 'Nothing open');
    var previewMeta = el('span', 'fine-print');
    previewHead.appendChild(previewTitle);
    previewHead.appendChild(previewMeta);
    previewPane.appendChild(previewHead);
    // Versions to choose from: when the team saved A/B/C versions of this draft, flip
    // between them here and keep one.
    var variantBar = el('div', 'studio-variants');
    variantBar.hidden = true;
    variantBar.setAttribute('role', 'group');
    variantBar.setAttribute('aria-label', 'Versions to choose from');
    previewPane.appendChild(variantBar);
    var recentWork = el('div', 'studio-recent');
    recentWork.hidden = true;
    previewPane.appendChild(recentWork);
    // sandbox="" - no scripts, no forms, no same-origin access. This markup came from a
    // model, so the canvas renders it without trusting or executing any of it.
    var frame = el('iframe', 'studio-preview-frame');
    frame.setAttribute('sandbox', '');
    frame.setAttribute('title', 'Draft preview');
    previewPane.appendChild(frame);
    previewPane.appendChild(el('p', 'fine-print',
      'The preview updates each time a new version is saved.'));
    canvas.appendChild(previewPane);
    layout.appendChild(canvas);

    // ----- state -----
    var activeArtifact = null;
    var renderedContent = null;
    var sessions = [];             // this user's chats for the acting client, newest first
    var watched = {};              // job id -> {after, done, status, seen}
    var typedJobs = {};            // jobs started by a typed turn: their answer belongs in the thread
    var pendingWait = null;        // the thinking bubble for the current typed turn
    var pollTimer = 0;
    var polling = false;
    var ticks = 0;
    var busy = false;
    var sending = false;           // a typed turn is between the click and its job id
    var voiceOn = false;
    var voiceWaiting = false;      // the team asked by voice and has not been answered
    var typedAnswer = false;       // the user chose to answer that question by typing
    var previewMobile = false;
    var sessionId = readStudioSession();
    // The welcome/tour voice can create the first session after this view mounted.
    // Adopt it and render its thread; our own saveSessionId calls arrive here too and
    // fall out on the equality check.
    function adoptSession(event) {
      var next = parseInt(event && event.detail, 10) || null;
      if (next === sessionId) return;
      if (!next) { saveSessionId(null); return; }
      saveSessionId(next);
      openSession(next, { quiet: true, keepCanvas: true, keepPane: true,
                          keepCanvasIfEmpty: true });
    }
    window.addEventListener('ascend:chat-session', adoptSession);
    // Every visit to Create used to leave another listener behind.
    onCleanup(function () { window.removeEventListener('ascend:chat-session', adoptSession); });

    function setTab(name) {
      livePane.hidden = name !== 'live';
      previewPane.hidden = name !== 'preview';
      liveTab.className = 'studio-tab' + (name === 'live' ? ' active' : '');
      previewTab.className = 'studio-tab' + (name === 'preview' ? ' active' : '');
      tools.hidden = name !== 'preview';
    }

    function updateComposerState() {
      send.disabled = busy || (voiceWaiting && voiceOn && !typedAnswer);
      talk.disabled = busy;
      if (voiceWaiting && voiceOn) {
        answerHint.hidden = false;
        answerText.textContent = typedAnswer
          ? 'Typing the answer here continues the same thread. '
          : 'The team asked a question by voice. Answer there, or ';
        typeInstead.hidden = typedAnswer;
      } else {
        answerHint.hidden = true;
        answerText.textContent = '';
        typeInstead.hidden = true;
      }
    }

    function anyRunning() {
      return Object.keys(watched).some(function (key) {
        return !watched[key].done;
      });
    }

    function refreshBusy() {
      // Busy is "the team owes us an answer": a typed turn in flight, or any job still
      // running. Deriving it stops a finished poll from unlocking the composer while a
      // new send is still waiting for its job id.
      busy = sending || anyRunning();
      updateComposerState();
      syncCanvas();
    }

    // Simple mode: the chat has the room to itself until there is something to show.
    function syncCanvas() {
      if (!simple) return;
      var empty = !activeArtifact && !busy && !Object.keys(watched).length;
      layout.classList.toggle('canvas-empty', empty);
      chatHead.hidden = !activeArtifact;
    }

    function bubble(who, text) {
      var wrap = el('div', 'asst-msg ' + who);
      wrap.appendChild(who === 'them' ? richText(el('div', 'asst-body'), text)
                                      : el('div', 'asst-body', text));
      thread.appendChild(wrap);
      thread.scrollTop = thread.scrollHeight;
      return wrap;
    }

    function welcome() {
      thread.innerHTML = '';
      var card = el('div', 'asst-welcome');
      // Edit suggestions only make sense with a draft open; otherwise suggest
      // something to create.
      var editing = !!activeArtifact;
      card.appendChild(el('h3', null, editing ? 'What should we change?'
                                              : 'What would you like to make?'));
      card.appendChild(el('p', 'fine-print', editing
        ? 'Say what to change and the page on the right updates. If anything is ' +
          'unclear, you will be asked here.'
        : 'Describe it in your own words, or open something you already have with ' +
          '\u201cChoose\u2026\u201d above.'));
      var chips = el('div', 'asst-suggest');
      var fallback = editing
        ? ['Make the headline shorter', 'Move the sign-up form to the top',
           'Warmer tone, same structure']
        : starterIdeas(null);
      function paint(items) {
        chips.innerHTML = '';
        items.forEach(function (item) {
          var text = item.action_text || item.title || String(item);
          var button = el('button', 'asst-chip', item.title || text);
          if (item.why) button.title = item.why;
          button.onclick = function () {
            box.value = text;
            box.focus();
          };
          chips.appendChild(button);
        });
      }
      if (simple && !editing) {
        card.innerHTML = '';
        card.appendChild(el('h3', null, 'What would you like to make?'));
        card.appendChild(el('p', 'fine-print', 'Pick a starting point, or type your own ' +
          'request below.'));
        var starters = el('div', 'starter-cards');
        starters.setAttribute('data-tour', 'studio-starters');
        var STARTERS = [
          { icon: 'pen', title: 'A blog post', text: 'Share news, tips or a story with your customers.' },
          { icon: 'globe', title: 'An offer page', text: 'One page for one offer, with a way to sign up.' },
          { icon: 'mail', title: 'An email', text: 'A newsletter or a message to your customers.' }
        ];
        function paintStarters(ideas) {
          starters.innerHTML = '';
          STARTERS.forEach(function (item, i) {
            var button = el('button', 'starter-card');
            button.type = 'button';
            button.innerHTML = '<span class="starter-icon">' + icon(item.icon) + '</span>' +
              '<span class="starter-title">' + esc(item.title) + '</span>' +
              '<span class="starter-text">' + esc(item.text) + '</span>';
            button.onclick = function () {
              box.value = ideas[i] || item.title;
              box.focus();
              try { box.setSelectionRange(box.value.length, box.value.length); } catch (e) { /* old browser */ }
            };
            starters.appendChild(button);
          });
        }
        paintStarters(starterIdeas(null));
        studioProfile().then(function (prof) {
          if (starters.isConnected) paintStarters(starterIdeas(prof));
        });
        card.appendChild(starters);
        var again = el('div', 'starter-recent');
        card.appendChild(again);
        api('GET', '/api/deliverables?summary=1').then(function (d) {
          var rows = (d.deliverables || []).slice().sort(function (a, b) {
            return String(b.updated_at || '').localeCompare(String(a.updated_at || ''));
          }).slice(0, 3);
          if (!rows.length || !again.isConnected) return;
          again.appendChild(el('p', 'fine-print', 'Or continue with:'));
          rows.forEach(function (row) {
            var link = el('button', 'starter-recent-item');
            link.type = 'button';
            link.innerHTML = esc(row.title || 'Untitled') + ' <span class="fine-print">' +
              esc(kindLabel(row.kind) || 'Draft') + '</span>';
            link.onclick = function () {
              api('GET', '/api/deliverables/' + row.id).then(function (full) {
                if (full.deliverable) {
                  setArtifact(full.deliverable, { announce: false });
                  setTab('preview');
                  welcome();
                }
              }).catch(function (e) { toast(e.message, false); });
            };
            again.appendChild(link);
          });
        }).catch(function () { /* the cards are enough */ });
        addStatIdeas(card);
        thread.appendChild(card);
        return;
      }
      paint(fallback.map(function (text) { return { title: text, action_text: text }; }));
      if (!editing) {
        // Ideas about this business and this month read like the team knows them; the
        // generic three stay only until the profile arrives (or if it cannot).
        studioProfile().then(function (prof) {
          if (!chips.isConnected || activeArtifact) return;
          paint(starterIdeas(prof).map(function (text) {
            return { title: text, action_text: text };
          }));
        });
      }
      card.appendChild(chips);
      if (!editing) addStatIdeas(card);
      thread.appendChild(card);
    }

    // Ideas from the client's statistics under the starting points: what to make next
    // because of what the numbers say. A click only fills the composer.
    function addStatIdeas(card) {
      var slot = el('div', 'studio-ideas');
      card.appendChild(slot);
      loadStatIdeas().then(function (data) {
        if (!slot.isConnected || activeArtifact) return;
        // A client's Create page shows only ideas from their own numbers. The labelled
        // samples stay on Website visitors and Google search, where they explain an
        // empty page; here they pushed the box you type in below the fold.
        if (simple && !((data && data.ideas) || []).length) { slot.remove(); return; }
        slot.appendChild(ideasPanel(data, function (prompt) {
          box.value = prompt;
          box.focus();
          try { box.setSelectionRange(box.value.length, box.value.length); } catch (e) { /* old browser */ }
        }));
      });
    }

    function renderMessages(messages) {
      thread.innerHTML = '';
      if (!messages.length) { welcome(); return; }
      messages.forEach(function (message) {
        bubble(message.role === 'user' ? 'me' : 'them', message.content);
      });
      thread.scrollTop = thread.scrollHeight;
    }

    function thinking() {
      var node = el('div', 'asst-msg them think');
      var dots = el('span', 'think-dots');
      dots.appendChild(el('span'));
      dots.appendChild(el('span'));
      dots.appendChild(el('span'));
      node.appendChild(dots);
      var phase = el('span', 'think-phase', 'Thinking');
      node.appendChild(phase);
      var steps = el('div', 'think-steps');
      node.appendChild(steps);
      thread.appendChild(node);
      thread.scrollTop = thread.scrollHeight;
      return {
        phase: function (text) {
          phase.textContent = text;
          thread.scrollTop = thread.scrollHeight;
        },
        step: function (text) {
          steps.appendChild(el('div', 'done', '\u2713 ' + String(text).slice(0, 60)));
          thread.scrollTop = thread.scrollHeight;
        },
        done: function () {
          if (node.parentNode) node.parentNode.removeChild(node);
        }
      };
    }

    // ----- the thread's server session -----
    function saveSessionId(value) {
      // Remember it before writing: the write announces the change straight away, and
      // the listener above compares against sessionId. Assigning afterwards made that
      // check fail and the two functions call each other until the stack ran out
      // (seen when Ask for help started a chat while Create was open in the background).
      sessionId = parseInt(value, 10) || null;
      writeStudioSession(sessionId);
    }

    function renderSessions() {
      sessionList.innerHTML = '';
      if (!sessions.length) {
        sessionList.appendChild(el('p', 'asst-rail-empty',
          'No chats yet. Ask for something to start one.'));
        return;
      }
      sessions.forEach(function (item) {
        var button = el('button', 'asst-session' + (item.id === sessionId ? ' active' : ''));
        button.type = 'button';
        button.appendChild(el('span', 'asst-session-title', item.title || 'New chat'));
        var meta = shortTime(item.updated_at);
        if (item.message_count) {
          meta += ' \u00b7 ' + item.message_count + ' message' +
            (item.message_count === 1 ? '' : 's');
        }
        button.appendChild(el('span', 'asst-session-time', meta));
        button.onclick = function () { openSession(item.id); };
        sessionList.appendChild(button);
      });
    }

    function loadSessions() {
      return api('GET', '/api/assistant/sessions').then(function (d) {
        sessions = d.sessions || [];
        renderSessions();
        return sessions;
      }).catch(function () { return sessions; });
    }

    // The canvas belongs to the chat: opening one restores its draft, and leaving one
    // clears a page that belonged to the thread we left behind.
    function rememberDraft() {
      if (!sessionId || !activeArtifact) return;
      api('POST', '/api/assistant/sessions/' + sessionId + '/draft',
          { deliverable_id: activeArtifact.id })
        .catch(function () { /* the next turn names it again anyway */ });
    }

    function clearArtifact() {
      setArtifact(null, { keepHash: true });
      try { history.replaceState(null, '', '#/app/studio'); } catch (e) { /* blocked */ }
    }

    // Returns a promise that settles *after* the canvas decision, so the mount can ask
    // "did the chat name a page?" instead of racing a parallel request for the stored
    // draft. That race is why a refresh could show the page and then blank it.
    function openSession(target, opts) {
      opts = opts || {};
      if (busy) { toast('Let the team finish first', false); return Promise.resolve(null); }
      return api('GET', '/api/assistant/sessions/' + target).then(function (d) {
        var found = (d && d.session) || {};
        saveSessionId(found.id || target);
        renderMessages(d.messages || []);
        renderSessions();
        if (!opts.keepPane) {
          layout.setAttribute('data-pane', 'chat');
          markMobileTab('Chat');
        }
        if (opts.keepCanvas) return found;
        if (found.deliverable_id) {
          return api('GET', '/api/deliverables/' + found.deliverable_id).then(function (r) {
            if (r.deliverable) {
              setArtifact(r.deliverable, { keepHash: true, restore: true });
              setTab('preview');
            } else {
              clearArtifact();   // the draft was deleted since
            }
            return found;
          }).catch(function () { clearArtifact(); return found; });
        }
        // A chat that never named a page is not a reason to throw away the page on
        // screen: on a refresh the mount may be about to restore the last draft.
        if (!opts.keepCanvasIfEmpty) clearArtifact();
        return found;
      }).catch(function (e) {
        if (opts.quiet) {          // the remembered chat was deleted since last visit
          saveSessionId(null);
          welcome();
          return null;
        }
        toast(e.message, false);
        return null;
      });
    }

    function startNewChat() {
      if (busy) { toast('Let the team finish first', false); return; }
      // A new chat starts a new piece of work: no thread, and a blank canvas. The old
      // draft is untouched and still in the Library - it simply stops being the target.
      saveSessionId(null);
      loadSessions();
      renderMessages([]);
      clearArtifact();
      layout.setAttribute('data-pane', 'chat');
      markMobileTab('Chat');
      try { box.focus(); } catch (e) { /* not focusable yet */ }
    }

    function ensureSession() {
      var stored = readStudioSession();
      if (stored && stored !== sessionId) saveSessionId(stored);
      if (sessionId) return Promise.resolve(sessionId);
      return ensureChatSession().then(function (id) {
        if (id) saveSessionId(id);
        rememberDraft();         // a draft opened before the chat existed
        return id;
      });
    }

    // ----- the artifact on the canvas -----
    function artifactRef() {
      // The only thing the browser is allowed to name: kind and id. The server loads
      // the title and the content, and checks the draft belongs to this client. The
      // stored draft is the fallback so a voice opened before the canvas painted still
      // names the page this user was editing.
      if (activeArtifact) return { kind: 'deliverable', id: activeArtifact.id };
      return readStudioDraft();
    }

    function renderChip() {
      // An empty chat's welcome depends on whether a draft is open; repaint it when
      // that changes, but never touch a thread that already has messages.
      if (thread.children.length === 1 && thread.firstChild.className === 'asst-welcome') {
        welcome();
      }
      if (!activeArtifact) {
        chip.className = 'studio-chip empty';
        chip.textContent = 'Working on: nothing yet';
        return;
      }
      chip.className = 'studio-chip';
      chip.textContent = 'Working on: ' + (activeArtifact.title ||
        kindLabel(activeArtifact.kind) || 'draft');
    }

    function flashPreview() {
      previewHead.className = 'studio-preview-head studio-flash';
      setTimeout(function () { previewHead.className = 'studio-preview-head'; }, 1000);
    }

    function renderPreview(item, opts) {
      if (!item) {
        previewTitle.textContent = 'Pick up where you left off';
        previewMeta.textContent = 'Or ask for something new in the chat.';
        frame.hidden = true;
        renderedContent = '';
        paintRecentWork();
        return;
      }
      frame.hidden = false;
      recentWork.hidden = true;
      previewTitle.textContent = 'Page #' + item.id + ' \u00b7 ' +
        (item.title || 'untitled');
      previewMeta.textContent = [item.kind, item.status,
        item.updated_at ? 'updated ' + shortTime(item.updated_at) : '']
        .filter(Boolean).join(' \u00b7 ');
      var content = item.content || '';
      if (content !== renderedContent) {
        renderedContent = content;
        frame.srcdoc = content ||
          '<p style="font-family:system-ui;padding:24px;color:#667">' +
          'Nothing to preview yet.</p>';
        if (opts && opts.flash) flashPreview();
      }
    }

    function paintRecentWork() {
      recentWork.hidden = false;
      recentWork.innerHTML = '';
      recentWork.appendChild(el('p', 'fine-print', 'Loading your recent work\u2026'));
      api('GET', '/api/deliverables?summary=1').then(function (d) {
        if (activeArtifact) return;
        var rows = (d.deliverables || []).slice().sort(function (a, b) {
          return String(b.updated_at || '').localeCompare(String(a.updated_at || ''));
        }).slice(0, 4);
        recentWork.innerHTML = '';
        if (!rows.length) {
          recentWork.appendChild(el('p', 'muted',
            'Nothing made yet. Ask for a page, a post or an email and you can watch it ' +
            'being built here.'));
          return;
        }
        rows.forEach(function (row) {
          var button = el('button', 'studio-recent-item');
          button.type = 'button';
          button.innerHTML = '<span class="studio-recent-title">' + esc(row.title || 'Untitled') +
            '</span><span class="fine-print">' + esc(kindLabel(row.kind) || 'Draft') +
            ' \u00b7 ' + esc(row.status === 'published' ? 'Live' : 'Draft') +
            (row.updated_at ? ' \u00b7 ' + esc(shortTime(row.updated_at)) : '') + '</span>';
          button.onclick = function () {
            button.disabled = true;
            api('GET', '/api/deliverables/' + row.id).then(function (full) {
              if (full.deliverable) setArtifact(full.deliverable, { announce: true });
            }).catch(function (e) {
              button.disabled = false;
              toast(e.message, false);
            });
          };
          recentWork.appendChild(button);
        });
      }).catch(function () { recentWork.hidden = true; });
    }

    function setArtifact(item, opts) {
      opts = opts || {};
      var changed = (item && item.id) !== (activeArtifact && activeArtifact.id);
      activeArtifact = item || null;
      syncCanvas();
      // Remember it outside the view: the route can be torn down at any moment, and a
      // reload or a tab switch must land back on this page.
      if (changed) writeStudioDraft(activeArtifact);
      renderChip();
      renderPreview(activeArtifact, opts);
      paintVariants(activeArtifact);
      if (activeArtifact && !opts.keepHash) {
        try {
          // replaceState, never location.hash: a hashchange re-renders the whole shell
          // and would take the thread and the docked voice panel with it.
          history.replaceState(null, '', '#/app/studio/deliverable/' + activeArtifact.id);
        } catch (e) { /* a blocked history call must not break the canvas */ }
      }
      // The chat is about whatever the canvas shows, so reopening it restores this page.
      // This runs on a restore too: opening a draft from Library and then reloading used to
      // lose the link, because only a *change* was ever recorded on the session.
      if (activeArtifact && changed) rememberDraft();
      if (opts.announce && activeArtifact) {
        toast(simple ? 'Opened ' + (activeArtifact.title || 'your page') : 'Draft #' + activeArtifact.id + ' is on the canvas', true);
      }
    }

    var variantKey = '';
    function paintVariants(item) {
      var key = item ? [item.id, item.variant_group || '', item.updated_at || ''].join('|') : '';
      if (key === variantKey) return;
      variantKey = key;
      tryVersions.hidden = !item || !!item.variant_group;
      if (!item || !item.variant_group) {
        variantBar.hidden = true;
        variantBar.innerHTML = '';
        return;
      }
      api('GET', '/api/deliverables/' + item.id + '/variants').then(function (d) {
        if (!activeArtifact || activeArtifact.id !== item.id) return;
        var rows = d.variants || [];
        variantBar.innerHTML = '';
        if (rows.length < 2) { variantBar.hidden = true; return; }
        variantBar.hidden = false;
        variantBar.appendChild(el('span', 'studio-variants-label',
          rows.length + ' versions to choose from'));
        rows.forEach(function (row) {
          var on = row.id === item.id;
          var chip = el('button', 'variant-chip' + (on ? ' active' : ''),
            'Version ' + (row.variant_label || '?'));
          chip.type = 'button';
          chip.setAttribute('aria-pressed', on ? 'true' : 'false');
          chip.onclick = function () {
            if (on) return;
            chip.disabled = true;
            api('GET', '/api/deliverables/' + row.id).then(function (full) {
              if (full.deliverable) setArtifact(full.deliverable);
            }).catch(function (e) {
              chip.disabled = false;
              toast(e.message, false);
            });
          };
          variantBar.appendChild(chip);
        });
        if (!canAdmin(state.user)) return;
        var keep = el('button', 'btn btn-primary btn-sm',
          'Keep version ' + (item.variant_label || 'this'));
        keep.type = 'button';
        keep.onclick = function () {
          if (!window.confirm('Keep version ' + (item.variant_label || '') +
              ' and delete the other versions?')) return;
          keep.disabled = true;
          api('POST', '/api/deliverables/' + item.id + '/keep').then(function (r) {
            toast('Kept version ' + (item.variant_label || '') + '.', true);
            if (r.deliverable) setArtifact(r.deliverable, { flash: true });
          }).catch(function (e) {
            keep.disabled = false;
            toast(e.message, false);
          });
        };
        variantBar.appendChild(keep);
      }).catch(function () { variantBar.hidden = true; });
    }

    tryVersions.onclick = function () {
      if (!activeArtifact) return;
      box.value = 'Make two more versions of "' + (activeArtifact.title || 'this') +
        '" (B and C) with a different angle each, so I can compare them and keep one.';
      box.focus();
      try { box.setSelectionRange(box.value.length, box.value.length); } catch (e) { /* old browser */ }
    };

    function refreshArtifact() {
      if (!activeArtifact) return;
      var wanted = activeArtifact.id;
      api('GET', '/api/deliverables/' + wanted).then(function (d) {
        var fresh = d.deliverable;
        // The canvas may have moved on to the run's new draft while this was loading;
        // reopening the old page here is how a new preview got replaced by the old one.
        if (!fresh || !activeArtifact || activeArtifact.id !== wanted) return;
        var changed = (fresh.content || '') !== (activeArtifact.content || '');
        setArtifact(fresh, { flash: changed, restore: true });
      }).catch(function () { /* deleted or unreachable: leave what is on screen */ });
    }

    // ----- watching the run -----
    function ensurePolling() {
      if (pollTimer) return;
      pollTimer = setInterval(pollOnce, 1500);
      onCleanup(function () {
        if (pollTimer) { clearInterval(pollTimer); pollTimer = 0; }
      });
    }

    function stopPolling() {
      if (!pollTimer) return;
      clearInterval(pollTimer);
      pollTimer = 0;
    }

    function watchJob(jobId) {
      var jobKey = Number(jobId);
      if (!jobKey) return;
      if (!watched[jobKey]) {
        watched[jobKey] = { after: 0, done: false, status: 'queued', seen: {},
                            suggested: false };
      }
      setTab('live');
      ensurePolling();
      renderWatched();
      pollOnce();
    }

    function renderWatched() {
      syncCanvas();
      var ids = Object.keys(watched);
      if (!ids.length) {
        liveSummary.textContent =
          'Nothing in progress. Ask for something and you can watch it being made here.';
        return;
      }
      liveSummary.textContent = 'Following ' + ids.map(function (key) {
        return '#' + key + ' ' + (watched[key].status || 'queued');
      }).join(' \u00b7 ');
    }

    function pollJob(jobId) {
      var watch = watched[jobId];
      if (!watch || watch.done) return Promise.resolve();
      return api('GET', '/api/jobs/' + jobId + '/events?after=' + watch.after)
        .then(function (d) {
          (d.events || []).forEach(function (ev) {
            watch.after = Math.max(watch.after, Number(ev.seq) || 0);
            handleEvent(jobId, ev);
          });
          var job = d.job || {};
          if (job.status) watch.status = String(job.status);
          if (['done', 'failed', 'cancelled'].indexOf(job.status) === -1) return;
          watch.done = true;
          if (job.status === 'done') {
            // The work saved; the page is what the user wants to see next - unless the
            // team asked a question, in which case the card on the Live tab is the thing
            // they need in front of them.
            if (activeArtifact && !watch.askedQuestion) setTab('preview');
          } else {
            appendLive(jobId, {
              source: 'system', type: 'error',
              content: job.error || 'The job stopped before it finished.'
            });
          }
          // A run writes its drafts itself; look for them by job id, never by title.
          refreshOutputs(jobId);
          refreshArtifact();
          if (!watch.suggested) {
            watch.suggested = true;
            refreshSuggestionBar(jobId);
          }
          if (pendingWait && typedJobs[jobId]) {
            pendingWait.done();
            pendingWait = null;
          }
        })
        .catch(function () { /* one failed poll is not a reason to tear the canvas down */ });
    }

    function pollOnce() {
      if (polling) return;
      var ids = Object.keys(watched);
      if (!ids.length) { stopPolling(); return; }
      polling = true;
      ticks += 1;
      var chain = Promise.resolve();
      ids.forEach(function (key) {
        chain = chain.then(function () { return pollJob(Number(key)); });
      });
      chain.then(function () {
        polling = false;
        renderWatched();
        if (!anyRunning()) stopPolling();
        refreshBusy();
        // A save can land mid-run: re-read the open draft so an in-place edit shows up
        // while the team is still working, not only when the job finishes.
        if (activeArtifact && anyRunning()) refreshArtifact();
      }).catch(function () { polling = false; });
      if (ticks % 2 === 0) refreshApprovals();
    }

    function appendLive(jobId, ev) {
      var row = el('div', 'studio-event type-' + (ev.type || 'system'));
      row.appendChild(el('span', 'studio-event-head',
        '#' + jobId + ' \u00b7 ' + (ev.source || 'system') + ' \u00b7 ' + (ev.type || '')));
      row.appendChild(el('div', 'studio-event-body', String(ev.content || '').slice(0, 2000)));
      liveLog.appendChild(row);
      while (liveLog.children.length > 250) liveLog.removeChild(liveLog.firstChild);
      liveLog.scrollTop = liveLog.scrollHeight;
    }

    function handleEvent(jobId, ev) {
      appendLive(jobId, ev);
      if (/^Usage: /.test(ev.content || '')) refreshCredits();
      if (ev.source === 'Manager' && ev.type === 'tool' && pendingWait) {
        pendingWait.step(String(ev.content || '').replace(/_/g, ' '));
      }
      if (ev.source === 'Manager' && ev.type === 'message' && typedJobs[jobId] && ev.content) {
        if (pendingWait) { pendingWait.done(); pendingWait = null; }
        bubble('them', ev.content);
      }
      if (ev.source === 'Manager' && ev.type === 'child_job') {
        try {
          var link = JSON.parse(ev.content || '{}');
          if (link.job_id) watchJob(link.job_id);
        } catch (e) { /* a malformed link is not worth a toast */ }
      }
      if (ev.source === 'Manager' && ev.type === 'question') {
        var questions = [];
        try { questions = JSON.parse(ev.content || '[]'); } catch (e) { questions = []; }
        if (watched[jobId]) watched[jobId].askedQuestion = true;
        if (pendingWait) { pendingWait.done(); pendingWait = null; }
        if (questions.length) showQuestions(questions);
        // A spoken session owns the answer: the composer steps aside until the user
        // either answers out loud or chooses to type it. Only the Manager asks, and it
        // asks on the job the Studio is following.
        voiceWaiting = voiceOn;
        typedAnswer = false;
        updateComposerState();
      }
      if (ev.source === 'Manager' && ev.type === 'build') {
        var info = {};
        try { info = JSON.parse(ev.content || '{}'); } catch (e) { info = {}; }
        if (info.build_id) showBuildCard(thread, info.build_id);
      }
      if (ev.type === 'tool_result' &&
          (String(ev.content || '').indexOf('save_deliverable') === 0 ||
           String(ev.content || '').indexOf('save_social_plan') === 0)) {
        refreshOutputs(jobId);
      }
    }

    function refreshOutputs(jobId) {
      api('GET', '/api/deliverables?job_id=' + jobId).then(function (d) {
        var rows = d.deliverables || [];
        if (!rows.length) return;
        var watch = watched[jobId];
        rows.forEach(function (row) {
          var isOpen = activeArtifact && activeArtifact.id === row.id;
          var seen = watch && watch.seen[row.id];
          if (watch) watch.seen[row.id] = true;
          if (!isOpen) {
            if (seen) return;
            // The user asked for a different page, or the run produced its first one:
            // the canvas follows the work instead of asking which draft is meant.
            setArtifact(row, { announce: true });
            setTab('preview');
          } else {
            // Refreshing the open draft on every save is the point of the canvas.
            setArtifact(row, { flash: true });
          }
        });
      }).catch(function () { /* a draft that cannot be listed yet is not an error */ });
    }

    function showQuestions(questions) {
      var card = el('div', 'panel-card studio-question');
      card.appendChild(el('strong', null, 'The team needs a little more'));
      var inputs = questions.map(function (question) {
        card.appendChild(el('p', 'fine-print', String(question)));
        var input = el('input');
        card.appendChild(input);
        return input;
      });
      var reply = el('button', 'btn btn-primary btn-sm', 'Send answers');
      reply.onclick = function () {
        var parts = inputs.map(function (input, index) {
          var text = (input.value || '').trim();
          return text ? questions[index] + ' ' + text : '';
        }).filter(function (part) { return part; });
        if (!parts.length) { toast('Answer at least one question', false); return; }
        if (card.parentNode) card.parentNode.removeChild(card);
        voiceWaiting = false;
        typedAnswer = false;
        updateComposerState();
        box.value = parts.join(' ');
        sendTurn();
      };
      card.appendChild(reply);
      liveLog.appendChild(card);
      liveLog.scrollTop = liveLog.scrollHeight;
    }

    function refreshApprovals() {
      var ids = Object.keys(watched).map(Number);
      if (!ids.length) return;
      api('GET', '/api/approvals?status=pending').then(function (d) {
        approvalsHost.innerHTML = '';
        if (d.dry_run) return;
        var rows = (d.approvals || []).filter(function (approval) {
          return approval.job_id == null || ids.indexOf(Number(approval.job_id)) !== -1;
        });
        if (!rows.length) return;
        var card = el('div', 'panel-card');
        card.appendChild(el('strong', null, 'Waiting for your approval'));
        rows.forEach(function (approval) {
          var row = el('div', 'approval-row');
          row.appendChild(el('div', null, approval.tool + ' - ' + approval.summary));
          var buttons = el('div', 'card-actions');
          var yes = el('button', 'btn btn-primary btn-sm', 'Approve');
          yes.onclick = function () { decide(approval.id, 'approve'); };
          var no = el('button', 'btn btn-danger btn-sm', 'Deny');
          no.onclick = function () { decide(approval.id, 'deny'); };
          buttons.appendChild(yes);
          buttons.appendChild(no);
          row.appendChild(buttons);
          card.appendChild(row);
        });
        approvalsHost.appendChild(card);
      }).catch(function () { /* approvals are best-effort on this screen */ });
    }

    function decide(approvalId, decision) {
      api('POST', '/api/approvals/' + approvalId + '/' + decision)
        .then(function () { toast('Recorded', true); refreshApprovals(); })
        .catch(function (e) { toast(e.message, false); });
    }

    function sendTurn() {
      var text = (box.value || '').trim();
      if (!text) { toast('Say what you want first', false); return; }
      if (busy) return;
      if (voiceWaiting && voiceOn && !typedAnswer) {
        // The voice owns the answer; the hint's button is the one-way door out of that.
        toast('The team asked by voice - answer there, or press Type the answer.', false);
        return;
      }
      box.value = '';
      box.style.height = 'auto';
      var hello = thread.querySelector('.asst-welcome');
      if (hello && hello.parentNode) hello.parentNode.removeChild(hello);
      bubble('me', text);
      sending = true;
      refreshBusy();
      voiceWaiting = false;
      typedAnswer = false;
      updateComposerState();
      pendingWait = thinking();
      var active = sessionId || readStudioSession();
      if (active && active !== sessionId) saveSessionId(active);
      var payload = { message: text };
      if (active) payload.session_id = active;
      else payload.create_session = true;
      var artifact = artifactRef();
      if (artifact) payload.artifact = artifact;
      function postTurn(data, retried) {
        return api('POST', '/api/manager/chat', data).then(function (d) {
          if (d.session_id) saveSessionId(d.session_id);
          typedJobs[d.job_id] = true;
          if (pendingWait) pendingWait.phase('Reading the draft\u2026');
          watchJob(d.job_id);
          loadSessions();          // a first turn titles the chat and puts it in the rail
          sending = false;
          refreshBusy();
        }).catch(function (e) {
          if (!retried && e.status === 404 && e.message === 'That chat was not found') {
            // The chat was deleted in another tab or by a workspace cleanup. A new
            // session keeps this turn instead of losing the thread on a dead id.
            saveSessionId(null);
            return ensureChatSession().then(function (id) {
              if (id) data.session_id = id;
              else { delete data.session_id; data.create_session = true; }
              return postTurn(data, true);
            });
          }
          throw e;
        });
      }
      postTurn(payload, false).catch(function (e) {
        sending = false;
        if (pendingWait) { pendingWait.done(); pendingWait = null; }
        bubble('them', e.message);
        refreshBusy();
      });
    }

    function pickArtifact() {
      api('GET', '/api/deliverables').then(function (d) {
        var rows = (d.deliverables || []).slice(0, 60);
        if (!rows.length) { toast(simple ? 'Nothing made yet. Ask for something first.' : 'No drafts yet - ask the team for one', false); return; }
        var options = rows.map(function (row) {
          return {
            value: String(row.id),
            label: '#' + row.id + ' \u00b7 ' + (row.title || 'untitled') +
                   ' (' + row.kind + ', ' + row.status + ')'
          };
        });
        formModal(simple ? 'Open something you made' : 'Open a draft in the Studio', [
          { name: 'draft', label: simple ? 'What to open' : 'Draft', type: 'select', options: options,
            value: activeArtifact ? String(activeArtifact.id) : options[0].value }
        ], function (data, fail, ok) {
          var chosen = rows.filter(function (row) {
            return String(row.id) === String(data.draft);
          })[0];
          if (!chosen) { fail(simple ? 'Choose what to open' : 'Choose a draft'); return; }
          ok();
          setArtifact(chosen, { announce: true });
          setTab('preview');
        });
      }).catch(function (e) { toast(e.message, false); });
    }

    chip.onclick = pickArtifact;
    pick.onclick = pickArtifact;
    newChat.onclick = startNewChat;
    liveTab.onclick = function () { setTab('live'); };
    previewTab.onclick = function () { setTab('preview'); };
    widthToggle.onclick = function () {
      previewMobile = !previewMobile;
      previewPane.className = 'studio-preview' + (previewMobile ? ' mobile' : '');
      widthToggle.textContent = previewMobile ? (simple ? 'Computer view' : 'Desktop') : (simple ? 'Phone view' : 'Mobile');
    };
    refresh.onclick = function () { refreshArtifact(); };
    openFull.onclick = function () {
      if (!activeArtifact) { toast(simple ? 'Open something first' : 'Open a draft first', false); return; }
      previewDeliverable(activeArtifact);
    };
    send.onclick = sendTurn;

    box.addEventListener('keydown', function (event) {
      if (event.key === 'Enter' && !event.shiftKey) {
        event.preventDefault();
        sendTurn();
      }
    });
    box.addEventListener('input', function () {
      box.style.height = 'auto';
      box.style.height = Math.min(160, box.scrollHeight || 48) + 'px';
    });

    // ----- voice, docked into the left pane -----
    talk.onclick = function () {
      if (!window.AscendVoice) { toast('The voice client did not load.', false); return; }
      if (window.AscendVoice.running()) { window.AscendVoice.restore(); return; }
      if (busy) return;
      // The voice is the same thread as typing: it must start from the active session,
      // not a fresh Manager prompt. The voice client persists each final turn into it.
      ensureSession().then(function (studioSession) {
        if (!studioSession) { toast('The chat could not be started.', false); return; }
        voiceHost.hidden = false;
        window.AscendVoice.open({
          page: 'studio',
          source: 'studio',
          host: voiceHost,
          compact: true,
          sessionId: studioSession,
          onSession: function (id) { saveSessionId(id); },
          // Read by the voice when it delegates, so "make it warmer" means the page on
          // screen even if the user picked another draft mid-sentence.
          getContext: artifactRef,
          onState: function (phase, label) {
            voiceOn = ['connecting', 'listening', 'thinking', 'speaking'].indexOf(phase) !== -1;
            voiceNote.textContent = voiceOn ? 'Voice: ' + label : '';
            if (!voiceOn) { voiceWaiting = false; typedAnswer = false; }
            updateComposerState();
          },
          onTurn: function (turn) {
            bubble(turn.role === 'user' ? 'me' : 'them', turn.text);
            loadSessions();       // the voice client saved the turn to the session
          },
          onJob: function (jobId) {
            voiceWaiting = false;
            typedAnswer = false;
            watchJob(jobId);
          },
          onClose: function () {
            voiceOn = false;
            voiceWaiting = false;
            typedAnswer = false;
            voiceHost.hidden = true;
            voiceNote.textContent = '';
            updateComposerState();
          }
        });
      });
    };

    api('GET', '/api/voice/status').then(function (s) {
      voiceStatusCache = Promise.resolve(!!(s && s.available && window.AscendVoice));
      if (!s.available) {
        // A client who has used today's minutes should know why Talk is gone. A
        // workspace where voice was never set up gets no permanent warning under the
        // main input: typing works, and the operator sees the real reason.
        if (isOwner(state.user) || /minute/i.test(s.reason || '')) {
          voiceNote.textContent = s.reason;
        }
        return;
      }
      talk.style.display = '';
      voiceNote.textContent = (s.voice ? 'Voice: ' + s.voice + ' \u00b7 '
                                       : 'Voice ready \u00b7 ') +
        s.remaining_minutes + ' min left today';
    }).catch(function () { /* no voice is not an error worth a toast */ });

    onCleanup(function () {
      stopPolling();
      if (window.AscendVoice && window.AscendVoice.phase &&
          window.AscendVoice.phase() !== 'idle') {
        window.AscendVoice.stop();
      }
    });

    // ----- first paint -----
    renderChip();
    renderPreview(null);
    renderWatched();
    renderSessions();
    // Nothing is running on a fresh mount, so open on Preview: it lists recent work to
    // pick up. Starting a job switches to Progress by itself.
    setTab('preview');
    updateComposerState();
    var sessionsReady = loadSessions();

    // A deep link to a draft or a job owns the canvas; restoring the last chat must not
    // pull a different page over it.
    var deepLinked = (kind === 'deliverable' && id) || (kind === 'job' && id);

    function restoreStoredDraft() {
      var remembered = readStudioDraft();
      if (!remembered) return Promise.resolve(false);
      return api('GET', '/api/deliverables/' + remembered.id).then(function (d) {
        if (!d.deliverable) throw new Error('gone');
        setArtifact(d.deliverable, { restore: true });
        setTab('preview');
        return true;
      }).catch(function () { writeStudioDraft(null); return false; });
    }

    // Order: deep link -> the chat's own draft -> this browser's last draft -> the newest
    // chat for this client. The last two are what make a refresh land where it was: a chat
    // that named no page no longer clears the canvas, and a stored chat that has since
    // gone falls back to the client's most recent one instead of a blank thread.
    function openChatForMount() {
      if (sessionId) {
        return openSession(sessionId, { keepCanvas: !!deepLinked, keepPane: true,
                                        quiet: true, keepCanvasIfEmpty: true });
      }
      welcome();
      return Promise.resolve(null);
    }

    if (kind === 'deliverable' && id) {
      api('GET', '/api/deliverables/' + encodeURIComponent(id)).then(function (d) {
        if (!d.deliverable) throw new Error('That draft was not found.');
        setArtifact(d.deliverable, { keepHash: true, restore: true });
        setTab('preview');
        layout.setAttribute('data-pane', 'canvas');
        markMobileTab('Preview');
      }).catch(function (e) { toast(e.message, false); });
    } else if (kind === 'job' && id) {
      layout.setAttribute('data-pane', 'canvas');
      markMobileTab('Live');
      watchJob(Number(id));
    }

    openChatForMount().then(function (opened) {
      if (opened) return null;
      return sessionsReady.then(function (list) {
        var newest = (list || [])[0];
        if (!newest || String(newest.id) === String(sessionId)) return null;
        return openSession(newest.id, { keepCanvas: !!deepLinked, keepPane: true,
                                        quiet: true, keepCanvasIfEmpty: true });
      });
    }).then(function () {
      if (deepLinked || activeArtifact) return null;
      return restoreStoredDraft();
    });

    return container;
  }


  // ---------- Usage: what the team spent, and on what ----------
  // The client's own meter. The operator's cross-client screen is separate, because it
  // owns the rate card and the credits themselves.
  function usageKind(kind) {
    var labels = { model: 'Assistant', voice: 'Voice', image: 'Image', video: 'Video' };
    return labels[kind] || kind || 'Activity';
  }

  function viewUsage() {
    var container = el('div', 'container');
    var head = el('div', 'page-head');
    var owner = isOwner(state.user);
    // Credits only. The dollar price of a credit is the operator's business, and it is
    // deliberately absent from this screen and from a client's payload. Technical
    // token/model detail is operator-only too; a client sees what the work cost.
    head.innerHTML = owner
      ? '<div><h2>Usage</h2><p class="muted">What the team has used, in credits. ' +
        'Cached input costs less than fresh input, so a cached prompt is cheaper to run.' +
        '</p></div>'
      : '<div><h2>Credits</h2><p class="muted">Your AI team uses credits when it writes, ' +
        'builds pages or answers in your chatbot.</p></div>';
    var range = el('select', 'range-select');
    range.setAttribute('aria-label', 'Time period');
    range.innerHTML = '<option value="7">Last 7 days</option>' +
      '<option value="30" selected>Last 30 days</option>' +
      '<option value="90">Last 90 days</option>';
    head.appendChild(range);
    container.appendChild(head);
    var body = el('div');
    container.appendChild(body);

    function load() {
      api('GET', '/api/usage?days=' + encodeURIComponent(range.value)).then(function (d) {
        body.innerHTML = '';
        var card = el('div', 'panel-card usage-head');
        if (owner) {
          card.appendChild(el('div', 'usage-balance',
            d.balance === null || d.balance === undefined
              ? 'No credits yet' : fmtCredits(d.balance) + ' credits'));
          card.appendChild(el('p', 'muted', [
            'Plan ' + (d.plan || 'standard'),
            d.allowance ? fmtCredits(d.allowance) + ' credits a month' : 'no monthly allowance',
            'enforcement: ' + (d.enforce || 'shadow')
          ].join(' \u00b7 ')));
          if (d.low) {
            card.appendChild(el('p', 'form-error',
              'Low balance. Once enforcement is on, new work is refused at zero.'));
          }
        } else {
          clientCreditSummary(card, d);
        }
        body.appendChild(card);

        if (owner && (d.missing_rates || []).length) {
          var warn = el('div', 'panel-card mt');
          warn.appendChild(el('h3', null, 'Unpriced models'));
          warn.appendChild(el('p', 'muted', 'These calls are recorded but not priced. ' +
            'An operator adds them in Platform \u2192 Usage \u2192 Rate card.'));
          d.missing_rates.slice(0, 8).forEach(function (row) {
            warn.appendChild(el('div', 'fine-print',
              (row.provider || '?') + ' / ' +
              (row.model_returned || row.model_configured || '?') +
              ' \u00b7 ' + (row.calls || 0) + ' call(s)'));
          });
          body.appendChild(warn);
        }

        var summary = el('div', 'panel-card mt');
        summary.appendChild(el('h3', null,
          owner ? 'Spend by model and agent' : 'Where your credits went'));
        var rows = d.rows || [];
        if (!rows.length) {
          summary.appendChild(el('p', 'muted', 'Nothing has been spent in this period.'));
        } else {
          // A client payload has no provider or model (stripped server-side); the
          // operator does. The client table is deliberately shorter: activity, team,
          // calls and credits only.
          var named = owner && rows.some(function (row) { return !!(row.provider || row.model); });
          var table = el('table', 'table');
          table.innerHTML = owner
            ? '<thead><tr><th>Where</th><th>Agent</th><th>Calls</th>' +
              '<th>Input (cached)</th><th>Output</th><th>Credits</th></tr></thead>'
            : '<thead><tr><th>Activity</th><th>Team</th><th>Calls</th>' +
              '<th>Credits</th></tr></thead>';
          var tbody = el('tbody');
          rows.forEach(function (row) {
            var tr = el('tr');
            var where = '<td><span class="badge">' + esc(usageKind(row.kind)) + '</span>' +
              (named ? ' ' + esc(row.provider || '') +
                (row.model ? ' \u00b7 ' + esc(row.model) : '') : '') + '</td>';
            var team = '<td>' + esc(row.label || '-') + '</td>' +
              '<td>' + esc(row.calls || 0) + '</td>';
            var credits = '<td>' + (row.unpriced && owner
              ? '<span class="badge badge-queued">unpriced</span> '
              : '') + esc(fmtCredits(row.credits)) + '</td>';
            tr.innerHTML = owner
              ? where + team +
                '<td>' + esc(row.input_uncached || 0) +
                (row.input_cached ? ' <span class="muted">(' + esc(row.input_cached) +
                  ' cached)</span>' : '') + '</td>' +
                '<td>' + esc(row.output_tokens || 0) + '</td>' + credits
              : where + team + credits;
            tbody.appendChild(tr);
          });
          table.appendChild(tbody);
          summary.appendChild(table);
        }
        body.appendChild(summary);

        var recent = el('div', 'panel-card mt');
        recent.appendChild(el('h3', null, owner ? 'Recent calls' : 'Latest charges'));
        var items = d.recent || [];
        if (!items.length) {
          recent.appendChild(el('p', 'muted', 'No activity yet.'));
        } else {
          var showModel = owner && items.some(function (item) {
            return !!(item.model_returned || item.model_configured);
          });
          var list = el('table', 'table');
          list.innerHTML = owner
            ? '<thead><tr><th>When</th><th>Kind</th>' +
              (showModel ? '<th>Model</th>' : '') +
              '<th>Agent</th><th>Credits</th></tr></thead>'
            : '<thead><tr><th>When</th><th>Activity</th><th>Team</th>' +
              '<th>Credits</th></tr></thead>';
          var listBody = el('tbody');
          items.forEach(function (item) {
            var tr = el('tr');
            var when = '<td class="muted">' +
              esc(shortTime(item.created_at)) + '</td>';
            var credits = '<td>' + (item.credits_milli === null && owner
              ? '<span class="badge badge-queued">unpriced</span>'
              : esc(fmtCredits((item.credits_milli || 0) / 1000))) + '</td>';
            tr.innerHTML = when +
              '<td>' + esc(usageKind(item.kind)) + '</td>' +
              (showModel ? '<td>' + esc(item.model_returned || item.model_configured || '-') +
                '</td>' : '') +
              '<td>' + esc(item.label || '-') + '</td>' + credits;
            listBody.appendChild(tr);
          });
          list.appendChild(listBody);
          recent.appendChild(list);
        }
        body.appendChild(recent);
      }).catch(function (e) {
        body.innerHTML = '<p class="form-error">' + esc(e.message) + '</p>';
      });
    }
    range.onchange = load;
    load();
    return container;
  }

  // A client's balance in one sentence: what is left, what this month used, and what
  // happens next. Plan names and enforcement modes are the operator's vocabulary.
  function clientCreditSummary(card, d) {
    var balance = d.balance;
    var allowance = Number(d.allowance || 0);
    var spent = Number(d.spent || 0);
    var tank = allowance > 0 ? allowance : Number(d.added || 0);
    if (balance === null || balance === undefined) {
      card.appendChild(el('div', 'usage-balance', 'No credits used yet'));
      card.appendChild(el('p', 'muted',
        'Nothing has been charged to your account. An Ascend specialist will add credits when ' +
        'your AI team starts working.'));
      return;
    }
    card.appendChild(el('div', 'usage-balance',
      fmtCredits(Math.max(0, balance)) + ' credits left'));
    var line = tank > 0
      ? 'You have used ' + fmtCredits(spent) + ' of ' + fmtCredits(tank) + ' credits this month.'
      : 'You have used ' + fmtCredits(spent) + ' credits this month.';
    card.appendChild(el('p', 'muted', line + ' ' + (allowance > 0
      ? 'Your monthly credits top up at the start of each month.'
      : 'An Ascend specialist adds credits to your account.')));
    if (tank > 0) {
      var bar = el('div', 'meter-bar');
      bar.setAttribute('role', 'progressbar');
      bar.setAttribute('aria-label', 'Credits used this month');
      bar.setAttribute('aria-valuemin', '0');
      bar.setAttribute('aria-valuemax', String(tank));
      bar.setAttribute('aria-valuenow', String(Math.max(0, Math.min(spent, tank))));
      bar.innerHTML = '<span style="width:' +
        Math.max(0, Math.min(100, Math.round(100 * spent / tank))) + '%"></span>';
      card.appendChild(bar);
    }
    if (d.low || balance <= 0) {
      var hard = d.enforce === 'hard';
      var warn = el('div', 'usage-warning');
      warn.setAttribute('role', 'status');
      warn.textContent = balance <= 0
        ? (hard ? 'You have run out of credits, so new AI work is paused. ' +
                  'Ask an Ascend specialist to add more.'
                : 'You have used all your credits. Ask an Ascend specialist to add more so ' +
                  'your AI team can keep working.')
        : 'You are running low on credits. Ask an Ascend specialist to add more before you run out.';
      card.appendChild(warn);
    }
  }

  function grantCreditsModal(org, onSaved) {
    formModal('Add credits to ' + org.name, [
      { name: 'credits', label: 'Credits', help: 'Negative corrects a balance.' },
      { name: 'note', label: 'Note', placeholder: 'why' }
    ], function (data, fail, ok) {
      api('POST', '/api/orgs/' + org.id + '/credits', {
        credits: data.credits, note: data.note
      }).then(function (res) {
        ok();
        toast('Balance now ' + fmtCredits(res.balance) + ' credits', true);
        if (onSaved) onSaved(res);
      }).catch(function (e) { fail(e.message); });
    });
  }


  // ---------- Platform usage: every client's balance, and the price list ----------
  function viewPlatformUsage() {
    var container = el('div', 'container');
    var head = el('div', 'page-head');
    head.innerHTML = '<div><h2>Usage</h2><p class="muted">Every client\u2019s balance, ' +
      'the rate card in dollars, and the models nobody has priced yet.</p></div>';
    var grant = el('button', 'btn btn-ghost', 'Grant monthly now');
    grant.onclick = function () {
      grant.disabled = true;
      api('POST', '/api/usage/grant-monthly', {}).then(function (d) {
        toast('Granted ' + d.granted + ' client(s)', true);
        load();
      }).catch(function (e) { toast(e.message, false); })
        .finally(function () { grant.disabled = false; });
    };
    head.appendChild(grant);
    container.appendChild(head);
    var body = el('div');
    container.appendChild(body);

    function reconForm() {
      formModal('Reconcile a month', [
        { name: 'provider', label: 'Provider', placeholder: 'deepseek' },
        { name: 'period', label: 'Month', placeholder: '2026-11',
          value: new Date().toISOString().slice(0, 7) },
        { name: 'billed_usd', label: 'Billed ($)', placeholder: '12.34' },
        { name: 'note', label: 'Note', placeholder: 'invoice number' }
      ], function (data, fail, ok) {
        api('POST', '/api/usage/reconciliation', data).then(function (res) {
          ok();
          var row = res.reconciliation;
          toast('We computed $' + Number(row.computed_usd || 0).toFixed(2) +
                ' against $' + Number(row.billed_usd || 0).toFixed(2) + ' billed', true);
          load();
        }).catch(function (e) { fail(e.message); });
      });
    }

    function rateForm(rate) {
      rate = rate || {};
      formModal(rate.id ? 'Edit rate' : 'Add a rate', [
        { name: 'provider', label: 'Provider', value: rate.provider || '',
          placeholder: 'deepseek' },
        { name: 'model', label: 'Model', value: rate.model || '',
          placeholder: 'deepseek-flash' },
        { name: 'kind', label: 'Kind', type: 'select',
          options: ['model', 'voice', 'image', 'video'], value: rate.kind || 'model' },
        { name: 'input_per_1m', label: 'Input ($ / 1M tokens)',
          value: rate.input_per_1m || 0 },
        { name: 'cached_input_per_1m', label: 'Cached input ($ / 1M)',
          value: rate.cached_input_per_1m || 0 },
        { name: 'cache_write_per_1m', label: 'Cache write ($ / 1M)',
          value: rate.cache_write_per_1m || 0 },
        { name: 'output_per_1m', label: 'Output ($ / 1M)',
          value: rate.output_per_1m || 0 },
        { name: 'per_unit', label: 'Per minute (voice) / image / second (video) ($)',
          value: rate.per_unit || 0 },
        { name: 'note', label: 'Note', value: rate.note || '',
          placeholder: 'list price 2026-11' }
      ], function (data, fail, ok) {
        api('POST', '/api/usage/rates', data).then(function () {
          ok(); toast('Rate saved', true); load();
        }).catch(function (e) { fail(e.message); });
      });
    }

    function load() {
      api('GET', '/api/usage?days=30').then(function (d) {
        body.innerHTML = '';
        // One price, stated once. The rate card below stays in provider cost, so
        // reconciliation never carries the markup and this line cannot disagree with it.
        var price = Number(d.credit_usd || 0);
        if (price > 0) {
          var priceCard = el('div', 'panel');
          priceCard.appendChild(el('h3', null, 'Credit price'));
          priceCard.appendChild(el('p', 'muted',
            '1 credit = $' + String(price) + ' · ' + fmtCredits(d.markup_percent) +
            '% markup · ' + fmtCredits(d.margin_percent) + '% margin. Clients see ' +
            'credits only; the rate card below is what the provider charges us.'));
          body.appendChild(priceCard);
        }
        var clients = el('div', 'panel');
        clients.appendChild(el('h3', null, 'Clients'));
        var orgs = d.orgs || [];
        if (!orgs.length) {
          clients.appendChild(el('p', 'muted', 'No clients yet.'));
        } else {
          var table = el('table', 'table');
          table.innerHTML = '<thead><tr><th>Client</th><th>Plan</th><th>Allowance</th>' +
            '<th>Balance</th><th>Value</th><th></th></tr></thead>';
          var tbody = el('tbody');
          orgs.forEach(function (org) {
            var tr = el('tr');
            var balance = org.balance === null || org.balance === undefined
              ? '-' : fmtCredits(org.balance);
            tr.innerHTML = '<td>' + esc(org.name) +
              '<div class="fine-print">' + esc(org.status) + '</div></td>' +
              '<td><span class="badge">' + esc(org.plan) + '</span></td>' +
              '<td>' + (org.allowance ? esc(fmtCredits(org.allowance)) : '-') + '</td>' +
              '<td>' + esc(balance) + '</td>' +
              '<td>' + (org.balance === null || org.balance === undefined ? '-' :
                (Number(org.balance) < 0 ? '-$' : '$') +
                Math.abs(Number(org.balance) * price).toFixed(2)) + '</td>';
            var td = el('td', 'row-actions');
            var add = el('button', 'btn btn-ghost btn-sm', 'Credits');
            add.onclick = function () { grantCreditsModal(org, load); };
            td.appendChild(add);
            tr.appendChild(td);
            tbody.appendChild(tr);
          });
          table.appendChild(tbody);
          clients.appendChild(table);
        }
        body.appendChild(clients);

        // The invoice check. The provider bills one number for a month; we compute the
        // same month from the snapshot on every call. Variance is ours minus theirs, so
        // a negative red row means the meter is charging less than the bill.
        var recon = el('div', 'panel');
        var reconBar = el('div', 'panel-head');
        reconBar.appendChild(el('h3', null, 'Reconcile against the invoice'));
        var addRecon = el('button', 'btn btn-ghost btn-sm', 'Check a month');
        addRecon.onclick = function () { reconForm(); };
        reconBar.appendChild(addRecon);
        recon.appendChild(reconBar);
        recon.appendChild(el('p', 'fine-print',
          'Provider, month and the total from their dashboard. A positive variance means ' +
          'the meter charges more than the invoice; a negative one means it charges less.'));
        body.appendChild(recon);
        api('GET', '/api/usage/reconciliation').then(function (r) {
          var rows = r.rows || [];
          if (!rows.length) {
            recon.appendChild(el('p', 'muted',
              'No month checked yet. Until one is, the meter has only been read by us.'));
            return;
          }
          var rt = el('table', 'table');
          rt.innerHTML = '<thead><tr><th>Checked</th><th>Provider</th><th>Month</th>' +
            '<th>Billed</th><th>We computed</th><th>Variance</th><th>Note</th></tr></thead>';
          var rtb = el('tbody');
          rows.forEach(function (row) {
            var tr = el('tr');
            var short = Number(row.variance_usd || 0) < 0;
            tr.innerHTML = '<td class="muted">' +
              esc((row.created_at || '').slice(0, 16)) + '</td>' +
              '<td>' + esc(row.provider) + '</td>' +
              '<td>' + esc(row.period) + '</td>' +
              '<td>$' + esc(Number(row.billed_usd || 0).toFixed(2)) + '</td>' +
              '<td>$' + esc(Number(row.computed_usd || 0).toFixed(2)) + '</td>' +
              '<td class="' + (short ? 'form-error' : '') + '">$' +
              esc(Number(row.variance_usd || 0).toFixed(2)) +
              (row.variance_pct === null || row.variance_pct === undefined
                ? '' : ' <span class="muted">(' + esc(row.variance_pct) + '%)</span>') +
              '</td>' +
              '<td class="muted">' + esc(row.note || '') + '</td>';
            rtb.appendChild(tr);
          });
          rt.appendChild(rtb);
          recon.appendChild(rt);
        }).catch(function (e) {
          recon.appendChild(el('p', 'form-error', esc(e.message)));
        });

        var ratesCard = el('div', 'panel');
        var bar = el('div', 'panel-head');
        bar.appendChild(el('h3', null, 'Rate card (dollars)'));
        var addRate = el('button', 'btn btn-primary btn-sm', '+ Add rate');
        addRate.onclick = function () { rateForm(null); };
        bar.appendChild(addRate);
        ratesCard.appendChild(bar);
        ratesCard.appendChild(el('p', 'fine-print',
          'Published prices are built in and change on the day the provider changes them. ' +
          'Add a rate only for another model, or when your own price is different. Input, ' +
          'cached input, cache write and output are dollars per million tokens; the unit ' +
          'is per voice minute, image or video second.'));
        body.appendChild(ratesCard);
        api('GET', '/api/usage/rates').then(function (r) {
          var own = r.rates || [];
          var taken = {};
          function key(row) { return [row.provider, row.model, row.kind].join('|'); }
          own.forEach(function (row) { taken[key(row)] = true; });
          var rows = own.concat((r.built_in || []).filter(function (row) {
            return !taken[key(row)];
          }));
          if (rows.length) {
            var rt = el('table', 'table');
            rt.innerHTML = '<thead><tr><th>Provider</th><th>Model</th><th>Kind</th>' +
              '<th>In / cached / write / out ($ per 1M)</th><th>Unit ($)</th><th></th></tr></thead>';
            var rtb = el('tbody');
            rows.forEach(function (row) {
              var tr = el('tr');
              tr.innerHTML = '<td>' + esc(row.provider) + '</td>' +
                '<td>' + esc(row.model) + (row.warning
                  ? '<div class="form-error">' + esc(row.warning) + '</div>' : '') + '</td>' +
                '<td><span class="badge">' + esc(row.kind) + '</span></td>' +
                '<td class="muted">' + esc(row.input_per_1m) + ' / ' +
                esc(row.cached_input_per_1m) + ' / ' + esc(row.cache_write_per_1m) +
                ' / ' + esc(row.output_per_1m) + '</td>' +
                '<td>' + esc(row.per_unit) + '</td>';
              var td = el('td', 'row-actions');
              var edit = el('button', 'btn btn-ghost btn-sm', row.built_in ? 'Override' : 'Edit');
              edit.onclick = function () { rateForm(row); };
              td.appendChild(edit);
              if (row.built_in) {
                td.insertBefore(el('span', 'muted', row.note), edit);
                tr.appendChild(td);
                rtb.appendChild(tr);
                return;
              }
              var del = el('button', 'btn btn-danger btn-sm', 'Delete');
              del.onclick = function () {
                if (!confirm('Delete this rate?')) return;
                api('DELETE', '/api/usage/rates/' + row.id).then(function () {
                  toast('Deleted', true); load();
                }).catch(function (e) { toast(e.message, false); });
              };
              td.appendChild(del);
              tr.appendChild(td);
              rtb.appendChild(tr);
            });
            rt.appendChild(rtb);
            ratesCard.appendChild(rt);
          }
          var missing = r.missing || [];
          if (missing.length) {
            ratesCard.appendChild(el('p', 'form-error', 'Unpriced models in use: ' +
              missing.map(function (item) {
                return (item.provider || '?') + '/' +
                  (item.model_returned || item.model_configured || '?');
              }).join(', ')));
          }
        }).catch(function (e) {
          ratesCard.appendChild(el('p', 'form-error', esc(e.message)));
        });
      }).catch(function (e) {
        body.innerHTML = '<p class="form-error">' + esc(e.message) + '</p>';
      });
    }

    load();
    return container;
  }

  // ---------- Contacts: the mini CRM ----------
  // Deliberately no GoHighLevel anywhere on this screen: a client without one gets the
  // same product, and the form endpoint is the thing most people come here for.
  function viewContacts() {
    var container = el('div', 'container');
    var head = el('div', 'page-head');
    var clientView = !isOwner(state.user);
    head.innerHTML = '<div><h2>' + (clientView ? 'People' : 'Contacts') +
      '</h2><p class="muted">Everyone who reached out ' +
      'through your forms or your chatbot, plus anyone you added yourself.</p></div>';
    var add = el('button', 'btn btn-primary', clientView ? '+ Add a person' : '+ New contact');
    // How a person got here and where they stand, in words rather than stored codes.
    var SOURCE_WORDS = { form: 'Form', chat: 'Chatbot', chatbot: 'Chatbot', widget: 'Chatbot',
      manual: 'Added by hand', ghl: 'Synced', import: 'Imported', api: 'Website form' };
    var STATUS_WORDS = { 'new': 'New', contacted: 'Contacted', qualified: 'Interested',
      customer: 'Customer', archived: 'Archived' };
    function wordFor(map, value) {
      var key = String(value || '').toLowerCase();
      if (map[key]) return map[key];
      var text = key.replace(/_/g, ' ');
      return text ? text.charAt(0).toUpperCase() + text.slice(1) : '\u2014';
    }
    var canSync = canAdmin(state.user);
    var sync = null;
    if (canSync) {
      // The agency CRM sync, named after the platform brand. Shown only once the agency
      // has connected it: a button that can only answer "not set up" is noise.
      sync = el('button', 'btn btn-ghost', 'Sync with ' + BRAND);
      sync.hidden = true;
      head.appendChild(sync);
      api('GET', '/api/contacts/sync').then(function (d) {
        sync.hidden = !(d && d.configured);
      }).catch(function () { /* stays hidden */ });
    }
    head.appendChild(add);
    container.appendChild(head);

    // The sync result belongs beside the list, not in a toast that disappears before
    // somebody can read a conflict. It starts hidden and is filled when a run finishes.
    var syncBox = el('div', 'panel-card');
    syncBox.hidden = true;
    container.appendChild(syncBox);

    // The list comes first: it is what people open this page for. The embed code for
    // a form on another website is a one-off setup task, so it waits below, folded.
    var body = el('div', 'mt');
    container.appendChild(body);

    var capture = el('details', 'panel-card mt contact-embed');
    capture.appendChild(el('summary', null, 'Add a contact form to another website'));
    container.appendChild(capture);
    api('GET', '/api/contacts/lead-token').then(function (d) {
      capture.appendChild(el('p', 'fine-print', 'Already have a website built somewhere ' +
        'else? Paste this form into it and new enquiries appear in this list. It can only ' +
        'add contacts; it cannot read anything. Easier option: build a form under Forms ' +
        'and share its link.'));
      if (d.snippet) {
        var code = el('pre', 'code-block', d.snippet);
        code.style.whiteSpace = 'pre-wrap';
        code.style.maxHeight = '220px';
        code.style.overflow = 'auto';
        capture.appendChild(code);
        var copyForm = el('button', 'btn btn-ghost btn-sm', 'Copy form code');
        copyForm.onclick = function () {
          navigator.clipboard.writeText(d.snippet).then(function () {
            copyForm.textContent = 'Copied';
            setTimeout(function () { copyForm.textContent = 'Copy form code'; }, 1200);
          }).catch(function () { toast('Copy failed', false); });
        };
        capture.appendChild(copyForm);
      }
      // The raw endpoint is for a web developer wiring their own form.
      var dev = el('p', 'fine-print', 'For your web developer: the form posts JSON to ');
      dev.appendChild(el('code', null, d.url));
      capture.appendChild(dev);
      var copy = el('button', 'btn btn-ghost btn-sm', 'Copy address');
      copy.onclick = function () {
        navigator.clipboard.writeText(d.url).then(function () {
          copy.textContent = 'Copied';
          setTimeout(function () { copy.textContent = 'Copy address'; }, 1200);
        }).catch(function () { toast('Copy failed', false); });
      };
      capture.appendChild(copy);
    }).catch(function () { capture.style.display = 'none'; });

    var shown = 200;      // grows with Load more; the server caps one request at 500
    function refresh() {
      api('GET', '/api/contacts?limit=' + shown).then(function (d) {
        body.innerHTML = '';
        var rows = d.contacts || [];
        if (!rows.length) {
          body.innerHTML = '<div class="empty-state">' +
            '<div class="big">' + icon('user') + '</div>' +
            '<strong>No one here yet</strong>' +
            '<p>When someone fills in one of your forms or chats with your chatbot, ' +
            'they appear here on their own. You can also add someone by hand.</p>' +
            '<div class="empty-actions"></div></div>';
          if (clientView) add.hidden = true;
          var emptyActions = body.querySelector('.empty-actions');
          var addFirst = el('button', 'btn btn-primary', clientView ? 'Add a person' : 'New contact');
          addFirst.type = 'button';
          addFirst.onclick = function () { add.click(); };
          emptyActions.appendChild(addFirst);
          if (clientView && canAdmin(state.user)) {
            var toForms = el('a', 'btn btn-ghost', 'Make a form');
            toForms.href = '#/app/forms';
            emptyActions.appendChild(toForms);
          }
          return;
        }
        add.hidden = false;
        var table = el('table', 'table');
        table.innerHTML = '<thead><tr><th>Name</th><th>Email</th><th>' +
          (clientView ? 'Came from' : 'Source') + '</th>' +
          '<th>Status</th><th>Added</th></tr></thead>';
        var tbody = el('tbody');
        rows.forEach(function (row) {
          var tr = el('tr');
          tr.innerHTML = '<td>' + esc(row.name || '—') + '</td>' +
            '<td class="muted">' + esc(row.email || '—') + '</td>' +
            '<td><span class="badge">' + esc(wordFor(SOURCE_WORDS, row.source)) + '</span></td>' +
            '<td><span class="badge">' + esc(wordFor(STATUS_WORDS, row.status)) + '</span></td>' +
            '<td class="muted">' + esc(shortTime(row.created_at)) + '</td>';
          tr.style.cursor = 'pointer';
          tr.title = 'Edit status, tags and notes';
          tr.onclick = function () {
            formModal('Edit ' + (row.name || row.email || 'contact'), [
              { name: 'status', label: 'Status', type: 'select', value: row.status,
                options: ['new', 'contacted', 'qualified', 'customer', 'archived']
                  .map(function (key) { return { value: key, label: STATUS_WORDS[key] }; }) },
              { name: 'tags', label: 'Tags (comma separated)',
                value: (row.tags || []).join(', ') },
              { name: 'notes', label: 'Notes', value: row.notes || '' }
            ], function (data, fail, ok) {
              api('PUT', '/api/contacts/' + row.id, data).then(function () {
                ok();
                toast('Saved', true);
                refresh();
              }).catch(function (e) { fail(e.message); });
            });
          };
          tbody.appendChild(tr);
        });
        table.appendChild(tbody);
        body.appendChild(table);
        // Never truncate silently: a list that stops at 200 without saying so is how
        // someone concludes a lead never arrived.
        if (rows.length >= shown && shown < 500) {
          var more = el('button', 'btn btn-ghost', 'Load more');
          more.onclick = function () {
            shown = Math.min(500, shown + 200);
            refresh();
          };
          body.appendChild(more);
        } else if (rows.length >= 500) {
          body.appendChild(el('p', 'fine-print',
            'Showing the first 500 - narrow it with the status filter.'));
        }
      }).catch(function (e) {
        body.innerHTML = '<p class="form-error">' + esc(e.message) + '</p>';
      });
    }

    function renderSyncReport(result) {
      result = result || {};
      syncBox.innerHTML = '<h3 class="card-title">Sync with ' + esc(BRAND) + '</h3>' +
        '<p class="muted">' + (result.pushed || 0) + ' sent | ' +
        (result.pulled || 0) + ' received | ' + (result.conflicts || []).length +
        ' conflict' + ((result.conflicts || []).length === 1 ? '' : 's') + ' | ' +
        (result.failed || []).length + ' failed | ' +
        (result.skipped || []).length + ' skipped</p>';
      (result.warnings || []).forEach(function (warning) {
        syncBox.appendChild(el('p', 'fine-print', warning));
      });
      function report(title, rows, describe) {
        if (!rows || !rows.length) return;
        var details = el('details');
        details.appendChild(el('summary', null, title + ' (' + rows.length + ')'));
        var list = el('ul');
        rows.forEach(function (row) {
          var li = el('li', 'fine-print', describe(row));
          list.appendChild(li);
        });
        details.appendChild(list);
        syncBox.appendChild(details);
      }
      report('Conflicts', result.conflicts, function (row) {
        return (row.contact || 'contact') + ': ' + (row.field || 'field') +
          ' - ' + (row.resolution || 'resolved');
      });
      report('Needs attention', result.failed, function (row) {
        return (row.contact || 'contact') + ': ' + (row.error || 'sync failed');
      });
      report('Skipped', result.skipped, function (row) {
        return (row.contact || 'contact') + ': ' + (row.reason || 'not matched');
      });

      var objects = result.objects || {};
      if (objects.total || objects.error) {
        syncBox.appendChild(el('p', 'fine-print',
          'Workspace records mirrored: ' + (objects.created || 0) + ' created, ' +
          (objects.updated || 0) + ' updated, ' + (objects.skipped || 0) +
          ' unchanged, ' + (objects.failed || []).length + ' failed.' +
          (objects.error ? ' ' + objects.error : '')));
        report('Workspace failures', objects.failed, function (row) {
          return (row.title || row.object || 'record') + ': ' +
            (row.error || 'mirror failed');
        });
        (objects.warnings || []).forEach(function (warning) {
          syncBox.appendChild(el('p', 'fine-print', warning));
        });
      }

      var opportunities = result.opportunities || {};
      if (opportunities.total || opportunities.error) {
        syncBox.appendChild(el('p', 'fine-print',
          'Opportunities mirrored: ' + (opportunities.created || 0) + ' created, ' +
          (opportunities.updated || 0) + ' updated, ' + (opportunities.skipped || 0) +
          ' unchanged, ' + (opportunities.failed || []).length + ' failed.' +
          (opportunities.error ? ' ' + opportunities.error : '')));
        report('Opportunity failures', opportunities.failed, function (row) {
          return (row.contact || 'contact') + ': ' + (row.error || 'mirror failed');
        });
        (opportunities.warnings || []).forEach(function (warning) {
          syncBox.appendChild(el('p', 'fine-print', warning));
        });
      }
      syncBox.hidden = false;
    }

    function pollSync(jobId) {
      var after = 0;
      function tick() {
        api('GET', '/api/jobs/' + jobId + '/events?after=' + after).then(function (d) {
          (d.events || []).forEach(function (ev) {
            after = Math.max(after, Number(ev.seq) || 0);
            if (ev.type === 'progress' && ev.content) {
              syncBox.hidden = false;
              syncBox.innerHTML = '<p class="muted">' + esc(ev.content) + '</p>';
            }
          });
          var job = d.job || {};
          if (['done', 'failed', 'cancelled'].indexOf(job.status) === -1) {
            setTimeout(tick, 1200);
            return;
          }
          sync.disabled = false;
          if (job.status === 'done') {
            var result = {};
            try { result = JSON.parse(job.result || '{}'); } catch (e) { result = {}; }
            renderSyncReport(result);
            refresh();
          } else {
            syncBox.hidden = false;
            syncBox.innerHTML = '<p class="form-error">' +
              esc(job.error || 'The sync stopped before it finished.') + '</p>';
          }
        }).catch(function (e) {
          sync.disabled = false;
          toast(e.message, false);
        });
      }
      tick();
    }

    if (sync) {
      sync.onclick = function () {
        sync.disabled = true;
        syncBox.hidden = false;
        syncBox.innerHTML = '<p class="muted">Starting the contact mirror...</p>';
        api('POST', '/api/contacts/sync').then(function (d) {
          pollSync(d.job_id);
        }).catch(function (e) {
          sync.disabled = false;
          syncBox.innerHTML = '<p class="form-error">' + esc(e.message) + '</p>';
        });
      };
    }

    add.onclick = function () {
      formModal(clientView ? 'Add a person' : 'New contact', [
        { name: 'name', label: 'Name' },
        { name: 'email', label: 'Email' },
        { name: 'phone', label: 'Phone (optional)' }
      ], function (data, fail, ok) {
        api('POST', '/api/contacts', data).then(function () {
          ok();
          toast(clientView ? 'Added to your list' : 'Contact added', true);
          refresh();
        }).catch(function (e) { fail(e.message); });
      });
    };

    refresh();
    return container;
  }

  // ---------- Domains: point it here, prove it, then go live ----------
  // The old DNS modal listed two records and a single yes/no. This shows every record
  // judged separately, what DNS actually answers, and whether a certificate exists -
  // because "it does not work" is almost always one specific record.
  // How a domain row describes its provisioning run. Pure, so the harness in
  // tests/domains_state.mjs can evaluate the real function rather than match strings.
  function provisionState(job) {
    if (!job) return '';
    if (job.status === 'queued' || job.status === 'running') {
      return 'provisioning ' + job.status;
    }
    if (job.status === 'failed' || job.status === 'error') {
      return 'last provision failed';
    }
    return '';
  }
  // End provisionState.

  function viewDomains(openId) {
    var owner = isOwner(state.user);
    var container = el('div', 'container');
    var head = el('div', 'page-head');
    head.innerHTML = owner
      ? '<div><h2>Domains</h2><p class="muted">Point a domain at this server, watch each ' +
        'record go green, then go live. A certificate is only reported once the site ' +
        'actually answers over HTTPS.</p></div>'
      : '<div><h2>Connect your web address</h2><p class="muted">Three short steps, done ' +
        'once. Not comfortable doing this? An Ascend specialist can do it for you.</p></div>';
    // For a client this is one step of Website (the list lives there now), so it leads
    // back rather than standing as a separate section.
    if (!owner) {
      var backToSite = el('button', 'btn btn-ghost', '\u2190 My website');
      backToSite.onclick = function () { location.hash = '#/app/sites'; };
      head.appendChild(backToSite);
      if (canAdmin(state.user)) {
        // The steps below are the main thing here; handing it over is the way out.
        head.appendChild(askAgencyButton('domain', 'Ask an Ascend specialist to do this',
          'Ask an Ascend specialist to connect your web address',
          'Please connect my web address for me.', 'btn btn-ghost'));
      }
    }
    container.appendChild(head);

    // The one thing the Sites tab says and this tab did not: whether anything will
    // actually be written. A dry-run domain can show green DNS and still fail in the
    // browser, because provisioning only pretends to install the site block.
    var banner = el('div', 'panel-card mt');
    // The heading already explains this to a client; the banner is the operator's status.
    if (!owner) banner.hidden = true;
    container.appendChild(banner);

    // After a server move, a domain pointing at the old address looks healthy from here and
    // dead from the visitor's side. One button asks DNS about every domain at once.
    var auditBar = el('div', 'chip-input');
    var auditBtn = el('button', 'btn', 'Check all domains');
    var auditHost = el('div');
    auditBar.appendChild(auditBtn);
    // The whole-fleet DNS audit is a server-move tool for the operator.
    if (owner) {
      container.appendChild(auditBar);
      container.appendChild(auditHost);
    }

    auditBtn.onclick = function () {
      auditBtn.disabled = true;
      auditHost.innerHTML = '';
      api('POST', '/api/domains/audit').then(function (d) {
        auditBtn.disabled = false;
        var stale = (d.rows || []).filter(function (r) { return r.status !== 'ok'; });
        var card = el('div', 'panel-card');
        card.innerHTML = '<h3 class="card-title">' + (d.checked || 0) + ' domain' +
          (d.checked === 1 ? '' : 's') + ' checked against ' +
          esc(d.server_ip || 'unknown') + '</h3>';
        if (!stale.length) {
          card.appendChild(el('p', 'muted', 'Every domain points at this server.'));
        } else {
          var table = el('table', 'table');
          table.innerHTML = '<thead><tr><th>Domain</th><th>Status</th><th>Resolves to</th>' +
            '<th>Note</th></tr></thead>';
          var tbody = el('tbody');
          stale.forEach(function (r) {
            var badge = r.status === 'missing' ? 'badge-queued' : 'badge-failed';
            tbody.innerHTML += '<tr><td>' + esc(r.domain) + '</td><td>' +
              '<span class="badge ' + badge + '">' + esc(r.status) + '</span></td>' +
              '<td><code>' + esc((r.seen || []).join(', ') || '-') + '</code></td>' +
              '<td class="fine-print">' + esc(r.note || '') + '</td></tr>';
          });
          table.appendChild(tbody);
          card.appendChild(table);
          card.appendChild(el('p', 'fine-print', 'A domain that moved on purpose is not ' +
            'broken - this is the list to work through after changing servers.'));
        }
        auditHost.appendChild(card);
      }).catch(function (e) {
        auditBtn.disabled = false;
        toast(e.message, false);
      });
    };

    var body = el('div', 'mt');
    container.appendChild(body);

    function chip(status) {
      var map = { ok: 'badge-done', wrong: 'badge-failed', missing: 'badge-queued',
                  proxied: 'badge-running', unknown: 'badge-failed' };
      // The operator reads the resolver's verdict; a client reads what to do about it.
      var words = owner ? null : { ok: 'Done', wrong: 'Needs changing', missing: 'Not added yet',
                                   proxied: 'Almost', unknown: 'Not checked yet' };
      return '<span class="badge ' + (map[status] || 'badge-queued') + '">' +
        esc((words && words[status]) || status || 'unknown') + '</span>';
    }

    function copyText(text, btn) {
      function done() {
        var was = btn.textContent;
        btn.textContent = 'Copied';
        setTimeout(function () { btn.textContent = was; }, 1200);
      }
      function fallback() {
        var input = el('input');
        input.value = String(text);
        document.body.appendChild(input);
        input.select();
        try { document.execCommand('copy'); done(); } catch (e) { toast('Copy failed', false); }
        input.remove();
      }
      if (navigator.clipboard && navigator.clipboard.writeText) {
        navigator.clipboard.writeText(String(text)).then(done).catch(fallback);
      } else {
        fallback();
      }
    }

    // ---------- Add a domain, the way GHL does it ----------
    // Type it, read the two rows, decide. Nothing is created until "Add this domain", so a
    // typo costs a re-type rather than a site row somebody has to go and delete.
    var addCard = el('div', 'panel-card');
    addCard.innerHTML = '<h3 class="card-title">Connect a new domain</h3>' +
      '<p class="fine-print">Type a domain you own. You get the exact records to add at ' +
      'your domain provider - copy them across, then press Check again until every row is ' +
      'green. Nothing is created until you add it.</p>';
    var addBar = el('div', 'chip-input');
    var addInput = el('input');
    addInput.placeholder = 'example.com';
    addInput.setAttribute('aria-label', 'Domain to add');
    var addGo = el('button', 'btn btn-primary', 'Get records');
    addBar.appendChild(addInput);
    addBar.appendChild(addGo);
    addCard.appendChild(addBar);
    var addPreview = el('div');
    addCard.appendChild(addPreview);

    addGo.onclick = function () {
      var name = (addInput.value || '').trim();
      if (!name) { toast('Type a domain first', false); return; }
      addGo.disabled = true;
      api('POST', '/api/domains/preview', { domain: name }).then(function (d) {
        addGo.disabled = false;
        addPreview.innerHTML = '';
        (d.warnings || []).forEach(function (text) {
          addPreview.appendChild(el('p', 'form-error', text));
        });
        addPreview.appendChild(el('p', 'fine-print', 'Point your domain at ' +
          esc(d.server_ip || 'the server address') +
          (owner ? ' (' + esc(d.server_ip_source || 'not set') + ')' : '') + '.'));

        var table = el('table', 'table');
        table.innerHTML = '<thead><tr><th>Type</th><th>Name</th><th>Value</th><th>TTL</th>' +
          '<th></th></tr></thead>';
        var tbody = el('tbody');
        (d.records || []).forEach(function (rec) {
          var tr = el('tr');
          tr.innerHTML = '<td><span class="badge">' + esc(rec.type) + '</span></td>' +
            '<td>' + esc(rec.name) + '</td><td><code>' + esc(rec.value) + '</code>' +
            (rec.note ? '<div class="fine-print">' + esc(rec.note) + '</div>' : '') +
            '</td><td>' + esc(String(rec.ttl || '')) + '</td>';
          var cell = el('td', 'row-actions');
          var copyOne = el('button', 'btn btn-ghost btn-sm', 'Copy');
          copyOne.onclick = function () { copyText(rec.copy || rec.value, copyOne); };
          cell.appendChild(copyOne);
          tr.appendChild(cell);
          tbody.appendChild(tr);
        });
        table.appendChild(tbody);
        addPreview.appendChild(table);

        var acts = el('div', 'row-actions');
        var copyAll = el('button', 'btn btn-ghost', 'Copy all');
        copyAll.onclick = function () { copyText(d.copy_all || '', copyAll); };
        var adopt = el('button', 'btn btn-primary', 'Add this domain');
        adopt.onclick = function () {
          adopt.disabled = true;
          api('POST', '/api/sites', { domain: d.domain, target: 'local' })
            .then(function (res) {
              var site = res.site || {};
              toast('Added ' + d.domain + ' - now add the records above', true);
              refresh();
              if (site.id) location.hash = '#/app/domains/' + site.id;
            })
            .catch(function (e) { adopt.disabled = false; toast(e.message, false); });
        };
        acts.appendChild(copyAll);
        acts.appendChild(adopt);
        addPreview.appendChild(acts);
      }).catch(function (e) {
        addGo.disabled = false;
        toast(e.message, false);
      });
    };
    // A client adds a domain from Website ("+ Connect a domain"); a second add form here
    // was the duplicate that made Website and Domains look like two products.
    if (owner) container.insertBefore(addCard, body);

    function refresh() {
      // The job list is what turns "dns_ok" into "provisioning queued": the site row
      // cannot know about the run that was started for it, and a failed run has to say
      // so here rather than only inside the transcript.
      var jobsPromise = api('GET', '/api/jobs').catch(function () { return { jobs: [] }; });
      Promise.all([api('GET', '/api/sites?summary=1'), jobsPromise]).then(function (results) {
        var d = results[0] || {};
        body.innerHTML = '';
        banner.innerHTML = owner
          ? '<h3>How this works</h3><div class="muted">' +
            (d.dry_run
              ? 'Dry-run: DNS checks and certificates are real, but provisioning writes ' +
                'nothing and reloads nothing until you set <code>ALLOW_LIVE_ACTIONS=1</code>.'
              : 'Live: provisioning writes the page and the site block, reloads the web ' +
                'server, then waits for the certificate. One approval covers the whole run.') +
            (d.server_ip
              ? '<br>Server IP: <b>' + esc(d.server_ip) + '</b>'
              : '<br>Set <code>SERVER_IP</code> so the DNS hints are accurate.') +
            '</div>'
          : '<h3>Connecting your address</h3><div class="muted">Add the settings we show ' +
            'at your domain provider. Once they are live, press Check and we will finish ' +
            'the secure setup.' + (d.server_ip
              ? '<br>Point the domain at <b>' + esc(d.server_ip) + '</b>.' : '') + '</div>';
        var sites = d.sites || [];
        // Newest first from the API, so the first match per domain is the current run.
        var latest = {};
        (((results[1] || {}).jobs) || []).forEach(function (job) {
          if (job.task !== 'site_provision') return;
          var key = String(job.prompt || '').trim().toLowerCase();
          if (!latest[key]) latest[key] = job;
        });
        if (!sites.length) {
          body.innerHTML = '<div class="empty-state">' +
            '<div class="big">' + icon('globe') + '</div>' +
            '<strong>No domains yet</strong>' +
            '<p>Add one under Website first — a domain has to exist before it can be ' +
            'pointed here.</p></div>';
          return;
        }
        if (!owner && openId) {
          // A client arrives here for one domain; the others are on Website.
          sites = sites.filter(function (site) { return String(site.id) === String(openId); });
        }
        sites.forEach(function (site) {
          var key = String(site.domain || '').trim().toLowerCase();
          body.appendChild(row(site, latest[key]));
          if (String(openId) === String(site.id)) body.appendChild(panel(site));
        });
      }).catch(function (e) {
        body.innerHTML = '<p class="form-error">' + esc(e.message) + '</p>';
      });
    }

    function row(site, prov) {
      var card = el('div', 'panel-card dom-row');
      var cls = site.status === 'live' ? 'badge-done'
        : (site.status === 'dns_ok' ? 'badge-running'
        : (site.status === 'error' ? 'badge-failed' : 'badge-queued'));
      var working = prov && (prov.status === 'queued' || prov.status === 'running');
      var state = provisionState(prov);
      card.innerHTML = '<div><div class="dom-name">' + esc(site.domain) + '</div>' +
        '<div class="dom-meta"><span class="badge ' + cls + '">' +
        esc(owner ? String(site.status || 'pending').replace('_', ' ')
                  : friendlySiteStatus(site.status)) +
        '</span>' +
        (owner && site.dns_last_ip ? ' · resolves to ' + esc(site.dns_last_ip) : '') +
        (owner && site.ssl_status ? ' · ssl ' + esc(site.ssl_status) : '') +
        (owner && state ? ' · ' + esc(state) : '') + '</div>' +
        (owner && site.last_error
          ? '<div class="fine-print">' + esc(site.last_error) + '</div>' : '') +
        '</div>';

      var actions = el('div', 'row-actions');
      var isOpen = String(openId) === String(site.id);
      var open = el('button', 'btn btn-ghost btn-sm',
        isOpen ? (owner ? 'Hide' : 'Done') : 'Records');
      open.onclick = function () {
        location.hash = isOpen
          ? (owner ? '#/app/domains' : '#/app/sites') : '#/app/domains/' + site.id;
      };
      // A client already has "Back to My website" at the top; a second way out named
      // "Done" beside an unfinished address read as "mark this as done".
      if (!owner && isOpen) open.hidden = true;
      actions.appendChild(open);

      if (working) {
        var inspect = el('button', 'btn btn-ghost btn-sm', 'View job');
        inspect.onclick = function () { location.hash = '#/app/jobs/' + prov.id; };
        actions.appendChild(inspect);
      }

      // The row is where someone looks when a domain is not detected, so the two things
      // they need next belong here: a fresh lookup, and the way to publish or remove it.
      // Before this, a typo could only be deleted from the Websites tab.
      var check = el('button', 'btn btn-ghost btn-sm', owner ? 'Check DNS' : 'Check connection');
      check.onclick = function () {
        check.disabled = true;
        api('POST', '/api/sites/' + site.id + '/check').then(function (d) {
          var verdict = d.check || {};
          var queued = d.provision || null;
          var message;
          if (owner) {
            message = verdict.ok
              ? (queued ? 'DNS points here - provisioning queued (job #' + queued.id + ')'
                        : 'DNS points here')
              : 'DNS: ' + (verdict.reason || 'not pointed here yet');
          } else {
            message = verdict.ok
              ? (queued ? 'Your address is connected. We are preparing your website.'
                        : 'Your address is connected.')
              : 'Your address is not connected yet. Check the steps and try again.';
          }
          toast(message, !!verdict.ok);
          refresh();
        }).catch(function (e) { toast(e.message, false); })
          .finally(function () { check.disabled = false; });
      };
      actions.appendChild(check);

      // One action for a site that is already live: install the form proxy without
      // rewriting the page. Provision would do that too, but it also rewrites index.html
      // - and "my page is fine, I just want forms on my domain" should not risk it.
      if (owner) {
      var refreshConfig = el('button', 'btn btn-ghost btn-sm', 'Refresh web config');
      refreshConfig.title = 'Serve forms at ' + site.domain + '/f/... without changing ' +
        'the website content.';
      refreshConfig.onclick = function () {
        if (!window.confirm('Refresh the web server config for ' + site.domain + '?\n\n' +
                            'This makes forms work at ' + site.domain + '/f/... and does ' +
                            'not change the website content.')) return;
        refreshConfig.disabled = true;
        api('POST', '/api/sites/' + site.id + '/refresh-config').then(function (d) {
          var result = (d && d.result) || {};
          toast(result.dry_run
            ? 'Dry-run: the form proxy is ready, but nothing was written'
            : 'Web config refreshed - forms are served at ' + site.domain,
            true);
          refresh();
        }).catch(function (e) { toast(e.message, false); })
          .finally(function () { refreshConfig.disabled = false; });
      };
      actions.appendChild(refreshConfig);
      }

      var provision = el('button', 'btn btn-primary btn-sm',
        owner ? 'Provision' : 'Publish website');
      // With the setup open, the same two actions sit under the settings; a client should
      // not be offered them twice on one screen.
      if (!owner && isOpen) { provision.hidden = true; check.hidden = true; }
      provision.onclick = function () {
        provision.disabled = true;
        api('POST', '/api/sites/' + site.id + '/provision').then(function (d) {
          var job = (d && d.job) || {};
          if (owner) {
            toast('Provisioning queued - job #' + (job.id || '?'), true);
            if (job.id) location.hash = '#/app/jobs/' + job.id;
          } else {
            toast('We are preparing your website. This can take a moment.', true);
            refresh();
          }
        }).catch(function (e) { toast(e.message, false); })
          .finally(function () { provision.disabled = false; });
      };
      actions.appendChild(provision);

      if (canAdmin(state.user)) {
        var remove = el('button', 'btn btn-danger btn-sm', owner ? 'Remove domain' : 'Remove this address');
        remove.onclick = function () {
          if (!confirm('Remove ' + site.domain + '? ' +
                       'The website will stop being served. Your DNS records are ' +
                       'unchanged, and the website files and history are kept.')) return;
          remove.disabled = true;
          api('DELETE', '/api/sites/' + site.id).then(function (res) {
            toast(res.dry_run
              ? (owner ? (res.message || 'Dry-run: nothing was removed')
                       : 'We could not remove the address right now. Please ask an Ascend specialist.')
              : (res.message || 'Removed ' + site.domain), owner || !res.dry_run);
            // Do not leave a Records panel open under an id that no longer exists.
            if (res.removed && String(openId) === String(site.id)) {
              location.hash = '#/app/domains';
            } else {
              refresh();
            }
          }).catch(function (e) {
            toast(e.message, false);
            remove.disabled = false;
          });
        };
        actions.appendChild(remove);
      }

      card.appendChild(actions);
      return card;
    }

    function panel(site) {
      var box = el('div', 'panel-card dom-panel');
      box.innerHTML = '<p class="muted">Checking…</p>';

      function load() {
        api('GET', '/api/sites/' + site.id + '/dns-report').then(function (d) {
          box.innerHTML = '';
          var report = d.report || {};
          if (owner) {
            box.appendChild(el('h3', 'card-title', 'Where ' + site.domain + ' should point'));
            box.appendChild(el('p', 'fine-print', 'Server address ' + esc(d.server_ip || 'unknown') +
              ' (' + esc(d.server_ip_source || 'not set') + ')'));
          } else {
            box.appendChild(el('h3', 'card-title', 'How to connect ' + site.domain));
            var how = el('ol', 'connect-steps');
            [['Sign in where you bought your address',
              'That is the company you pay for ' + site.domain + ' each year, such as ' +
              'GoDaddy, Namecheap or Squarespace. Open its \u201cDNS\u201d settings.'],
             ['Add ' + ((d.records || []).length === 1 ? 'this line' : 'these lines') +
              ' exactly as shown',
              'Use Copy so nothing is mistyped. If a line with the same Type and Name is ' +
              'already there, change it instead of adding a second one.'],
             ['Come back and press Check my connection',
              'It usually works within a few minutes, and can take up to an hour.']
            ].forEach(function (pair) {
              var item = el('li');
              item.appendChild(el('strong', null, pair[0]));
              item.appendChild(el('span', null, pair[1]));
              how.appendChild(item);
            });
            box.appendChild(how);
          }

          var table = el('table', 'table');
          table.innerHTML = '<thead><tr><th>Type</th><th>Name</th><th>Value</th>' +
            '<th>Status</th><th></th></tr></thead>';
          var tbody = el('tbody');
          (d.records || []).forEach(function (rec) {
            var judged = (report.rows || []).filter(function (r) {
              return r.type === rec.type && r.name === rec.name;
            })[0] || {};
            var tr = el('tr');
            tr.innerHTML = '<td><span class="badge">' + esc(rec.type) + '</span></td>' +
              '<td>' + esc(rec.name) + '</td>' +
              '<td><code>' + esc(rec.value) + '</code>' +
              (judged.note && owner ? '<div class="fine-print">' + esc(judged.note) + '</div>' : '') +
              '</td><td>' + chip(judged.status) + '</td>';
            var cell = el('td', 'row-actions');
            var copy = el('button', 'btn btn-ghost btn-sm', 'Copy');
            copy.onclick = function () { copyText(rec.copy || rec.value, copy); };
            cell.appendChild(copy);
            tr.appendChild(cell);
            tbody.appendChild(tr);
          });
          table.appendChild(tbody);
          box.appendChild(table);

          var copyAllBtn = el('button', 'btn btn-ghost btn-sm', 'Copy all');
          copyAllBtn.onclick = function () {
            copyText((d.records || []).map(function (rec) {
              return rec.copy || rec.value;
            }).join('\n'), copyAllBtn);
          };
          // One line needs no "Copy all" beside its own Copy.
          if (owner || (d.records || []).length > 1) box.appendChild(copyAllBtn);

          var actions = el('div', 'row-actions');
          var check = el('button', owner || report.ok ? 'btn btn-ghost' : 'btn btn-primary',
            owner ? 'Check again' : 'Check my connection');
          check.onclick = function () {
            check.disabled = true;
            if (!owner) check.textContent = 'Checking\u2026';
            api('POST', '/api/sites/' + site.id + '/verify').then(function (res) {
              var probe = res.probe || {};
              toast(probe.ok
                    ? (owner ? 'Live - certificate verified' : 'Your website is live.')
                    : (owner ? (probe.hint || ('DNS: ' + (report.reason || 'not pointed here')))
                             : 'Not connected yet. Changes can take up to an hour to show up.'),
                    !!probe.ok);
              refresh();
            }).catch(function (e) { toast(e.message, false); })
              .finally(function () { check.disabled = false; });
          };
          actions.appendChild(check);

          var live = el('button', owner || report.ok ? 'btn btn-primary' : 'btn btn-ghost',
            owner ? 'Go live' : 'Put my website online');
          live.disabled = !report.ok;
          if (!report.ok) {
            live.title = owner ? (report.reason || 'DNS is not pointed here yet')
                               : 'Your address needs to be connected first';
          }
          live.onclick = function () {
            live.disabled = true;
            api('POST', '/api/sites/' + site.id + '/provision').then(function (res) {
              toast(owner
                    ? 'Provisioning queued - job #' + ((res.job || {}).id || '?')
                    : 'We are preparing your website. This can take a moment.', true);
              refresh();
            }).catch(function (e) {
              live.disabled = false;
              toast(e.message, false);
            });
          };
          actions.appendChild(live);
          box.appendChild(actions);

          if (report.reason) {
            // Not connected yet is where everyone starts, not an error.
            box.appendChild(owner ? el('p', 'form-error', report.reason)
              : el('p', 'fine-print connect-state', 'Not connected yet. That is normal ' +
                  'until the steps above are done.'));
          }
          var probe = d.probe || {};
          var cert;
          if (owner) {
            if (probe.ok) {
              cert = 'Certificate: ' + (probe.issuer || 'issued') +
                (probe.expires ? ' · expires ' + probe.expires : '') +
                ' · HTTPS answered ' + probe.status_code;
            } else if (probe.error) {
              cert = 'Certificate: ' + (probe.hint || probe.error);
            } else {
              cert = 'Certificate: pending — issued after the site answers, so this is not ' +
                'a failure yet.';
            }
          } else {
            cert = probe.ok ? 'Your website is secure (it shows a padlock in the browser).'
                            : 'Once your address connects, we make it secure automatically.';
          }
          box.appendChild(el('p', 'fine-print', cert));
          if (owner && report.ok && !probe.ok) {
            box.appendChild(el('p', 'fine-print', 'DNS is right, so the next step is Go ' +
              'live: it writes the page and the site block, reloads the web server, then ' +
              'waits for the certificate. Until that runs a browser shows ' +
              'ERR_SSL_PROTOCOL_ERROR - that is the missing site block, not a DNS fault.'));
          }
        }).catch(function (e) {
          box.innerHTML = '<p class="form-error">' + esc(e.message) + '</p>';
        });
      }

      load();
      return box;
    }

    refresh();
    return container;
  }

  // Plain words for the screen. A client should never have to read "form.submitted",
  // "agent" or "awaiting_approval" to understand what their automation does.
  function automationStepTitles(steps) {
    return (steps || []).map(function (step) {
      return step.title || step.id || '';
    }).filter(Boolean).join(' → ');
  }

  function automationStepLabel(type) {
    return ({
      agent: 'AI', tool: 'Action', condition: 'Decision', gate: 'Approval',
      notify: 'Message', stop: 'Finish', delay: 'Wait'
    })[type] || String(type || '');
  }

  function automationRunLabel(status) {
    return ({
      queued: 'Starting', running: 'Running', done: 'Finished',
      failed: 'Needs attention', awaiting_approval: 'Waiting for your approval',
      waiting: 'Waiting', cancelled: 'Stopped'
    })[status] || String(status || '').replace(/_/g, ' ');
  }

  function automationTriggerLabel(a) {
    if (a && a.trigger_label) return a.trigger_label;
    if (a && a.trigger_type === 'schedule') return 'On a schedule';
    if (a && a.trigger_type === 'event') return 'When something happens';
    return 'Only when you press Try it now';
  }

  function viewAutomations() {
    if (!canAdmin(state.user)) {
      var denied = el('div', 'container');
      var deniedCard = el('div', 'panel-card empty-state');
      deniedCard.innerHTML = '<strong>Automations are managed by an admin.</strong>' +
        '<p>Ask your workspace admin to make changes.</p>';
      denied.appendChild(deniedCard);
      return denied;
    }
    var container = el('div', 'container');
    // The trigger picker speaks in form names, not ids. One request per visit is enough;
    // if it fails, the advanced field still lets an operator type an event name.
    var formChoices = [];
    api('GET', '/api/forms').then(function (d) {
      formChoices = (d.forms || []).map(function (form) {
        return { id: form.id, name: form.name || ('Form #' + form.id) };
      });
    }).catch(function () { /* keep the advanced fallback */ });
    var head = el('div', 'page-head');
    head.innerHTML = '<div><h2>Automations</h2><p class="muted">Things that happen by ' +
      'themselves, like saving a new enquiry to your contacts. You approve each one once.</p></div>';
    var add = el('button', 'btn btn-primary', 'New automation');
    head.appendChild(add);
    container.appendChild(head);

    // Ask in words, on this page: the draft it produces lands in the strip below, so the
    // question and the answer share a screen instead of living in the floating widget.
    var composer = el('div', 'panel-card mt');
    composer.innerHTML = '<h3 class="card-title">What should happen automatically?</h3>' +
      '<p class="fine-print">For example: “When someone sends the Tour Enquiry form, ' +
      'save them as a contact and tag them as a tour enquiry.” Tell it once — you approve ' +
      'the result below.</p>';
    var askBox = el('textarea', 'prompt-box');
    askBox.placeholder = 'When someone sends the Tour Enquiry form, add them to my contacts…';
    composer.appendChild(askBox);
    var askBtn = el('button', 'btn btn-primary', 'Create it for me');
    askBtn.onclick = function () {
      var text = (askBox.value || '').trim();
      if (!text) {
        toast('Say what should happen first', false);
        return;
      }
      askBtn.disabled = true;
      api('POST', '/api/manager/chat',
          { message: text, history: [], automation_id: 0,
            context: 'Automations screen. Draft it and stop - the approval card on this ' +
                     'screen is the yes, so do not ask a separate question.' })
        .then(function () {
          toast('Writing it now — it will appear below for your approval', true);
          askBox.value = '';
          var tries = 0;
          var timer = setInterval(function () {
            tries += 1;
            loadDrafts();
            if (tries >= 20) {
              clearInterval(timer);
              askBtn.disabled = false;
            }
          }, 3000);
        })
        .catch(function (e) {
          askBtn.disabled = false;
          toast(e.message, false);
        });
    };
    composer.appendChild(askBtn);
    container.appendChild(composer);

    // Tools the agent asked for. Approving records them; this build has no executor, and
    // the screen says so rather than implying the tool now works.
    var toolsHost = el('div');
    container.appendChild(toolsHost);

    function decideTool(id, what) {
      api('POST', '/api/agent-tools/' + id + '/' + what).then(function () {
        toast('Tool ' + (what === 'approve' ? 'approved' : 'rejected'), true);
        loadTools();
      }).catch(function (e) { toast(e.message, false); });
    }

    function loadTools() {
      api('GET', '/api/agent-tools?status=pending').then(function (d) {
        toolsHost.innerHTML = '';
        var rows = d.tools || [];
        if (!rows.length) return;
        var card = el('div', 'panel-card mt');
        card.appendChild(el('h3', 'card-title', 'New abilities (' + rows.length + ')'));
        card.appendChild(el('p', 'fine-print', 'The assistant asked for these. Approve one ' +
          'only if you want it available to the team.'));
        rows.forEach(function (tool) {
          var row = el('div', 'auto-proposal');
          var label = el('div');
          label.innerHTML = '<strong>' + esc(tool.name) + '</strong>' +
            '<div class="fine-print">' + esc(tool.kind) + ' · ' +
            esc(tool.description || 'no description') + '</div>' +
            '<pre class="fine-print" style="white-space:pre-wrap;max-height:120px;' +
            'overflow:auto;margin:4px 0 0">' + esc(String(tool.body || '').slice(0, 600)) +
            '</pre>';
          row.appendChild(label);
          var yes = el('button', 'btn btn-primary btn-sm', 'Approve');
          yes.onclick = function () { decideTool(tool.id, 'approve'); };
          var no = el('button', 'btn btn-ghost btn-sm', 'Not now');
          no.onclick = function () { decideTool(tool.id, 'reject'); };
          row.appendChild(yes);
          row.appendChild(no);
          card.appendChild(row);
        });
        toolsHost.appendChild(card);
      }).catch(function () { toolsHost.style.display = 'none'; });
    }

    // Drafts for automations that do not exist yet. The first thing an agent produces is
    // a brand new one, and until this strip there was nowhere to accept it.
    var draftsHost = el('div');
    container.appendChild(draftsHost);

    function loadDrafts() {
      api('GET', '/api/automations/proposals?status=pending').then(function (d) {
        draftsHost.innerHTML = '';
        var fresh = (d.proposals || []).filter(function (p) { return !p.automation_id; });
        if (!fresh.length) return;
        var card = el('div', 'panel-card mt');
        card.appendChild(el('h3', 'card-title', 'Ready for your approval (' + fresh.length + ')'));
        fresh.forEach(function (draft) {
          var row = el('div', 'auto-proposal');
          var label = el('div');
          label.innerHTML = '<strong>' + esc(draft.name || 'Untitled') + '</strong>' +
            '<div class="fine-print">' +
            esc(draft.note || (automationTriggerLabel(draft) +
              ((draft.steps || []).length ? ' → ' + automationStepTitles(draft.steps) : ''))) +
            '</div>';
          row.appendChild(label);

          var apply = el('button', 'btn btn-primary btn-sm', 'Approve & turn on');
          apply.onclick = function () {
            apply.disabled = true;
            api('POST', '/api/automations/proposals/' + draft.id + '/apply').then(function (res) {
              var saved = (res.automation || {});
              toast('It’s on. “' + (saved.name || draft.name) + '” will now run by itself', true);
              loadDrafts();
              refresh();
            }).catch(function (e) {
              apply.disabled = false;
              toast(e.message, false);
            });
          };

          // The chart, before you commit to it: the same renderer the editor uses, so a
          // draft looks exactly like the automation it will become.
          var preview = el('button', 'btn btn-ghost btn-sm', 'See the steps');
          preview.onclick = function () {
            var modal = el('div', 'auto-modal');
            var panel = el('div', 'auto-panel');
            var top = el('div', 'auto-panel-head');
            top.appendChild(el('h3', 'card-title', draft.name || 'Draft'));
            var close = el('button', 'btn', 'Close');
            close.onclick = function () { modal.parentNode.removeChild(modal); };
            top.appendChild(close);
            panel.appendChild(top);
            panel.appendChild(el('p', 'fine-print', 'A preview — nothing changes until you ' +
              'approve it.'));
            var layout = {};
            (draft.steps || []).forEach(function (step, index) {
              layout[step.id] = { x: 20, y: 20 + index * 84 };
            });
            // Same canvas as the editor, so a draft can be zoomed and expanded before you
            // decide anything - a 12-step sequence is unreadable at thumbnail size.
            var shell = graphShell(function () {
              return { steps: draft.steps || [], layout: layout, states: {} };
            }, {});
            panel.appendChild(shell.node);
            panel.appendChild(el('p', 'fine-print', automationStepTitles(draft.steps)));
            modal.appendChild(panel);
            document.body.appendChild(modal);
          };
          row.appendChild(preview);

          var drop = el('button', 'btn btn-ghost btn-sm', 'Discard');
          drop.onclick = function () {
            api('POST', '/api/automations/proposals/' + draft.id + '/discard').then(function () {
              toast('Draft discarded', true);
              loadDrafts();
            }).catch(function (e) { toast(e.message, false); });
          };

          row.appendChild(apply);
          row.appendChild(drop);
          card.appendChild(row);
        });
        draftsHost.appendChild(card);
      }).catch(function () { /* no drafts is not an error */ });
    }

    var body = el('div');
    container.appendChild(body);

    var STARTER = [
      { id: 'draft', type: 'agent', title: 'Draft the work',
        config: { prompt: 'Write a short launch email for this client.' }, next: ['approve'] },
      { id: 'approve', type: 'gate', title: 'Approve before anything leaves', next: ['report'] },
      { id: 'report', type: 'notify', title: 'Report back to the client', next: ['end'] },
      { id: 'end', type: 'stop', title: 'Done', next: [] }
    ];

    function card(a) {
      var box = el('div', 'panel-card auto-card');
      var steps = (a.steps || []).length;
      var trigger = automationTriggerLabel(a);
      box.innerHTML =
        '<div class="auto-head"><div><div class="auto-name">' + esc(a.name) + '</div>' +
        '<div class="auto-meta">' + esc(a.enabled ? 'On' : 'Paused') + ' · ' +
        esc(trigger) + ' · ' + steps + (steps === 1 ? ' action' : ' actions') +
        (a.last_run_at ? ' · last ran ' +
        esc(String(a.last_run_at).slice(0, 16)) : ' · not run yet') +
        (a.last_run ? ' · <span class="run-status ' + esc(a.last_run.status) + '">' +
          esc(automationRunLabel(a.last_run.status)) + '</span>' : '') +
        '</div></div></div>';
      var actions = el('div', 'auto-actions');
      var toggle = el('button', 'btn', a.enabled ? 'Pause' : 'Turn on');
      toggle.onclick = function () {
        api('PUT', '/api/automations/' + a.id, { enabled: !a.enabled })
          .then(refresh).catch(function (e) { toast(e.message, false); });
      };
      var edit = el('button', 'btn', 'Edit');
      edit.onclick = function () { openEditor(a); };
      var del = el('button', 'btn', 'Delete');
      del.onclick = function () {
        if (!confirm('Delete "' + a.name + '"?')) return;
        api('DELETE', '/api/automations/' + a.id).then(refresh)
          .catch(function (e) { toast(e.message, false); });
      };
      var run = el('button', 'btn', 'Try it now');
      run.onclick = function () {
        run.disabled = true;
        api('POST', '/api/automations/' + a.id + '/run').then(function (d) {
          toast('Starting a test run…');
          watchJob(d.job_id, run, function () { run.disabled = false; });
        }).catch(function (e) {
          run.disabled = false;
          toast(e.message, false);
        });
      };
      if (a.last_run && a.last_run.status === 'awaiting_approval') {
        var go = el('button', 'btn btn-primary', 'Approve & continue');
        go.onclick = function () {
          go.disabled = true;
          api('POST', '/api/automations/' + a.id + '/resume').then(function (d) {
            toast('Continuing…');
            watchJob(d.job_id, go, function () { go.disabled = false; refresh(); });
          }).catch(function (e) { go.disabled = false; toast(e.message, false); });
        };
        actions.appendChild(go);
      }
      actions.appendChild(toggle); actions.appendChild(run);
      actions.appendChild(edit); actions.appendChild(del);
      box.appendChild(actions);
      return box;
    }

    function refresh() {
      api('GET', '/api/automations').then(function (d) {
        body.innerHTML = '';
        var rows = d.automations || [];
        if (!rows.length) {
          var blank = el('div', 'panel-card empty-state');
          blank.innerHTML = '<div class="big">' + icon('cog') + '</div>' +
            '<strong>Nothing runs automatically yet.</strong>' +
            '<p>Describe what you want above. The assistant builds it and you approve it ' +
            'once.</p>';
          body.appendChild(blank);
          return;
        }
        rows.forEach(function (a) { body.appendChild(card(a)); });
      }).catch(function (e) { toast(e.message, false); });
    }

    // The editor is a step list for now; the canvas arrives next, reading this same shape.
    function openEditor(a) {
      state.openAutomation = a ? a.id : 0;
      var modal = el('div', 'auto-modal');
      var panel = el('div', 'auto-panel');
      var head = el('div', 'auto-panel-head');
      head.appendChild(el('h3', 'card-title', a ? a.name : 'New automation'));
      var close = el('button', 'btn', 'Close');
      close.onclick = function () {
        state.openAutomation = 0;      // the manager must not keep editing a closed graph
        modal.parentNode.removeChild(modal);
      };
      head.appendChild(close);
      panel.appendChild(head);

      var nameField = el('input');
      nameField.placeholder = 'Name, e.g. Save tour enquiries';
      nameField.value = a ? a.name : '';
      panel.appendChild(nameField);

      // The trigger in the client's words. The form picker lists actual form names; the
      // raw event field is under "Something else" for an operator who needs it.
      var triggerConfig = (a && a.trigger_config) || {};
      var currentKind = 'manual';
      if (a && a.trigger_type === 'schedule') currentKind = 'schedule';
      if (a && a.trigger_type === 'event') {
        if (triggerConfig.event === 'form.submitted') currentKind = 'form';
        else if (triggerConfig.event === 'contact.created') currentKind = 'contact';
        else currentKind = 'other';
      }
      var whenLabel = el('p', 'fine-print', 'When should it run?');
      whenLabel.style.margin = '0';
      panel.appendChild(whenLabel);

      var triggerKind = el('select', 'auto-trigger');
      triggerKind.setAttribute('aria-label', 'When should it run');
      var triggerOptions = [
        { value: 'manual', label: 'Only when I press Try it now' },
        { value: 'form', label: 'When someone sends a form' },
        { value: 'contact', label: 'When a new contact is added' },
        { value: 'schedule', label: 'On a schedule' }
      ];
      // Only a legacy draft that already has an unusual event keeps that option. A normal
      // user never sees a technical choice.
      if (currentKind === 'other') {
        triggerOptions.push({ value: 'other', label: 'Something else (advanced)' });
      }
      triggerOptions.forEach(function (option) {
        var node = el('option', null, option.label);
        node.value = option.value;
        triggerKind.appendChild(node);
      });
      triggerKind.value = currentKind;
      panel.appendChild(triggerKind);

      var formSelect = el('select', 'auto-event');
      formSelect.setAttribute('aria-label', 'Which form');
      if (!formChoices.length) {
        var noForms = el('option', null, 'No forms yet — ask the assistant to make one');
        noForms.value = '';
        formSelect.appendChild(noForms);
      }
      formChoices.forEach(function (form) {
        var option = el('option', null, form.name);
        option.value = String(form.id);
        formSelect.appendChild(option);
      });
      var savedForm = triggerConfig.form_id ? String(triggerConfig.form_id) : '';
      if (savedForm && !formChoices.some(function (form) {
        return String(form.id) === savedForm;
      })) {
        var keptForm = el('option', null, 'Form #' + savedForm);
        keptForm.value = savedForm;
        formSelect.appendChild(keptForm);
      }
      formSelect.value = savedForm;
      panel.appendChild(formSelect);

      var scheduleSelect = el('select', 'auto-event');
      scheduleSelect.setAttribute('aria-label', 'How often');
      var scheduleOptions = [
        { value: '60', label: 'Every hour' },
        { value: '1440', label: 'Every day' },
        { value: '10080', label: 'Every week' }
      ];
      var savedEvery = String(triggerConfig.every_minutes || 1440);
      if (!scheduleOptions.some(function (option) { return option.value === savedEvery; })) {
        scheduleOptions.push({ value: savedEvery, label: 'Every ' + savedEvery + ' minutes' });
      }
      scheduleOptions.forEach(function (option) {
        var node = el('option', null, option.label);
        node.value = option.value;
        scheduleSelect.appendChild(node);
      });
      scheduleSelect.value = savedEvery;
      panel.appendChild(scheduleSelect);

      var eventField = el('input', 'auto-event');
      eventField.placeholder = 'Event name, e.g. contact.created';
      eventField.setAttribute('aria-label', 'Advanced event name');
      eventField.value = triggerConfig.event || '';
      panel.appendChild(eventField);

      function syncTriggerFields() {
        formSelect.style.display = triggerKind.value === 'form' ? '' : 'none';
        scheduleSelect.style.display = triggerKind.value === 'schedule' ? '' : 'none';
        eventField.style.display = triggerKind.value === 'other' ? '' : 'none';
      }
      triggerKind.onchange = syncTriggerFields;
      syncTriggerFields();

      var stepsTitle = el('p', 'fine-print', 'What it does');
      stepsTitle.style.margin = '0';
      panel.appendChild(stepsTitle);

      var steps = a ? a.steps : STARTER;
      var list = el('div', 'auto-steps');
      list.innerHTML = '<div class="auto-step-head">Actions</div>';
      var advancedToggle = el('label', 'fine-print auto-advanced');
      var advancedBox = el('input');
      advancedBox.type = 'checkbox';
      advancedBox.onchange = function () {
        list.classList.toggle('show-advanced', advancedBox.checked);
      };
      advancedToggle.appendChild(advancedBox);
      advancedToggle.appendChild(document.createTextNode(' Advanced settings'));
      panel.appendChild(advancedToggle);
      steps.forEach(function (step, index) {
        var row = el('div', 'auto-step');
        row.innerHTML = '<span class="auto-step-num">' + (index + 1) + '</span>' +
          '<span class="auto-step-title">' + esc(step.title || step.id) + '</span>' +
          '<span class="auto-step-type">' + esc(automationStepLabel(step.type)) + '</span>';
        // A condition is a count compared with a number - "fewer than 1 email". The editor
        // writes those three fields straight into step.config, which Save posts unchanged.
        if (step.type === 'condition') {
          var cfg = step.config || (step.config = {});
          var rules = el('div', 'auto-cond');
          function condPicker(options, key, fallback) {
            var sel = el('select', 'auto-cond-select');
            options.forEach(function (o) {
              var opt = el('option', null, o.label);
              opt.value = o.value;
              sel.appendChild(opt);
            });
            sel.value = cfg[key] || fallback;
            sel.onchange = function () { cfg[key] = sel.value; };
            return sel;
          }
          rules.appendChild(condPicker([
            { value: 'drafts', label: 'draft pages' },
            { value: 'sites', label: 'websites' },
            { value: 'failed_jobs', label: 'failed tasks' }
          ], 'fact', 'drafts')).setAttribute('aria-label', 'Condition fact');
          rules.appendChild(condPicker([
            { value: '==', label: 'is' }, { value: '!=', label: 'is not' },
            { value: '>', label: 'more than' }, { value: '>=', label: 'at least' },
            { value: '<', label: 'fewer than' }, { value: '<=', label: 'at most' }
          ], 'op', '>')).setAttribute('aria-label', 'Comparison');
          var num = el('input', 'auto-cond-num');
          num.type = 'number';
          num.min = '0';
          num.setAttribute('aria-label', 'Value');
          num.value = cfg.value === undefined ? '0' : String(cfg.value);
          num.oninput = function () { cfg.value = parseInt(num.value, 10) || 0; };
          rules.appendChild(num);
          var kindField = el('input', 'auto-cond-kind');
          kindField.placeholder = 'type, e.g. email';
          kindField.value = cfg.kind || '';
          kindField.oninput = function () { cfg.kind = kindField.value.trim(); };
          rules.appendChild(kindField);
          row.appendChild(rules);
        }
        // Tool steps used to require hand-written JSON in the graph. Two fields: the tool's
        // name, and its args as JSON with {{contact.id}} available at run time.
        if (step.type === 'tool') {
          var toolCfg = step.config || (step.config = {});
          var toolRow = el('div', 'auto-cond');
          var toolName = el('input', 'auto-cond-kind');
          toolName.placeholder = 'action, e.g. send_email';
          toolName.setAttribute('aria-label', 'Tool name');
          toolName.value = toolCfg.tool || '';
          toolName.oninput = function () { toolCfg.tool = toolName.value.trim(); };
          toolRow.appendChild(toolName);

          var argsField = el('input', 'auto-args');
          argsField.placeholder = '{"template_id": 3, "contact_id": "{{contact.id}}"}';
          argsField.setAttribute('aria-label', 'Tool arguments as JSON');
          argsField.value = toolCfg.args ? JSON.stringify(toolCfg.args) : '';
          argsField.style.minWidth = '320px';
          argsField.oninput = function () {
            var text = argsField.value.trim();
            if (!text) {
              toolCfg.args = {};
              argsField.title = 'No arguments';
              return;
            }
            try {
              toolCfg.args = JSON.parse(text);
              argsField.title = 'Valid JSON';
            } catch (e) {
              // Keep the typed text: Save refuses an invalid step rather than losing it.
              argsField.title = 'Not valid JSON yet - ' + e.message;
            }
          };
          toolRow.appendChild(argsField);
          row.appendChild(toolRow);
        }
        list.appendChild(row);
      });
      panel.appendChild(list);

      // Read-only graph: the same steps JSON, drawn. Zoom and full screen come from the
      // shell, drag from attachDrag - the canvas is shared with the draft preview.
      var layout = {};
      steps.forEach(function (step, index) {
        var saved = (a && a.layout && a.layout[step.id]) || null;
        layout[step.id] = saved
          ? { x: saved.x, y: saved.y }
          : { x: 20, y: 20 + index * 84 };
      });
      var nodeStates = {};
      var shell = graphShell(function () {
        // steps is reassigned when a draft is previewed, so read it, never close over it.
        return { steps: steps, layout: layout, states: nodeStates };
      }, { draggable: true });
      function draw() { shell.draw(); }
      panel.appendChild(shell.node);
      panel.appendChild(el('p', 'fine-print',
        'Drag a step to move it. Scroll or pinch to zoom, Expand for the whole canvas.'));

      // A draft from the agent is offered here, never applied silently: preview swaps the
      // canvas over to the proposed graph, Apply is the only thing that saves it.
      var bannerHost = el('div');
      panel.appendChild(bannerHost);
      var previewOf = null;

      if (a) {
        api('GET', '/api/automations/proposals?status=pending').then(function (d) {
          var draft = (d.proposals || []).filter(function (p) {
            return String(p.automation_id) === String(a.id);
          })[0];
          if (!draft) return;
          var bar = el('div', 'auto-proposal');
          var label = el('div');
          label.innerHTML = '<strong>A change is waiting for your approval</strong>' +
            '<div class="fine-print">' + esc(draft.note || ((draft.steps || []).length +
              ' actions · proposed ' + String(draft.created_at || '').slice(11, 16))) +
            '</div>';
          bar.appendChild(label);

          var view = el('button', 'btn btn-ghost btn-sm', 'See the draft');
          var savedSteps = null;
          var savedLayout = null;
          view.onclick = function () {
            if (savedSteps) {
              steps = savedSteps;
              Object.keys(layout).forEach(function (key) { delete layout[key]; });
              Object.keys(savedLayout).forEach(function (key) { layout[key] = savedLayout[key]; });
              savedSteps = null;
              savedLayout = null;
              modal.dataset.previewing = '';
              view.textContent = 'See the draft';
              draw();
              return;
            }
            savedSteps = steps;
            savedLayout = JSON.parse(JSON.stringify(layout));
            steps = draft.steps;
            steps.forEach(function (step, index) {
              if (!layout[step.id]) layout[step.id] = { x: 20, y: 20 + index * 84 };
            });
            modal.dataset.previewing = '1';
            view.textContent = 'Hide the draft';
            draw();
          };

          var apply = el('button', 'btn btn-primary btn-sm', 'Approve & turn on');
          apply.onclick = function () {
            apply.disabled = true;
            api('POST', '/api/automations/proposals/' + draft.id + '/apply').then(function () {
              toast('Approved — this automation now runs by itself', true);
              modal.parentNode.removeChild(modal);
              refresh();
            }).catch(function (e) {
              apply.disabled = false;
              toast(e.message, false);
            });
          };

          var drop = el('button', 'btn btn-ghost btn-sm', 'Discard');
          drop.onclick = function () {
            api('POST', '/api/automations/proposals/' + draft.id + '/discard').then(function () {
              bannerHost.innerHTML = '';
              toast('Draft discarded', true);
            }).catch(function (e) { toast(e.message, false); });
          };

          bar.appendChild(view);
          bar.appendChild(apply);
          bar.appendChild(drop);
          bannerHost.appendChild(bar);
          previewOf = draft;
        }).catch(function () { /* no banner is not an error */ });
      }

      // Live states: the job already emits {"node": id, "status": ...} per step, so this
      // only has to recolour boxes - no new backend, no websocket.
      function followRun(jobId, runBtn) {
        var after = 0;
        var timer = setInterval(function () {
          api('GET', '/api/jobs/' + jobId + '/events?after=' + after).then(function (res) {
            (res.events || []).forEach(function (ev) {
              after = Math.max(after, ev.seq || 0);
              if (ev.type !== 'node') return;
              var data = null;
              try { data = JSON.parse(ev.content || '{}'); } catch (e) { return; }
              if (data && data.node) nodeStates[data.node] = String(data.status || '');
            });
            draw();
            var status = (res.job || {}).status;
            if (['done', 'failed', 'cancelled'].indexOf(status) !== -1) {
              clearInterval(timer);
              runBtn.disabled = false;
              refresh();
            }
          }).catch(function () { clearInterval(timer); runBtn.disabled = false; });
        }, 1500);
      }

      var save = el('button', 'btn btn-primary', 'Save changes');
      save.onclick = function () {
        // While previewing, the canvas shows the *draft*. Saving here would quietly write
        // the assistant's graph over the saved one and skip the whole review step.
        if (modal.dataset.previewing) {
          toast('You are looking at a draft — approve it, or hide the draft to save your ' +
                'own edits', false);
          return;
        }
        var triggerType = 'manual';
        var triggerConfig = {};
        if (triggerKind.value === 'form') {
          if (!formSelect.value) {
            toast('Pick a form first', false);
            return;
          }
          triggerType = 'event';
          triggerConfig = { event: 'form.submitted',
                            form_id: parseInt(formSelect.value, 10) || 0 };
        } else if (triggerKind.value === 'contact') {
          triggerType = 'event';
          triggerConfig = { event: 'contact.created' };
        } else if (triggerKind.value === 'schedule') {
          triggerType = 'schedule';
          triggerConfig = { every_minutes: parseInt(scheduleSelect.value, 10) || 1440 };
        } else if (triggerKind.value === 'other') {
          triggerType = 'event';
          triggerConfig = { event: (eventField.value || '').trim() };
        }
        var payload = { name: nameField.value, steps: steps, trigger_type: triggerType,
                        trigger_config: triggerConfig,
                        layout: layout };
        var req = a ? api('PUT', '/api/automations/' + a.id, payload)
                    : api('POST', '/api/automations', payload);
        req.then(function () {
          toast('Saved');
          modal.parentNode.removeChild(modal);
          refresh();
        }).catch(function (e) { toast(e.message, false); });
      };
      panel.appendChild(save);

      if (a) {
        var runBtn = el('button', 'btn', 'Try it and watch');
        runBtn.onclick = function () {
          panel.querySelectorAll('.auto-node.done, .auto-node.running').forEach(function () {
            this.classList.remove('done', 'running');
          });
          nodeStates = {};
          draw();
          runBtn.disabled = true;
          api('POST', '/api/automations/' + a.id + '/run').then(function (d) {
            toast('Starting a test run…');
            followRun(d.job_id, runBtn);
          }).catch(function (e) {
            runBtn.disabled = false;
            toast(e.message, false);
          });
        };
        panel.appendChild(runBtn);
      }
      modal.appendChild(panel);
      modal.onclick = function (ev) { if (ev.target === modal) close.onclick(); };
      document.body.appendChild(modal);
    }

    add.onclick = function () { openEditor(null); };
    refresh();
    loadDrafts();
    loadTools();
    return container;
  }

  // One SVG, no library: boxes and bezier links. Positions come from the saved layout, or
  // fall back to a vertical stack so a graph is never unreadable.
  function graphSvg(steps, layout, states) {
    var NODE_W = 210, NODE_H = 44, GAP = 40, pos = {}, i;
    for (i = 0; i < steps.length; i++) {
      var saved = layout && layout[steps[i].id];
      pos[steps[i].id] = {
        x: saved ? saved.x : 20,
        y: saved ? saved.y : 20 + i * (NODE_H + GAP)
      };
    }
    var width = 20, height = 20;
    Object.keys(pos).forEach(function (id) {
      width = Math.max(width, pos[id].x + NODE_W + 20);
      height = Math.max(height, pos[id].y + NODE_H + 20);
    });
    var out = ['<svg class="auto-svg" viewBox="0 0 ' + width + ' ' + height + '" ' +
      'width="100%" role="img" aria-label="Automation flow">',
      '<defs><marker id="auto-arrow" viewBox="0 0 10 10" refX="9" refY="5" ' +
      'markerWidth="6" markerHeight="6" orient="auto"><path d="M0 0 L10 5 L0 10 z" ' +
      'fill="#94a3b8"/></marker></defs>'];
    steps.forEach(function (step) {
      (step.next || []).forEach(function (target) {
        var a = pos[step.id], b = pos[target];
        if (!a || !b) return;
        var x1 = a.x + NODE_W / 2, y1 = a.y + NODE_H, x2 = b.x + NODE_W / 2, y2 = b.y;
        var mid = y1 + Math.max(18, (y2 - y1) / 2);
        out.push('<path d="M' + x1 + ' ' + y1 + ' C ' + x1 + ' ' + mid + ', ' + x2 + ' ' +
          mid + ', ' + x2 + ' ' + y2 + '" fill="none" stroke="#cbd5e1" stroke-width="2" ' +
          'marker-end="url(#auto-arrow)"/>');
      });
    });
    steps.forEach(function (step) {
      var p = pos[step.id];
      out.push('<g data-node="' + esc(step.id) + '" class="auto-node ' +
        esc((states && states[step.id]) || '') + '"><rect x="' + p.x + '" y="' + p.y + '" width="' + NODE_W + '" height="' +
        NODE_H + '" rx="10" fill="#fff" stroke="' +
        (step.type === 'gate' ? '#4338ca' : '#e2e8f0') + '" stroke-width="' +
        (step.type === 'gate' ? 2 : 1) + '"/>' +
        '<text x="' + (p.x + 12) + '" y="' + (p.y + 19) + '" font-size="12.5" ' +
        'font-weight="600" fill="#111827" font-family="inherit">' +
        esc(String(step.title || step.id).slice(0, 26)) + '</text>' +
        '<text x="' + (p.x + 12) + '" y="' + (p.y + 34) + '" font-size="10.5" ' +
        'fill="#94a3b8" letter-spacing=".06em" font-family="inherit">' +
        esc(automationStepLabel(step.type)) + '</text></g>');
    });
    out.push('</svg>');
    return out.join('');
  }

  // ---------- The graph canvas: zoom, pan, and a full-screen mode ----------
  // Zoom drives the SVG's viewBox rather than a CSS transform. That is the whole trick:
  // attachDrag() converts pointer travel through rect.width / viewBox.width, so leaving the
  // geometry in the element keeps node dragging exact at any zoom - a CSS scale would apply
  // that factor twice and make every drag feel wrong. k = 1 fits the whole graph; 8 is 8x.
  function graphShell(read, opts) {
    opts = opts || {};
    var MAX_K = 8;
    var wrap = el('div', 'auto-graph');
    var canvas = el('div', 'auto-canvas');
    var bar = el('div', 'auto-zoom');
    var minus = el('button', 'btn btn-ghost btn-sm', '−');
    var pct = el('span', 'auto-zoom-pct', '100%');
    var plus = el('button', 'btn btn-ghost btn-sm', '+');
    var fit = el('button', 'btn btn-ghost btn-sm', 'Fit');
    var expand = el('button', 'btn btn-ghost btn-sm', 'Expand');
    minus.type = plus.type = fit.type = expand.type = 'button';
    minus.title = 'Zoom out';
    plus.title = 'Zoom in';
    fit.title = 'Show the whole graph';
    expand.title = 'Fill the screen';
    pct.title = '100% fits the whole graph';
    [minus, pct, plus, fit, expand].forEach(function (node) { bar.appendChild(node); });
    wrap.appendChild(canvas);
    wrap.appendChild(bar);

    var view = { k: 1, x: 0, y: 0 };
    var bounds = { w: 1, h: 1 };

    function svg() { return canvas.querySelector('svg'); }

    function apply() {
      var node = svg();
      if (!node) return;
      var w = bounds.w / view.k, h = bounds.h / view.k;
      view.x = Math.max(0, Math.min(Math.max(0, bounds.w - w), view.x));
      view.y = Math.max(0, Math.min(Math.max(0, bounds.h - h), view.y));
      node.setAttribute('viewBox', [view.x, view.y, w, h].join(' '));
      pct.textContent = Math.round(view.k * 100) + '%';
    }

    // Zoom about a screen point, so the node under the cursor stays under the cursor.
    function zoomTo(k, clientX, clientY) {
      var node = svg();
      if (!node) return;
      var rect = node.getBoundingClientRect();
      var w = bounds.w / view.k, h = bounds.h / view.k;
      var fx = rect.width ? (clientX - rect.left) / rect.width : 0.5;
      var fy = rect.height ? (clientY - rect.top) / rect.height : 0.5;
      var px = view.x + fx * w, py = view.y + fy * h;
      k = Math.max(1, Math.min(MAX_K, k));
      var w2 = bounds.w / k, h2 = bounds.h / k;
      view.k = k;
      view.x = px - fx * w2;
      view.y = py - fy * h2;
      apply();
    }

    function zoomAround(k) {
      var rect = canvas.getBoundingClientRect();
      zoomTo(k, rect.left + rect.width / 2, rect.top + rect.height / 2);
    }

    function reset() { view.k = 1; view.x = 0; view.y = 0; apply(); }

    function draw() {
      var state = read();
      canvas.innerHTML = graphSvg(state.steps || [], state.layout || {}, state.states || {});
      var node = svg();
      if (node) {
        bounds.w = node.viewBox.baseVal.width || 1;
        bounds.h = node.viewBox.baseVal.height || 1;
      }
      apply();   // a redraw resets the viewBox to content bounds; put the view back
      if (opts.draggable) attachDrag(canvas, state.layout || {}, draw);
    }

    minus.onclick = function () { zoomAround(view.k / 1.25); };
    plus.onclick = function () { zoomAround(view.k * 1.25); };
    fit.onclick = reset;

    function setFull(on) {
      wrap.classList.toggle('is-full', on);
      document.body.classList.toggle('graph-full', on);
      expand.textContent = on ? 'Collapse' : 'Expand';
      expand.title = on ? 'Back to the panel (Esc)' : 'Fill the screen';
      apply();
    }
    expand.onclick = function () { setFull(!wrap.classList.contains('is-full')); };

    // Closing the editor while expanded must not leave the page scroll locked, so the
    // canvas collapses itself the moment it leaves the document.
    if (typeof MutationObserver === 'function') {
      var watcher = new MutationObserver(function () {
        if (wrap.isConnected) return;
        if (wrap.classList.contains('is-full')) setFull(false);
        watcher.disconnect();
      });
      watcher.observe(document.body, { childList: true, subtree: true });
    }

    // In the panel the page keeps its scroll; full screen the wheel zooms - and ctrl/cmd
    // zooms anywhere, which is also what a trackpad pinch arrives as.
    canvas.addEventListener('wheel', function (ev) {
      if (!wrap.classList.contains('is-full') && !ev.ctrlKey && !ev.metaKey) return;
      ev.preventDefault();
      zoomTo(view.k * (ev.deltaY < 0 ? 1.12 : 1 / 1.12), ev.clientX, ev.clientY);
    }, { passive: false });

    canvas.addEventListener('dblclick', function (ev) {
      if (ev.target.closest('[data-node]')) return;
      reset();
    });

    // Pan with one pointer, pinch with two. A press that starts on a node belongs to
    // attachDrag's handler, so it never pans the canvas underneath it.
    var pointers = {}, drag = null, pinch = null;

    function pair() {
      return Object.keys(pointers).map(function (id) { return pointers[id]; });
    }

    function begin() {
      var pts = pair();
      if (pts.length === 1) {
        drag = { x: pts[0].x, y: pts[0].y, vx: view.x, vy: view.y };
        pinch = null;
        canvas.classList.add('panning');
      } else if (pts.length === 2) {
        drag = null;
        pinch = {
          dist: Math.max(1, Math.hypot(pts[0].x - pts[1].x, pts[0].y - pts[1].y)),
          k: view.k,
          cx: (pts[0].x + pts[1].x) / 2,
          cy: (pts[0].y + pts[1].y) / 2
        };
      }
    }

    function move(ev) {
      if (!pointers[ev.pointerId]) return;
      pointers[ev.pointerId] = { x: ev.clientX, y: ev.clientY };
      var node = svg();
      if (!node) return;
      var rect = node.getBoundingClientRect();
      var pts = pair();
      if (pinch && pts.length >= 2) {
        var dist = Math.max(1, Math.hypot(pts[0].x - pts[1].x, pts[0].y - pts[1].y));
        zoomTo(pinch.k * (dist / pinch.dist), pinch.cx, pinch.cy);
        return;
      }
      if (!drag || !rect.width || !rect.height) return;
      var w = bounds.w / view.k, h = bounds.h / view.k;
      view.x = drag.vx - (ev.clientX - drag.x) * (w / rect.width);
      view.y = drag.vy - (ev.clientY - drag.y) * (h / rect.height);
      apply();
    }

    function end(ev) {
      delete pointers[ev.pointerId];
      if (!Object.keys(pointers).length) {
        drag = null;
        pinch = null;
        canvas.classList.remove('panning');
      } else {
        begin();
      }
    }

    canvas.addEventListener('pointerdown', function (ev) {
      if (ev.button && ev.button !== 0) return;
      if (ev.target.closest('[data-node]')) return;
      pointers[ev.pointerId] = { x: ev.clientX, y: ev.clientY };
      begin();
    });
    window.addEventListener('pointermove', move);
    window.addEventListener('pointerup', end);
    window.addEventListener('pointercancel', end);

    // Esc to leave, +/-/0 to zoom - only while expanded, and only while this canvas is on
    // the page (an editor opened twice must not answer for the one that was closed).
    document.addEventListener('keydown', function (ev) {
      if (!wrap.isConnected || !wrap.classList.contains('is-full')) return;
      if (ev.key === 'Escape') { setFull(false); return; }
      if (ev.key === '+' || ev.key === '=') { zoomAround(view.k * 1.25); ev.preventDefault(); }
      if (ev.key === '-') { zoomAround(view.k / 1.25); ev.preventDefault(); }
      if (ev.key === '0') { reset(); ev.preventDefault(); }
    });

    draw();
    return { node: wrap, draw: draw, view: view, fit: reset };
  }

  // Pointer drag on an SVG group. The scale factor matters: the SVG scales to the panel
  // width, so pixels of mouse travel are not pixels of viewBox.
  function attachDrag(container, layout, redraw) {
    var svg = container.querySelector('svg');
    if (!svg) return;
    var vb = svg.viewBox.baseVal;
    Array.prototype.forEach.call(svg.querySelectorAll('[data-node]'), function (g) {
      g.style.cursor = 'grab';
      g.addEventListener('pointerdown', function (ev) {
        var id = g.getAttribute('data-node');
        ev.preventDefault();
        var rect = svg.getBoundingClientRect();
        var scale = vb.width ? rect.width / vb.width : 1;
        var startX = ev.clientX, startY = ev.clientY;
        var from = { x: layout[id].x, y: layout[id].y };
        g.style.cursor = 'grabbing';
        function move(e) {
          var next = {
            x: Math.max(0, Math.round(from.x + (e.clientX - startX) / scale)),
            y: Math.max(0, Math.round(from.y + (e.clientY - startY) / scale))
          };
          g.setAttribute('transform', 'translate(' + (next.x - from.x) + ',' +
            (next.y - from.y) + ')');
          layout[id] = next;
        }
        function up() {
          window.removeEventListener('pointermove', move);
          window.removeEventListener('pointerup', up);
          g.style.cursor = 'grab';
          redraw();
        }
        window.addEventListener('pointermove', move);
        window.addEventListener('pointerup', up);
      });
    });
  }

  // ---------- Forms: what a client sends people, and what comes back ----------
  // The list is deliberately plain - name, kind, live state, answers so far - because those
  // are the three things a client checks. Editing arrives next; today a form can be created,
  // published and read, which is enough to start collecting real answers.
  // Plain names for what forms_engine stores ("radio", "quiz"); the values stay the same.
  var FORM_KINDS = [['form', 'Form'], ['survey', 'Survey'], ['quiz', 'Quiz']];
  var QUESTION_TYPES = [['text', 'Short answer'], ['textarea', 'Long answer'],
    ['email', 'Email'], ['phone', 'Phone number'], ['number', 'Number'], ['date', 'Date'],
    ['select', 'Dropdown'], ['radio', 'Pick one'], ['checkbox', 'Pick several'],
    ['rating', 'Rating']];
  function formKindLabel(kind) {
    var hit = FORM_KINDS.filter(function (pair) { return pair[0] === kind; })[0];
    return hit ? hit[1] : (kind || 'Form');
  }
  function optionsSelect(pairs, value) {
    var select = el('select');
    pairs.forEach(function (pair) {
      var option = el('option', null, pair[1]);
      option.value = pair[0];
      select.appendChild(option);
    });
    select.value = value;
    return select;
  }
  // A visible label tied to its control, with optional help underneath.
  function labelled(text, control, help) {
    var wrap = el('label', 'field');
    wrap.appendChild(el('span', null, text));
    wrap.appendChild(control);
    if (help) wrap.appendChild(el('small', 'muted', help));
    return wrap;
  }

  function viewForms() {
    var container = el('div', 'container');
    var head = el('div', 'page-head');
    head.innerHTML = '<div><h2>Forms</h2><p class="muted">Forms, surveys and quizzes. ' +
      'Each one has its own link to share, and everyone who answers is added to ' +
      (isOwner(state.user) ? 'Contacts' : 'People') + '.</p></div>';
    var add = el('button', 'btn btn-primary', '+ New form');
    head.appendChild(add);
    container.appendChild(head);

    var body = el('div');
    container.appendChild(body);

    function load() {
      body.innerHTML = '';
      api('GET', '/api/forms').then(function (d) {
        var rows = d.forms || [];
        if (!rows.length) {
          var empty = el('div', 'panel-card empty-state');
          empty.innerHTML = '<div class="big">' + icon('form') + '</div>' +
            '<strong>No forms yet</strong>' +
            '<p>A contact form, a booking request, a short survey or a quiz. Build one ' +
            'yourself, or tell your AI team what you want to ask and it writes the ' +
            'questions for you.</p><div class="empty-actions"></div>';
          if (!isOwner(state.user)) add.hidden = true;
          var formActions = empty.querySelector('.empty-actions');
          var firstForm = el('button', 'btn btn-primary', 'Make a form');
          firstForm.type = 'button';
          firstForm.onclick = function () { add.click(); };
          formActions.appendChild(firstForm);
          var askForm = el('button', 'btn btn-ghost', 'Have AI write one');
          askForm.type = 'button';
          askForm.onclick = function () {
            openStudioWithPrompt('Make a contact form for my website that asks for ', false);
          };
          formActions.appendChild(askForm);
          body.appendChild(empty);
          return;
        }
        add.hidden = false;
        rows.forEach(function (item) { body.appendChild(card(item)); });
      }).catch(function (e) { toast(e.message, false); });
    }

    function card(item) {
      var box = el('div', 'panel-card auto-card');
      // The API decides: the client's own live domain first, the platform as fallback.
      // A form shared from here must not send a visitor to the platform when the
      // client has a perfectly good domain of their own.
      var link = absoluteLink(item.public_url || ('/f/' + item.slug));
      var status = item.status === 'published' ? 'Live'
        : (item.status === 'archived' ? 'Archived' : 'Draft');
      box.innerHTML = '<div class="auto-head"><div><div class="auto-name">' + esc(item.name) +
        '</div><div class="auto-meta">' + esc(formKindLabel(item.kind)) + ' · ' + item.question_count +
        (item.question_count === 1 ? ' question' : ' questions') + ' · ' +
        (item.responses || 0) + ' answer' + ((item.responses || 0) === 1 ? '' : 's') +
        ' · <span class="run-status ' + esc(item.status) + '">' + esc(status) + '</span></div>' +
        '</div></div><div class="fine-print">' + esc(link) + '</div>';

      var actions = el('div', 'auto-actions');


      var copy = el('button', 'btn btn-ghost btn-sm', 'Copy link');
      copy.onclick = function () {
        navigator.clipboard.writeText(link)
          .then(function () { toast('Link copied', true); })
          .catch(function () { toast('Copy failed', false); });
      };

      var answerCount = item.responses || 0;
      var answers = el('button', 'btn btn-ghost btn-sm',
        'Answers' + (answerCount ? ' (' + answerCount + ')' : ''));
      answers.onclick = function () { location.hash = '#/app/forms/' + item.id + '/responses'; };

      var edit = el('button', 'btn btn-primary btn-sm', 'Edit form');
      edit.onclick = function () { location.hash = '#/app/forms/' + item.id; };

      function publishToggle() {
        api('PUT', '/api/forms/' + item.id,
            { status: item.status === 'published' ? 'draft' : 'published' })
          .then(function (saved) {
            var updated = (saved && saved.form) || {};
            toast(item.status === 'published' ? 'Unpublished'
                 : 'Live at ' + absoluteLink(updated.public_url || link), true);
            load();
          })
          .catch(function (e) { toast(e.message, false); });
      }

      function removeForm() {
        if (!window.confirm('Delete “' + item.name + '”? A form with answers is archived ' +
                            'instead of removed.')) return;
        api('DELETE', '/api/forms/' + item.id).then(function (d) {
          toast(d.archived ? 'Archived - it has ' + d.responses + ' answers' : 'Deleted', true);
          load();
        }).catch(function (e) { toast(e.message, false); });
      }

      // One main action per row; the rest live behind the row menu.
      var more = rowMenu([
        { label: item.status === 'published' ? 'View the live form' : 'Preview the form',
          run: function () {
            window.open(item.status === 'published' ? link : link + '?preview=1', '_blank',
                        'noopener');
          } },
        { label: item.status === 'published' ? 'Unpublish' : 'Publish', run: publishToggle },
        { label: 'Delete', danger: true, run: removeForm }
      ]);
      [edit, answers, copy, more].forEach(function (button) {
        actions.appendChild(button);
      });
      box.appendChild(actions);
      return box;
    }

    // The shared dialog, so labels, button order and Escape behave like every other one.
    add.onclick = function () {
      formModal('New form', [
        { name: 'name', label: 'Name', placeholder: 'e.g. Cake order request' },
        { name: 'kind', label: 'Type', type: 'select',
          options: FORM_KINDS.map(function (pair) { return { value: pair[0], label: pair[1] }; }),
          value: 'form', help: 'You can add questions, pages and scoring next.' }
      ], function (data, fail, ok) {
        api('POST', '/api/forms', {
          name: (data.name || '').trim() || 'Untitled form',
          kind: data.kind,
          questions: [{ id: 'q1', type: 'text', label: 'What would you like to know?', page: 0 }]
        }).then(function (d) {
          ok();
          toast('Created \u201c' + d.form.name + '\u201d', true);
          // Straight into the builder: a new form with one placeholder question is not done.
          location.hash = '#/app/forms/' + d.form.id;
        }).catch(function (e) { fail(e.message); });
      }, 'Create form');
    };
    load();
    return container;
  }

  // Every answer to one form, newest first. The CSV is the same rows, so nobody has to retype
  // a report out of a table.
  function viewFormResponses(formId) {
    var container = el('div', 'container');
    var head = el('div', 'page-head');
    var title = el('div');
    head.appendChild(title);
    var bar = el('div', 'page-actions');
    var back = el('button', 'btn btn-ghost', '\u2190 Forms');
    back.onclick = function () { location.hash = '#/app/forms'; };
    var csv = el('a', 'btn btn-ghost', 'Download spreadsheet (CSV)');
    csv.href = '/api/forms/' + formId + '/responses.csv';
    bar.appendChild(back);
    bar.appendChild(csv);
    head.appendChild(bar);
    container.appendChild(head);
    var body = el('div');
    container.appendChild(body);

    api('GET', '/api/forms/' + formId + '/responses').then(function (d) {
      var item = d.form || {};
      var rows = d.responses || [];
      var questions = item.questions || [];
      title.innerHTML = '<h2>' + esc(item.name || 'Form') + '</h2><p class="muted">' +
        esc(formKindLabel(item.kind)) + ' \u00b7 ' + rows.length + ' answer' +
        (rows.length === 1 ? '' : 's') + ' \u00b7 ' +
        (item.status === 'published' ? 'Live' : 'Not published') + '</p>';
      var quiz = item.kind === 'quiz';
      if (!rows.length) {
        var empty = el('div', 'panel-card empty-state');
        empty.innerHTML = '<div class="big">' + icon('form') + '</div>' +
          '<strong>No answers yet.</strong>' +
          '<p>Publish the form and share its link.</p>';
        body.appendChild(empty);
        return;
      }
      var table = el('table', 'table');
      table.innerHTML = '<thead><tr><th>Received</th>' + (quiz ? '<th>Score</th>' : '') +
        questions.map(function (question) {
          return '<th>' + esc(question.label || question.id) + '</th>';
        }).join('') + '</tr></thead>';
      var tbody = el('tbody');
      rows.forEach(function (row) {
        var cells = questions.map(function (question) {
          var value = (row.answers || {})[question.id];
          if (Array.isArray(value)) value = value.join(', ');
          return '<td>' + esc(value === undefined || value === '' ? '-' : String(value)) +
            '</td>';
        }).join('');
        tbody.innerHTML += '<tr><td class="muted" title="' + esc(fmtDate(row.created_at)) +
          '">' + esc(shortTime(row.created_at)) + '</td>' +
          (quiz ? '<td>' + (row.max_score ? row.score + '/' + row.max_score : '-') + '</td>'
                : '') + cells + '</tr>';
      });
      table.appendChild(tbody);
      body.appendChild(table);
      if (item.kind === 'quiz') {
        body.appendChild(el('p', 'fine-print', 'Scores count only the questions each ' +
          'visitor was actually asked, so a branching quiz is marked out of its own path.'));
      }
    }).catch(function (e) {
      var problem = el('div', 'panel-card empty-state');
      problem.innerHTML = '<p><strong>' + esc(e.message) + '</strong></p>';
      body.appendChild(problem);
      toast(e.message, false);
    });
    return container;
  }

  // ---------- The form builder ----------
  // One document edited in place: questions, pages and settings live in `draft`, and only
  // Save writes them. Structural changes (add, delete, move) re-render; typing does not,
  // because re-rendering the field you are typing in is how a builder loses keystrokes.
  function viewFormBuilder(formId) {
    var container = el('div', 'container');
    var body = el('div');
    container.appendChild(body);
    var draft = null;

    function load() {
      api('GET', '/api/forms/' + formId).then(function (d) {
        draft = d.form || {};
        draft.questions = draft.questions || [];
        draft.settings = draft.settings || {};
        draft.pages = draft.pages || [];
        render();
      }).catch(function (e) { toast(e.message, false); });
    }

    function save(patch) {
      var payload = { name: draft.name, kind: draft.kind, questions: draft.questions,
                      pages: draft.pages, settings: draft.settings };
      Object.keys(patch || {}).forEach(function (key) { payload[key] = patch[key]; });
      return api('PUT', '/api/forms/' + formId, payload).then(function (d) {
        draft = d.form;
        toast(patch && patch.status
          ? (patch.status === 'published'
              ? 'Live at ' + absoluteLink(draft.public_url || ('/f/' + draft.slug))
              : 'Unpublished')
          : 'Saved', true);
        render();
      }).catch(function (e) { toast(e.message, false); });
    }

    function highestPage() {
      return draft.questions.reduce(function (top, question) {
        return Math.max(top, Number(question.page) || 0);
      }, 0);
    }

    function nextId() {
      var n = draft.questions.length + 1;
      while (draft.questions.some(function (q) { return q.id === 'q' + n; })) n += 1;
      return 'q' + n;
    }

    function row(question, index) {
      var box = el('div', 'panel-card');
      var head = el('div', 'auto-head');
      var title = el('strong', null, 'Question ' + (index + 1));
      head.appendChild(title);
      var tools = el('div', 'chip-input');
      var up = el('button', 'btn btn-ghost btn-sm', '\u2191');
      var down = el('button', 'btn btn-ghost btn-sm', '\u2193');
      up.setAttribute('aria-label', 'Move question ' + (index + 1) + ' up');
      down.setAttribute('aria-label', 'Move question ' + (index + 1) + ' down');
      var drop = el('button', 'btn btn-ghost btn-sm', 'Remove');
      up.disabled = index === 0;
      down.disabled = index === draft.questions.length - 1;
      up.onclick = function () { swap(index, index - 1); };
      down.onclick = function () { swap(index, index + 1); };
      drop.onclick = function () {
        draft.questions.splice(index, 1);
        render();
      };
      [up, down, drop].forEach(function (button) { tools.appendChild(button); });
      head.appendChild(tools);
      box.appendChild(head);

      var label = el('input');
      label.value = question.label || '';
      label.placeholder = 'The question, in the words your visitor reads';
      label.oninput = function () { question.label = label.value; };
      box.appendChild(labelled('Question', label));

      var line = el('div', 'form-row');
      var type = optionsSelect(QUESTION_TYPES, question.type || 'text');
      type.onchange = function () { question.type = type.value; render(); };
      line.appendChild(labelled('Answer type', type));

      // Pages only matter once a form has more than one; until then the number is noise.
      if (highestPage() > 0) {
        var page = el('input');
        page.type = 'number';
        page.min = '1';
        page.value = (Number(question.page) || 0) + 1;
        page.onchange = function () {
          question.page = Math.max(0, (Number(page.value) || 1) - 1);
        };
        line.appendChild(labelled('Page', page));
      }
      box.appendChild(line);

      var required = el('label', 'opt');
      var check = el('input');
      check.type = 'checkbox';
      check.checked = !!question.required;
      check.onchange = function () { question.required = check.checked; };
      required.appendChild(check);
      required.appendChild(el('span', null, 'Required - visitors must answer this'));
      box.appendChild(required);

      if (['select', 'radio', 'checkbox'].indexOf(question.type) >= 0) {
        var options = el('input');
        options.value = (question.options || []).map(function (option) {
          return typeof option === 'string' ? option : (option.label || option.value);
        }).join(', ');
        options.placeholder = 'e.g. Chocolate, Vanilla, Lemon';
        options.oninput = function () {
          question.options = options.value.split(',')
            .map(function (text) { return text.trim(); })
            .filter(function (text) { return text; });
        };
        box.appendChild(labelled('Choices', options, 'Separate them with commas.'));
      }

      if (draft.kind === 'quiz') {
        var marks = el('div', 'chip-input');
        var points = el('input');
        points.type = 'number';
        points.min = '0';
        points.style.width = '70px';
        points.value = (question.score || {}).points || 0;
        points.setAttribute('aria-label', 'Points for a correct answer');
        points.onchange = function () {
          question.score = question.score || {};
          question.score.points = Math.max(0, Number(points.value) || 0);
        };
        var correct = el('input');
        correct.value = (question.score || {}).correct || '';
        correct.placeholder = 'Correct answer (must match an option)';
        correct.setAttribute('aria-label', 'Correct answer');
        correct.oninput = function () {
          question.score = question.score || {};
          question.score.correct = correct.value;
        };
        marks.appendChild(points);
        marks.appendChild(correct);
        box.appendChild(marks);
      }
      box.appendChild(rule(question));
      return box;
    }

    function swap(from, to) {
      var moved = draft.questions.splice(from, 1)[0];
      draft.questions.splice(to, 0, moved);
      render();
    }

    // One branching rule per question in the UI. The engine allows a list; expressing it as
    // "after this answer, go there" is what a person actually means, and one line per
    // question is easier to read than a rules table. The first rule wins, which is the
    // engine's rule too.
    function rule(question) {
      // Skip logic is an advanced tool: folded away unless this question already has a rule.
      var fold = el('details', 'form-logic');
      var existing = (question.logic || [])[0] || {};
      fold.open = !!existing.goto;
      fold.appendChild(el('summary', null,
        existing.goto ? 'Skip logic (on)' : 'Add skip logic'));
      var box = el('div', 'chip-input');
      fold.appendChild(box);
      var when = existing.when || {};
      box.appendChild(el('span', 'fine-print', 'If this answer'));
      var op = el('select');
      [['is_set', 'is given'], ['eq', 'is'], ['ne', 'is not'], ['contains', 'contains'],
       ['gt', 'is more than'], ['lt', 'is less than'], ['is_empty', 'is empty']
      ].forEach(function (pair) {
        var option = el('option', null, pair[1]);
        option.value = pair[0];
        op.appendChild(option);
      });
      op.value = when.op || 'is_set';
      op.setAttribute('aria-label', 'Condition');
      box.appendChild(op);
      var value = el('input');
      value.value = when.value === undefined || when.value === null ? '' : String(when.value);
      value.placeholder = 'value';
      value.setAttribute('aria-label', 'Compared value');
      value.style.maxWidth = '160px';
      box.appendChild(value);
      box.appendChild(el('span', 'fine-print', 'then go to'));
      var target = el('select');
      var cont = el('option', null, 'the next question');
      cont.value = '';
      target.appendChild(cont);
      draft.questions.forEach(function (other) {
        var option = el('option', null, (other.label || other.id).slice(0, 40));
        option.value = other.id;
        target.appendChild(option);
      });
      var stop = el('option', null, 'the end of the form');
      stop.value = 'end';
      target.appendChild(stop);
      var pages = Math.max(highestPage() + 1, 1);
      for (var page = 0; page < pages; page++) {
        var jump = el('option', null, 'page ' + (page + 1));
        jump.value = 'page:' + page;
        target.appendChild(jump);
      }
      target.value = existing.goto || '';
      target.setAttribute('aria-label', 'Then go to');
      box.appendChild(target);

      function sync() {
        var goto = target.value;
        if (!goto) {
          delete question.logic;
          return;
        }
        question.logic = [{ when: { q: question.id, op: op.value, value: value.value },
                            goto: goto }];
      }
      op.onchange = sync;
      value.oninput = sync;
      target.onchange = sync;
      return fold;
    }

    function render() {
      body.innerHTML = '';
      var head = el('div', 'page-head');
      var titleBox = el('div');
      var pages = highestPage() + 1;
      titleBox.innerHTML = '<h2>' + esc(draft.name || 'Form') + '</h2><p class="muted">' +
        esc(formKindLabel(draft.kind)) + ' \u00b7 ' + draft.questions.length + ' question' +
        (draft.questions.length === 1 ? '' : 's') +
        (pages > 1 ? ' \u00b7 ' + pages + ' pages' : '') + ' \u00b7 ' +
        (draft.status === 'published' ? 'Live' : 'Not published yet') + '</p>';
      head.appendChild(titleBox);
      var bar = el('div', 'page-actions');
      var back = el('button', 'btn btn-ghost', '\u2190 Forms');
      back.onclick = function () { location.hash = '#/app/forms'; };
      var preview = el('button', 'btn btn-ghost', 'Preview');
      preview.onclick = function () {
        window.open(location.origin + '/f/' + draft.slug + '?preview=1', '_blank', 'noopener');
      };
      var saveBtn = el('button', 'btn btn-primary', 'Save');
      saveBtn.onclick = function () { save(); };
      var publish = el('button', 'btn',
                       draft.status === 'published' ? 'Unpublish' : 'Save & publish');
      publish.onclick = function () {
        save({ status: draft.status === 'published' ? 'draft' : 'published' });
      };
      [back, preview, publish, saveBtn].forEach(function (button) { bar.appendChild(button); });
      head.appendChild(bar);
      body.appendChild(head);

      var meta = el('div', 'panel-card');
      meta.appendChild(el('h3', 'card-title', 'Form settings'));
      var top = el('div', 'form-row');
      var name = el('input');
      name.value = draft.name || '';
      name.oninput = function () { draft.name = name.value; };
      top.appendChild(labelled('Form name', name));
      var kind = optionsSelect(FORM_KINDS, draft.kind || 'form');
      kind.onchange = function () { draft.kind = kind.value; render(); };
      top.appendChild(labelled('Type', kind, 'A quiz can score answers.'));
      meta.appendChild(top);
      var description = el('input');
      description.value = draft.settings.description || '';
      description.placeholder = 'e.g. Tell us about your order and we reply within a day';
      description.oninput = function () { draft.settings.description = description.value; };
      // Name and type are what every form needs; the look, the wording around it and the
      // contact mapping are More options, closed until someone wants them.
      var extras = moreOptions('More options',
        'Intro line, button, colour, thank-you message and contacts', null);
      extras.body.appendChild(labelled('Intro line', description, 'Shown under the title.'));
      var second = el('div', 'form-row');
      var submit = el('input');
      submit.value = draft.settings.submit_label || '';
      submit.placeholder = 'e.g. Send enquiry';
      submit.oninput = function () { draft.settings.submit_label = submit.value; };
      second.appendChild(labelled('Button text', submit));
      var brand = el('input');
      brand.type = 'color';
      brand.value = draft.settings.brand || '#4f46e5';
      brand.oninput = function () { draft.settings.brand = brand.value; };
      second.appendChild(labelled('Accent colour', brand));
      extras.body.appendChild(second);
      var success = el('input');
      success.value = draft.settings.success || '';
      success.placeholder = 'e.g. Thanks! We will be in touch soon.';
      success.oninput = function () { draft.settings.success = success.value; };
      extras.body.appendChild(labelled('Thank-you message', success,
        'What people see after they submit.'));

      var contact = el('label', 'opt');
      var contactCheck = el('input');
      contactCheck.type = 'checkbox';
      contactCheck.checked = draft.settings.create_contact !== false;
      contactCheck.onchange = function () {
        draft.settings.create_contact = contactCheck.checked;
      };
      contact.appendChild(contactCheck);
      contact.appendChild(el('span', null, 'Add people who answer to Contacts'));
      extras.body.appendChild(contact);
      meta.appendChild(extras.node);

      // The API has always accepted settings.contact as {role: question id}. It only matters
      // when the questions are not obviously "name" and "email", so it is folded away.
      draft.settings.contact = draft.settings.contact || {};
      var mapped = Object.keys(draft.settings.contact).length > 0;
      var fold = el('details', 'form-logic');
      fold.open = mapped;
      fold.appendChild(el('summary', null, 'Choose which answers become the contact name, ' +
        'email and phone'));
      fold.appendChild(el('p', 'fine-print', 'Usually detected automatically. Pick a ' +
        'question here if yours are worded differently, e.g. \u201cWho are you?\u201d.'));
      var crmMap = el('div', 'form-row');
      [['name', 'Name'], ['email', 'Email'], ['phone', 'Phone']].forEach(function (pair) {
        var role = pair[0];
        var select = el('select');
        var auto = el('option', null, 'Detect automatically');
        auto.value = '';
        select.appendChild(auto);
        draft.questions.forEach(function (question) {
          var option = el('option', null, (question.label || question.id).slice(0, 50));
          option.value = question.id;
          select.appendChild(option);
        });
        select.value = draft.settings.contact[role] || '';
        select.onchange = function () {
          if (select.value) draft.settings.contact[role] = select.value;
          else delete draft.settings.contact[role];
        };
        crmMap.appendChild(labelled(pair[1] + ' comes from', select));
      });
      fold.appendChild(crmMap);
      extras.body.appendChild(fold);
      body.appendChild(meta);

      if (!draft.questions.length) {
        body.appendChild(el('p', 'muted', 'No questions yet - add the first one below.'));
      }
      draft.questions.forEach(function (question, index) {
        body.appendChild(row(question, index));
      });

      // Adding happens where the list ends, not in the header far above it.
      var adders = el('div', 'chip-input');
      var add = el('button', 'btn', '+ Add question');
      add.onclick = function () {
        draft.questions.push({ id: nextId(), type: 'text', label: '',
                               page: highestPage(), required: false });
        render();
      };
      var addPage = el('button', 'btn btn-ghost', '+ Start a new page');
      addPage.onclick = function () {
        draft.questions.push({ id: nextId(), type: 'text', label: '',
                               page: highestPage() + 1, required: false });
        render();
      };
      adders.appendChild(add);
      adders.appendChild(addPage);
      body.appendChild(adders);
      body.appendChild(el('p', 'fine-print', 'Changes are kept when you press Save. ' +
        'Use Preview to try the form the way visitors see it.'));
    }

    load();
    return container;
  }

  // ---------- Activity bell ----------
  // What happened in the workspace since this person last looked: new contacts, form
  // answers, chatbot conversations, drafts ready, things published. The same feed
  // (activity.py) fills the dashboard's Recent activity card and the weekly email.
  var activityCache = { at: 0, data: null, promise: null };
  var bellPainters = [];
  var ACTIVITY_ICONS = {
    lead: 'user', form: 'form', chat: 'chat', draft: 'pen', published: 'globe',
    sent: 'mail', problem: 'alert', alert: 'trend', review: 'store'
  };

  function activityAvailable() {
    return !!state.user && (!isOwner(state.user) || !!state.user.acting_org);
  }

  function loadActivity(force) {
    if (!force && activityCache.data && Date.now() - activityCache.at < 30000) {
      return Promise.resolve(activityCache.data);
    }
    if (activityCache.promise) return activityCache.promise;
    activityCache.promise = api('GET', '/api/activity?limit=20').then(function (d) {
      activityCache = { at: Date.now(), data: d, promise: null };
      paintBells(d);
      return d;
    }, function (e) {
      activityCache.promise = null;
      throw e;
    });
    return activityCache.promise;
  }

  function paintBells(d) {
    bellPainters = bellPainters.filter(function (paint) { return paint(d); });
  }

  // A quiet refresh while the tab is in view, so a lead that arrives while someone is
  // working shows up without a reload.
  setInterval(function () {
    if (document.hidden || !bellPainters.length || !activityAvailable()) return;
    loadActivity(true).catch(function () {});
  }, 120000);

  function activityRow(item, compact) {
    var row = el('a', 'feed-row' + (item.unread ? ' is-unread' : ''));
    row.href = item.href || '#/app/dashboard';
    row.innerHTML = '<span class="feed-icon">' + icon(ACTIVITY_ICONS[item.kind] || 'alert') +
      '</span><span class="feed-text"><span class="feed-title">' + esc(item.title) +
      '</span>' + (item.detail && !compact
        ? '<span class="feed-detail">' + esc(item.detail) + '</span>' : '') +
      '</span><span class="feed-time" title="' + esc(fmtDate(item.at)) + '">' +
      esc(shortTime(item.at)) + '</span>';
    return row;
  }

  function activityBell() {
    var wrap = el('div', 'bell-wrap');
    if (!activityAvailable()) { wrap.hidden = true; return wrap; }
    var button = el('button', 'bell-btn');
    button.type = 'button';
    button.innerHTML = icon('bell') + '<span class="bell-count" hidden></span>';
    button.setAttribute('aria-label', 'Notifications');
    button.setAttribute('aria-haspopup', 'dialog');
    button.setAttribute('aria-expanded', 'false');
    button.title = 'What’s new';
    var count = button.querySelector('.bell-count');
    wrap.appendChild(button);
    function paint(d) {
      if (!wrap.isConnected && wrap.dataset.mounted) return false;
      var n = (d && d.unread) || 0;
      count.hidden = !n;
      count.textContent = n > 9 ? '9+' : String(n);
      button.setAttribute('aria-label', n ? 'Notifications, ' + n + ' new' : 'Notifications');
      return true;
    }
    bellPainters.push(paint);
    loadActivity().then(function (d) { wrap.dataset.mounted = '1'; paint(d); })
      .catch(function () { wrap.hidden = true; });

    var panel = null;
    function close() {
      if (!panel) return;
      if (panel.parentNode) panel.parentNode.removeChild(panel);
      panel = null;
      button.setAttribute('aria-expanded', 'false');
      document.removeEventListener('click', outside, true);
      document.removeEventListener('keydown', onKey);
      window.removeEventListener('hashchange', close);
    }
    function outside(event) {
      if (panel && !panel.contains(event.target) && !button.contains(event.target)) close();
    }
    function onKey(event) {
      if (event.key === 'Escape') { close(); button.focus(); }
    }
    button.onclick = function () {
      if (panel) { close(); return; }
      panel = el('div', 'bell-panel');
      panel.setAttribute('role', 'dialog');
      panel.setAttribute('aria-label', 'What’s new');
      panel.appendChild(el('div', 'bell-panel-head', 'What’s new'));
      var list = el('div', 'bell-list');
      list.appendChild(el('div', 'bell-empty', 'Loading…'));
      panel.appendChild(list);
      var digest = el('label', 'bell-digest');
      var box = el('input');
      box.type = 'checkbox';
      digest.appendChild(box);
      digest.appendChild(el('span', null, 'Email me a summary every week'));
      panel.appendChild(digest);
      document.body.appendChild(panel);
      var rect = button.getBoundingClientRect();
      var width = Math.min(360, window.innerWidth - 24);
      panel.style.width = width + 'px';
      panel.style.top = Math.round(rect.bottom + 8) + 'px';
      panel.style.left = Math.round(Math.max(12, Math.min(rect.left, window.innerWidth - width - 12))) + 'px';
      button.setAttribute('aria-expanded', 'true');
      setTimeout(function () { document.addEventListener('click', outside, true); }, 0);
      document.addEventListener('keydown', onKey);
      window.addEventListener('hashchange', close);
      loadActivity(true).then(function (d) {
        list.innerHTML = '';
        var items = d.items || [];
        if (!items.length) {
          list.appendChild(el('div', 'bell-empty',
            'Nothing new yet. New contacts, form answers, chatbot conversations and ' +
            'finished drafts will show up here.'));
        }
        items.forEach(function (item) { list.appendChild(activityRow(item)); });
        box.checked = !!d.weekly_digest;
        if (d.unread) {
          // Opening the bell is reading it. The dots stay on this panel until it closes.
          api('POST', '/api/activity/seen').then(function () {
            var seen = {};
            Object.keys(d).forEach(function (key) { seen[key] = d[key]; });
            seen.unread = 0;
            seen.items = (d.items || []).map(function (item) {
              var copy = {};
              Object.keys(item).forEach(function (key) { copy[key] = item[key]; });
              copy.unread = false;
              return copy;
            });
            activityCache.data = seen;
            paintBells(seen);
          }).catch(function () {});
        }
      }).catch(function (e) {
        list.innerHTML = '';
        list.appendChild(el('div', 'bell-empty', e.message));
      });
      box.onchange = function () {
        api('PUT', '/api/activity/digest', { enabled: box.checked }).then(function () {
          toast(box.checked ? 'You will get a weekly summary by email'
                            : 'Weekly summary turned off', true);
        }).catch(function (e) {
          box.checked = !box.checked;
          toast(e.message, false);
        });
      };
    };
    return wrap;
  }

  // ---------- Workspace switcher ----------
  // One row under the logo. The operator picks a client to act as; a client just sees
  // their own name. The choice lives in the session, so every scoped view follows it.
  function workspaceSwitcher() {
    var row = el('div', 'side-workspace');
    var top = el('div', 'side-workspace-top');
    top.appendChild(el('div', 'side-workspace-label', 'Workspace'));
    top.appendChild(activityBell());
    row.appendChild(top);
    api('GET', '/api/session/org').then(function (d) {
      if (!((d.orgs || []).length)) {
        row.appendChild(el('div', 'side-workspace-name', d.name || 'No client'));
        return;
      }
      var pick = el('select', 'side-workspace-select');
      var all = el('option', null, 'All clients');
      all.value = '0';
      pick.appendChild(all);
      d.orgs.forEach(function (o) {
        var opt = el('option', null, o.name);
        opt.value = o.id;
        pick.appendChild(opt);
      });
      pick.value = d.acting_org ? String(d.acting_org) : '0';
      pick.onchange = function () {
        var chosen = pick.value === '0' ? null : pick.value;
        api('POST', '/api/session/org', { org_id: chosen }).then(function () {
          // The remembered chat and draft are keyed by the acting client now. Update the
          // user object in place so the next mount reads the right slot without a reload.
          if (state.user) state.user.acting_org = chosen ? Number(chosen) : null;
          toast(chosen ? 'Now acting as ' + pick.options[pick.selectedIndex].text
                       : 'Showing all clients', true);
          creditCache.at = 0;   // the sidebar bar must follow the new tenant at once
          // The kept Studio was built for the old tenant: its thread and canvas are
          // another client's work now, so it must not come back on the next visit.
          discardStudio();
          render();     // re-render the current route against the new tenant
        }).catch(function (e) { toast(e.message, false); });
      };
      row.appendChild(pick);
    }).catch(function () { row.style.display = 'none'; });
    return row;
  }

  // ---------- Floating manager ----------
  // Lives outside the router so it survives navigation: a manager you have to find a
  // tab for is not a manager.
  function managerWidget() {
    if (document.getElementById('mgr-fab')) return;
    var fab = el('button', 'mgr-fab', 'Ask');
    fab.id = 'mgr-fab';
    var panel = el('div', 'mgr-panel hidden');
    var log = el('div', 'mgr-log');
    var say = el('input');
    say.placeholder = 'Ask about traffic, sites or drafts…';
    var send = el('button', 'mgr-send', '↑');
    send.setAttribute('aria-label', 'Send');
    var row = el('div', 'mgr-composer');
    row.appendChild(say); row.appendChild(send);

    var head = el('div', 'mgr-head');
    var mark = el('div', 'mgr-mark');
    mark.innerHTML = '<img src="/admin/favicon-64.png" alt="" />';
    var titles = el('div', null);
    titles.appendChild(el('div', 'mgr-title', 'Manager'));
    var sub = el('div', 'mgr-sub');
    sub.innerHTML = '<span class="dot"></span>ready';
    titles.appendChild(sub);
    head.appendChild(mark); head.appendChild(titles);

    var empty = el('div', 'mgr-empty');
    empty.appendChild(el('p', null, 'Ask me anything about the account — or hand off some work.'));
    var chips = el('div', 'mgr-chips');
    ['How is traffic this week?', 'Write a launch email', 'Review my site'].forEach(function (t) {
      var chip = el('button', 'mgr-chip', t);
      chip.onclick = function () { say.value = t; send.onclick(); };
      chips.appendChild(chip);
    });
    empty.appendChild(chips);

    log.appendChild(empty);
    panel.appendChild(head);
    panel.appendChild(log);
    panel.appendChild(row);
    document.body.appendChild(panel);
    document.body.appendChild(fab);

    function line(text, cls) {
      if (empty.parentNode) empty.parentNode.removeChild(empty);
      log.appendChild(el('div', cls || 'mgr-msg', text));
      log.scrollTop = log.scrollHeight;
    }

    fab.onclick = function () {
      panel.classList.toggle('hidden');
      if (!panel.classList.contains('hidden')) say.focus();
    };

    send.onclick = function () {
      var text = (say.value || '').trim();
      if (!text) return;
      say.value = '';
      line(text, 'mgr-msg mine');
      var thinking = el('span', 'activity running');
      log.appendChild(thinking);
      send.disabled = true;
      ensureChatSession().then(function (session) {
        if (!session) throw new Error('The chat could not be started.');
        return api('POST', '/api/manager/chat', {
          message: text,
          session_id: session,
          // Tells the manager which graph the user is looking at, so a change request
          // revises it instead of drafting a second automation.
          automation_id: state.openAutomation || 0
        });
      })
        .then(function (d) {
          watchJob(d.job_id, thinking, function () {
            api('GET', '/api/jobs/' + d.job_id + '/events?after=0').then(function (r) {
              if (thinking.parentNode) thinking.parentNode.removeChild(thinking);
              var said = (r.events || []).filter(function (ev) {
                return ev.source === 'Manager' && ev.type === 'message';
              }).pop();
              var result = (r.job && r.job.result) || '';
              var answer = said ? said.content
                : (result || ('The assistant could not answer: ' +
                  (jobFailure(r.events) || ('open job #' + d.job_id + ' to see why.'))));
              line(answer, 'mgr-msg');
              // Questions arrive as their own event, so they get a card with inputs rather
              // than being folded into the answer text where they scroll away.
              var asked = (r.events || []).filter(function (ev) {
                return ev.source === 'Manager' && ev.type === 'question';
              }).pop();
              if (asked) {
                var questions = [];
                try { questions = JSON.parse(asked.content || '[]'); } catch (e) { questions = []; }
                if (questions.length) {
                  var card = el('div', 'mgr-questions');
                  card.appendChild(el('div', 'mgr-q-title', 'The team needs a little more'));
                  var inputs = questions.map(function (question) {
                    var field = el('div', 'mgr-q');
                    field.appendChild(el('label', 'mgr-q-label', String(question)));
                    var input = el('input', 'mgr-q-input');
                    field.appendChild(input);
                    card.appendChild(field);
                    return input;
                  });
                  var reply = el('button', 'btn btn-primary btn-sm', 'Send answers');
                  reply.onclick = function () {
                    var parts = inputs.map(function (input, index) {
                      var text = (input.value || '').trim();
                      return text ? questions[index] + ' ' + text : '';
                    }).filter(function (part) { return part; });
                    if (!parts.length) {
                      toast('Answer at least one question', false);
                      return;
                    }
                    reply.disabled = true;
                    line(parts.join(' '), 'mgr-msg me');
                    card.parentNode.removeChild(card);
                    // The send handler reads the widget's own box, so the answers go there
                    // and a normal turn carries them - no second code path to keep in step.
                    var host = log.closest ? log.closest('.mgr, .manager, .chat, .widget') : null;
                    var box = (host || document).querySelector('textarea, input[type="text"]');
                    if (!box) {
                      toast('Type the answers into the box and send', false);
                      reply.disabled = false;
                      return;
                    }
                    box.value = parts.join(' ');
                    send.click();
                  };
                  card.appendChild(reply);
                  log.appendChild(card);
                }
              }
              var built = (r.events || []).filter(function (ev) {
                return ev.source === 'Manager' && ev.type === 'build';
              }).pop();
              if (built) {
                var info = {};
                try { info = JSON.parse(built.content || '{}'); } catch (e) { info = {}; }
                if (info.build_id) showBuildCard(log, info.build_id);
              }
              send.disabled = false;
            }).catch(function () { send.disabled = false; });
          });
        })
        .catch(function (e) {
          if (thinking.parentNode) thinking.parentNode.removeChild(thinking);
          line(e.message, 'form-error');
          send.disabled = false;
        });
    };

    say.onkeydown = function (ev) { if (ev.key === 'Enter') send.onclick(); };
  }

  // ---------- The Studio, kept alive across app tabs ----------
  // The Studio owns the voice and the job pollers, so a tab switch must not end the
  // call. Its node is moved into a hidden holder - never cloned - so every listener and
  // closure survives, and a strip in the corner is the compact door back.
  var studioKept = { node: null, cleanups: [], pending: '' };
  var lastRoute = '';
  var studioStripEl = null;
  var syncOrbAfterRender = null;

  function keepStudio(app) {
    var shell = app.querySelector('.app-shell');
    if (!shell) { runCleanups(); app.innerHTML = ''; return; }
    var holder = document.getElementById('studio-kept');
    if (!holder) {
      holder = el('div', 'studio-kept');
      holder.id = 'studio-kept';
      holder.hidden = true;
      document.body.appendChild(holder);
    }
    holder.appendChild(shell);
    studioKept.node = shell;
    studioKept.cleanups = cleanups;
    studioKept.pending = '';
    cleanups = [];
    app.innerHTML = '';
    showStudioStrip();
  }

  function restoreStudio(app) {
    runCleanups();                    // the tab being left
    app.innerHTML = '';
    app.appendChild(studioKept.node);
    cleanups = studioKept.cleanups;
    var pending = studioKept.pending;
    studioKept = { node: null, cleanups: [], pending: '' };
    lastRoute = 'app/studio';
    hideStudioStrip();
    // Keep the URL on the draft so a reload lands on the same page, not an empty canvas.
    var draft = readStudioDraft();
    if (draft) {
      try { history.replaceState(null, '', '#/app/studio/deliverable/' + draft.id); }
      catch (e) { /* a blocked history call is not fatal */ }
    }
    if (pending === 'talk') {
      try { app.querySelector('.studio-voice-row .btn').click(); }
      catch (e) { /* no button: the user can press Talk */ }
    }
  }

  function discardStudio() {
    if (!studioKept.node) return;
    var saved = cleanups;
    cleanups = studioKept.cleanups;
    runCleanups();
    cleanups = saved;
    if (studioKept.node.parentNode) studioKept.node.parentNode.removeChild(studioKept.node);
    studioKept = { node: null, cleanups: [], pending: '' };
    hideStudioStrip();
  }

  function ensureStudioStrip() {
    if (studioStripEl) return studioStripEl;
    var strip = el('div', 'studio-strip');
    strip.id = 'studio-strip';
    strip.hidden = true;
    var dot = el('span', 'studio-strip-dot');
    var state = el('span', 'studio-strip-state', studioStripWord());
    var last = el('span', 'studio-strip-last');
    var talk = el('button', 'btn btn-ghost btn-sm', 'Talk');
    // "Open" on its own did not say open what.
    var open = el('button', 'btn btn-primary btn-sm', 'Back to chat');
    talk.type = 'button';
    open.type = 'button';
    talk.onclick = function () {
      if (!studioKept.node) return;
      // Already talking? The panel is still docked in the kept view, so restoring the
      // Studio is enough; pressing the view own Talk would raise the full-screen overlay
      // instead of keeping the call in its pane.
      var running = window.AscendVoice && window.AscendVoice.running &&
        window.AscendVoice.running();
      studioKept.pending = running ? '' : 'talk';
      location.hash = '#/app/studio';
    };
    open.onclick = function () { location.hash = '#/app/studio'; };
    strip.appendChild(dot);
    strip.appendChild(state);
    strip.appendChild(last);
    strip.appendChild(talk);
    strip.appendChild(open);
    document.body.appendChild(strip);
    studioStripEl = strip;
    setInterval(refreshStudioStrip, 2000);
    return strip;
  }

  function refreshStudioStrip() {
    var strip = studioStripEl;
    if (!strip) return;
    // A kept chat can start talking after the page was left (a voice call connecting).
    if (strip.hidden) {
      var onApp = (location.hash || '').indexOf('#/app/') === 0 &&
        (location.hash || '').indexOf('#/app/studio') !== 0;
      if (!(onApp && studioHasConversation())) return;
      strip.hidden = false;
      if (syncOrbAfterRender) syncOrbAfterRender();
    }
    var phase = (window.AscendVoice && window.AscendVoice.phase)
      ? window.AscendVoice.phase() : 'idle';
    var states = { connecting: 'Connecting', listening: 'Listening',
                   thinking: 'Thinking', speaking: 'Speaking', error: 'Voice error' };
    strip.querySelector('.studio-strip-state').textContent = states[phase] || studioStripWord();
    strip.className = 'studio-strip phase-' + phase;
    var thread = studioKept.node && studioKept.node.querySelector('.studio-thread');
    var rows = thread ? thread.querySelectorAll('.asst-body') : [];
    var latest = rows.length ? rows[rows.length - 1] : null;
    strip.querySelector('.studio-strip-last').textContent =
      latest ? String(latest.textContent || '').slice(0, 90) : '';
  }

  // A client knows the page as Create; the operator still calls it the Studio.
  function studioStripWord() {
    return state.user && !isOwner(state.user) ? 'Your Create chat' : 'Studio';
  }

  // Is there anything to come back to? An untouched Create page (no message sent, no
  // call running) is not a chat: a strip saying "Your Create chat" over every other
  // page was noise, and on a phone it covered a third of the screen.
  function studioHasConversation() {
    if (!studioKept.node) return false;
    var running = window.AscendVoice && window.AscendVoice.running &&
      window.AscendVoice.running();
    if (running) return true;
    var thread = studioKept.node.querySelector('.studio-thread');
    return !!(thread && thread.querySelector('.asst-body'));
  }

  function showStudioStrip() {
    var strip = ensureStudioStrip();
    strip.hidden = !studioHasConversation();
    refreshStudioStrip();
    if (syncOrbAfterRender) syncOrbAfterRender();
  }

  function hideStudioStrip() {
    if (studioStripEl) studioStripEl.hidden = true;
    if (syncOrbAfterRender) syncOrbAfterRender();
  }

  // ---------- Router ----------
  function render() {
    var app = document.getElementById('app');
    var parts = (location.hash || '').replace(/^#/, '').split('/').filter(Boolean);
    var previous = lastRoute;
    var studioRoot = parts[0] === 'app' && parts[1] === 'studio' && parts.length === 2;
    var studioDeep = parts[0] === 'app' && parts[1] === 'studio' && parts.length > 2;

    // A deeper Studio link asks for another page, and the operator's console is another
    // app: both end the kept session. Ordinary app tabs keep it in the background.
    if (studioKept.node && (studioDeep || parts[0] !== 'app')) discardStudio();
    if (studioRoot && studioKept.node) { restoreStudio(app); return; }

    lastRoute = parts.join('/');
    // Clients get simple mode: larger type, plain labels, one action at a time.
    document.body.classList.toggle('simple-ui', !!state.user && !isOwner(state.user));
    if (previous === 'app/studio' && parts[0] === 'app' && parts[1] !== 'studio') {
      keepStudio(app);
    } else {
      runCleanups();
      app.innerHTML = '';
    }

    // These links have to work before anyone is signed in, so they are handled ahead
    // of the auth gate and rendered without the app shell.
    if (parts[0] === 'accept' && parts[1]) {
      app.appendChild(viewAccept(decodeURIComponent(parts[1])));
      return;
    }
    if (parts[0] === 'forgot-password') {
      app.appendChild(viewForgotPassword());
      return;
    }
    if (parts[0] === 'reset' && parts[1]) {
      app.appendChild(viewResetPassword(decodeURIComponent(parts[1])));
      return;
    }

    if (!state.user) { app.appendChild(viewLogin()); return; }

    // Landing: the operator belongs in the console, a client in their workspace.
    if (!parts.length) {
      location.replace(isOwner(state.user) ? AREAS.platform.home : AREAS.app.home);
      return;
    }
    // A bookmark, or an in-page link written before the split. Rebuild it inside the
    // workspace instead of bouncing the user somewhere unrelated.
    if (parts[0] !== 'app' && parts[0] !== 'platform') {
      location.replace('#/app/' + parts.join('/'));
      return;
    }
    // #/platform/* is the operator's console. Sending a client home is friendlier
    // than letting them render it and collect a 403 from every request.
    if (parts[0] === 'platform' && !isOwner(state.user)) {
      location.replace(AREAS.app.home);
      return;
    }
    // The Assistant tab became the Studio. An old bookmark, the tour or a chat link
    // still points here, and rendering a second, canvas-less thread would be a worse
    // version of the same screen.
    if (parts[0] === 'app' && parts[1] === 'assistant') {
      location.replace('#/app/studio');
      return;
    }
    // Website and Domains were merged for clients. The list moved into Website; a
    // per-domain setup link (#/app/domains/<id>) still opens its own screen.
    if (parts[0] === 'app' && parts[1] === 'domains' && !parts[2] &&
        !isOwner(state.user)) {
      location.replace('#/app/sites');
      return;
    }
    // Settings and Team are admin-only (nav hides them); a bookmark should not collect
    // a 403 toast.
    if (parts[0] === 'app' && (parts[1] === 'settings' || parts[1] === 'team')
        && !canAdmin(state.user)) {
      location.replace(AREAS.app.home);
      return;
    }
    // Jobs is the raw transcript, with tool and backend detail. Clients get the
    // friendly Studio progress instead; the owner keeps the operator view.
    if (parts[0] === 'app' && parts[1] === 'jobs' && !isOwner(state.user)) {
      location.replace(AREAS.app.home);
      return;
    }

    var area = parts[0];
    var tab = parts[1] || '';
    var rest = parts.slice(2);
    // A first-run setup callback must not fire later after the user deliberately
    // navigates away from the wizard.
    if (tab !== 'setup') state.afterSetup = null;

    var shell = el('div', 'app-shell');
    shell.appendChild(sidebar(parts));
    var main = el('div', 'main');
    main.appendChild(topbar());
    var content = el('div', 'content');
    main.appendChild(content);
    shell.appendChild(main);
    app.appendChild(shell);

    var view;
    if (area === 'platform') {
      if (tab === 'clients' && rest[0]) view = viewClient(rest[0], rest[1] || 'overview');
      else if (tab === 'people') view = viewPlatformPeople();
      else if (tab === 'bugs') view = viewBugTracker();
      else if (tab === 'domains') view = viewPlatformDomains();
      else if (tab === 'usage') view = viewPlatformUsage();
      else if (tab === 'servers') view = viewServers();
      else if (tab === 'email') view = viewPlatformEmail();
      else if (tab === 'sources') view = viewDataSources();
      else if (tab === 'agents') view = viewAgents();
      else if (tab === 'settings') view = viewSettings();
      else view = viewClients();
    } else if (tab === 'bot' && rest[0] === 'new') view = viewEditor(null);
    else if (tab === 'bot' && rest[1] === 'stats') view = viewStats(rest[0]);
    else if (tab === 'bot' && rest[1] === 'conversations') view = viewConversations(rest[0]);
    else if (tab === 'bot' && rest[0]) view = viewEditor(rest[0]);
    else if (tab === 'profile') view = viewProfile();
    else if (tab === 'setup') view = viewSetup();
    else if (tab === 'bots') view = viewBots();
    else if (tab === 'conversations') view = viewConversationsIndex();
    else if (tab === 'domains') view = viewDomains(rest[0]);
    else if (tab === 'contacts') view = viewContacts();
    else if (tab === 'forms' && rest[1] === 'responses') view = viewFormResponses(rest[0]);
    else if (tab === 'forms' && rest[0]) view = viewFormBuilder(rest[0]);
    else if (tab === 'forms') view = viewForms();
    else if (tab === 'media') view = viewMedia();
    else if (tab === 'studio') view = viewStudio(rest[0] || '', rest[1] || '');
    else if (tab === 'usage') view = viewUsage();
    else if (tab === 'analytics') view = viewAnalytics(rest[0] || '');
    else if (tab === 'google') view = viewGoogle(rest[0] || '');
    else if (tab === 'seo') view = viewSeo(rest[0] || '');
    else if (tab === 'social') view = viewSocial();
    else if (tab === 'messages') view = viewMessages();
    else if (tab === 'reviews') view = viewReviews();
    else if (tab === 'ads') view = viewAds();
    else if (tab === 'automations') view = viewAutomations();
    else if (tab === 'sites') view = viewSites();
    else if (tab === 'jobs' && rest[0]) view = viewJob(rest[0]);
    else if (tab === 'jobs') view = viewJobs();
    else if (tab === 'team') view = viewUsers();
    else if (tab === 'settings') view = viewSettings();
    else if (CONTENT_TABS[tab]) view = viewDeliverables(tab);
    else if (isSoonTab(tab)) view = viewSoon(tab);
    else view = viewDashboard();

    var botChats = tab === 'bot' && rest[1] === 'conversations';
    var sectionTabs = area === 'app'
      ? clientSectionTabs(botChats ? 'conversations' : tab, botChats ? [] : rest) : null;
    if (sectionTabs) content.appendChild(sectionTabs);
    content.appendChild(view);
  }

  // ---------- The always-there assistant ----------
  // A floating entry point on every screen, because an assistant you have to navigate to is an
  // assistant nobody uses. Same endpoint as the Studio: it is a second door, not a
  // second brain.
  function assistOrb() {
    // A symbol alone does not say what it does. A client sees the words.
    var labelled = !!state.user && !isOwner(state.user);
    var orb = el('button', 'assist-orb' + (labelled ? ' has-label' : ''), '✦');
    if (labelled) {
      orb.innerHTML = '<span aria-hidden="true">\u2726</span>' +
        '<span class="assist-orb-label">Ask for help</span>';
    }
    orb.title = labelled ? 'Ask for help' : 'Ask the AI';
    orb.setAttribute('aria-label', labelled ? 'Ask for help' : 'Ask the AI');
    document.body.appendChild(orb);
    var sheet = null;

    function closeAll() {
      if (sheet && sheet.parentNode) sheet.parentNode.removeChild(sheet);
      sheet = null;
    }

    function open() {
      if (sheet) { closeAll(); return; }
      sheet = el('div', 'assist-sheet');
      var head = el('div', 'assist-head');
      head.appendChild(el('strong', null, labelled ? 'Ask for help' : 'Ask the AI'));
      var fresh = el('button', 'btn btn-ghost btn-sm', labelled ? 'Start over' : 'New');
      fresh.title = 'Start a new chat';
      fresh.onclick = function () {
        // The only way to start a new thread. Typing, talking and the Studio all share
        // the same active session until this clears it.
        writeStudioSession(null);
        log.innerHTML = '';
        greeting();
        input.focus();
      };
      var toPage = el('button', 'btn btn-ghost btn-sm', 'Full screen');
      toPage.onclick = function () { closeAll(); location.hash = '#/app/studio'; };
      var close = el('button', 'btn btn-ghost btn-sm', '×');
      close.setAttribute('aria-label', 'Close');
      close.onclick = closeAll;
      head.appendChild(fresh);
      head.appendChild(toPage);
      head.appendChild(close);
      sheet.appendChild(head);

      var log = el('div', 'assist-log');
      sheet.appendChild(log);
      var row = el('div', 'chip-input');
      var input = el('input');
      input.placeholder = labelled ? 'What do you need help with?' : 'What do you want done?';
      input.setAttribute('aria-label', labelled ? 'Ask for help' : 'Ask the AI');
      var go = el('button', 'btn btn-primary btn-sm', 'Send');
      var mic = el('button', 'btn btn-ghost btn-sm', 'Talk');
      mic.style.display = 'none';
      row.appendChild(input);
      row.appendChild(go);
      row.appendChild(mic);
      sheet.appendChild(row);
      var sheetChoices = el('div', 'asst-suggest asst-suggest-bar');
      sheetChoices.hidden = true;
      sheet.appendChild(sheetChoices);
      assistantChoices(sheetChoices, function (text) {
        input.value = text;
        input.focus();
      });
      if (labelled && canAdmin(state.user)) {
        // Some things are easier for a person to do: hand them to the agency.
        if (window.AscendWalkthrough) {
          var tourRow = el('div', 'assist-human');
          tourRow.appendChild(el('span', 'fine-print', 'New here?'));
          var tourBtn = walkthroughButton('btn btn-ghost btn-sm');
          tourBtn.onclick = function () { closeAll(); startWalkthrough(); };
          tourRow.appendChild(tourBtn);
          sheet.appendChild(tourRow);
        }
        var human = el('div', 'assist-human');
        human.appendChild(el('span', 'fine-print', 'Rather a person did it?'));
        human.appendChild(askAgencyButton('other', 'Ask a specialist', 'Ask an Ascend specialist for help',
          '', 'btn btn-ghost btn-sm'));
        sheet.appendChild(human);
      }
      document.body.appendChild(sheet);
      input.focus();

      function say(who, text) {
        log.appendChild(el('div', 'assist-line ' + who, text));
        log.scrollTop = log.scrollHeight;
        return log.lastChild;
      }

      function greeting() {
        log.innerHTML = '';
        say('them', 'Ask me to build, change or explain anything on this page.');
      }

      // The sheet used to keep its own last-8 array, so closing it started a blank
      // conversation and voice turns never reached the Manager. The server session is
      // the thread now: opening the sheet shows the same one the Studio has.
      function loadThread() {
        ensureChatSession().then(function (id) {
          if (!id) { greeting(); return; }
          api('GET', '/api/assistant/sessions/' + id).then(function (d) {
            var messages = (d.messages || []).slice(-30);
            log.innerHTML = '';
            if (!messages.length) { greeting(); return; }
            messages.forEach(function (message) {
              say(message.role === 'user' ? 'me' : 'them', message.content);
            });
          }).catch(function (e) {
            if (e && e.status === 404) writeStudioSession(null);
            greeting();
          });
        });
      }

      // The hash is the only reliable statement of where the user is: #/app/forms/12/responses
      // is a different question from "the forms screen", and the manager can only ask about a
      // record it has the id for.
      var parts = (location.hash || '').replace(/^#\/?/, '').split('/');
      var page = parts[1] || 'home';
      var record = parts[2] || '';
      var where = record ? (page + ' screen, record #' + record) : (page + ' screen');
      loadThread();

      function ask(text) {
        say('me', text);
        var wait = say('them', 'Working…');
        function send(sessionId, retried) {
          return api('POST', '/api/manager/chat', {
            message: text,
            // The screen is prompt context; the server stores the user's words as the
            // turn, so the chat title is not "[context: ...]".
            context: where,
            session_id: sessionId,
            automation_id: state.openAutomation || 0
          }).catch(function (e) {
            if (!retried && e.status === 404 && e.message === 'That chat was not found') {
              writeStudioSession(null);
              return ensureChatSession().then(function (id) {
                if (!id) throw e;
                return send(id, true);
              });
            }
            throw e;
          });
        }
        ensureChatSession().then(function (id) {
          if (!id) throw new Error('The chat could not be started.');
          return send(id, false);
        }).then(function (d) {
          if (d.session_id) writeStudioSession(d.session_id);
          watchJob(d.job_id, el('span', 'activity running'), function () {
            api('GET', '/api/jobs/' + d.job_id + '/events?after=0').then(function (r) {
              var said = (r.events || []).filter(function (ev) {
                return ev.source === 'Manager' && ev.type === 'message';
              }).pop();
              var result = (r.job && r.job.result) || '';
              var answer = said ? said.content
                : (result || ('The assistant could not answer: ' +
                  (jobFailure(r.events) || ('open job #' + d.job_id + ' to see why.'))));
              if (wait.parentNode) wait.parentNode.removeChild(wait);
              say('them', answer);
              assistantChoices(sheetChoices, function (text) {
                input.value = text;
                input.focus();
              }, {
                jobId: d.job_id,
                surface: 'sheet',
                sessionId: d.session_id || ''
              });
            }).catch(function () { wait.textContent = 'Something went wrong.'; });
          });
        }).catch(function (e) { wait.textContent = e.message; });
      }

      go.onclick = function () {
        var text = (input.value || '').trim();
        if (!text) return;
        input.value = '';
        ask(text);
      };
      input.onkeydown = function (event) {
        if (event.key === 'Enter' && !event.shiftKey) { event.preventDefault(); go.click(); }
      };

      api('GET', '/api/voice/status').then(function (s) {
        if (!s.available) return;
        mic.style.display = '';
        mic.onclick = function () {
          // The sheet stays for typing; Talk hands the screen to the one voice mode. Final
          // turns land in this log and in the same session the typed chat uses.
          if (!window.AscendVoice) { toast('The voice client did not load.', false); return; }
          if (window.AscendVoice.running()) { window.AscendVoice.restore(); return; }
          ensureChatSession().then(function (id) {
            if (!id) { toast('The chat could not be started.', false); return; }
            window.AscendVoice.open({
              page: page,
              source: 'sheet',
              sessionId: id,
              onSession: function (next) { writeStudioSession(next); },
              onState: function (phase, label) { mic.title = label; },
              onTurn: function (turn) {
                say(turn.role === 'user' ? 'me' : 'them', turn.text);
              },
              onJob: function (jobId) {
                say('them', 'The team is working - job #' + jobId);
              }
            });
          });
        };
      }).catch(function () { /* text still works */ });
    }

    orb.onclick = open;

    // The Studio is the full version of this sheet; a second floating door over its
    // own composer is just clutter. Every other screen keeps the quick entry point.
    function syncOrbVisibility() {
      var hash = location.hash || '';
      var onStudio = hash.indexOf('#/app/studio') === 0;
      // A kept Studio shows its strip in the same corner. Help stays reachable: the
      // button moves up above the strip instead of disappearing on every page.
      var kept = !!studioKept.node && hash.indexOf('#/app/') === 0 &&
        !!studioStripEl && !studioStripEl.hidden;
      document.body.classList.toggle('studio-strip-on', kept);
      orb.style.display = onStudio ? 'none' : '';
      if (onStudio) closeAll();
    }
    syncOrbAfterRender = syncOrbVisibility;
    window.addEventListener('hashchange', syncOrbVisibility);
    syncOrbVisibility();
  }

  // ---------- Onboarding tours ----------
  // The Studio walkthrough is deliberately only four stops. It names the four things a
  // newcomer must recognise (where to ask, what the canvas is targeting, where the work
  // appears, where the result is reviewed) and then gets out of the way.
  var STUDIO_TOUR_VERSION = '2026-11-studio';

  // Whether this workspace can talk right now, asked once per page load. The tour only
  // mentions or offers voice when the answer is yes.
  var voiceStatusCache = null;
  function voiceAvailable() {
    if (!voiceStatusCache) {
      voiceStatusCache = api('GET', '/api/voice/status').then(function (s) {
        return !!(s && s.available && window.AscendVoice);
      }, function () { return false; });
    }
    return voiceStatusCache;
  }

  // Each step names one thing to recognise. `target` is a selector or a list of them; the
  // first one that is on screen wins, so a step can point at the desktop control and
  // fall back to its phone equivalent. `activate` is clicked first (a tab to switch to),
  // using the same first-visible rule.
  function studioTourSteps(voice) {
    if (state.user && !isOwner(state.user)) {
      // The simple Create page: the composer, the starting points, what happens next and
      // where past requests live. `target: false` means a centred card, no highlight.
      return [
        { hash: '#/app/studio', target: '[data-tour="studio-composer"]',
          title: 'Ask in plain words',
          text: 'Type what you need, like “a page for our Christmas opening hours”.' +
                (voice ? ' You can also press Talk and say it.' : '') },
        { hash: '#/app/studio', target: '[data-tour="studio-starters"]',
          title: 'Or pick a starting point',
          text: 'Choose a blog post, an offer page or an email and we fill in a first idea ' +
                'for you to change.' },
        { hash: '#/app/studio', target: false,
          title: 'Watch it being made',
          text: 'What you asked for appears next to the chat as it is written. Ask for ' +
                'changes until you are happy. Nothing goes live until you say so.' },
        { hash: '#/app/studio', target: '[data-tour="studio-history"]',
          title: 'Find it again later',
          text: 'History keeps your past requests. Everything you made is also under My ' +
                'content.' }
      ];
    }
    return [
      { hash: '#/app/studio',
        activate: '[data-tour="studio-mobile-chat"]',
        target: '[data-tour="studio-composer"]',
        title: 'Ask in plain words',
        text: 'Tell the team what you want: build a page, rewrite a headline, add a ' +
              'form.' + (voice ? ' You can also press Talk and say it.' : '') },
      { hash: '#/app/studio',
        activate: '[data-tour="studio-mobile-chat"]',
        target: '[data-tour="studio-working-on"]',
        title: 'See what you’re working on',
        text: 'This shows the draft the team is changing. Create something starts a new ' +
              'one, and Choose… opens one you already have.' },
      { hash: '#/app/studio',
        activate: ['[data-tour="studio-mobile-live"]', '[data-tour="studio-live"]'],
        target: ['[data-tour="studio-mobile-tabs"]', '[data-tour="studio-canvas"]'],
        title: 'Watch the work happen',
        text: 'Progress shows each step as it happens and any question the team needs ' +
              'answered. Nothing sensitive happens until you approve it.' },
      { hash: '#/app/studio',
        activate: ['[data-tour="studio-mobile-preview"]', '[data-tour="studio-preview"]'],
        target: ['[data-tour="studio-mobile-tabs"]', '[data-tour="studio-canvas"]'],
        title: 'Check the result',
        text: 'Preview shows the page as visitors will see it, and updates each time the ' +
              'team saves. Nothing goes live until you publish it.' }
    ];
  }

  // The rest of the workspace, one screen at a time. On a desktop each stop points at its
  // link in the sidebar, so people learn where it lives, not just what it is.
  function tourSteps() {
    if (isOwner(state.user)) {
      return [
        { hash: '#/app/studio', title: 'Ask, and it builds',
          text: 'Every job is a chat: type or talk in plain English, and the page it is ' +
                'changing stays on the canvas beside it. New starts a fresh page; the chats ' +
                'are on the left.' },
        { hash: '#/app/sites', title: 'Websites',
          text: 'Each client gets a site here. Publish a page, and the domain points at this ' +
                'server.' },
        { hash: '#/app/automations', title: 'Automations',
          text: 'Tell the assistant what should happen, like “when someone sends the Tour ' +
                'Enquiry form, tag them as a tour enquiry”. It writes it, and you approve it ' +
                'once.' },
        { hash: '#/app/forms', title: 'Forms, surveys and quizzes',
          text: 'Build one, publish it, and it lives at its own link. Answers land in the ' +
                'list, and a submission can start an automation.' },
        { hash: '#/app/domains', title: 'Domains',
          text: 'Type a domain and copy two records to your DNS provider. Press Check again ' +
                'until every row is green, then go live.' }
      ];
    }
    // A client's five places, each pointed at in the sidebar on a desktop.
    function place(hash) { return '.sidebar a.side-item[href="' + hash + '"]'; }
    return [
      { hash: '#/app/studio', title: 'Ask for what you need',
        text: 'Type or talk in plain English. The page you are working on stays beside ' +
              'the chat.' },
      { hash: '#/app/dashboard', target: place('#/app/dashboard'), title: 'Home',
        text: 'What is new since you last looked, and the one thing worth doing next.' },
      { hash: '#/app/library', target: place('#/app/studio'), title: 'Create and My content',
        text: 'Make something new under Create. Everything already made for you is in ' +
              'the My content tab, ready to open and put live.' },
      { hash: '#/app/sites', target: place('#/app/sites'), title: 'My website',
        text: 'Your pages and your web address. Not sure how to connect it? An Ascend ' +
              'specialist can do it for you.' },
      { hash: '#/app/contacts', target: place('#/app/contacts'), title: 'My customers',
        text: 'Everyone who reached you through a form or your chatbot, in one list.' },
      { hash: '#/app/profile', target: place('#/app/profile'), title: 'Settings',
        text: 'Your business details, your team and your credits.' },
      { hash: '#/app/dashboard',
        target: ['.sidebar .bell-btn', '.topbar .bell-btn'],
        title: 'Stay up to date',
        text: 'The bell shows new contacts, form answers and finished drafts. Tick the box ' +
              'inside it to get a weekly summary by email.' }
    ];
  }

  // A step a person cannot open is left out: a team member is not sent to Settings.
  function tourStepAllowed(step) {
    if (!step.hash) return true;
    var allowed = true;
    (AREAS.app.nav || []).forEach(function (item) {
      [item].concat(item.children || []).forEach(function (entry) {
        if (entry.hash !== step.hash) return;
        if (entry.adminOnly && !canAdmin(state.user)) allowed = false;
        if ((entry.ownerOnly || entry.clientHidden) && !isOwner(state.user)) allowed = false;
      });
    });
    return allowed;
  }

  function tourViewport() {
    return { w: document.documentElement.clientWidth || window.innerWidth,
             h: window.innerHeight };
  }

  // On screen and big enough to point at. A closed phone drawer is laid out off-canvas,
  // so "has a size" is not enough.
  function tourVisible(node) {
    if (!node || !node.isConnected) return false;
    var rect = node.getBoundingClientRect();
    var view = tourViewport();
    return rect.width > 0 && rect.height > 0 && rect.right > 0 && rect.left < view.w;
  }

  function tourFind(selectors) {
    var list = [].concat(selectors || []);
    for (var i = 0; i < list.length; i++) {
      var nodes = document.querySelectorAll(list[i]);
      for (var j = 0; j < nodes.length; j++) {
        if (tourVisible(nodes[j])) return nodes[j];
      }
    }
    return null;
  }

  // One card shape for every tour screen: a label and position, a title, the text, and
  // the actions. Used by the steps, the welcome and the closing card.
  function tourCardBody(card, opts) {
    card.innerHTML = '';
    var meta = el('div', 'tour-meta');
    meta.appendChild(el('span', 'tour-label', opts.label || ''));
    if (opts.total) {
      meta.appendChild(el('span', 'tour-count', (opts.index + 1) + ' of ' + opts.total));
    }
    card.appendChild(meta);
    if (opts.total) {
      var dots = el('div', 'tour-dots');
      dots.setAttribute('aria-hidden', 'true');
      for (var i = 0; i < opts.total; i++) {
        dots.appendChild(el('span', i === opts.index ? 'is-current' : (i < opts.index ? 'is-done' : '')));
      }
      card.appendChild(dots);
    }
    var title = el('h3', 'tour-title', opts.title);
    title.id = 'tour-title';
    card.appendChild(title);
    var text = el('p', 'tour-text', opts.text);
    text.id = 'tour-text';
    card.appendChild(text);
    card.setAttribute('aria-labelledby', 'tour-title');
    card.setAttribute('aria-describedby', 'tour-text');
    var row = el('div', 'tour-actions');
    var left = el('div', 'tour-actions-left');
    var right = el('div', 'tour-actions-right');
    (opts.secondary || []).forEach(function (button) { left.appendChild(button); });
    (opts.primary || []).forEach(function (button) { right.appendChild(button); });
    row.appendChild(left);
    row.appendChild(right);
    card.appendChild(row);
  }

  function tourButton(cls, label, onClick) {
    var button = el('button', cls, label);
    button.type = 'button';
    button.onclick = onClick;
    return button;
  }

  function runTour(tour, options) {
    options = options || {};
    tour = (tour || []).filter(tourStepAllowed);
    if (!tour.length) {
      if (options.onDone) options.onDone();
      return;
    }
    var index = 0;
    var completed = false;
    var activeTarget = null;
    var stepToken = 0;
    var voiceOn = false;
    var stepShownAt = 0;
    if (options.voice) {
      voiceAvailable().then(function (yes) {
        if (yes && !completed) { voiceOn = true; show(); }
      });
    }
    // The veil takes the clicks; the spotlight is a hole drawn with a huge shadow, so the
    // highlighted control stays bright whatever stacking context it lives in.
    var veil = el('div', 'tour-veil');
    var spot = el('div', 'tour-spot');
    spot.setAttribute('aria-hidden', 'true');
    var card = el('div', 'tour-card');
    card.setAttribute('role', 'dialog');
    card.setAttribute('aria-modal', 'true');
    card.setAttribute('tabindex', '-1');
    veil.appendChild(spot);
    veil.appendChild(card);
    document.body.appendChild(veil);

    var frame = 0;
    function schedule() {
      if (frame) return;
      frame = requestAnimationFrame(function () { frame = 0; position(); });
    }
    function onKey(event) {
      if (event.key === 'Escape') {
        event.preventDefault();
        markSeen();
        close(true);
      } else if (event.key === 'ArrowRight' && event.target === card) {
        go(1);
      } else if (event.key === 'ArrowLeft' && event.target === card) {
        go(-1);
      }
    }
    document.addEventListener('keydown', onKey);
    window.addEventListener('resize', schedule);
    window.addEventListener('scroll', schedule, true);
    // A route change re-renders the shell and replaces the element being pointed at, so
    // the target is looked up again whenever it falls out of the page.
    var watcher = setInterval(function () {
      if (completed) return;
      var step = tour[index];
      if (step && (!activeTarget || !activeTarget.isConnected || !tourVisible(activeTarget))) {
        var found = tourFind(stepTargets(step));
        if (found !== activeTarget) { activeTarget = found; reveal(); return; }
      }
      // Just after a step opens, the screen is still settling (chips load, a pane
      // switches): keep the target in view then, but never fight someone scrolling later.
      if (activeTarget && Date.now() - stepShownAt < 1500) {
        var box = activeTarget.getBoundingClientRect();
        if (box.top < 8 || box.bottom > tourViewport().h - 8) { reveal(); return; }
      }
      schedule();
    }, 250);

    function close(skipped) {
      if (completed) return;
      completed = true;
      clearInterval(watcher);
      if (frame) cancelAnimationFrame(frame);
      document.removeEventListener('keydown', onKey);
      window.removeEventListener('resize', schedule);
      window.removeEventListener('scroll', schedule, true);
      window.removeEventListener('hashchange', onLeave);
      if (window.AscendVoice && window.AscendVoice.running()) window.AscendVoice.stop();
      if (veil.parentNode) veil.parentNode.removeChild(veil);
      var callback = skipped ? options.onSkip : options.onFinish;
      if (callback) callback();
      else if (options.onDone) options.onDone();
    }

    // Back or a typed address leaves the page a stop is about, so the tour ends instead of
    // covering the next page. Moves the tour makes itself land on `tourPage`.
    var tourPage = options.page || '';
    function pageOf(hash) { return String(hash || '').split('/').slice(0, 3).join('/'); }
    function onLeave() {
      if (tourPage && pageOf(location.hash) !== tourPage) { markSeen(); close(true); }
    }
    window.addEventListener('hashchange', onLeave);

    function markSeen() {
      if (!options.storeKey) return;
      try { localStorage.setItem(options.storeKey, '1'); } catch (e) { /* private mode */ }
    }

    function stepTargets(step) {
      if (step.target === false) return null;
      if (step.target) return step.target;
      // A page stop points at its own link in the sidebar.
      return step.hash ? '.sidebar a.side-item[href="' + step.hash + '"]' : null;
    }

    // Bring the target into view at once (a smooth scroll would move it after the card
    // was placed), then place the card.
    function reveal() {
      if (activeTarget) {
        var rect = activeTarget.getBoundingClientRect();
        var view = tourViewport();
        if (rect.top < 8 || rect.bottom > view.h - 8) {
          try { activeTarget.scrollIntoView({ block: 'center', behavior: 'auto' }); }
          catch (e) { /* older browser */ }
        }
      }
      position();
    }

    function position() {
      if (completed) return;
      var view = tourViewport();
      var narrow = view.w <= 600;
      var target = activeTarget && tourVisible(activeTarget) ? activeTarget : null;
      card.style.left = card.style.top = card.style.right = card.style.bottom = '';
      if (!target) {
        veil.className = 'tour-veil';
        spot.style.display = 'none';
        card.className = 'tour-card' + (narrow ? ' tour-card-sheet is-bottom' : '');
        return;
      }
      var rect = target.getBoundingClientRect();
      var pad = 6;
      veil.className = 'tour-veil has-spot';
      spot.style.display = 'block';
      spot.style.left = Math.round(rect.left - pad) + 'px';
      spot.style.top = Math.round(rect.top - pad) + 'px';
      spot.style.width = Math.round(rect.width + pad * 2) + 'px';
      spot.style.height = Math.round(rect.height + pad * 2) + 'px';
      if (narrow) {
        // A phone gets a sheet along the edge away from the target, never on top of it.
        var lower = rect.top + rect.height / 2 > view.h / 2;
        card.className = 'tour-card tour-card-sheet ' + (lower ? 'is-top' : 'is-bottom');
        return;
      }
      card.className = 'tour-card tour-card-anchored';
      var width = card.offsetWidth || 400;
      var height = card.offsetHeight || 220;
      var gap = 14;
      function clamp(value, low, high) { return Math.max(low, Math.min(value, high)); }
      var spots = [
        { ok: rect.bottom + pad + gap + height <= view.h - gap,
          left: clamp(rect.left, gap, view.w - width - gap), top: rect.bottom + pad + gap },
        { ok: rect.top - pad - gap - height >= gap,
          left: clamp(rect.left, gap, view.w - width - gap), top: rect.top - pad - gap - height },
        { ok: rect.right + pad + gap + width <= view.w - gap,
          left: rect.right + pad + gap, top: clamp(rect.top, gap, view.h - height - gap) },
        { ok: rect.left - pad - gap - width >= gap,
          left: rect.left - pad - gap - width, top: clamp(rect.top, gap, view.h - height - gap) }
      ];
      // A sidebar link reads best with the card beside it, over the page, not on top of
      // the rest of the menu.
      if (target.closest && target.closest('.sidebar')) spots.unshift(spots.splice(2, 1)[0]);
      var chosen = spots.filter(function (option) { return option.ok; })[0] ||
        { left: view.w - width - gap, top: view.h - height - gap };
      card.style.left = Math.round(chosen.left) + 'px';
      card.style.top = Math.round(chosen.top) + 'px';
    }

    function go(delta) {
      var next = index + delta;
      if (next < 0) return;
      if (next >= tour.length) { markSeen(); close(false); return; }
      index = next;
      show();
    }

    function show() {
      var step = tour[index];
      var token = ++stepToken;
      stepShownAt = Date.now();
      if (step.hash) tourPage = pageOf(step.hash);
      else if (!tourPage) tourPage = pageOf(location.hash);
      if (step.hash && location.hash !== step.hash) location.hash = step.hash;
      activeTarget = null;
      var secondary = [tourButton('btn-link tour-skip', 'Skip tour', function () {
        markSeen();
        close(true);
      })];
      if (options.voice && voiceOn) {
        var talk = tourButton('btn btn-ghost btn-sm', 'Talk about this', function () {
          window.AscendVoice.open({
            page: 'tour, step: ' + step.title,
            source: 'tour',
            // The scripted tour is not a chat. A real work request during it creates the
            // first session; the tour's own turns never enter the thread.
            persistTurns: false,
            onSession: function (id) { writeStudioSession(id); },
            onState: function (phase, label) { talk.textContent = label; },
            onTurn: function () {},
            onClose: function () { talk.textContent = 'Talk about this'; }
          });
        });
        secondary.push(talk);
      }
      var primary = [];
      if (index > 0) primary.push(tourButton('btn btn-ghost', 'Back', function () { go(-1); }));
      var last = index === tour.length - 1;
      var next = tourButton('btn btn-primary', last ? (options.finishLabel || 'Finish') : 'Next',
                            function () { go(1); });
      primary.push(next);
      tourCardBody(card, {
        label: options.label || 'Quick tour', index: index, total: tour.length,
        title: step.title, text: step.text, secondary: secondary, primary: primary
      });
      try { next.focus({ preventScroll: true }); } catch (e) { /* not focusable */ }
      position();
      // The screen may still be rendering after a route change: activate the step's tab
      // and find its target as soon as they exist, for up to two seconds.
      var attempt = 0;
      (function seek() {
        if (completed || token !== stepToken) return;
        if (step.activate) {
          var tab = tourFind(step.activate);
          if (tab && !tab.classList.contains('active')) {
            try { tab.click(); } catch (e) { /* detached */ }
          }
        }
        var found = tourFind(stepTargets(step));
        if (found || attempt >= 25 || step.target === false) {
          activeTarget = found;
          reveal();
          return;
        }
        attempt += 1;
        setTimeout(seek, 80);
      })();
    }
    show();
  }

  function startTour(force, options) {
    options = options || {};
    var key = 'tour:' + ((state.user && state.user.id) || 0);
    try {
      if (!force && localStorage.getItem(key)) {
        if (options.onDone) options.onDone();
        return;
      }
    } catch (e) {
      if (options.onDone) options.onDone();
      return;                     // private mode: no tour rather than a tour every load
    }
    var tour = tourSteps();
    if (options.skipStudio) {
      tour = tour.filter(function (step) {
        return step.hash !== '#/app/studio';
      });
    }
    if (!tour.length) {
      if (options.onDone) options.onDone();
      return;
    }
    runTour(tour, {
      storeKey: key,
      label: 'Getting around',
      voice: true,
      onFinish: function () {
        if (options.onDone) options.onDone();
      },
      onSkip: function () {
        if (options.onDone) options.onDone();
      }
    });
  }

  function studioTourCurrent() {
    return !!(state.user && (state.user.studio_tour_at || '').trim() &&
              (state.user.studio_tour_version || '') === STUDIO_TOUR_VERSION);
  }

  function markStudioTour() {
    if (!state.user) return;
    // Optimistic locally; the server timestamp is the cross-device truth.
    state.user.studio_tour_at = state.user.studio_tour_at || new Date().toISOString();
    state.user.studio_tour_version = STUDIO_TOUR_VERSION;
    api('POST', '/api/auth/studio-tour', {}).then(function (saved) {
      if (!saved) return;
      state.user.studio_tour_at = saved.studio_tour_at || state.user.studio_tour_at;
      state.user.studio_tour_version =
        saved.studio_tour_version || STUDIO_TOUR_VERSION;
    }).catch(function () { /* next login retries */ });
  }

  function showStudioTourComplete() {
    var veil = el('div', 'tour-veil');
    var card = el('div', 'tour-card' + (tourViewport().w <= 600 ? ' tour-card-sheet is-bottom' : ''));
    card.setAttribute('role', 'dialog');
    card.setAttribute('aria-modal', 'true');
    veil.appendChild(card);
    document.body.appendChild(veil);
    function done() { if (veil.parentNode) veil.parentNode.removeChild(veil); }
    var start = tourButton('btn btn-primary', 'Start creating', function () {
      done();
      try { location.hash = '#/app/studio'; } catch (e) { /* blocked */ }
      focusStudioComposer();
    });
    var rest = tourButton('btn btn-ghost', 'Show me around', function () {
      done();
      startTour(true, { skipStudio: true });
    });
    tourCardBody(card, {
      label: 'Quick tour',
      title: 'You\u2019re ready to create',
      text: 'Start with a plain request. Your AI team asks before anything goes live. ' +
            'Want a quick look at the rest of your workspace?',
      secondary: [tourButton('btn-link tour-skip', 'Not now', done)],
      primary: [rest, start]
    });
    try { start.focus({ preventScroll: true }); } catch (e) { /* not focusable */ }
  }

  // A client's first visit offers the narrated tour. It starts from a press, because a
  // browser only plays sound after the person has clicked something. Starting it, or
  // choosing Not now, is remembered for the account, so it is offered once.
  function offerClientTour() {
    if (!window.AscendWalkthrough || studioTourCurrent()) return;
    var veil = el('div', 'tour-veil');
    var card = el('div', 'tour-card' + (tourViewport().w <= 600 ? ' tour-card-sheet is-bottom' : ''));
    card.setAttribute('role', 'dialog');
    card.setAttribute('aria-modal', 'true');
    veil.appendChild(card);
    document.body.appendChild(veil);
    function done() {
      if (veil.parentNode) veil.parentNode.removeChild(veil);
      markStudioTour();
    }
    var start = tourButton('btn btn-primary', '\u25B6 Start the tour', function () {
      done();
      startWalkthrough();
    });
    tourCardBody(card, {
      label: 'Welcome',
      title: 'Welcome to ' + BRAND,
      text: 'Take a short guided tour with sound. In about three minutes it shows you ' +
            'everything your workspace can do. You don\u2019t need to click anything.',
      secondary: [tourButton('btn-link tour-skip', 'Not now', function () {
        done();
        toast('You can watch the tour any time from Home.', true);
      })],
      primary: [start]
    });
    try { start.focus({ preventScroll: true }); } catch (e) { /* not focusable */ }
  }

  function startStudioTour(force, onDone, showComplete) {
    if (!force && studioTourCurrent()) {
      if (onDone) onDone();
      return;
    }
    voiceAvailable().then(function (voice) {
      runStudioTour(voice, onDone, showComplete);
    });
  }

  // The last steps switch a phone to Live and Preview; finishing puts it back on the
  // chat, where the first request is typed.
  function backToStudioChat() {
    var chatTab = tourFind('[data-tour="studio-mobile-chat"]');
    if (chatTab && !chatTab.classList.contains('active')) chatTab.click();
  }

  function focusStudioComposer() {
    setTimeout(function () {
      backToStudioChat();
      var box = document.querySelector('[data-tour="studio-composer"] textarea');
      if (box) { try { box.focus(); } catch (e) { /* not focusable */ } }
    }, 250);
  }

  function runStudioTour(voice, onDone, showComplete) {
    runTour(studioTourSteps(voice), {
      label: isOwner(state.user) ? 'Studio walkthrough' : 'Quick tour',
      page: '#/app/studio',
      voice: true,
      finishLabel: showComplete ? 'Done' : 'Finish',
      onFinish: function () {
        markStudioTour();
        backToStudioChat();
        if (showComplete) showStudioTourComplete();
        else if (onDone) onDone();
      },
      onSkip: function () {
        markStudioTour();
        backToStudioChat();
        if (onDone) onDone();
      }
    });
  }

  // ---------- The first login: a short spoken welcome ----------
  // Marked per account (users.onboarded_at), not per browser, so a second device does not
  // replay it and a cleared localStorage cannot bring it back. The tour stays separate and
  // follows when the voice overlay closes.
  var INTRO_TEXT =
    'Ask for anything in your own words - a page, an email, a whole website - and your ' +
    'AI team makes it while you watch. Nothing goes live or gets sent until you say so, ' +
    'and an Ascend specialist is one click away if you get stuck.';

  function markOnboarded() {
    if (!state.user || state.user.onboarded_at) return;
    state.user.onboarded_at = new Date().toISOString();
    api('POST', '/api/auth/onboarded', {}).catch(function () { /* next login retries */ });
  }

  // The same words the voice is asked to say, for a browser with no voice configured and
  // for anyone who cannot use a microphone.
  function showTextIntro(after) {
    var veil = el('div', 'tour-veil');
    var card = el('div', 'tour-card' + (tourViewport().w <= 600 ? ' tour-card-sheet is-bottom' : ''));
    card.setAttribute('role', 'dialog');
    card.setAttribute('aria-modal', 'true');
    veil.appendChild(card);
    document.body.appendChild(veil);
    function done() { if (veil.parentNode) veil.parentNode.removeChild(veil); }
    var go = tourButton('btn btn-primary', 'Show me how it works', function () {
      done();
      after();
    });
    tourCardBody(card, {
      label: 'Welcome',
      title: 'A quick look at ' + BRAND,
      text: INTRO_TEXT + ' The walkthrough takes under a minute.',
      secondary: [tourButton('btn-link tour-skip', 'Not now', function () {
        done();
        markStudioTour();
      })],
      primary: [go]
    });
    try { go.focus({ preventScroll: true }); } catch (e) { /* not focusable */ }
  }

  function setupGate(after) {
    // Client admins get the setup wizard before the Studio tour. Members and the
    // operator keep the existing first-run path; the operator's shortcut lives in
    // Platform -> Clients and sets an acting client explicitly.
    if (!state.user || !canAdmin(state.user) || isOwner(state.user)) {
      after();
      return;
    }
    api('GET', '/api/onboarding').then(function (d) {
      if (d && d.setup && d.setup.auto_open) {
        state.afterSetup = after;
        location.hash = '#/app/setup';
        return;
      }
      after();
    }).catch(function () { after(); });
  }

  function firstRun() {
    if (!state.user) return;
    // An account that has never seen the welcome gets it first. An existing account
    // that predates this walkthrough goes straight to the setup check and then the
    // Studio guide without repeating the welcome. Completion is versioned and per
    // account; setup itself is per client in users' org row.
    // A client's first visit is the narrated tour: it welcomes them, so it replaces the
    // spoken or written welcome and the click-through Studio guide. The operator keeps
    // the existing flow.
    if (!isOwner(state.user) && window.AscendWalkthrough) {
      if (!state.user.onboarded_at) markOnboarded();
      setupGate(offerClientTour);
      return;
    }
    if (state.user.onboarded_at) {
      setupGate(function () {
        if (!studioTourCurrent()) {
          startStudioTour(false, null, true);
        } else if (isOwner(state.user)) {
          // The page-by-page tour moves between screens, so it only starts by itself
          // for the operator. A client asked for it with "Show me the rest" at the end
          // of the Studio walkthrough, and was not marched through the app on every
          // new browser (the tour is remembered per browser, not per account).
          startTour(false, { skipStudio: true });
        }
      });
      return;
    }
    markOnboarded();
    var after = function () {
      setupGate(function () { startStudioTour(false, null, true); });
    };
    api('GET', '/api/voice/status').then(function (s) {
      if (s && s.available && window.AscendVoice) {
        window.AscendVoice.open({
          page: 'welcome',
          source: 'welcome',
          intro: true,
          // The welcome is a one-off introduction, not a chat. If the user asks for
          // real work, the server starts the thread and the voice client hands us its id.
          persistTurns: false,
          onSession: function (id) { writeStudioSession(id); },
          onClose: after
        });
        return;
      }
      showTextIntro(after);
    }).catch(function () { showTextIntro(after); });
  }

  window.addEventListener('hashchange', render);

  api('GET', '/api/health').then(function (d) {
    // The product name comes from the server (BRAND_NAME), so renaming is a
    // Settings-tab change rather than a code edit.
    if (d && d.brand) BRAND = d.brand;
  }).catch(function () { /* keep the compiled-in default */ }).then(function () {
    return api('GET', '/api/auth/me');
  }).then(function (d) {
    state.user = d.user;
    navVeil();
    // The Ask sheet is the single floating entry point. Its header links to the full
    // Studio, so the old manager panel is no longer booted alongside it. Signed out,
    // /api/auth/me still answers (with no user), so the orb must wait for a person.
    if (state.user) assistOrb();
    render();
    // A first login gets the short spoken welcome, then the tour.
    firstRun();
  }).catch(function () {
    state.user = null;
    render();
  });
})();
