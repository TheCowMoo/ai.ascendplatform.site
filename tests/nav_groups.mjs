/* The grouped sidebar, without a browser.
 *
 * Run: node tests/nav_groups.mjs
 *
 * The nav is data. A group that drops a child, a duplicated hash or a one-child heading
 * is invisible until someone cannot reach a page, so this evaluates the real AREAS
 * literal and the real flattenNav/groupFor from admin.js and checks the shape.
 */

import assert from 'node:assert/strict';
import fs from 'node:fs';

const source = fs.readFileSync(new URL('../admin/admin.js', import.meta.url), 'utf8');
const areStart = source.indexOf('  var AREAS = {');
const areEnd = source.indexOf('  // Flattened leaves from one nav', areStart);
assert.ok(areStart > 0 && areEnd > areStart, 'AREAS is in admin.js');
const fnStart = source.indexOf('  function flattenNav(nav) {');
const fnEnd = source.indexOf('  // Which groups are open is per user', fnStart);
assert.ok(fnStart > 0 && fnEnd > fnStart, 'the nav helpers are in admin.js');

const code = source.slice(areStart, areEnd) + String.fromCharCode(10) +
  source.slice(fnStart, fnEnd) +
  String.fromCharCode(10) +
  'return { AREAS: AREAS, flattenNav: flattenNav, groupFor: groupFor };';
const helpers = new Function(code)();
const AREAS = helpers.AREAS;
const flattenNav = helpers.flattenNav;
const groupFor = helpers.groupFor;

const app = AREAS.app.nav;
assert.equal(app.length, 7, 'seven rows in the workspace');
assert.equal(app[0].id, 'studio', 'the Studio is first');
assert.equal(app[0].children, undefined, 'the Studio stays a leaf');
assert.equal(new Set(app.map((item) => item.id)).size, 7, 'row ids are unique');

app.filter((item) => item.children).forEach((group) => {
  assert.ok(group.icon, group.id + ' needs an icon');
  assert.ok(group.children.length > 1, group.id + ' is not a one-child group');
  group.children.forEach((child) => {
    assert.ok(child.hash && child.hash.indexOf('#/app/') === 0, child.id + ' has an app hash');
  });
});

const leaves = flattenNav(app);
assert.equal(leaves.length, 25, 'every destination is in the nav (Domains lives in Website)');
assert.equal(new Set(leaves.map((leaf) => leaf.id)).size, 25, 'leaf ids are unique');
assert.equal(new Set(leaves.map((leaf) => leaf.hash)).size, 25, 'no duplicate hashes');

// Website and Domains merged: one Website row; a domain's setup screen opens from it.
const website = app.find((item) => item.id === 'sites');
assert.ok(website && !website.children, 'Website is a single destination');
assert.equal(website.hash, '#/app/sites');
assert.equal(website.label, 'Website');
assert.ok(!leaves.some((leaf) => leaf.id === 'domains'), 'Domains is no longer its own tab');
assert.ok(source.includes("parts[1] === 'domains' && !parts[2]"),
          "a client's old Domains link is redirected to Website");
assert.ok(source.includes("location.hash = '#/app/domains/' + site.id"),
          'Website still opens the setup screen for a domain');

const content = app.find((item) => item.id === 'content');
assert.deepEqual(content.children.map((child) => child.id),
  ['blogs', 'funnels', 'emails', 'social', 'library', 'media'],
  'Content holds every page-like tab');
assert.equal(groupFor(app, 'emails'), content, 'a child finds its group');
assert.equal(groupFor(app, 'studio'), null, 'a leaf belongs to no group');
assert.equal(groupFor(app, 'nope'), null, 'an unknown tab belongs to no group');
assert.ok(app.find((item) => item.id === 'automations').clientHidden,
          'Automations stays out of the default client nav');

const customers = app.find((item) => item.id === 'customers');
assert.deepEqual(customers.children.map((child) => child.id),
  ['contacts', 'forms', 'conversations', 'messages', 'reviews', 'bots']);

const account = app.find((item) => item.id === 'account');
assert.deepEqual(account.children.map((child) => child.id), ['profile', 'team', 'settings']);
assert.equal(account.children.filter((child) => child.adminOnly).length, 2,
             'Team and Settings stay admin-only');

