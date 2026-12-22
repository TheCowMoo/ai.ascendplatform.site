/* The narrated walkthrough: a voice explains the client workspace while the screen
 * follows along.
 *
 * The voice is the clock. Each line opens its page, waits for the thing it talks about
 * to be on screen, highlights it, speaks, and the next line starts when the voice
 * finishes. Nothing is timed by hand, so a faster voice, a slower voice or a recorded
 * voice-over all stay in step with the screen.
 *
 * How a line is voiced, in order of preference:
 *   0. One recording of the whole script: admin/walkthrough/tour.mp3, with tour.json
 *      giving each line's start and end inside it. It plays straight through and the
 *      screen moves to each line as the voice reaches it.
 *   1. A recording per line: admin/walkthrough/<id>.mp3 (made with ElevenLabs or any
 *      voice-over). The timing comes from each clip.
 *   2. The browser's built-in voice (speechSynthesis). Free, no account needed.
 *   3. Captions only (muted, or no voice in this browser): the line stays up for as
 *      long as it takes to read.
 *
 * Loaded before admin.js; admin.js calls window.AscendWalkthrough.start().
 */
(function () {
  'use strict';

  // ---------------------------------------------------------------------------------
  // THE SCRIPT. Edit the words freely: the timing follows the voice.
  //   id       names the recording: admin/walkthrough/<id>.mp3 (e.g. 01-welcome.mp3)
  //   hash     the page to show (omit to stay on the current one)
  //   target   what to highlight: a CSS selector or a list (first one on screen wins);
  //            omit for a line with no highlight
  //   say      what the narrator says, as pasted into ElevenLabs. Words in [square
  //            brackets] are ElevenLabs v4 audio tags ([warmly], [short pause]): they
  //            shape the recording and are stripped from the caption and the browser
  //            voice. docs/walkthrough-voiceover.txt lists every line, ready to paste.
  //   pause    silence after the line, in ms (default 450)
  //   admin    true for a line only workspace admins should hear
  //   menu     true to slide the menu open on a phone while the line plays
  //
  // Recordings: put one MP3 per line in admin/walkthrough/, named after its id. When
  // the first one is there, every line plays its recording and the screen moves when
  // each file ends. A line whose file is missing uses the browser voice instead.
  // ---------------------------------------------------------------------------------
  var AUDIO_DIR = '/admin/walkthrough/';
  var SCRIPT = [
    { id: '01-welcome', hash: '#/app/dashboard',
      say: '[warmly] Welcome to Ascend: a whole marketing team that never sleeps, all in ' +
           'one place. [short pause] Sit back. You don\'t need to click anything.' },
    { id: '02-ai-team',
      say: 'Behind the scenes, a team of AI specialists plans, researches, writes, designs ' +
           'and checks the work, [short pause] in your voice, using your business details.' },
    { id: '03-menu', target: '.side-nav-places', menu: true,
      say: 'Everything lives in five places on the left: Home, Create, My website, My ' +
           'customers, and Settings.' },
    { id: '04-your-week', hash: '#/app/dashboard', target: '.stats-grid',
      say: 'Home shows how your week is going: new leads, chatbot conversations, form ' +
           'answers and published pages.' },
    { id: '05-next-step', target: '[data-tour="home-next"]',
      say: 'Your next step is the one thing most worth doing now. [short pause] One click, ' +
           'and the team gets to work.' },
    { id: '06-bell', target: ['.sidebar .bell-btn', '.topbar .bell-btn'],
      say: 'The bell tells you the moment something new comes in.' },
    { id: '07-help', target: '.assist-orb',
      say: '[reassuring] Stuck? Press Ask for help, down in the corner, or have an Ascend ' +
           'specialist do it for you.' },
    { id: '08-visitors', hash: '#/app/analytics', target: '.section-tab[href="#/app/analytics"]',
      say: 'Website visitors shows how your site is doing, and warns you if traffic ' +
           'suddenly drops.' },
    { id: '09-google-search', hash: '#/app/seo', target: '.section-tab[href="#/app/seo"]',
      say: 'Google search shows what people type to find you. [short pause] Your team can ' +
           'write a page for any of those searches.' },
    { id: '10-create', hash: '#/app/studio', target: '[data-tour="studio-composer"]',
      say: '[upbeat] This is Create. Just type what you need, in your own words, like “a ' +
           'page for our holiday hours”.' },
    { id: '11-starters', target: '[data-tour="studio-starters"]',
      say: 'Or pick a starting point: a blog post, an offer page, or an email.' },
    { id: '12-talk', target: ['.studio-voice-row .btn', '.studio-voice-row'],
      say: 'Rather talk? Press Talk, and just say it out loud, like you would to your own ' +
           'team.' },
    { id: '13-watch',
      say: '[excited] Then watch your AI team build it, live, next to the chat, with real ' +
           'photos. [short pause] Nothing goes live until you say so.' },
    { id: '14-my-content', hash: '#/app/library', target: '.filter-chips',
      say: 'Everything the team makes is saved in My content. Press Open on anything to ' +
           'see it, put it live, or ask for changes.' },
    { id: '15-social', hash: '#/app/social', target: '.section-tab[href="#/app/social"]',
      say: 'In Social posts, the team plans your posts for the weeks ahead. You approve ' +
           'them, and they go out on time.' },
    { id: '16-images', hash: '#/app/media', target: '.section-tab[href="#/app/media"]',
      say: 'Images keeps your photos, videos and PDFs, ready for any page, email or post.' },
    { id: '17-my-website', hash: '#/app/sites', target: ['.grid .bot-card', '.grid .empty-state'],
      say: 'My website is where your website lives. We host it for you, on your own web ' +
           'address, with the padlock that tells visitors it\'s safe.' },
    { id: '18-connect', target: ['.bot-card .card-actions', '.panel-card'], admin: true,
      say: 'Not connected yet? Follow the steps, [short pause] or press the button and an ' +
           'Ascend specialist will do it for you.' },
    { id: '19-google-listing', hash: '#/app/google', target: '.section-tab[href="#/app/google"]',
      say: 'Google listing is how you show up on Google Search and Maps: your reviews, ' +
           'opening hours and posts.' },
    { id: '20-chatbot', hash: '#/app/bots', target: '.section-tab[href="#/app/bots"]',
      say: 'Your chatbot answers visitors day and night, and on Instagram, Messenger and ' +
           'WhatsApp once an Ascend specialist connects them.' },
    { id: '21-my-customers', hash: '#/app/contacts', target: ['.section-tabs', '.table', '.empty-state'],
      say: 'Everyone who fills in a form or chats with your bot lands in My customers, in ' +
           'one list.' },
    { id: '22-settings', hash: '#/app/profile', target: '.section-tabs',
      say: 'In Settings, keep your business details up to date. That\'s how everything the ' +
           'team writes sounds like you. [short pause] It\'s also where you check your ' +
           'credits.' },
    { id: '23-finish', hash: '#/app/studio',
      say: '[cheerful] That\'s Ascend: your website, content, customers and chatbot, run by ' +
           'an AI team that works for you. [short pause] Let\'s make something.' }
  ];

  // The words people read and the browser speaks: the line without its audio tags.
  function spoken(text) {
    return String(text || '').replace(/\[[^\]]*\]\s*/g, '').replace(/\s{2,}/g, ' ').trim();
  }

  var STORE_MUTED = 'ascend.walkthrough.muted';
  var WORDS_PER_SECOND = 2.5;          // a relaxed reading pace for captions-only mode
  var running = null;                  // the stop() of the walkthrough on screen
  var position = function () { return null; };

  function el(tag, cls, text) {
    var node = document.createElement(tag);
    if (cls) node.className = cls;
    if (text != null) node.textContent = text;
    return node;
  }

  function readMuted() {
    try { return localStorage.getItem(STORE_MUTED) === '1'; } catch (e) { return false; }
  }
  function writeMuted(value) {
    try { localStorage.setItem(STORE_MUTED, value ? '1' : '0'); } catch (e) { /* private */ }
  }

  function readingTime(text) {
    var words = spoken(text).split(/\s+/).filter(Boolean).length;
    return Math.max(2500, Math.round(words / WORDS_PER_SECOND * 1000) + 600);
  }

  function visible(node) {
    if (!node || !node.isConnected) return false;
    var box = node.getBoundingClientRect();
    if (box.width < 2 || box.height < 2) return false;
    // A phone's menu is parked off-screen; it is not "on screen" until it slides in.
    if (box.right <= 0 || box.left >= window.innerWidth) return false;
    var style = getComputedStyle(node);
    return style.visibility !== 'hidden' && style.display !== 'none';
  }

  function find(target) {
    var list = [].concat(target || []);
    for (var i = 0; i < list.length; i += 1) {
      var nodes = document.querySelectorAll(list[i]);
      for (var j = 0; j < nodes.length; j += 1) {
        if (visible(nodes[j])) return nodes[j];
      }
    }
    return null;
  }

  // A natural-sounding English voice when the browser has one; otherwise the default.
  function pickVoice() {
    if (!window.speechSynthesis) return null;
    var voices = window.speechSynthesis.getVoices() || [];
    var english = voices.filter(function (v) { return /^en(-|_|$)/i.test(v.lang || ''); });
    var prefer = [/natural/i, /neural/i, /google (uk|us) english/i, /samantha/i, /aria/i,
                  /jenny/i, /daniel/i, /karen/i];
    for (var i = 0; i < prefer.length; i += 1) {
      for (var j = 0; j < english.length; j += 1) {
        if (prefer[i].test(english[j].name)) return english[j];
      }
    }
    return english[0] || null;
  }

  // Voices load asynchronously in Chrome; wait briefly for the list.
  function voicesReady() {
    return new Promise(function (resolve) {
      var synth = window.speechSynthesis;
      if (!synth || (synth.getVoices() || []).length) { resolve(); return; }
      var done = false;
      function finish() { if (!done) { done = true; resolve(); } }
      synth.addEventListener('voiceschanged', finish, { once: true });
      setTimeout(finish, 1200);
    });
  }

  function start(options) {
    options = options || {};
    if (running) return;
    var lines = SCRIPT.filter(function (line) { return !(line.admin && !options.canAdmin); });
    if (!lines.length) return;

    var index = 0;
    var token = 0;
    var paused = false;
    var muted = readMuted();
    var timers = [];
    var audio = null;
    var activeTarget = null;
    var voice = null;
    var finished = false;
    var recorded = false;          // true once the first recording is found on the server
    // One recording of the whole script (admin/walkthrough/tour.json + its MP3). When it
    // is there, that file is the clock: it plays straight through and the screen moves
    // to each line as the voice reaches it.
    var whole = null;              // {audio, cues: {id: {start, end}}}
    var clock = 0;                 // requestAnimationFrame id of the clock loop

    // ----- the overlay: a dimmed page, a spotlight, and a caption bar with controls -----
    var veil = el('div', 'wt-veil');
    var spot = el('div', 'wt-spot');
    spot.setAttribute('aria-hidden', 'true');
    var bar = el('div', 'wt-bar');
    bar.setAttribute('role', 'region');
    bar.setAttribute('aria-label', 'Guided tour');
    var meta = el('div', 'wt-meta');
    var label = el('span', 'wt-label', 'Guided tour');
    var count = el('span', 'wt-count');
    meta.appendChild(label);
    meta.appendChild(count);
    var caption = el('p', 'wt-caption');
    var track = el('div', 'wt-track');
    var fill = el('div', 'wt-fill');
    track.appendChild(fill);
    var controls = el('div', 'wt-controls');
    function button(cls, text, title, run) {
      var b = el('button', 'btn ' + cls, text);
      b.type = 'button';
      if (title) { b.title = title; b.setAttribute('aria-label', title); }
      b.onclick = run;
      return b;
    }
    var back = button('btn-ghost btn-sm', '←', 'Previous', function () { go(index - 1); });
    var playBtn = button('btn-ghost btn-sm wt-play', 'Pause', null, togglePause);
    var next = button('btn-ghost btn-sm', '→', 'Next', function () { go(index + 1); });
    var sound = button('btn-ghost btn-sm', '', null, toggleMute);
    var close = button('btn-ghost btn-sm wt-close', 'Close tour', null, function () { stop(); });
    [back, playBtn, next, sound].forEach(function (b) { controls.appendChild(b); });
    controls.appendChild(el('span', 'wt-spacer'));
    controls.appendChild(close);
    bar.appendChild(meta);
    bar.appendChild(caption);
    bar.appendChild(track);
    bar.appendChild(controls);
    veil.appendChild(spot);
    document.body.appendChild(veil);
    document.body.appendChild(bar);
    document.body.classList.add('wt-active');
    syncSound();

    function syncSound() {
      sound.textContent = muted ? 'Sound on' : 'Sound off';
      // With the voice off, the captions are the tour: let a screen reader read them.
      caption.setAttribute('aria-live', muted ? 'polite' : 'off');
    }

    function later(fn, ms) { timers.push(setTimeout(fn, ms)); }
    function clearTimers() {
      timers.forEach(clearTimeout);
      timers = [];
    }
    function silence() {
      clearTimers();
      if (window.speechSynthesis) window.speechSynthesis.cancel();
      if (audio) { audio.onended = audio.onerror = null; audio.pause(); audio = null; }
    }

    function setProgress(fraction, ms) {
      var overall = (index + Math.max(0, Math.min(1, fraction))) / lines.length;
      fill.style.transition = ms ? 'width ' + ms + 'ms linear' : 'none';
      fill.style.width = (overall * 100).toFixed(2) + '%';
    }

    // ----- placing the spotlight and the caption bar -----
    function place() {
      if (finished) return;
      var target = activeTarget && visible(activeTarget) ? activeTarget : null;
      if (!target) {
        spot.style.display = 'none';
        veil.classList.remove('has-spot');
        bar.classList.remove('is-top');
        return;
      }
      var rect = target.getBoundingClientRect();
      var pad = 6;
      veil.classList.add('has-spot');
      spot.style.display = 'block';
      spot.style.left = (rect.left - pad) + 'px';
      spot.style.top = (rect.top - pad) + 'px';
      spot.style.width = (rect.width + pad * 2) + 'px';
      spot.style.height = (rect.height + pad * 2) + 'px';
      // Keep the captions clear of what they talk about.
      var barHeight = bar.getBoundingClientRect().height || 160;
      var viewH = window.innerHeight;
      bar.classList.toggle('is-top', rect.bottom + pad > viewH - barHeight - 24 &&
                                     rect.top > barHeight + 24);
    }

    function reveal(node) {
      if (!node) return;
      var rect = node.getBoundingClientRect();
      var barHeight = bar.getBoundingClientRect().height || 160;
      if (rect.top < 8 || rect.bottom > window.innerHeight - barHeight - 16) {
        try { node.scrollIntoView({ block: 'center', behavior: 'auto' }); } catch (e) { /* old */ }
      }
    }

    // A route change re-renders the page, so the highlighted element is looked up again
    // whenever it disappears; layout shifts (cards loading) move the spotlight with it.
    var watcher = setInterval(function () {
      if (finished) return;
      var line = lines[index];
      if (line && line.target && (!activeTarget || !visible(activeTarget))) {
        activeTarget = find(line.target);
      }
      place();
    }, 200);
    window.addEventListener('resize', place);
    window.addEventListener('scroll', place, true);

    function onKey(event) {
      if (event.key === 'Escape') { event.preventDefault(); stop(); }
      else if (event.key === 'ArrowRight') { event.preventDefault(); go(index + 1); }
      else if (event.key === 'ArrowLeft') { event.preventDefault(); go(index - 1); }
      else if (event.key === ' ' && event.target === document.body) {
        event.preventDefault();
        togglePause();
      }
    }
    document.addEventListener('keydown', onKey);

    // ----- playing one line -----
    function go(to) {
      if (to < 0) to = 0;
      if (to >= lines.length) { stop(true); return; }
      paused = false;
      playBtn.textContent = 'Pause';
      play(to);
    }

    // ----- one recording for the whole tour -----
    function cueOf(i) { return whole && lines[i] ? whole.cues[lines[i].id] : null; }

    function startWhole() {
      if (!whole || paused || finished) return;
      whole.audio.muted = muted;
      var playing = whole.audio.play();
      if (playing && playing.catch) {
        playing.catch(function () {
          // The browser refused to play it (or the file broke): carry on line by line
          // with the per-line recordings or the browser voice instead.
          if (!whole || finished) return;
          dropWhole();
          play(index);
        });
      }
      if (!clock) clock = requestAnimationFrame(tick);
    }

    function dropWhole() {
      if (!whole) return;
      whole.audio.pause();
      whole = null;
      if (clock) { cancelAnimationFrame(clock); clock = 0; }
    }

    // The audio's own time decides which line is on screen. The screen moves a quarter
    // of a second early, so the highlight is in place as the words begin.
    function tick() {
      clock = 0;
      if (!whole || finished) return;
      var t = whole.audio.currentTime;
      var cue = cueOf(index);
      if (cue && !paused) {
        setProgress((t - cue.start) / Math.max(0.1, cue.end - cue.start), 0);
        var nextCue = cueOf(index + 1);
        if (!nextCue) {
          if (t >= cue.end || whole.audio.ended) { stop(true); return; }
        } else if (t >= cue.end && nextCue.start - cue.end > 1.5) {
          play(index + 1);           // a line this viewer does not hear: jump past it
        } else if (t >= nextCue.start - 0.25) {
          play(index + 1, true);     // the voice has reached the next line
        }
      }
      clock = requestAnimationFrame(tick);
    }

    function play(to, follow) {
      var mine = ++token;
      if (whole) {
        clearTimers();
        var cue = cueOf(to);
        // Back, Next or a skipped line: move the recording to that line's start.
        if (!follow && cue) whole.audio.currentTime = cue.start;
      } else {
        silence();
      }
      index = to;
      var line = lines[index];
      count.textContent = (index + 1) + ' of ' + lines.length;
      caption.textContent = spoken(line.say);
      back.disabled = index === 0;
      next.textContent = index === lines.length - 1 ? 'Finish' : '→';
      next.setAttribute('aria-label', index === lines.length - 1 ? 'Finish' : 'Next');
      setProgress(0, 0);
      activeTarget = null;
      place();
      if (line.hash && location.hash !== line.hash) location.hash = line.hash;
      // On a phone the menu lives behind the menu button: open it for the line about it.
      setMenu(!!line.menu && window.innerWidth <= 900);
      // With one recording the voice never waits for the screen: keep it playing and let
      // the highlight land as soon as the page has drawn it.
      if (whole) startWhole();

      // Wait for the page and the thing this line talks about, then speak. A target that
      // never appears (a member's hidden button, an empty list) does not stall the tour.
      var waited = 0;
      (function wait() {
        if (mine !== token) return;
        var node = line.target ? find(line.target) : null;
        if (node || !line.target || waited >= 3000) {
          activeTarget = node;
          reveal(node);
          place();
          if (whole) return;         // the recording is already speaking this line
          // One frame for the scroll and the spotlight to settle before the voice starts.
          later(function () { if (mine === token && !paused) speak(line, mine); }, 250);
          return;
        }
        waited += 100;
        later(wait, 100);
      })();
    }

    function speak(line, mine) {
      var done = false;
      function finishLine() {
        if (done || mine !== token) return;
        done = true;
        setProgress(1, 0);
        later(function () {
          if (mine === token && !paused) go(index + 1);
        }, line.pause == null ? 450 : line.pause);
      }
      var budget = readingTime(line.say);

      if (!muted && recorded && line.id) {
        audio = new Audio(AUDIO_DIR + line.id + '.mp3');
        audio.onloadedmetadata = function () {
          if (mine === token && isFinite(audio.duration)) {
            setProgress(1, Math.round(audio.duration * 1000));
          }
        };
        audio.onended = finishLine;
        // A missing or blocked file falls back to the browser voice for this line.
        audio.onerror = function () { audio = null; speakSynth(); };
        audio.play().catch(function () { if (audio) { audio = null; speakSynth(); } });
        later(finishLine, budget * 3 + 5000);   // a stalled file must not stop the tour
        return;
      }
      speakSynth();

      function speakSynth() {
        var synth = window.speechSynthesis;
        if (muted || !synth || typeof SpeechSynthesisUtterance === 'undefined') {
          setProgress(1, budget);
          later(finishLine, budget);
          return;
        }
        var text = spoken(line.say);
        var utterance = new SpeechSynthesisUtterance(text);
        if (voice) utterance.voice = voice;
        utterance.lang = (voice && voice.lang) || 'en-US';
        utterance.rate = 1;
        // The progress bar follows the words actually being spoken.
        utterance.onboundary = function (event) {
          if (mine === token && typeof event.charIndex === 'number') {
            setProgress(event.charIndex / Math.max(1, text.length), 200);
          }
        };
        utterance.onend = finishLine;
        utterance.onerror = function (event) {
          // "interrupted" and "canceled" are our own skips; anything else falls back to
          // reading time so the tour keeps going.
          if (event && (event.error === 'interrupted' || event.error === 'canceled')) return;
          later(finishLine, budget);
        };
        synth.speak(utterance);
        // Some browsers never fire onend; never wait much longer than the words take.
        later(finishLine, budget * 2 + 3000);
      }
    }

    var menuOpened = false;
    function setMenu(open) {
      if (open && !document.body.classList.contains('nav-open')) {
        document.body.classList.add('nav-open');
        menuOpened = true;
      } else if (!open && menuOpened) {
        document.body.classList.remove('nav-open');
        menuOpened = false;
      }
    }

    function togglePause() {
      if (finished) return;
      if (whole) {
        // One recording pauses and carries on from the same word.
        paused = !paused;
        playBtn.textContent = paused ? 'Play' : 'Pause';
        if (paused) whole.audio.pause();
        else startWhole();
        return;
      }
      if (paused) {
        paused = false;
        playBtn.textContent = 'Pause';
        play(index);                 // replay the line from its start
      } else {
        paused = true;
        token += 1;
        silence();
        playBtn.textContent = 'Play';
      }
    }

    function toggleMute() {
      muted = !muted;
      writeMuted(muted);
      syncSound();
      // Sound off with one recording keeps it running silently, so the screen keeps time.
      if (whole) { whole.audio.muted = muted; return; }
      if (!paused) play(index);
    }

    // Leaving by the browser's Back button or a typed address ends the tour; the card
    // used to stay on top of whatever page came next. The tour's own moves are expected.
    // A tour of one page names no address, so it belongs to the page it was opened on.
    var startedOn = location.hash.split('/').slice(0, 3).join('/');
    function onHash() {
      var expected = startedOn;
      for (var i = 0; i <= index && i < lines.length; i += 1) {
        if (lines[i].hash) expected = lines[i].hash;
      }
      if (expected && location.hash.indexOf(expected) !== 0) stop();
    }
    window.addEventListener('hashchange', onHash);

    function stop(completed) {
      if (finished) return;
      window.removeEventListener('hashchange', onHash);
      finished = true;
      token += 1;
      silence();
      dropWhole();
      clearInterval(watcher);
      setMenu(false);
      window.removeEventListener('resize', place);
      window.removeEventListener('scroll', place, true);
      document.removeEventListener('keydown', onKey);
      if (veil.parentNode) veil.parentNode.removeChild(veil);
      if (bar.parentNode) bar.parentNode.removeChild(bar);
      document.body.classList.remove('wt-active');
      running = null;
      if (options.onDone) options.onDone(!!completed);
    }
    running = stop;
    // Where the tour is, for tests and for checking a recording's timings by eye.
    position = function () {
      return { line: lines[index] && lines[index].id, mode: whole ? 'recording' :
               (recorded ? 'clips' : (muted ? 'captions' : 'browser')),
               time: whole ? Math.round(whole.audio.currentTime * 100) / 100 : null };
    };

    // Quiet checks for a whole-tour recording, then per-line recordings, then the browser
    // voice list; whichever is found, the tour starts within about a second.
    var wholeProbe = fetch(AUDIO_DIR + 'tour.json', { cache: 'no-store' })
      .then(function (r) { return r.ok ? r.json() : null; })
      .then(function (spec) {
        var cues = spec && spec.cues;
        if (!cues || !spec.file) return;
        // Every line in the script needs its time, or the recording is out of date.
        var complete = SCRIPT.every(function (line) {
          var cue = cues[line.id];
          return cue && typeof cue.start === 'number' && cue.end > cue.start;
        });
        if (!complete) return;
        var media = new Audio(AUDIO_DIR + String(spec.file).replace(/[^A-Za-z0-9._-]/g, ''));
        media.preload = 'auto';
        whole = { audio: media, cues: cues };
      })
      .catch(function () { whole = null; });
    var probe = fetch(AUDIO_DIR + lines[0].id + '.mp3', { method: 'HEAD', cache: 'no-store' })
      .then(function (r) {
        var type = r.headers.get('Content-Type') || '';
        recorded = r.ok && /audio/i.test(type);
      }, function () { recorded = false; });
    Promise.all([wholeProbe, probe, voicesReady()]).then(function () {
      if (finished) return;
      voice = pickVoice();
      play(0);
    });
    try { bar.focus(); } catch (e) { /* not focusable */ }
  }

  window.AscendWalkthrough = {
    start: start,
    running: function () { return !!running; },
    position: function () { return running ? position() : null; },
    stop: function () { if (running) running(); },
    // The script as plain data, for tests and for recording a voice-over.
    script: function () {
      return SCRIPT.map(function (line) {
        return { id: line.id, hash: line.hash || '', target: line.target || null,
                 say: spoken(line.say), voice: line.say,
                 audio: AUDIO_DIR + line.id + '.mp3', admin: !!line.admin };
      });
    }
  };
})();
