// Polls /state once a second and keeps the scene, the score and the feed in step with it.

import * as art from './art.js';

const $ = (id) => document.getElementById(id);
const SVG_NS = 'http://www.w3.org/2000/svg';
const scene = $('scene');
const calm = matchMedia('(prefers-reduced-motion: reduce)').matches;
const FEED_COLORS = { customer: '#e07a5f', chef: '#81b29a', timer: '#f2cc8f', town: '#a996d0' };

// The parts of the room that never change.
$('bg-wall').innerHTML = art.wall();
$('bg-kitchen').innerHTML = art.kitchen();
$('glows').innerHTML = art.glows();
$('bg-front').innerHTML = art.front();

// The page lives at /r/<room>, and everything it asks for is under that path.
const base = location.pathname.replace(/\/+$/, '');
const room = decodeURIComponent(base.split('/').pop());
const endpoint = `${location.origin}${base}/mcp`;
$('room').textContent = room;
$('url').textContent = endpoint;
$('standin').textContent = `uv run ${location.origin}/cook.py ${endpoint}`;
$('fa-connect').textContent = `/mcp connect ${endpoint} --name kitchen`;
$('oc-config').textContent = JSON.stringify({ mcp: { kitchen: { type: 'remote', url: endpoint } } });
document.title = `${room} | MCP Events Test Kitchen`;

// Redraw the moving lines with a new wobble a few times a second, the way hand-drawn frames boil.
if (!calm) {
  const noise = $('boil-noise');
  let seed = 1;
  const boil = setInterval(() => {
    if (document.hidden) return;
    seed = (seed % 4) + 1;
    noise.setAttribute('seed', seed);
  }, 300);

  // If the page cannot keep up while it is being watched, hold the lines still.
  let frames = 0;
  let slow = 0;
  const count = () => { frames += 1; requestAnimationFrame(count); };
  requestAnimationFrame(count);
  const guard = setInterval(() => {
    if (document.hasFocus() && !document.hidden) slow = frames < 30 ? slow + 1 : 0;
    frames = 0;
    if (slow >= 3) {
      clearInterval(boil);
      clearInterval(guard);
    }
  }, 2000);
}

// A layer is only replaced when its markup changes, so its animations are not restarted.
const cache = {};
function setLayer(id, html) {
  if (cache[id] !== html) {
    cache[id] = html;
    $(id).innerHTML = html;
  }
}

function svgNode(html, className) {
  const node = document.createElementNS(SVG_NS, 'g');
  if (className) node.setAttribute('class', className);
  node.innerHTML = html;
  return node;
}

// Show a one-shot drawing for a while, then take it away.
function show(layer, html, ms, className) {
  const node = svgNode(html, className);
  $(layer).appendChild(node);
  setTimeout(() => node.remove(), ms);
  return node;
}

function flash(target, className, ms) {
  const node = typeof target === 'string' ? $(target) : target;
  if (!node) return;
  node.classList.remove(className);
  // Reading the box makes the browser notice the class went away, so the animation restarts.
  node.getBoundingClientRect();
  node.classList.add(className);
  setTimeout(() => node.classList.remove(className), ms);
}

const pow = (x, y, text, options) => show('fx', art.pow(x, y, text, options), 1500);

// ---------------------------------------------------------------------------
// Customers come and go one at a time, so each keeps its own node.
// ---------------------------------------------------------------------------

const customers = new Map();
const goodbyes = new Map();

function syncCustomers(list) {
  const here = new Set();
  for (const c of list) {
    here.add(c.id);
    let node = customers.get(c.id);
    if (!node) {
      node = svgNode('', 'cust enter');
      $('customers').appendChild(node);
      customers.set(c.id, node);
    }
    const key = [c.accessory, c.color, c.mood, c.seat].join('|');
    if (node.dataset.key !== key) {
      node.dataset.key = key;
      node.dataset.seat = c.seat;
      node.innerHTML = art.customer(c);
    }
  }
  for (const [id, node] of customers) {
    if (here.has(id)) continue;
    customers.delete(id);
    const mood = goodbyes.get(id);
    goodbyes.delete(id);
    node.setAttribute('class', `cust ${mood ? `exit-${mood}` : 'exit'}`);
    setTimeout(() => node.remove(), 1200);
  }
}

function seatOf(customerId) {
  const node = customers.get(customerId);
  return node ? art.SEAT_X[Number(node.dataset.seat)] : null;
}

// ---------------------------------------------------------------------------
// One-shot effects from the server
// ---------------------------------------------------------------------------

const STATION_WORDS = { board: 'chop chop', 'burner-1': 'sizzle', 'burner-2': 'sizzle', oven: 'whirr' };

