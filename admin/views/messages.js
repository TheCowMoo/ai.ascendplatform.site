/* AscendPlatform console view: My customers > Messages (#/app/messages). */
// Text and WhatsApp conversations with the client's customers, read live from their
// connected account, plus the appointments the website chatbot booked. Anyone in the
// workspace can read; sending is client-admin only and guarded on the server.
(function () {
  'use strict';
  window.AscendViews = window.AscendViews || {};

  window.AscendViews.messages = function (shell) {
    var api = shell.api, el = shell.el, toast = shell.toast, state = shell.state,
      canAdmin = shell.canAdmin, isOwner = shell.isOwner, parseStamp = shell.parseStamp,
      askAgencyButton = shell.askAgencyButton;

    function when(stamp, long) {
      var d = parseStamp(stamp);
      if (!d) return '';
      var today = new Date().toDateString() === d.toDateString();
      if (today && !long) {
        return d.toLocaleTimeString(undefined, { hour: 'numeric', minute: '2-digit' });
      }
      return d.toLocaleString(undefined, long
        ? { month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit' }
        : { month: 'short', day: 'numeric' });
    }

    function notConnected(admin) {
      var box = el('div', 'panel-card social-note');
      box.appendChild(el('strong', null, 'Messages are not set up yet'));
      box.appendChild(el('p', 'muted', 'Once they are, the texts and WhatsApp messages ' +
        'your customers send you show here, and you can answer them without leaving ' +
        'Ascend.'));
      if (admin && !isOwner(state.user)) {
        box.appendChild(askAgencyButton('messages', 'Ask an Ascend specialist to set ' +
          'this up', 'Set up my customer messages',
          'Please set up text and WhatsApp messages in my workspace.', 'btn btn-ghost'));
      }
      return box;
    }

    function appointmentsCard(rows) {
      var card = el('div', 'panel-card msg-bookings');
      card.appendChild(el('h3', null, 'Booked through your chatbot'));
      var list = el('ul', 'msg-booking-list');
      rows.slice(0, 8).forEach(function (row) {
        var li = el('li', row.past ? 'is-past' : '');
        li.appendChild(el('strong', null, row.when));
        li.appendChild(el('span', null, row.name || row.email));
        li.appendChild(el('span', 'muted', [row.email, row.phone].filter(Boolean).join(' · ')));
        list.appendChild(li);
      });
      card.appendChild(list);
      return card;
    }

    function viewMessages() {
      var admin = canAdmin(state.user);
      var container = el('div', 'container');
      var head = el('div', 'page-head');
      var title = el('div');
      title.appendChild(el('h2', null, 'Messages'));
      title.appendChild(el('p', 'muted', 'Texts and WhatsApp messages from your ' +
        'customers, and the appointments your chatbot booked.'));
      head.appendChild(title);
      container.appendChild(head);
      var bookings = el('div');
      container.appendChild(bookings);
      var body = el('div');
      container.appendChild(body);

      api('GET', '/api/appointments').then(function (d) {
        if ((d.appointments || []).length) bookings.appendChild(appointmentsCard(d.appointments));
      }).catch(function () { /* the messages below still load */ });

      var layout, listPane, threadPane, info, openId = '';

      function load(query) {
        body.innerHTML = '<div class="empty-state">Loading…</div>';
        api('GET', '/api/customer-messages' + (query ? '?q=' + encodeURIComponent(query) : ''))
          .then(function (d) {
            body.innerHTML = '';
            info = d;
            if (!d.connected) { body.appendChild(notConnected(admin)); return; }
            if (d.error) body.appendChild(el('div', 'panel-card form-error', d.error));
            paint(d, query);
          }).catch(function (e) {
            body.innerHTML = '';
            body.appendChild(el('div', 'panel-card form-error', e.message));
          });
      }

      function paint(d, query) {
        layout = el('div', 'msg-layout');
        listPane = el('div', 'panel-card msg-list');
        threadPane = el('div', 'panel-card msg-thread');
        var search = el('form', 'msg-search');
        var box = el('input');
        box.type = 'search';
        box.placeholder = 'Search by name or number';
        box.value = query || '';
        box.setAttribute('aria-label', 'Search conversations');
        search.appendChild(box);
        search.addEventListener('submit', function (event) {
          event.preventDefault();
          load(box.value.trim());
        });
        listPane.appendChild(search);
        if (!d.conversations.length) {
          listPane.appendChild(el('p', 'muted msg-empty', query
            ? 'No conversation matches that.' : 'No messages yet. When a customer texts ' +
              'you, it shows here.'));
        }
        d.conversations.forEach(function (row) {
          var item = el('button', 'msg-item' + (row.unread ? ' is-unread' : ''));
          item.type = 'button';
          item.setAttribute('data-id', row.id);
          var top = el('span', 'msg-item-top');
          top.appendChild(el('strong', null, row.name));
          top.appendChild(el('span', 'muted', when(row.when)));
          item.appendChild(top);
          item.appendChild(el('span', 'msg-item-last', (row.inbound ? '' : 'You: ') + row.last));
          var foot = el('span', 'msg-item-foot');
          foot.appendChild(el('span', 'social-chip', row.channel));
          if (row.unread) foot.appendChild(el('span', 'badge badge-running', row.unread + ' new'));
          item.appendChild(foot);
          item.onclick = function () { open(row.id); };
          listPane.appendChild(item);
        });
        threadPane.appendChild(el('p', 'muted msg-empty', 'Pick a conversation to read it.'));
        layout.appendChild(listPane);
        layout.appendChild(threadPane);
        body.appendChild(layout);
      }

      function open(id) {
        openId = id;
        layout.classList.add('is-open');
        Array.prototype.forEach.call(listPane.querySelectorAll('.msg-item'), function (node) {
          node.classList.toggle('is-current', node.getAttribute('data-id') === id);
        });
        threadPane.innerHTML = '<p class="muted msg-empty">Loading…</p>';
        api('GET', '/api/customer-messages/' + encodeURIComponent(id)).then(function (d) {
          if (openId === id) paintThread(d);
        }).catch(function (e) {
          threadPane.innerHTML = '';
          threadPane.appendChild(backButton());
          threadPane.appendChild(el('p', 'form-error', e.message));
        });
      }

      function backButton() {
        var back = el('button', 'btn btn-ghost btn-sm msg-back', 'All conversations');
        back.type = 'button';
        back.onclick = function () { layout.classList.remove('is-open'); };
        return back;
      }

      function paintThread(d) {
        var who = d.conversation;
        threadPane.innerHTML = '';
        var top = el('div', 'msg-thread-head');
        top.appendChild(backButton());
        var name = el('div');
        name.appendChild(el('h3', null, who.name));
        name.appendChild(el('span', 'muted', [who.phone, who.email].filter(Boolean).join(' · ')));
        top.appendChild(name);
        threadPane.appendChild(top);

        var log = el('div', 'msg-log');
        log.setAttribute('role', 'log');
        if (!d.messages.length) log.appendChild(el('p', 'muted msg-empty', 'No messages yet.'));
        d.messages.forEach(function (m) {
          var bubble = el('div', 'msg-bubble ' + (m.inbound ? 'is-in' : 'is-out'));
          bubble.appendChild(el('div', 'msg-body', m.body || '(attachment)'));
          (m.attachments || []).forEach(function (url) {
            var link = el('a', null, 'Open attachment');
            link.href = url;
            link.target = '_blank';
            link.rel = 'noopener noreferrer';
            bubble.appendChild(link);
          });
          bubble.appendChild(el('div', 'msg-meta', (m.inbound ? who.name : 'You') + ' · ' +
            m.channel + ' · ' + when(m.when, true)));
          log.appendChild(bubble);
        });
        threadPane.appendChild(log);
        log.scrollTop = log.scrollHeight;

        if (!info.can_send) {
          threadPane.appendChild(el('p', 'fine-print', 'Only an admin of this workspace ' +
            'can reply.'));
          return;
        }
        if (!info.live) {
          threadPane.appendChild(el('p', 'fine-print', isOwner(state.user)
            ? 'Live actions are off, so replies cannot be sent yet.'
            : 'Replying is switched off for this workspace right now. An Ascend ' +
              'specialist can switch it on.'));
          return;
        }
        var form = el('form', 'msg-reply');
        var text = el('textarea');
        text.rows = 2;
        text.maxLength = 1500;
        text.placeholder = 'Write a reply to ' + who.name;
        text.setAttribute('aria-label', 'Your reply');
        form.appendChild(text);
        var row = el('div', 'msg-reply-row');
        var channel = el('select');
        channel.setAttribute('aria-label', 'Send as');
        info.channels.forEach(function (c) {
          var opt = el('option', null, 'Send as ' + c.label);
          opt.value = c.id;
          channel.appendChild(opt);
        });
        channel.value = who.reply_channel;
        row.appendChild(channel);
        var send = el('button', 'btn btn-primary', 'Send');
        send.type = 'submit';
        row.appendChild(send);
        form.appendChild(row);
        form.addEventListener('submit', function (event) {
          event.preventDefault();
          var message = text.value.trim();
          if (!message) { toast('Write a message first.', false); return; }
          send.disabled = true;
          api('POST', '/api/customer-messages/' + encodeURIComponent(who.id) + '/reply',
            { channel: channel.value, message: message }).then(function () {
            toast('Sent', true);
            open(who.id);
          }).catch(function (e) {
            send.disabled = false;
            toast(e.message, false);
          });
        });
        threadPane.appendChild(form);
      }

      load('');
      return container;
    }

    return { viewMessages: viewMessages };
  };
})();