assert.equal(AREAS.platform.nav.length, 10, 'the console stays flat');
assert.equal(flattenNav(AREAS.platform.nav).length, 10);
assert.equal(AREAS.platform.nav.filter((item) => item.id === 'people').length, 1,
             'the agency-wide People directory is one click away');
assert.equal(AREAS.platform.nav.filter((item) => item.id === 'bugs').length, 1,
             'the agency bug tracker is one click away');
assert.equal(AREAS.platform.nav.filter((item) => item.id === 'domains').length, 1,
             'the owner-wide Domains page is one click away');

// Clients now get the same grouped nav as the operator: six short rows, the active
// group open, no "More" layer hiding every section. The old renderer is kept but unused.
assert.ok(source.includes('var simpleClient = false;'), 'clients get the grouped nav');
assert.ok(source.includes("if (area === 'app' && tab === 'domains') tab = 'sites';"),
          'the domain setup screen highlights Website');
assert.ok(source.includes("aria-expanded"), 'groups are accessible disclosures');
assert.ok(source.includes('visibleChildren(item)'), 'client links use the existing role filter');
assert.ok(source.includes('function sidebar(parts)'), 'the sidebar shell still exists');

// A client gets five places instead of the grouped menu. Each place lists the routes it
// covers, and every route a client can open must belong to exactly one place, or a page
// would light up nothing in the sidebar and have no tabs to find it from.
const places = AREAS.app.clientNav;
assert.ok(Array.isArray(places), 'clients have their own menu');
assert.deepEqual(places.map((p) => p.label),
  ['Home', 'Create', 'My website', 'My customers', 'Settings'], 'five plain places');
const clientRoutes = leaves.filter((leaf) => !leaf.ownerOnly && !leaf.clientHidden)
  .map((leaf) => leaf.id);
clientRoutes.forEach((id) => {
  const owners = places.filter((p) => p.covers.indexOf(id) !== -1);
  assert.equal(owners.length, 1, id + ' belongs to exactly one client place');
});
places.forEach((place) => {
  assert.ok(place.hash.indexOf('#/app/') === 0, place.id + ' has an app hash');
  assert.ok(place.tabs.length >= 2, place.id + ' has tabs for what lives inside it');
  place.tabs.forEach((tab) => {
    tab.covers.forEach((id) => assert.ok(place.covers.indexOf(id) !== -1,
      tab.label + ' only covers routes of its place'));
  });
});
const adminTabs = places.flatMap((p) => p.tabs).filter((t) => t.adminOnly).map((t) => t.label);
assert.deepEqual(adminTabs, ['Forms', 'Team', 'Email and more'],
  'admin-only pages stay admin-only as tabs');
const websitePlace = places.find((p) => p.id === 'website');
assert.deepEqual(websitePlace.tabs.map((t) => t.label),
  ['Pages and address', 'Google listing', 'Chatbot'],
  'the Google listing lives with the website');
assert.deepEqual(places.find((p) => p.id === 'home').tabs.map((t) => t.label),
  ['Overview', 'Website visitors', 'Google search', 'Ads'],
  'search and ad numbers live on Home');
assert.deepEqual(places.find((p) => p.id === 'customers').tabs.map((t) => t.label),
  ['People', 'Forms', 'Chatbot conversations', 'Messages', 'Reviews'],
  'customer messages and reviews live with the customers');
['messages', 'reviews', 'ads'].forEach((id) => {
  const name = 'view' + id[0].toUpperCase() + id.slice(1);
  assert.ok(source.includes("else if (tab === '" + id + "') view = " + name + '('),
    'the ' + id + ' route renders its view');
});
assert.ok(source.includes("else if (tab === 'seo') view = viewSeo("),
  'the Google search route renders its view');
assert.deepEqual(places.find((p) => p.id === 'create').tabs.map((t) => t.label),
  ['Create', 'My content', 'Social posts', 'Images'], 'social posts live in Create');
assert.ok(source.includes("else if (tab === 'social') view = viewSocial("),
  'the Social posts route renders its view');
assert.ok(source.includes("else if (tab === 'google') view = viewGoogle("),
  'the Google listing route renders its view');
assert.ok(source.includes('function clientSectionTabs(tab, rest)'), 'places render their tabs');
assert.ok(source.includes("area === 'app' && !isOwner(state.user)"), 'clients get the five places');

console.log('NAV GROUPS OK - seven data rows, twenty-five destinations, five client places');