function play(effect) {
  const station = art.STATIONS[effect.station];
  const seat = effect.customer_id ? seatOf(effect.customer_id) : null;
  switch (effect.kind) {
    case 'event': {
      if (!effect.streams) break;
      // A pushed event: a slip flies from where it happened to the cook, who wakes.
      const from = station ? [station.x, station.top + 50]
        : effect.seat != null ? [art.SEAT_X[effect.seat], art.SEAT_Y] : [art.WINDOW.x, 180];
      const node = show('fx', art.slip(effect.name), 900, 'slip');
      node.style.setProperty('--x0', `${from[0]}px`);
      node.style.setProperty('--y0', `${from[1]}px`);
      node.style.setProperty('--x1', `${art.COOK.x}px`);
      node.style.setProperty('--y1', `${art.COOK.y}px`);
      setTimeout(() => pow(art.COOK.x + 52, art.COOK.y - 18, '!', { size: 44, color: '#d0694e', tilt: 10 }), 800);
      document.querySelectorAll(`.sub[data-name="${effect.name}"]`).forEach((sub) => flash(sub, 'fresh', 600));
      break;
    }
    case 'goose':
      show('fx', art.goose(effect.dish), 6400, 'goose-walk');
      setTimeout(() => pow(700, 236, 'HONK!', { size: 34, tilt: 8 }), 900);
      setTimeout(() => pow(330, 250, 'honk!', { size: 28, tilt: -10 }), 3400);
      break;
    case 'bus':
      show('winfx', art.bus(), 5600, 'bus-ride');
      pow(art.WINDOW.x, art.WINDOW.y, 'beep beep!', { size: 24, tilt: -5 });
      break;
    case 'rain':
      pow(art.WINDOW.x, art.WINDOW.y, 'pitter patter', { size: 24, tilt: -5, color: '#5b6b9a' });
      break;
    case 'flicker':
      flash(scene, 'flicker', 1300);
      pow(art.MIDDLE.x, art.MIDDLE.y, 'bzzt!', { size: 30, tilt: 5 });
      break;
    case 'ding':
      if (station) pow(station.x + 36, station.top - 8, 'ding!', { color: '#3f7a5d', tilt: 8 });
      flash('bell', 'ring', 700);
      break;
    case 'burnt':
      if (station) pow(station.x, station.top - 10, 'oh no!', { color: '#b3472f', tilt: -8 });
      break;
    case 'cook':
      if (station) pow(station.x - 30, station.top + 30, STATION_WORDS[effect.station], { size: 22, tilt: -10 });
      flash('chef', 'hop', 450);
      break;
    case 'toss':
      if (station) {
        pow(station.x, station.top + 30, 'whoosh', { size: 24, tilt: 6 });
        // The plate sails over to the washing-up pile.
        const flying = show('fx', art.plate(effect.burnt), 700, 'fly');
        flying.style.setProperty('--x0', `${station.x}px`);
        flying.style.setProperty('--y0', `${station.top + 60}px`);
        flying.style.setProperty('--x1', `${art.PILE.x}px`);
        flying.style.setProperty('--y1', `${art.PILE.y - 30}px`);
        setTimeout(() => pow(art.PILE.x + 44, art.PILE.y - 44, 'clink!', { size: 24, tilt: 8 }), 650);
      }
      flash('chef', 'hop', 450);
      break;
    case 'flies':
      pow(art.PILE.x + 78, art.PILE.y - 74, 'bzzz', { size: 32, tilt: -8 });
      break;
    case 'say':
      flash('chef', 'hop', 450);
      break;
    case 'served':
      goodbyes.set(effect.customer_id, 'happy');
      flash('chef', 'hop', 450);
      if (seat != null) {
        pow(seat - 6, 418, 'yum!', { size: 32, color: '#3f7a5d', tilt: -8 });
        const coin = show('fx', art.pow(seat + 40, art.SEAT_Y, `+${effect.tip}`, { size: 28, color: '#b7791f', tilt: 0 }), 1300, 'coin');
        coin.style.setProperty('--dx', `${art.JAR.x - seat - 40}px`);
        coin.style.setProperty('--dy', `${art.JAR.y - art.SEAT_Y}px`);
        setTimeout(() => flash(document.querySelector('#tipjar .jar'), 'shake', 600), 1100);
      }
      break;
    case 'left_sad':
      goodbyes.set(effect.customer_id, 'sad');
      if (seat != null) {
        show('fx', art.grump(seat + 4, 398), 1500);
        pow(seat - 44, 430, 'hmph.', { size: 26, color: '#b3472f', tilt: -10 });
      }
      break;
    case 'grumble':
      if (seat != null) show('fx', art.grump(seat + 4, 398), 1500);
      break;
    case 'knock':
      flash(document.querySelector('#closed-sign .sway'), 'knock', 900);
      pow(120, 300, 'knock knock', { size: 28, tilt: -7 });
      break;
    case 'open':
      pow(art.MIDDLE.x, art.MIDDLE.y, 'open!', { size: 40, color: '#3f7a5d', tilt: -4 });
      break;
    case 'new_day':
      pow(art.MIDDLE.x, 300, 'a fresh day!', { size: 44, tilt: -4 });
      break;
    default:
      break;
  }
}

