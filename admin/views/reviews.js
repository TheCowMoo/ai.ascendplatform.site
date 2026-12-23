/* AscendPlatform console view: My customers > Reviews (#/app/reviews). */
// Reviews from every site the client has connected (Facebook, Yelp and others), read
// live. Google reviews stay on the Google listing page when that listing is linked
// here. Anyone in the workspace can read; a public reply is client-admin only.
(function () {
  'use strict';
  window.AscendViews = window.AscendViews || {};

  window.AscendViews.reviews = function (shell) {
    var api = shell.api, el = shell.el, toast = shell.toast, state = shell.state,
      canAdmin = shell.canAdmin, isOwner = shell.isOwner, formModal = shell.formModal,
      parseStamp = shell.parseStamp, askAgencyButton = shell.askAgencyButton;

    function day(stamp) {
      var d = parseStamp(stamp);
      return d ? d.toLocaleDateString(undefined, { year: 'numeric', month: 'short',
        day: 'numeric' }) : '';
    }

    function stars(rating) {
      var node = el('span', 'review-stars');
      node.setAttribute('role', 'img');
      node.setAttribute('aria-label', rating + ' out of 5 stars');
      node.textContent = '\u2605\u2605\u2605\u2605\u2605'.slice(0, rating) +
        '\u2606\u2606\u2606\u2606\u2606'.slice(0, 5 - rating);
      return node;
    }

    function viewReviews() {
      var admin = canAdmin(state.user);
      var container = el('div', 'container');
      var head = el('div', 'page-head');
      var title = el('div');
      title.appendChild(el('h2', null, 'Reviews'));
      title.appendChild(el('p', 'muted', 'What customers say about you on the review ' +
        'sites you have connected, in one place.'));
      head.appendChild(title);
      container.appendChild(head);
      var body = el('div');
      container.appendChild(body);
      var list, more, info;

      function card(review) {
        var box = el('div', 'panel-card review-card');
        var top = el('div', 'review-top');
        top.appendChild(stars(review.rating));
        top.appendChild(el('strong', null, review.reviewer));
        top.appendChild(el('span', 'social-chip', review.platform_name));
        top.appendChild(el('span', 'muted', day(review.when)));
        box.appendChild(top);
        box.appendChild(el('p', review.comment ? 'review-text' : 'review-text muted',
          review.comment || 'No comment, only a rating.'));
        var replies = el('div', 'review-replies');
        function addReply(reply) {
          var r = el('div', 'review-reply');
          r.appendChild(el('span', 'muted', 'Reply' + (reply.when ? ' · ' + day(reply.when) : '')));
          r.appendChild(el('p', null, reply.comment));
          replies.appendChild(r);
        }
        review.replies.forEach(addReply);
        box.appendChild(replies);
        if (review.can_reply && info.can_reply && !review.replies.length) {
          var reply = el('button', 'btn btn-ghost btn-sm', 'Reply');
          reply.type = 'button';
          reply.onclick = function () {
            if (!info.live) {
              toast(isOwner(state.user) ? 'Live actions are off, so replies cannot be posted yet.'
                : 'Replying is switched off for this workspace right now. An Ascend ' +
                  'specialist can switch it on.', false);
              return;
            }
            formModal('Reply to ' + review.reviewer, [
              { name: 'reply', label: 'Your reply', type: 'textarea', value: '',
                help: 'Everyone who reads this review on ' + review.platform_name +
                  ' will see your reply.' }
            ], function (data, fail, ok) {
              api('POST', '/api/reviews/' + encodeURIComponent(review.id) + '/reply',
                { reply: data.reply }).then(function (r) {
                ok();
                toast('Reply posted', true);
                addReply(r.reply);
                reply.remove();
              }).catch(function (e) { fail(e.message); });
            }, 'Post reply');
          };
          box.appendChild(reply);
        }
        return box;
      }

      function addPage(d) {
        d.reviews.forEach(function (review) { list.appendChild(card(review)); });
        more.innerHTML = '';
        if (d.next) {
          var button = el('button', 'btn btn-ghost', 'Show more reviews');
          button.type = 'button';
          button.onclick = function () {
            button.disabled = true;
            api('GET', '/api/reviews?cursor=' + encodeURIComponent(d.next)).then(addPage)
              .catch(function (e) { button.disabled = false; toast(e.message, false); });
          };
          more.appendChild(button);
        }
      }

      api('GET', '/api/reviews').then(function (d) {
        info = d;
        body.innerHTML = '';
        if (d.google_here) {
          var note = el('p', 'fine-print');
          note.appendChild(document.createTextNode('Your Google reviews are on the '));
          var link = el('a', null, 'Google listing');
          link.href = '#/app/google';
          note.appendChild(link);
          note.appendChild(document.createTextNode(' page.'));
          body.appendChild(note);
        }
        if (!d.connected) {
          var box = el('div', 'panel-card social-note');
          box.appendChild(el('strong', null, 'Reviews from other sites are not set up yet'));
          box.appendChild(el('p', 'muted', 'Once they are, your Facebook, Yelp and other ' +
            'reviews show here as they come in.'));
          if (admin && !isOwner(state.user)) {
            box.appendChild(askAgencyButton('reviews', 'Ask an Ascend specialist to set ' +
              'this up', 'Show my reviews', 'Please connect my review sites so I can ' +
              'see my reviews in Ascend.', 'btn btn-ghost'));
          }
          body.appendChild(box);
          return;
        }
        if (d.error) body.appendChild(el('div', 'panel-card form-error', d.error));
        if (d.pages.length) {
          var row = el('div', 'social-accounts');
          row.appendChild(el('span', 'muted', 'Showing reviews from:'));
          d.pages.forEach(function (page) {
            row.appendChild(el('span', 'social-chip' + (page.ok ? '' : ' is-off'),
              page.platform_name + (page.name ? ' · ' + page.name : '') +
              (page.ok ? '' : ' (reconnect)')));
          });
          body.appendChild(row);
        }
        list = el('div', 'review-list');
        more = el('div', 'review-more');
        body.appendChild(list);
        body.appendChild(more);
        if (!d.reviews.length) {
          list.appendChild(el('div', 'empty-state', 'No reviews yet. New ones show here ' +
            'as customers leave them.'));
          return;
        }
        addPage(d);
      }).catch(function (e) {
        body.innerHTML = '';
        body.appendChild(el('div', 'panel-card form-error', e.message));
      });
      body.innerHTML = '<div class="empty-state">Loading…</div>';
      return container;
    }

    return { viewReviews: viewReviews };
  };
})();
