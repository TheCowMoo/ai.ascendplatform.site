/* The narrated walkthrough's script, without a browser.
 *
 * Run: node tests/walkthrough.mjs
 *
 * The script is data that points at pages and elements by name. A renamed route or a
 * removed data-tour anchor would leave the narrator talking about something that is no
 * longer on screen, so this loads the real script and checks each line against the
 * client menu and the console source.
 */

import assert from 'node:assert/strict';
import fs from 'node:fs';

const read = (path) => fs.readFileSync(new URL(path, import.meta.url), 'utf8');
const player = read('../admin/walkthrough.js');
const admin = read('../admin/admin.js');
const html = read('../admin/index.html');

const fakeWindow = {};
new Function('window', 'document', 'localStorage', player)(fakeWindow, {}, {});
const api = fakeWindow.AscendWalkthrough;
assert.ok(api && typeof api.start === 'function', 'the player registers itself');
const lines = api.script();
assert.ok(lines.length >= 10, 'the script walks the whole workspace');

// Every page it opens is a client page that belongs to one of the five places.
const areStart = admin.indexOf('  var AREAS = {');
const areEnd = admin.indexOf('  // Flattened leaves from one nav', areStart);
const AREAS = new Function(admin.slice(areStart, areEnd) + '\nreturn AREAS;')();
const covered = new Set(AREAS.app.clientNav.flatMap((place) => place.covers));
assert.ok(lines[0].hash, 'the first line opens a page');
lines.filter((line) => line.hash).forEach((line) => {
  const route = line.hash.replace('#/app/', '').split('/')[0];
  assert.ok(covered.has(route), line.hash + ' is a client page');
});

// Every place is visited, in menu order.
const order = AREAS.app.clientNav.map((place) => place.id);
const visited = [];
lines.filter((line) => line.hash).forEach((line) => {
  const route = line.hash.replace('#/app/', '').split('/')[0];
  const place = AREAS.app.clientNav.find((p) => p.covers.includes(route)).id;
  if (visited[visited.length - 1] !== place) visited.push(place);
});
order.forEach((id) => assert.ok(visited.includes(id), 'the tour visits ' + id));

// Every data-tour anchor it highlights exists in the console.
lines.forEach((line) => {
  assert.ok(line.say && line.say.length > 10, 'every line says something');
  [].concat(line.target || []).forEach((selector) => {
    const anchor = /data-tour="([a-z-]+)"/.exec(selector);
    if (anchor) {
      assert.ok(admin.includes("'data-tour', '" + anchor[1] + "'"),
        'admin.js sets data-tour="' + anchor[1] + '"');
    }
  });
});