let boot = null;
let lastSeq = 0;

function playNew(state) {
  if (boot !== state.boot) {
    // First look, or a new game after a restart or a sweep: whatever already happened is old news.
    boot = state.boot;
    lastSeq = state.effects.length ? state.effects[state.effects.length - 1].seq : 0;
    return;
  }
  for (const effect of state.effects) {
    if (effect.seq <= lastSeq) continue;
    lastSeq = effect.seq;
    play(effect);
  }
}

// ---------------------------------------------------------------------------
// Drawing a state
// ---------------------------------------------------------------------------

let newestNote = null;
let cooksSeen = 0;
let notice = '';
let noticeUntil = 0;

function statusLine(state, crowd, standIn) {
  if (state.night === 'late') return '<b>Closed</b>Closing time. No events until someone reopens.';
  if (!state.open) return '<b>Closed</b>Waiting for a cook to connect.';
  const streams = state.chef_streams;
  if (!streams) return '<b>Open</b>A cook is here, polling or using tools.';
  const who = crowd > 1 ? `Too many cooks: ${crowd} are` : standIn ? 'A stand-in cook is' : 'A cook is';
  return `<b>Open</b>${who} connected by push (${streams} stream${streams === 1 ? '' : 's'}).`;
}

function span(seconds) {
  if (seconds >= 7200) return `${Math.round(seconds / 3600)} hours`;
  if (seconds >= 120) return `${Math.round(seconds / 60)} minutes`;
  return `${Math.round(seconds)} seconds`;
}

// One event type in the "On the wire" card: whether a stream is open, and the counts.
function subscription(sub) {
  const how = sub.streams ? `push stream open${sub.streams > 1 ? ` x${sub.streams}` : ''}` : 'no stream open';
  const counts = [`${sub.pushed} pushed`, sub.polled ? `${sub.polled} polled` : '', `cursor ${sub.cursor}`].filter(Boolean).join(', ');
  return `<div class="sub ${sub.streams ? 'on' : 'off'}" data-name="${sub.name}"><code>${sub.name}</code><span>${how}</span><span>${counts}</span></div>`;
}

