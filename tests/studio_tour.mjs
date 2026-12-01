/* The four-stop Studio walkthrough is the onboarding contract.
 *
 * Run: node tests/studio_tour.mjs
 *
 * Static harness: the real behavior is in admin.js and the API completion flag is covered
 * by smoke_onboarding.py. This keeps the four anchors, the completion card, the replay
 * path and the phone behaviour from disappearing in a UI edit.
 */

import assert from 'node:assert/strict';
import fs from 'node:fs';

const source = fs.readFileSync(new URL('../admin/admin.js', import.meta.url), 'utf8')
  .split('\r\n').join('\n');
const app = fs.readFileSync(new URL('../app.py', import.meta.url), 'utf8');
const css = fs.readFileSync(new URL('../admin/admin.css', import.meta.url), 'utf8');

for (const title of [
  'Ask in plain words',
  'See what you’re working on',
  'Watch the work happen',
  'Check the result'
]) {
  assert.ok(source.includes("title: '" + title + "'"), `walkthrough step: ${title}`);
}

for (const target of [
  'studio-composer', 'studio-working-on', 'studio-live', 'studio-preview',
  'studio-chats', 'studio-create', 'studio-canvas', 'studio-mobile-tabs'
]) {
  assert.ok(source.includes(`data-tour', '${target}'`),
            `stable Studio hook: ${target}`);
}
// The phone tabs carry their own hooks so a step can switch to Live or Preview.
assert.ok(source.includes("'studio-mobile-' + label.toLowerCase()"), 'phone tab hooks');
for (const target of [
  'studio-composer', 'studio-working-on', 'studio-live', 'studio-preview',
  'studio-canvas', 'studio-mobile-tabs', 'studio-mobile-chat', 'studio-mobile-live',
  'studio-mobile-preview'
]) {
  assert.ok(source.includes(`[data-tour="${target}"]`),
            `walkthrough target: ${target}`);
}

// The phone switch lives outside the canvas; inside it, it vanished with the canvas.
assert.ok(source.includes('layout.insertBefore(mobileTabs, chat)'), 'phone tabs above the chat');
assert.ok(!source.includes('canvas.appendChild(mobileTabs)'), 'phone tabs not inside the canvas');
assert.ok(/\.studio-mobile-tabs \{[^}]*grid-area: tabs/.test(css), 'phone tabs have a grid row');

assert.ok(source.includes('function studioTourSteps'), 'Studio steps are data');
assert.ok(source.includes('function runTour'), 'there is a shared anchored tour runner');
assert.ok(source.includes('function startStudioTour'), 'the Studio walkthrough starts');
assert.ok(source.includes('function studioTourCurrent'), 'completion is version checked');
assert.ok(source.includes('function markStudioTour'), 'completion is recorded');
assert.ok(source.includes('function showStudioTourComplete'), 'there is a completion card');
assert.ok(source.includes("'How Studio works'"), 'the Studio has a replay button');
assert.ok(source.includes("'Show me around'"), 'the completion card offers the wider tour');
assert.ok(source.includes('skipStudio: true'), 'the wider tour skips the Studio repeat');
assert.ok(source.includes('function tourFind'), 'targets resolve to the first visible match');
assert.ok(source.includes('function tourStepAllowed'), 'steps a person cannot open are dropped');
assert.ok(source.includes("'tour-spot'"), 'targets are highlighted by a spotlight');
assert.ok(source.includes("behavior: 'auto'"), 'the target is scrolled before the card is placed');
assert.ok(source.includes("'tour-card tour-card-sheet '"), 'phones get an edge sheet');
assert.ok(source.includes("'Back'"), 'the walkthrough can go back');
assert.ok(source.includes('/api/auth/studio-tour'), 'completion is server-backed');
assert.ok(app.includes('STUDIO_TOUR_VERSION'), 'server owns the tour version');
assert.ok(css.includes('.tour-spot'), 'the spotlight style exists');
assert.ok(css.includes('.tour-card-anchored'), 'the anchored card style exists');
assert.ok(css.includes('.tour-card-sheet'), 'the phone sheet style exists');

// Every step runner path: a person who cannot open a page is not sent there.
const steps = source.slice(source.indexOf('function tourSteps()'),
                           source.indexOf('function tourStepAllowed'));
assert.ok(steps.includes("place('#/app/profile')"), 'Settings is a client stop, pointed at in the sidebar');
assert.ok(source.includes('tour = (tour || []).filter(tourStepAllowed)'), 'runTour filters steps');

console.log('STUDIO TOUR OK - four anchors, phone tabs, spotlight, access filter, completion');