// The voice-over sheet the recordings are made from matches the script word for word,
// in order, with one file name per line.
const sheet = read('../docs/walkthrough-voiceover.md');
const ids = lines.map((line) => line.id);
assert.equal(new Set(ids).size, ids.length, 'every line has its own recording name');
ids.forEach((id, i) => {
  assert.match(id, /^\d\d-[a-z-]+$/, id + ' is a file-safe name');
  assert.equal(Number(id.slice(0, 2)), i + 1, id + ' is numbered in order');
});
let cursor = 0;
lines.forEach((line) => {
  const heading = sheet.indexOf('### ' + line.id + '.mp3', cursor);
  assert.ok(heading >= 0, 'the voice-over sheet has ' + line.id + '.mp3, in order');
  const next = sheet.indexOf('### ', heading + 4);
  const block = sheet.slice(heading, next < 0 ? undefined : next);
  assert.ok(block.includes('> ' + line.voice), line.id + ' reads the same in the sheet and the app');
  cursor = heading + 1;
});
assert.equal((sheet.match(/^### /gm) || []).length, lines.length, 'no extra lines in the sheet');

// The paste-ready text for the voice generator: the spoken words only, one paragraph per
// line, in order, nothing a voice would read out by mistake (headings, file names, quotes).
const plain = read('../docs/walkthrough-voiceover.txt');
assert.deepEqual(plain.trim().split(/\r?\n\s*\r?\n/), lines.map((line) => line.voice),
  'docs/walkthrough-voiceover.txt is exactly the script, one paragraph per line');

// A short tour at a relaxed speaking pace (150 words a minute).
const words = lines.reduce((n, line) => n + line.say.split(/\s+/).length, 0);
const minutes = words / 150;
assert.ok(minutes > 0.8 && minutes < 3, 'a tour of three minutes at most, got ' +
  minutes.toFixed(1));

// Loaded before admin.js, started from Home and the help panel, voiced by the browser
// unless a recording is given, and never left running with the voice still talking.
const tag = '<script src="/admin/walkthrough.js"></script>';
assert.ok(html.includes(tag), 'index.html loads the player');
assert.ok(html.indexOf(tag) < html.indexOf('<script src="/admin/admin.js"></script>'),
  'the player loads before admin.js');
assert.ok(admin.includes('function startWalkthrough()'), 'admin.js starts it');
assert.ok(admin.includes("Watch the tour"), 'clients are offered it');
// A client's first login offers it once (a press is what lets the browser play sound),
// and starting it or choosing Not now is remembered for the account.
assert.ok(admin.includes('setupGate(offerClientTour);'), 'first login offers the tour');
assert.ok(/function offerClientTour\(\)[\s\S]{0,400}studioTourCurrent\(\)/.test(admin),
  'the offer is skipped once the account has seen it');
assert.ok(/function offerClientTour\(\)[\s\S]{0,900}markStudioTour\(\)/.test(admin),
  'starting or declining is remembered');
// ElevenLabs audio tags shape the recording; they never reach the caption or the browser voice.
lines.forEach((line) => assert.ok(!/[[\]]/.test(line.say), line.id + ' caption has no audio tags'));
assert.ok(lines.some((line) => /\[[a-z ]+\]/.test(line.voice)), 'the recording script carries audio tags');
assert.ok(player.includes('utterance.onend = finishLine'), 'the voice sets the pace');
assert.ok(player.includes('audio.onended = finishLine'), 'a recording can set the pace');
assert.ok(player.includes("AUDIO_DIR + line.id + '.mp3'"), 'recordings are found by line id');
assert.ok(player.includes('window.speechSynthesis.cancel()'), 'closing stops the voice');

// One recording of the whole tour: tour.json gives every line its start and end inside the
// file, in order, without overlaps. A script line with no time (a line added after the
// recording) makes the player ignore the recording, so a stale file fails here first.
const tourJson = new URL('../admin/walkthrough/tour.json', import.meta.url);
let recording = 'no whole-tour recording';
if (fs.existsSync(tourJson)) {
  const spec = JSON.parse(fs.readFileSync(tourJson, 'utf8'));
  assert.match(spec.file, /^[A-Za-z0-9._-]+\.mp3$/, 'tour.json names a plain mp3 file');
  assert.ok(fs.existsSync(new URL('../admin/walkthrough/' + spec.file, import.meta.url)),
    spec.file + ' is in admin/walkthrough/');
  let last = -1;
  lines.forEach((line) => {
    const cue = spec.cues[line.id];
    assert.ok(cue, line.id + ' has a time in tour.json');
    assert.ok(cue.start >= last && cue.end > cue.start, line.id + ' is in order and not empty');
    last = cue.end;
  });
  assert.equal(Object.keys(spec.cues).length, lines.length, 'tour.json has no stale lines');
  assert.ok(player.includes("fetch(AUDIO_DIR + 'tour.json'"), 'the player looks for it');
  recording = spec.file + ', ' + last.toFixed(0) + ' s, every line timed';
}

console.log('WALKTHROUGH OK - ' + lines.length + ' lines, ' + words + ' words (~' +
  minutes.toFixed(1) + ' min), every page and anchor exists; ' + recording);