function render(state) {
  scene.classList.toggle('closed', !state.open);
  playNew(state);

  for (const s of state.stations) setLayer(`st-${s.id}`, art.station(s));
  const crowd = Math.max(1, ...state.wire.map((sub) => sub.streams));
  setLayer('chef', state.open ? art.chef(crowd) : '');
  const anotherCookCame = state.open && cooksSeen > 0 && crowd > cooksSeen;
  if (anotherCookCame) pow(art.COOK.x, art.MIDDLE.y, 'too many cooks!', { size: 38, color: '#b3472f', tilt: -5 });
  cooksSeen = state.open ? crowd : 0;
  // The first cook frets about the helpers: a sweat drop when one is in, and open worry with
  // two of them, with a plate on the pile, or with flies about.
  const helped = state.open && crowd > 1;
  const stress = state.flies || crowd > 2 || (helped && state.pile >= 1) ? 2 : helped ? 1 : 0;
  $('chef').classList.toggle('stress1', stress === 1);
  $('chef').classList.toggle('stress2', stress === 2);
  setLayer('pile', art.pile(state.pile) + (state.flies ? art.flies(state.pile) : ''));
  $('chef').classList.toggle('talking', Boolean(state.chef_says));
  setLayer('tipjar', art.tipJar(state.stats.tips));
  syncCustomers(state.customers);
  setLayer('tags', state.stations.map(art.stationTag).join('') + state.customers.map(art.customerTag).join(''));
  // The bubble has its own layer. The tags change every second, which would restart its pop.
  setLayer('speech', art.speech(state.open ? state.chef_says : ''));
  setLayer('closed-sign', state.open ? '' : art.closedSign());

  const raining = Boolean(state.raining);
  if (raining !== scene.classList.contains('raining')) {
    scene.classList.toggle('raining', raining);
    document.querySelectorAll('#winfx .weather').forEach((node) => node.remove());
    if (raining) $('winfx').prepend(svgNode(art.rain(), 'weather'));
  }

  $('status').className = `status ${state.open ? 'open' : 'closed'}`;
  // While the diner is closed, the main button calls in the stand-in cook that the server runs.
  const shift = state.stand_in || { left_s: 0, shift_s: 300 };
  const standIn = shift.left_s > 0;
  const callable = !state.open && !standIn;
  $('stand-in').hidden = !callable;
  document.querySelector('[data-post="/bell"]').hidden = callable;
  setLayer('status', statusLine(state, crowd, standIn));
  if (Date.now() < noticeUntil) $('hint').textContent = notice;
  else if (standIn) $('hint').textContent = `A stand-in cook is on shift for another ${span(shift.left_s)}. It is a script, with no model.`;
  else if (state.night === 'late') $('hint').textContent = `The diner closed after ${span(state.max_shift_s)} open, so a cook left running does not use up model tokens all night. Start a fresh day, or call in the stand-in cook, to reopen.`;
  else if (!state.open) $('hint').textContent = `The diner is closed. A stand-in cook will open it for ${span(shift.shift_s)}. The goose does not care.`;
  else $('hint').textContent = '';

  $('expiry').textContent = `The diner closes for the night after ${span(state.unwatched_s)} with this page shut, or after ${span(state.max_shift_s)} open. Room ${room} is swept after ${span(state.room_idle_s)} with nobody watching or cooking in it.`;

  $('served').textContent = state.stats.served;
  $('tips').textContent = state.stats.tips;
  $('sad').textContent = state.stats.left_sad;
  $('tossed').textContent = state.pile;

  setLayer('subs', state.wire.map(subscription).join(''));

  const notes = state.feed.slice().reverse();
  const top = notes.length ? notes[0].at + notes[0].text : null;
  const fresh = newestNote !== null && top !== newestNote;
  newestNote = top;
  setLayer('feed', notes.map((note, i) =>
    `<li${fresh && i === 0 ? ' class="new"' : ''}><span class="dot" style="background:${FEED_COLORS[note.kind] || '#ccc'}"></span><span>${chip(note)}${art.esc(note.text)}</span></li>`).join('') ||
    '<li class="empty"><span>Nothing yet. A cook has to connect before anyone is seated.</span></li>');
}

// The protocol behind a feed line: the event that was emitted, or the tool the cook called.
function chip(note) {
  if (note.tool) return `<code class="chip tool">${note.tool}()</code>`;
  if (!note.event) return '';
  return `<code class="chip${note.streams ? '' : ' held'}" title="${note.streams ? 'Pushed on an open stream' : 'No stream was open. It waits for a poll.'}">${note.event}${note.streams ? '' : ' (not pushed)'}</code>`;
}

// ---------------------------------------------------------------------------
// The wire log: MCP messages between the cook and the kitchen
// ---------------------------------------------------------------------------

let logBoot = null;
let logSeq = 0;
const LOG_LINES = 150;

function brief(entry) {
  const d = entry.detail;
  switch (entry.method) {
    case 'events/stream': return `${d.name}, stream ${d.stream}${d.cursor ? `, from cursor ${d.cursor}` : ''}`;
    case 'events/stream closed': return `${d.name}, stream ${d.stream}`;
    case 'notifications/events/active': return `stream ${d.stream}, cursor ${d.cursor}`;
    case 'notifications/events/heartbeat': return `stream ${d.stream}, cursor ${d.cursor}`;
    case 'notifications/events/event': return `${d.name} #${String(d.cursor).split(':').pop()} ${JSON.stringify(d.data)}`;
    case 'events/poll': return `${d.name}${d.cursor ? `, cursor ${d.cursor}` : ''}`;
    case 'events/poll result': return `${d.name}, ${d.events.length} event${d.events.length === 1 ? '' : 's'}, cursor ${d.cursor}`;
    case 'tools/call': return `${d.name}(${Object.keys(d.arguments || {}).length ? JSON.stringify(d.arguments) : ''})`;
    case 'tools/call result': return `${d.name}: ${d.text}`;
    default: return '';
  }
}

function logLine(entry) {
  const item = document.createElement('li');
  item.className = `${entry.dir}${entry.quiet ? ' quiet' : ''}${entry.detail.isError ? ' err' : ''}`;
  const time = new Date(entry.at).toLocaleTimeString([], { hour12: false });
  item.innerHTML = `<details><summary><time>${time}</time><span class="who">${entry.dir === 'recv' ? 'cook' : 'kitchen'}</span>` +
    `<span class="method">${art.esc(entry.method)}</span><span class="brief">${art.esc(brief(entry))}</span></summary>` +
    `<pre>${art.esc(JSON.stringify(entry.detail, null, 2))}</pre></details>`;
  return item;
}

async function refreshLog() {
  const response = await fetch(`${base}/log?after=${logSeq}`);
  const { boot: id, entries } = await response.json();
  const list = $('log');
  if (id !== logBoot) {
    const restarted = logBoot !== null;
    logBoot = id;
    if (restarted) {
      // The room is a new game, after a restart or a sweep, and its numbering began again.
      logSeq = 0;
      list.innerHTML = '';
      return;
    }
  }
  if (!entries.length) return;
  list.querySelector('.empty')?.remove();
  for (const entry of entries) {
    // Two refreshes can overlap and fetch the same entries.
    if (entry.seq <= logSeq) continue;
    list.prepend(logLine(entry));
    logSeq = entry.seq;
  }
  while (list.children.length > LOG_LINES) list.lastChild.remove();
}

$('quiet').addEventListener('change', (event) => $('log').classList.toggle('loud', event.target.checked));

async function refresh() {
  try {
    const response = await fetch(`${base}/state`);
    render(await response.json());
    await refreshLog();
  } catch (err) {
    $('status').className = 'status closed';
    setLayer('status', '<b>Hmm</b>Lost the connection to the kitchen. Retrying...');
  }
}

async function post(path, body = {}) {
  await fetch(base + path, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
  refresh();
}

// A little longer than the server's two-second cooldown for the same button.
function rest(button, ms = 2100) {
  button.disabled = true;
  setTimeout(() => { button.disabled = false; }, ms);
}

document.querySelectorAll('[data-post]').forEach((button) =>
  button.addEventListener('click', () => { rest(button); post(button.dataset.post); }));
document.querySelectorAll('[data-happen]').forEach((button) =>
  button.addEventListener('click', () => { rest(button); post('/happening', { kind: button.dataset.happen }); }));

// The server may have no stand-in cook to spare. Its reason is shown in the hint for a while.
$('stand-in').addEventListener('click', async () => {
  rest($('stand-in'));
  const response = await fetch(`${base}/stand-in`, { method: 'POST' });
  if (!response.ok) {
    notice = (await response.json()).error || 'No stand-in cook could come just now.';
    noticeUntil = Date.now() + 8000;
  }
  refresh();
});

// Starting a fresh day wipes the score, so it takes a second click to mean it.
const reset = $('reset');
let armed = null;
reset.addEventListener('click', () => {
  if (armed) {
    clearTimeout(armed);
    armed = null;
    reset.textContent = 'Start a fresh day';
    rest(reset);
    post('/reset');
    return;
  }
  reset.textContent = 'Wipe the score? Click again';
  armed = setTimeout(() => { armed = null; reset.textContent = 'Start a fresh day'; }, 4000);
});

// Each copy button copies the room link, the endpoint, or the text of the element it names.
const copies = [[$('copy'), () => endpoint], [$('copy-room'), () => location.origin + base]];
document.querySelectorAll('[data-copy]').forEach((button) =>
  copies.push([button, () => $(button.dataset.copy).textContent]));
for (const [button, text] of copies) {
  const label = button.textContent;
  button.addEventListener('click', async () => {
    try {
      await navigator.clipboard.writeText(text());
      button.textContent = 'copied';
    } catch (err) {
      button.textContent = 'copy failed';
    }
    setTimeout(() => { button.textContent = label; }, 1600);
  });
}

document.querySelectorAll('[data-tab]').forEach((tab) => tab.addEventListener('click', () => {
  document.querySelectorAll('[data-tab]').forEach((other) => {
    other.setAttribute('aria-selected', String(other === tab));
    $(`tab-${other.dataset.tab}`).hidden = other !== tab;
  });
}));

// ?fx=goose,ding:burner-1,served:c2 plays effects on load, for looking at one without a cook.
const staged = new URLSearchParams(location.search).get('fx');

refresh().then(() => {
  if (!staged) return;
  staged.split(',').forEach((item) => {
    const [kind, target = ''] = item.split(':');
    const seat = /^\d$/.test(target) ? Number(target) : undefined;
    const name = seat != null ? 'diner.customer' : target ? 'kitchen.timer' : 'town.happening';
    play({ kind, station: target, customer_id: target, dish: kind === 'goose' && target ? target : undefined, tip: 3, streams: 1, name, seat });
  });
});
setInterval(refresh, 1000);
