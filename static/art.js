// Every drawing in the scene, as SVG strings. Nothing here touches the DOM.
//
// ink() draws its shapes twice: once as flat colour, nudged a little off register, and once as
// outlines. style.css gives each pass its look. Classes used inside ink():
//   nl  colour only, no outline        t  thin outline        b  bold outline
//   c   a coloured line that keeps its own stroke
// Anything outside ink() is drawn as written. Class ln is a plain ink line, lo an ink outline
// that keeps its fill.

const INK = '#3f322b';
export const SEAT_X = [150, 370, 590, 810];
export const STATIONS = {
  board: { x: 327, top: 190 },
  'burner-1': { x: 598, top: 128 },
  'burner-2': { x: 698, top: 128 },
  oven: { x: 831, top: 186 },
};
export const JAR = { x: 919, y: 262 };
export const COOK = { x: 456, y: 196 };
// Where lettering about the street goes, the height of a seated customer, and the middle of the room.
export const WINDOW = { x: 140, y: 292 };
export const SEAT_Y = 450;
export const MIDDLE = { x: 480, y: 150 };

const PAPER = '#fffdf8';
const TOMATO = '#e07a5f';
const BUTTER = '#f2cc8f';
const LEAF = '#81b29a';
const BLUSH = '#f4a59a';

const ink = (html) => `<g class="fills">${html}</g><g class="inks">${html}</g>`;

export function esc(text) {
  return String(text).replace(/[&<>"']/g, (ch) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[ch]));
}

// A filled box whose edges are drawn one at a time and overshoot the corners.
function box(x, y, w, h, fill, o = 3) {
  return `<rect class="nl" x="${x}" y="${y}" width="${w}" height="${h}" fill="${fill}"/>` +
    `<path d="M${x - o} ${y + 0.8}L${x + w + o} ${y - 0.8}M${x + w - 0.8} ${y - o}L${x + w + 0.8} ${y + h + o}` +
    `M${x + w + o} ${y + h - 0.8}L${x - o} ${y + h + 0.8}M${x + 0.8} ${y + h + o}L${x - 0.8} ${y - o}"/>`;
}

const hatch = (x, y, w, h, opacity = 0.5) =>
  `<rect x="${x}" y="${y}" width="${w}" height="${h}" fill="url(#hatch)" opacity="${opacity}"/>`;

// ---------------------------------------------------------------------------
// Food, centred on 0,0 and about 44 wide
// ---------------------------------------------------------------------------

const PLATE = '<ellipse cx="0" cy="9" rx="23" ry="8" fill="#fffdf8"/>';

const FOOD = {
  onigiri: () =>
    ink('<path d="M0 -17C7 -17 19 4 17 10C15 16 -15 16 -17 10C-19 4 -7 -17 0 -17Z" fill="#fffdf6"/>' +
        '<path d="M-8 3h16v11q-8 3 -16 0Z" fill="#3b4a40"/>') +
    `<g fill="${INK}" opacity=".45"><circle cx="-5" cy="-5" r="1"/><circle cx="4" cy="-8" r="1"/><circle cx="7" cy="-1" r="1"/></g>`,
  miso_soup: () =>
    ink('<path class="t" d="M-8 17h16v4h-16Z" fill="#8e3f2a"/>' +
        '<path d="M-20 -3H20C20 12 11 18 0 18C-11 18 -20 12 -20 -3Z" fill="#b5553a"/>' +
        '<ellipse cx="0" cy="-3" rx="20" ry="6" fill="#dfae6a"/>') +
    '<rect x="-9" y="-6" width="5" height="5" rx="1" fill="#fffaf0"/><rect x="3" y="-5" width="5" height="5" rx="1" fill="#fffaf0"/>' +
    '<circle cx="-1" cy="-2" r="1.7" fill="#6ea85c"/><circle cx="11" cy="-2" r="1.7" fill="#6ea85c"/>',
  omurice: () =>
    ink(PLATE + '<path d="M-17 3C-16 -7 -6 -10 2 -9C12 -8 18 -2 17 5C16 11 -18 12 -17 3Z" fill="#f7d154"/>') +
    '<path d="M-9 2C-5 -4 -1 6 3 0S9 -3 11 1" fill="none" stroke="#d6453d" stroke-width="2.8" stroke-linecap="round"/>',
  yakisoba: () =>
    ink(PLATE + '<path d="M-17 6C-18 -3 -8 -9 0 -8C9 -9 18 -3 17 6C12 12 -12 12 -17 6Z" fill="#dba861"/>') +
    '<path d="M-12 4C-8 -5 -4 8 0 0S7 -5 12 3M-9 8C-5 2 -1 10 4 5" fill="none" stroke="#a8692f" stroke-width="2" stroke-linecap="round"/>' +
    '<circle cx="-6" cy="-2" r="2" fill="#6ea85c"/><circle cx="8" cy="5" r="2" fill="#e07a5f"/><circle cx="3" cy="-4" r="1.6" fill="#e07a5f"/>',
  curry: () =>
    ink(PLATE + '<path d="M0 -7C10 -9 20 -3 19 5C18 11 6 12 0 11Z" fill="#9a5f2c"/>' +
        '<path d="M-18 6C-18 -6 -3 -9 1 -7L1 11C-8 13 -18 11 -18 6Z" fill="#fffdf6"/>') +
    '<circle cx="8" cy="1" r="2.4" fill="#f08c3a"/><circle cx="13" cy="6" r="2" fill="#f08c3a"/><circle cx="6" cy="7" r="1.8" fill="#6ea85c"/>',
  pudding: () =>
    ink(PLATE + '<path d="M-12 8L-8 -9H8L12 8Q0 12 -12 8Z" fill="#f6d58e"/>' +
        '<path d="M-8 -9H8L9.5 -3C4 -1 -4 -1 -9.5 -3Z" fill="#a0522d"/>' +
        '<path class="t" d="M0 -11q2 -6 6 -7"/><circle cx="0" cy="-12" r="3.6" fill="#d6453d"/>'),
};

function food(id, burnt = false) {
  const art = (FOOD[id] || FOOD.onigiri)();
  return burnt ? `<g class="burnt">${art}</g>` : art;
}

function steam(x, y, dark = false) {
  const cls = dark ? 'smoke' : 'steam';
  return [-12, 0, 12].map((dx, i) =>
    `<path class="${cls} s${i + 1}" d="M${x + dx} ${y}c-7 -7 7 -11 0 -19s7 -11 0 -17"/>`).join('');
}

function sparkle(x, y, size = 1) {
  return `<g transform="translate(${x} ${y}) scale(${size})"><g class="sparkle">` +
    ink('<path d="M0 -11L3 -3L11 0L3 3L0 11L-3 3L-11 0L-3 -3Z" fill="#ffd34e"/>') + '</g></g>';
}

// ---------------------------------------------------------------------------
// The room
// ---------------------------------------------------------------------------

export function wall() {
  const lights = [[62, 206], [76, 206], [118, 204], [128, 216], [164, 210], [176, 210], [212, 208], [224, 220]]
    .map(([x, y]) => `<rect x="${x}" y="${y}" width="6" height="8" rx="1.5" fill="#ffe29a"/>`).join('');
  return '<rect width="960" height="344" fill="#fbe9cf"/><rect width="960" height="344" fill="url(#sprigs)"/>' +
    '<g clip-path="url(#glass)">' +
    '<rect x="40" y="104" width="200" height="146" fill="#f9c9a6"/>' +
    '<path d="M40 166C80 156 120 176 160 164S220 158 240 168V250H40Z" fill="#f0b3c5"/>' +
    '<path d="M40 198C90 190 150 204 240 192V250H40Z" fill="#cdb0e0"/>' +
    ink('<circle cx="196" cy="140" r="16" fill="#fff1c9"/>' +
        '<path class="t" d="M62 132c4 -12 20 -12 24 -2c8 -6 20 0 16 10h-44c-6 -2 -2 -10 4 -8Z" fill="#fff7ec"/>' +
        '<path d="M36 240V214H56V200L71 186L86 200V220H110V198H138V224H156V206L170 192L184 206V226H204V202H232V216H244V240Z" fill="#8f7bb0"/>') +
    lights +
    '<rect x="40" y="232" width="200" height="18" fill="#6f5c94"/>' +
    '<path class="ln t" d="M52 241h14M82 241h14M112 241h14M142 241h14M172 241h14M202 241h14" stroke="#fff7ec" opacity=".5"/>' +
    '</g>';
}

function lantern(x, y, color) {
  return ink(
    `<path class="t" d="M${x} ${y - 12}V${y}"/>` +
    `<rect x="${x - 12}" y="${y + 2}" width="24" height="30" rx="11" fill="${color}"/>` +
    `<path class="t" d="M${x - 5} ${y + 4}q-5 13 0 26M${x + 5} ${y + 4}q5 13 0 26"/>` +
    `<rect x="${x - 7}" y="${y - 1}" width="14" height="5" rx="2" fill="#6d4c41"/>` +
    `<rect x="${x - 7}" y="${y + 30}" width="14" height="5" rx="2" fill="#6d4c41"/>` +
    `<path class="t" d="M${x} ${y + 35}v9"/>`);
}

// Points along the two swags of string, either side of the sign.
function lanternSpots() {
  const quad = (a, b, c, t) => (1 - t) ** 2 * a + 2 * (1 - t) * t * b + t * t * c;
  const colors = [TOMATO, BUTTER, '#f28fa5', BUTTER, TOMATO, '#f28fa5'];
  const left = [0.2, 0.5, 0.8].map((t) => [quad(-10, 176, 362, t), quad(12, 70, 34, t)]);
  const right = [0.2, 0.5, 0.8].map((t) => [quad(598, 784, 970, t), quad(34, 70, 12, t)]);
  return [...left, ...right].map(([x, y], i) => ({ x: Math.round(x), y: Math.round(y) + 12, color: colors[i] }));
}

export function glows() {
  return lanternSpots().map(({ x, y }) => `<circle class="glow" cx="${x}" cy="${y + 16}" r="34" fill="url(#lamp)"/>`).join('');
}

export function kitchen() {
  let out = '';

  // window frame, sill and plant
  out += ink(
    '<path fill-rule="evenodd" d="M30 94H250V260H30ZM44 108H236V246H44Z" fill="#fff6ea"/>' +
    '<rect x="136" y="108" width="8" height="138" fill="#fff6ea"/><rect x="44" y="172" width="192" height="8" fill="#fff6ea"/>') +
    ink(box(20, 258, 240, 13, '#e9c49a')) + hatch(26, 271, 228, 6, 0.4) +
    ink('<path d="M73 232C58 220 54 200 62 190C74 198 80 216 73 232Z" fill="#81b29a"/>' +
        '<path d="M75 232C74 212 82 196 94 192C98 206 90 224 75 232Z" fill="#93c4a8"/>' +
        '<path d="M74 232C68 214 70 192 78 182C86 194 84 216 74 232Z" fill="#6fa58b"/>' +
        '<path class="t" d="M76 226Q76 206 78 192"/>' +
        '<path d="M58 234H90L86 258H62Z" fill="#d98a6a"/><rect x="55" y="229" width="38" height="8" rx="3" fill="#e39a7a"/>');

  // string of lanterns, in two swags that meet the sign
  out += '<path class="ln" d="M-10 12Q176 70 362 34M598 34Q784 70 970 12"/>';
  out += lanternSpots().map(({ x, y, color }) => lantern(x, y, color)).join('');

  // sign
  out += '<g transform="rotate(-1.2 480 60)">' +
    ink('<path d="M394 -6V32M566 -6V32"/><rect x="356" y="28" width="248" height="72" rx="13" fill="#8a5a3c"/>' +
        '<rect class="c" x="364" y="36" width="232" height="56" rx="8" fill="none" stroke="#d9ac80" stroke-width="1.8" stroke-dasharray="5 6"/>') +
    '<text x="480" y="56" text-anchor="middle" font-size="15" letter-spacing="4" fill="#f2cc8f">MCP EVENTS</text>' +
    '<text class="brush" x="480" y="87" text-anchor="middle" font-size="35" fill="#fff1dc">Test Kitchen</text></g>';

  // tiles, shelf and back counter
  out += '<rect x="262" y="124" width="698" height="122" fill="url(#tiles)"/><path class="ln" d="M258 124H964M262 121V246"/>';
  out += ink(box(776, 160, 130, 8, '#b07c55') + '<path class="t" d="M788 168v11l10 -11M894 168v11l-10 -11"/>') +
    ink('<rect x="784" y="134" width="22" height="26" rx="4" fill="#f2cc8f"/><rect x="782" y="129" width="26" height="7" rx="3" fill="#b07c55"/>' +
        '<rect x="813" y="140" width="19" height="20" rx="4" fill="#e07a5f"/><rect x="811" y="135" width="23" height="7" rx="3" fill="#b07c55"/>' +
        '<rect x="839" y="130" width="17" height="30" rx="4" fill="#81b29a"/><rect x="837" y="125" width="21" height="7" rx="3" fill="#b07c55"/>' +
        '<path class="t" d="M878 146C870 138 870 128 874 124M882 146C882 136 886 128 892 126M880 146V130"/>' +
        '<path d="M868 146H894L891 160H871Z" fill="#fff6ea"/>');
  out += '<rect x="262" y="258" width="698" height="78" fill="#d9a46f"/>' + hatch(262, 258, 698, 9) +
    '<path class="ln t" d="M268 268V332M394 268V332M540 268V332M762 268V332M902 268V332" opacity=".6"/>' +
    ink(box(256, 244, 712, 14, '#eac190'));

  // cutting board and knife
  out += ink('<rect x="272" y="231" width="112" height="15" rx="6" fill="#e8c08f"/><circle class="t" cx="283" cy="238" r="2.6" fill="#d9a46f"/>') +
    ink('<path class="t" d="M350 229H374L380 233H350Z" fill="#cfd5dc"/><rect class="t" x="379" y="227.5" width="19" height="6.5" rx="3" fill="#6d4c41"/>');

  // stove
  out += ink(box(548, 254, 200, 84, '#62677a')) + hatch(712, 256, 36, 80, 0.4) +
    ink(box(542, 240, 212, 14, '#7b8196') +
        '<path class="b" d="M570 240H626M670 240H726"/>' +
        '<circle cx="566" cy="272" r="6" fill="#d5d8e0"/><circle cx="586" cy="272" r="6" fill="#d5d8e0"/>' +
        '<circle cx="710" cy="272" r="6" fill="#d5d8e0"/><circle cx="730" cy="272" r="6" fill="#d5d8e0"/>' +
        '<path class="t" d="M566 266v4M586 266v4M710 266v4M730 266v4"/>');

  // oven
  out += ink(box(772, 196, 118, 142, '#efe7da') +
        '<rect class="t" x="780" y="204" width="102" height="16" rx="5" fill="#d8cfc0"/>' +
        '<circle class="t" cx="796" cy="212" r="4.5" fill="#e07a5f"/><circle class="t" cx="812" cy="212" r="4.5" fill="#f2cc8f"/>' +
        '<path class="t" d="M836 212h36"/>' +
        '<rect x="794" y="285" width="74" height="7" rx="3" fill="#b8ae9f"/>') + hatch(864, 222, 26, 114, 0.3);
  return out;
}

export function front() {
  let out = '<rect x="0" y="336" width="960" height="68" fill="#c98b5a"/>' + hatch(0, 336, 960, 11) +
    '<path class="ln t" d="M118 350Q121 376 117 402M352 350Q349 378 353 402M604 350Q607 376 603 402M842 350Q839 378 843 402" opacity=".5"/>' +
    '<path class="ln t" d="M30 372q30 -6 56 2M210 386q26 -7 60 0M440 368q32 6 70 -2M690 384q30 -8 64 0M880 366q20 5 50 0" opacity=".3"/>' +
    '<rect x="0" y="404" width="960" height="236" fill="#f6e2c6"/><rect x="0" y="404" width="960" height="236" fill="url(#floor)"/>' +
    hatch(0, 404, 960, 10, 0.45) + '<path class="ln" d="M-4 404H964"/>' +
    ink(box(-12, 320, 984, 17, '#e8b27f')) + '<path class="ln t" d="M20 326H300M380 327H700M760 326H930" stroke="#fff3dc" opacity=".8"/>';

  // counter bell
  out += '<g transform="translate(52 320)"><g id="bell">' +
    ink('<path d="M-17 -4H17L15 0H-15Z" fill="#b07c55"/><path d="M-14 -4C-14 -22 14 -22 14 -4Z" fill="#f2cc8f"/>' +
        '<rect class="t" x="-2.5" y="-23" width="5" height="5" rx="2" fill="#b07c55"/>') +
    '<path class="ln t" d="M-8 -9C-7 -14 -3 -16 0 -16" stroke="#fff7e0"/></g></g>';

  out += SEAT_X.map(stool).join('');
  return out;
}

function stool(x) {
  return `<ellipse cx="${x}" cy="625" rx="46" ry="7" fill="url(#hatch)" opacity=".5"/>` +
    ink(`<path d="M${x - 5} 546L${x - 4} 614H${x + 4}L${x + 5} 546Z" fill="#b8bfca"/>` +
        `<ellipse cx="${x}" cy="616" rx="30" ry="7" fill="#9aa2b0"/>` +
        `<ellipse class="t" cx="${x}" cy="598" rx="19" ry="4.5" fill="none"/>` +
        `<path d="M${x - 46} 538q0 -8 9 -8h74q9 0 9 8v5q0 9 -9 9h-74q-9 0 -9 -9Z" fill="${TOMATO}"/>` +
        `<path class="t" d="M${x - 40} 542h80"/>`) +
    `<path class="ln t" d="M${x - 34} 535h30" stroke="#f6b3a3"/>`;
}

export function tipJar(tips) {
  const { x, y } = JAR;
  const coins = Math.min(8, Math.ceil(tips / 3));
  let stack = '';
  for (let i = 0; i < coins; i += 1) {
    stack += `<ellipse class="t" cx="${x + (i % 2 ? 3 : -3)}" cy="${y + 52 - i * 5}" rx="13" ry="4" fill="#f2c94c"/>`;
  }
  return '<g class="jar">' +
    ink(`<path d="M${x - 19} ${y + 8}h38q3 0 3 5v38q0 7 -7 7h-30q-7 0 -7 -7v-38q0 -5 3 -5Z" fill="#f4f7f5"/>`) +
    (stack ? ink(stack) : '') +
    ink(`<rect x="${x - 22}" y="${y + 1}" width="44" height="8" rx="4" fill="#dfe8e6"/>` +
        `<rect class="t" x="${x - 15}" y="${y + 20}" width="30" height="20" rx="3" fill="${PAPER}" transform="rotate(-3 ${x} ${y + 30})"/>`) +
    `<text x="${x}" y="${y + 28}" text-anchor="middle" font-size="9" fill="#8c7a6e">tips</text>` +
    `<text class="brush" x="${x}" y="${y + 39.5}" text-anchor="middle" font-size="13" fill="${INK}">${tips}</text></g>`;
}

// ---------------------------------------------------------------------------
// Stations
// ---------------------------------------------------------------------------

const PAN_DISHES = new Set(['omurice', 'yakisoba']);

function badge(x, y, dish, burnt) {
  return ink(`<path d="M${x - 6} ${y + 17}L${x} ${y + 27}L${x + 6} ${y + 17}Z" fill="${PAPER}"/><circle cx="${x}" cy="${y}" r="20" fill="${PAPER}"/>`) +
    `<circle cx="${x}" cy="${y}" r="17.5" fill="${PAPER}"/>` +
    `<g transform="translate(${x} ${y - 1}) scale(.62)">${food(dish, burnt)}</g>`;
}

function burner(x, s) {
  if (s.state === 'empty') return '';
  const burnt = s.state === 'burnt';
  const cooking = s.state === 'cooking';
  let out = '';
  if (cooking) {
    out += '<g class="flames">' + ink([-20, -2, 16].map((dx, i) =>
      `<path class="t f${i}" d="M${x + dx} 248c-5 -5 0 -8 1 -13c5 4 8 9 3 13Z" fill="#f08c3a"/>`).join('')) + '</g>';
  }
  if (PAN_DISHES.has(s.dish)) {
    out += ink(`<path d="M${x + 28} 228l30 -12l3 7l-30 12Z" fill="#8a5a3c"/>` +
               `<path d="M${x - 33} 221H${x + 33}L${x + 27} 240H${x - 27}Z" fill="${burnt ? '#3d3534' : '#555a67'}"/>`) +
      `<path class="ln t" d="M${x - 27} 226H${x + 27}" opacity=".5"/>`;
  } else {
    out += ink(`<path d="M${x - 30} 209h-9q-5 0 -5 5t5 5h9M${x + 30} 209h9q5 0 5 5t-5 5h-9"/>` +
               `<path d="M${x - 30} 200H${x + 30}V230Q${x + 30} 240 ${x + 20} 240H${x - 20}Q${x - 30} 240 ${x - 30} 230Z" fill="${burnt ? '#6b4a44' : '#aab4c4'}"/>` +
               `<rect x="${x - 34}" y="194" width="68" height="9" rx="4.5" fill="${burnt ? '#59403b' : '#8d96a6'}"/>`) +
      `<path class="ln t" d="M${x - 22} 210v18" stroke="#e8edf3" opacity="${burnt ? 0 : 0.9}"/>`;
    if (cooking) {
      out += '<g class="jiggle">' + ink(`<path d="M${x - 29} 195Q${x} 174 ${x + 29} 195Z" fill="#9aa3b2"/><circle cx="${x}" cy="182" r="4.5" fill="#6d4c41"/>`) + '</g>';
    }
  }
  const top = PAN_DISHES.has(s.dish) ? 216 : cooking ? 176 : 190;
  out += steam(x, top - 2, burnt);
  out += badge(x, 148, s.dish, burnt);
  if (s.state === 'ready') out += sparkle(x + 27, 128);
  return out;
}

export function station(s) {
  const burnt = s.state === 'burnt';
  if (s.id === 'board') {
    if (s.state === 'empty') return '';
    return `<g transform="translate(327 215)">${food(s.dish, burnt)}</g>` +
      (s.state === 'cooking' ? '<g class="chop">' + ink('<path class="t" d="M339 188h22l5 5v9h-27Z" fill="#cfd5dc"/><rect class="t" x="345" y="176" width="7" height="14" rx="3" fill="#6d4c41"/>') + '</g>' : '') +
      (s.state === 'ready' ? sparkle(359, 196) : '');
  }
  if (s.id === 'oven') {
    const glass = { empty: '#4a4f5c', cooking: '#f6b26b', ready: '#f9d98a', burnt: '#5a3d38' }[s.state];
    let out = ink(`<rect x="786" y="228" width="90" height="52" rx="8" fill="${glass}"/>`) +
      (s.state === 'cooking' ? '<rect class="glow" x="789" y="231" width="84" height="46" rx="6" fill="#ffe7a8"/>' : '') +
      '<path class="ln t" d="M790 270H872" opacity=".5"/>';
    if (s.state === 'empty') return out + '<path class="ln t" d="M798 238l10 -6M806 244l14 -9" stroke="#8d93a3"/>';
    out += `<g transform="translate(831 256) scale(.72)">${food(s.dish, burnt)}</g>`;
    if (s.state === 'ready') out += sparkle(866, 236, 0.9);
    if (burnt) out += steam(831, 192, true);
    return out;
  }
  return burner(STATIONS[s.id].x, s);
}

function pie(cx, cy, r, fraction, color) {
  const p = Math.max(0, Math.min(1, fraction));
  let wedge = '';
  if (p >= 0.999) wedge = `<circle cx="${cx}" cy="${cy}" r="${r}" fill="${color}"/>`;
  else if (p > 0.01) {
    const a = p * 2 * Math.PI;
    const x = (cx + r * Math.sin(a)).toFixed(1);
    const y = (cy - r * Math.cos(a)).toFixed(1);
    wedge = `<path d="M${cx} ${cy}V${cy - r}A${r} ${r} 0 ${p > 0.5 ? 1 : 0} 1 ${x} ${y}Z" fill="${color}"/>`;
  }
  return `<circle cx="${cx}" cy="${cy}" r="${r}" fill="${PAPER}"/>${wedge}<circle class="lo t" cx="${cx}" cy="${cy}" r="${r}" fill="none"/>`;
}

export function stationTag(s) {
  if (s.state === 'empty') return '';
  const x = STATIONS[s.id].x;
  const y = 298;
  let text = 'burnt...';
  let color = '#8c7a6e';
  let dial = '';
  if (s.state === 'cooking') {
    text = `${s.ready_in_s}s`;
    color = INK;
    dial = LEAF;
  } else if (s.state === 'ready') {
    text = s.burns_in_s == null ? 'ready!' : `ready! ${s.burns_in_s}s`;
    color = '#3f7a5d';
    if (s.burns_in_s != null) dial = TOMATO;
  }
  const w = text.length * 7.6 + (dial ? 38 : 20);
  const tilt = s.id === 'burner-1' || s.id === 'oven' ? 1.5 : -1.5;
  return `<g transform="rotate(${tilt} ${x} ${y})">` +
    ink(`<rect class="t" x="${x - w / 2}" y="${y - 12}" width="${w}" height="24" rx="5" fill="${PAPER}"/>`) +
    (dial ? pie(x - w / 2 + 15, y, 7.5, s.progress ?? 0, dial) : '') +
    `<text x="${x + (dial ? 10 : 0)}" y="${y + 5}" text-anchor="middle" font-size="15" fill="${color}">${text}</text></g>`;
}

// ---------------------------------------------------------------------------
// The cook
// ---------------------------------------------------------------------------

// One cook, centred on x = 0. The ones squeezed in behind are sure they are helping: each
// beams and holds up a wooden spoon on its outer side, given as -1 for left or 1 for right.
function cookFigure(extra, side = 1) {
  const body = ink('<path d="M0 222C40 222 62 258 62 296C62 340 38 360 0 360C-38 360 -62 340 -62 296C-62 258 -40 222 0 222Z" fill="#fffaf3"/>') +
    '<path d="M20 352C46 340 60 314 56 282C52 310 40 334 20 352Z" fill="url(#hatch)" opacity=".4"/>';
  const scarf = ink(`<path d="M40 300l16 14l-18 2Z" fill="${extra ? '#6fa58b' : '#d0694e'}"/>` +
    `<path d="M-56 296Q0 322 56 296L54 308Q0 336 -54 308Z" fill="${extra ? LEAF : TOMATO}"/>`);
  const spoon = ink(`<path class="b" d="M${side * 64} 292L${side * 80} 240"/>` +
    `<ellipse cx="${side * 83}" cy="229" rx="8.5" ry="12" fill="#c98b5a" transform="rotate(${side * 16} ${side * 83} 229)"/>` +
    '<ellipse cx="62" cy="296" rx="11" ry="9" fill="#fffaf3"/>');
  const spatula = '<g class="wave">' +
    ink('<path d="M66 290L76 240" class="b"/><path d="M66 212h20l-2 30h-16Z" fill="#cfd5dc"/><path class="t" d="M72 218v16M79 218v16"/>' +
        '<ellipse cx="64" cy="292" rx="11" ry="9" fill="#fffaf3"/>') + '</g>';
  const otherHand = ink('<ellipse cx="-62" cy="298" rx="11" ry="9" fill="#fffaf3"/>');
  const hat = ink('<path d="M-36 214C-56 206 -50 176 -27 181C-24 160 22 158 27 180C50 174 56 206 36 214Z" fill="#fff"/>' +
    '<rect x="-35" y="210" width="70" height="21" rx="6" fill="#fff"/><path class="t" d="M-14 214v12M0 214v13M14 214v12"/>');
  const eyes = `<g class="blink"><circle cx="-17" cy="258" r="4.8" fill="${INK}"/><circle cx="17" cy="258" r="4.8" fill="${INK}"/>` +
    '<circle cx="-15.4" cy="256.2" r="1.5" fill="#fff"/><circle cx="18.6" cy="256.2" r="1.5" fill="#fff"/></g>' +
    `<ellipse cx="-31" cy="272" rx="9" ry="5" fill="${BLUSH}" opacity=".75"/><ellipse cx="31" cy="272" rx="9" ry="5" fill="${BLUSH}" opacity=".75"/>`;
  const beam = '<path class="lo" d="M-10 272Q0 291 10 272Z" fill="#f28fa5"/>';
  // The first cook's mouths, brows and sweat drop are all drawn. #chef.talking, .stress1 and
  // .stress2 in style.css pick which ones show.
  const moods = '<path class="ln mouth-shut" d="M-9 274Q0 284 9 274"/><path class="lo mouth-open" d="M-8 273Q0 290 8 273Z" fill="#f28fa5"/>' +
    '<path class="ln mouth-wavy" d="M-10 278q5 -6 10 0t10 0"/><path class="ln worry" d="M-28 249l13 -5M28 249l-13 -5"/>' +
    '<path class="lo t sweat" d="M41 230q-7 10 0 15q7 -5 0 -15Z" fill="#9fd3e6"/>';
  return body + scarf + (extra ? spoon : spatula) + otherHand + hat + eyes + (extra ? beam : moods);
}

// The cook, with up to two more squeezed in behind when several cooks are connected.
export function chef(count = 1) {
  const crowd = [-1, 1].slice(0, Math.min(count, 3) - 1).map((side, i) =>
    `<g transform="translate(${COOK.x + side * 74} 46) scale(.84)"><g class="jostle j${i}">${cookFigure(true, side)}</g></g>`).join('');
  const more = count > 3 ? `<text class="brush" x="${COOK.x + 118}" y="216" font-size="26" fill="${INK}">+${count - 3}</text>` : '';
  return `<g class="cook"><g class="hopper">${crowd}<g transform="translate(${COOK.x} 0)"><g class="bob">${cookFigure(false)}</g></g>${more}</g></g>`;
}

// ---------------------------------------------------------------------------
// The washing-up pile: one plate for every dish tossed, leaning more as it grows
// ---------------------------------------------------------------------------

export const PILE = { x: 150, y: 320 };

const RIMS = [TOMATO, LEAF, '#eab54f', '#8fb7d9', '#d5a6bd'];

// A dinner plate seen from the side, with a coloured rim so a stack of them stands out.
export function plate(burnt = false, rim = TOMATO) {
  return ink(`<path d="M-13 3h26l-4 5h-18Z" fill="${burnt ? '#6b5a55' : '#efe6d8'}"/>` +
             `<ellipse cx="0" cy="0" rx="24" ry="6.5" fill="${burnt ? '#7a6a64' : PAPER}"/>`) +
    `<ellipse cx="0" cy="0" rx="18.5" ry="4.2" fill="none" stroke="${burnt ? '#4a3d39' : rim}" stroke-width="2.2"/>`;
}

export function pile(count) {
  const shown = Math.min(count, 8);
  let plates = '';
  for (let i = 0; i < shown; i += 1) {
    const dx = (i % 2 ? 1 : -1) * (2 + i * 1.1);
    plates += `<g transform="translate(${PILE.x + dx} ${PILE.y - 9 - i * 8})">${plate(false, RIMS[i % RIMS.length])}</g>`;
  }
  return count ? `<g class="teeter t${Math.min(shown, 6)}">${plates}</g>` : '';
}

// Flies around the pile, more of them the taller it is. Each trails a dashed loop.
export function flies(count) {
  const mid = PILE.y - 12 - Math.min(count, 8) * 4;
  return [[-48, -6], [46, -20], [8, -52], [-36, -44], [52, 16]].slice(0, Math.min(5, count - 1)).map(([dx, dy], i) =>
    `<g transform="translate(${PILE.x + dx} ${mid + dy})">` +
    `<path class="ln t" d="M-16 6q-8 -12 2 -14t10 8" stroke-dasharray="2 4" opacity=".6" transform="rotate(${i * 70})"/>` +
    `<g class="buzz b${i}"><g transform="scale(1.7)">` +
    `<ellipse cx="-3.4" cy="-3" rx="4.4" ry="2.4" fill="#fff" stroke="${INK}" stroke-width="1" transform="rotate(-35 -3.4 -3)"/>` +
    `<ellipse cx="3.4" cy="-3" rx="4.4" ry="2.4" fill="#fff" stroke="${INK}" stroke-width="1" transform="rotate(35 3.4 -3)"/>` +
    `<ellipse cx="0" cy="0" rx="3.6" ry="2.8" fill="${INK}"/></g></g></g>`).join('');
}

function wrap(text, width, maxLines) {
  const lines = [''];
  text.split(' ').forEach((word) => {
    const line = `${lines[lines.length - 1]} ${word}`.trim();
    if (line.length > width && lines[lines.length - 1]) lines.push(word);
    else lines[lines.length - 1] = line;
  });
  if (lines.length > maxLines) {
    lines.length = maxLines;
    lines[maxLines - 1] = lines[maxLines - 1].slice(0, width - 3).trimEnd() + '...';
  }
  return lines;
}

export function speech(text) {
  if (!text) return '';
  const lines = wrap(text, 32, 3);
  const h = 22 + lines.length * 20;
  const y = 164 - h;
  return '<g class="pop">' +
    ink(`<path d="M352 150Q380 160 392 198Q362 178 330 164Z" fill="${PAPER}"/><rect x="98" y="${y}" width="264" height="${h}" rx="18" fill="${PAPER}"/>`) +
    `<path d="M338 147Q352 150 356 158L326 161Z" fill="${PAPER}"/>` +
    lines.map((line, i) => `<text x="116" y="${y + 27 + i * 20}" font-size="17" fill="${INK}">${esc(line)}</text>`).join('') + '</g>';
}

export function closedSign() {
  return '<g class="sway">' +
    ink('<path class="t" d="M420 100L404 190M540 100L556 190"/>' +
        '<rect x="372" y="188" width="216" height="92" rx="10" fill="#fffaf3"/>' +
        `<rect class="c" x="380" y="196" width="200" height="76" rx="6" fill="none" stroke="${TOMATO}" stroke-width="2.2"/>`) +
    `<text class="brush" x="480" y="238" text-anchor="middle" font-size="40" fill="${TOMATO}">Closed</text>` +
    '<text x="480" y="261" text-anchor="middle" font-size="15" fill="#8c7a6e">back when a cook connects</text></g>';
}

// ---------------------------------------------------------------------------
// Townsfolk
// ---------------------------------------------------------------------------

const blob = (rx, ry) =>
  `M0 ${-ry}C${rx * 0.62} ${-ry} ${rx} ${-ry * 0.5} ${rx} ${ry * 0.1}C${rx} ${ry * 0.72} ${rx * 0.6} ${ry} 0 ${ry}` +
  `C${-rx * 0.6} ${ry} ${-rx} ${ry * 0.72} ${-rx} ${ry * 0.1}C${-rx} ${-ry * 0.5} ${-rx * 0.62} ${-ry} 0 ${-ry}Z`;

// Each look has a body size, things drawn behind the body, things worn on it, and things over the
// face. top is the crown of the head, ey the eye line and my the mouth line.
const LOOKS = {
  keeper: {
    rx: 52, ry: 54, mouthDy: 7,
    wear: ({ top }) => ink(
      `<path d="M-31 ${top + 12}C-34 ${top - 16} 34 ${top - 16} 31 ${top + 12}Z" fill="#3d5a80"/>` +
      `<path d="M-33 ${top + 20}Q0 ${top + 8} 33 ${top + 20}Q38 ${top + 28} 28 ${top + 28}Q0 ${top + 18} -28 ${top + 28}Q-38 ${top + 28} -33 ${top + 20}Z" fill="#22344e"/>` +
      `<circle class="t" cx="0" cy="${top + 1}" r="5" fill="#f2cc8f"/>`),
    over: ({ my }) => ink(`<path class="t" d="M0 ${my - 5}C-6 ${my - 12} -22 ${my - 9} -25 ${my}C-15 ${my + 4} -6 ${my + 3} 0 ${my - 1}C6 ${my + 3} 15 ${my + 4} 25 ${my}C22 ${my - 9} 6 ${my - 12} 0 ${my - 5}Z" fill="#fff"/>`),
  },
  pip: {
    rx: 45, ry: 47,
    wear: ({ top }) => ink(
      `<path d="M-30 ${top + 15}C-36 ${top - 12} 18 ${top - 20} 30 ${top + 9}Z" fill="#d9654b"/>` +
      `<path d="M10 ${top + 10}Q34 ${top + 4} 46 ${top + 17}Q28 ${top + 22} 8 ${top + 18}Z" fill="#b9503a"/>` +
      `<circle class="t" cx="-4" cy="${top - 7}" r="3.5" fill="#b9503a"/>`),
    over: ({ rx, ey }) => `<g fill="#c0763f"><circle cx="${-rx * 0.5}" cy="${ey + 8}" r="1.3"/><circle cx="${-rx * 0.38}" cy="${ey + 11}" r="1.3"/><circle cx="${-rx * 0.6}" cy="${ey + 12}" r="1.3"/>` +
      `<circle cx="${rx * 0.5}" cy="${ey + 8}" r="1.3"/><circle cx="${rx * 0.38}" cy="${ey + 11}" r="1.3"/><circle cx="${rx * 0.6}" cy="${ey + 12}" r="1.3"/></g>`,
  },
  professor: {
    rx: 46, ry: 60,
    wear: ({ top, ry }) =>
      `<path class="ln" d="M-12 ${top + 3}C-22 ${top - 12} -6 ${top - 20} -4 ${top - 6}C-6 ${top - 22} 12 ${top - 22} 6 ${top - 5}C14 ${top - 16} 24 ${top - 4} 12 ${top + 4}"/>` +
      ink(`<path class="t" d="M0 ${ry * 0.5}L-15 ${ry * 0.5 - 9}V${ry * 0.5 + 9}ZM0 ${ry * 0.5}L15 ${ry * 0.5 - 9}V${ry * 0.5 + 9}Z" fill="#e07a5f"/><circle class="t" cx="0" cy="${ry * 0.5}" r="3.5" fill="#d0694e"/>`),
    over: ({ ey }) => `<g class="lo" fill="#fff" fill-opacity=".35"><circle cx="-15" cy="${ey}" r="11"/><circle cx="15" cy="${ey}" r="11"/></g><path class="ln" d="M-4 ${ey - 1}Q0 ${ey - 4} 4 ${ey - 1}"/>`,
  },
  mayor: {
    rx: 58, ry: 50, mouthDy: 8,
    wear: ({ top }) => ink(
      `<rect x="-21" y="${top - 38}" width="42" height="44" rx="4" fill="#4a3d39"/>` +
      `<rect class="nl" x="-21" y="${top - 9}" width="42" height="8" fill="#e07a5f"/>` +
      `<rect x="-35" y="${top + 3}" width="70" height="10" rx="5" fill="#4a3d39"/>`),
    over: ({ my }) => `<path class="ln b" d="M0 ${my - 3}Q-10 ${my + 6} -21 ${my - 2}Q-25 ${my - 6} -22 ${my - 10}M0 ${my - 3}Q10 ${my + 6} 21 ${my - 2}Q25 ${my - 6} 22 ${my - 10}"/>`,
  },
  cat: {
    rx: 50, ry: 50,
    behind: ({ rx, ry, top, color }) => ink(
      `<path d="M${rx - 14} ${ry - 8}C${rx + 22} ${ry} ${rx + 30} ${ry - 38} ${rx + 12} ${ry - 48}C${rx + 2} ${ry - 50} ${rx + 2} ${ry - 40} ${rx + 8} ${ry - 36}C${rx + 16} ${ry - 28} ${rx + 10} ${ry - 16} ${rx - 12} ${ry - 20}Z" fill="${color}"/>` +
      `<path d="M${-rx * 0.86} ${top + 30}L${-rx * 0.66} ${top - 14}L${-rx * 0.14} ${top + 8}ZM${rx * 0.86} ${top + 30}L${rx * 0.66} ${top - 14}L${rx * 0.14} ${top + 8}Z" fill="${color}"/>`) +
      `<path d="M${-rx * 0.66} ${top + 12}L${-rx * 0.6} ${top - 2}L${-rx * 0.36} ${top + 8}ZM${rx * 0.66} ${top + 12}L${rx * 0.6} ${top - 2}L${rx * 0.36} ${top + 8}Z" fill="${BLUSH}"/>`,
    over: ({ rx, ey, my }) =>
      `<path class="ln t" d="M${-rx * 0.5} ${ey + 14}h-24M${-rx * 0.5} ${ey + 19}l-22 6M${rx * 0.5} ${ey + 14}h24M${rx * 0.5} ${ey + 19}l22 6"/>` +
      `<path d="M-4 ${my - 7}h8l-4 5Z" fill="#d98a8a"/>`,
    mouth: { ok: (my) => `<path class="ln" d="M-9 ${my}q4.5 6 9 0q4.5 6 9 0"/>` },
  },
  granny: {
    rx: 54, ry: 48,
    behind: ({ top }) => ink(`<circle cx="0" cy="${top - 6}" r="16" fill="#e8e3df"/><path class="t" d="M-8 ${top - 12}q8 -6 16 0"/>`),
    wear: ({ rx, top }) => ink(`<path d="M${-rx * 0.84} ${top + 26}C${-rx * 0.7} ${top - 8} ${rx * 0.7} ${top - 8} ${rx * 0.84} ${top + 26}C${rx * 0.3} ${top + 6} ${-rx * 0.3} ${top + 6} ${-rx * 0.84} ${top + 26}Z" fill="#e8e3df"/>`),
    over: ({ ey }) => `<g class="lo" fill="#fff" fill-opacity=".4"><path d="M-25 ${ey + 4}h19a9.5 9.5 0 0 1 -19 0ZM6 ${ey + 4}h19a9.5 9.5 0 0 1 -19 0Z"/></g><path class="ln" d="M-6 ${ey + 5}h12"/>`,
  },
  knitter: {
    rx: 51, ry: 54,
    wear: ({ rx, ry, top }) => ink(
      `<path d="M${-rx * 0.8} ${top + 24}C${-rx} ${top + 8} ${-rx * 0.7} ${top - 8} ${-rx * 0.46} ${top}C${-rx * 0.44} ${top - 16} ${-rx * 0.04} ${top - 18} 0 ${top - 5}C${rx * 0.1} ${top - 18} ${rx * 0.5} ${top - 14} ${rx * 0.48} ${top}C${rx * 0.76} ${top - 8} ${rx} ${top + 8} ${rx * 0.8} ${top + 24}C${rx * 0.3} ${top + 8} ${-rx * 0.3} ${top + 8} ${-rx * 0.8} ${top + 24}Z" fill="#8a5a3c"/>` +
      `<path d="M${-rx * 0.56} ${ry * 0.6}L${-rx * 0.66} ${ry + 12}H${-rx * 0.32}L${-rx * 0.28} ${ry * 0.66}Z" fill="#f2cc8f"/>` +
      `<path d="M${-rx * 0.95} ${ry * 0.3}Q0 ${ry * 0.64} ${rx * 0.95} ${ry * 0.3}L${rx * 0.88} ${ry * 0.6}Q0 ${ry * 0.94} ${-rx * 0.88} ${ry * 0.6}Z" fill="#f2cc8f"/>`) +
      `<path d="M${-rx * 0.4} ${ry * 0.52}l-2 14M${-rx * 0.1} ${ry * 0.6}v14M${rx * 0.2} ${ry * 0.59}l1 14M${rx * 0.5} ${ry * 0.5}l3 14M${-rx * 0.6} ${ry + 2}h15" fill="none" stroke="#e07a5f" stroke-width="3" stroke-linecap="round"/>`,
  },
  rider: {
    rx: 50, ry: 52,
    wear: ({ rx, top }) => ink(
      `<path d="M${-rx * 0.9} ${top + 28}C${-rx * 0.96} ${top - 14} ${rx * 0.96} ${top - 14} ${rx * 0.9} ${top + 28}Q0 ${top + 14} ${-rx * 0.9} ${top + 28}Z" fill="#fffaf3"/>` +
      `<path class="nl" d="M-7 ${top - 3}h14l2 22q-9 -2 -18 0Z" fill="#e07a5f"/>` +
      `<path class="t" d="M${-rx * 0.86} ${top + 16}Q0 ${top - 2} ${rx * 0.86} ${top + 16}"/>` +
      `<rect class="t" x="-27" y="${top + 2}" width="22" height="14" rx="6" fill="#9fd3e6"/><rect class="t" x="5" y="${top + 2}" width="22" height="14" rx="6" fill="#9fd3e6"/>`),
  },
};

function face(p, mood, look) {
  const { rx, ey } = p;
  const my = p.my + (look.mouthDy || 0);
  const ex = 15;
  const eyes = mood === 'happy'
    ? `<path class="ln" d="M${-ex - 6} ${ey + 2}q6 -9 12 0M${ex - 6} ${ey + 2}q6 -9 12 0"/>`
    : `<g class="blink"><circle cx="${-ex}" cy="${ey}" r="4.6" fill="${INK}"/><circle cx="${ex}" cy="${ey}" r="4.6" fill="${INK}"/>` +
      `<circle cx="${-ex + 1.6}" cy="${ey - 1.8}" r="1.5" fill="#fff"/><circle cx="${ex + 1.6}" cy="${ey - 1.8}" r="1.5" fill="#fff"/></g>`;
  const brows = mood === 'grumbly' ? `<path class="ln" d="M${-ex - 9} ${ey - 14}l13 6M${ex + 9} ${ey - 14}l-13 6"/>` : '';
  const cheeks = `<ellipse cx="${-rx * 0.58}" cy="${ey + 15}" rx="8.5" ry="5" fill="${BLUSH}" opacity=".75"/>` +
    `<ellipse cx="${rx * 0.58}" cy="${ey + 15}" rx="8.5" ry="5" fill="${BLUSH}" opacity=".75"/>`;
  let mouth;
  if (look.mouth && look.mouth[mood]) mouth = look.mouth[mood](my);
  else if (mood === 'happy') mouth = `<path class="lo" d="M-10 ${my - 3}Q0 ${my + 15} 10 ${my - 3}Z" fill="#f28fa5"/>`;
  else if (mood === 'grumbly') mouth = `<path class="ln" d="M-8 ${my + 5}Q0 ${my - 4} 8 ${my + 5}"/>`;
  else mouth = `<path class="ln" d="M-7 ${my}Q0 ${my + 8} 7 ${my}"/>`;
  return cheeks + eyes + brows + mouth;
}

export function customer(c) {
  const look = LOOKS[c.accessory] || LOOKS.pip;
  const { rx, ry } = look;
  const p = { rx, ry, top: -ry, ey: -ry * 0.2, my: -ry * 0.2 + 21, color: c.color };
  return `<g transform="translate(${SEAT_X[c.seat]} ${534 - ry})"><g class="bob" style="animation-delay:${-c.seat * 0.7}s">` +
    (look.behind ? look.behind(p) : '') +
    ink(`<path d="${blob(rx, ry)}" fill="${c.color}"/>`) +
    `<path d="M${rx * 0.15} ${ry * 0.94}C${rx * 0.7} ${ry * 0.84} ${rx * 0.98} ${ry * 0.4} ${rx * 0.93} ${-ry * 0.05}C${rx * 0.8} ${ry * 0.4} ${rx * 0.5} ${ry * 0.74} ${rx * 0.15} ${ry * 0.94}Z" fill="url(#hatch)" opacity=".4"/>` +
    (look.wear ? look.wear(p) : '') +
    face(p, c.mood, look) +
    (look.over ? look.over(p) : '') +
    '</g></g>';
}

// The order bubble beside a customer, with the dish and a patience bar, and the name tag.
export function customerTag(c) {
  const x = SEAT_X[c.seat];
  const bx = x + 96;
  const patience = Math.max(0, Math.min(1, c.patience));
  const barColor = patience > 0.5 ? LEAF : patience > 0.25 ? '#eab54f' : TOMATO;
  const w = c.name.length * 7.7 + 22;
  const tilt = c.seat % 2 ? 2 : -2;
  return ink(`<path d="M${bx - 30} 398L${bx - 44} 424L${bx - 12} 400Z" fill="${PAPER}"/><rect x="${bx - 42}" y="340" width="84" height="64" rx="16" fill="${PAPER}"/>`) +
    `<path d="M${bx - 32} 396L${bx - 38} 408L${bx - 14} 398Z" fill="${PAPER}"/>` +
    `<g transform="translate(${bx} 363) scale(.82)">${food(c.order)}</g>` +
    `<rect x="${bx - 30}" y="387" width="60" height="8" rx="4" fill="#efe3d3"/>` +
    `<rect x="${bx - 30}" y="387" width="${(60 * patience).toFixed(1)}" height="8" rx="4" fill="${barColor}"/>` +
    `<rect class="lo t" x="${bx - 30}" y="387" width="60" height="8" rx="4" fill="none"/>` +
    `<g transform="rotate(${tilt} ${x} 574)">` +
    ink(`<rect class="t" x="${x - w / 2}" y="562" width="${w}" height="24" rx="5" fill="${PAPER}"/>`) +
    `<text x="${x}" y="579" text-anchor="middle" font-size="15.5" fill="${INK}">${esc(c.name)}</text></g>`;
}

// ---------------------------------------------------------------------------
// Things that happen
// ---------------------------------------------------------------------------

// Faces left, feet at 0,0.
export function goose(dish) {
  return '<g class="waddle">' +
    '<path d="M-7 -10V0h-8M9 -10V0h-8" fill="none" stroke="#f08c3a" stroke-width="3.5" stroke-linecap="round" stroke-linejoin="round"/>' +
    ink('<path d="M20 -36L40 -46L34 -28Z" fill="#fffdf8"/>' +
        '<path d="M-24 -30C-34 -48 -32 -64 -30 -74C-28 -86 -10 -86 -10 -72C-10 -60 -8 -48 -2 -40Z" fill="#fffdf8"/>' +
        '<ellipse cx="2" cy="-28" rx="28" ry="19" fill="#fffdf8"/>' +
        '<path d="M-29 -78L-46 -73L-30 -68Z" fill="#f08c3a"/>' +
        '<path class="t" d="M-6 -30Q10 -40 22 -28Q10 -18 -6 -30Z" fill="#efe9dd"/>') +
    `<circle cx="-22" cy="-77" r="2.2" fill="${INK}"/>` +
    (dish ? `<g transform="translate(-52 -66) scale(.6)">${food(dish)}</g>` : '') +
    '</g>';
}

// Faces left, wheels on y = 0, about 84 wide.
export function bus() {
  return ink('<rect x="0" y="-30" width="84" height="26" rx="7" fill="#f2cc8f"/>' +
             '<rect class="nl" x="1" y="-14" width="82" height="5" fill="#e07a5f"/>' +
             '<path class="t" d="M8 -25h12v9h-12ZM24 -25h12v9h-12ZM40 -25h12v9h-12ZM56 -25h12v9h-12Z" fill="#fff7ec"/>' +
             '<circle cx="18" cy="-3" r="5.5" fill="#4a3d39"/><circle cx="64" cy="-3" r="5.5" fill="#4a3d39"/>') +
    '<circle cx="4" cy="-9" r="2" fill="#fff1c9"/>';
}

export function rain() {
  let drops = '';
  for (let i = 0; i < 26; i += 1) {
    const x = 40 + ((i * 53) % 210);
    const y = 96 + ((i * 37) % 150);
    drops += `M${x} ${y}l-5 14`;
  }
  return '<rect x="40" y="104" width="200" height="146" fill="#5b6b9a" opacity=".35"/>' +
    `<path class="rain" d="${drops}" fill="none" stroke="#eaf2ff" stroke-width="1.8" stroke-linecap="round" opacity=".9"/>`;
}

export function pow(x, y, text, { size = 26, color = INK, tilt = -6 } = {}) {
  return `<g transform="translate(${x} ${y}) rotate(${tilt})"><text class="brush pow" text-anchor="middle" font-size="${size}" fill="${color}">${esc(text)}</text></g>`;
}

// A paper slip with an event type on it, centred on 0,0. It flies to the cook when one is pushed.
export function slip(name) {
  const w = name.length * 6.4 + 18;
  return ink(`<rect class="t" x="${-w / 2}" y="-11" width="${w}" height="22" rx="4" fill="#fff6cf"/>`) +
    `<text x="0" y="4.5" text-anchor="middle" font-size="13.5" fill="${INK}">${esc(name)}</text>`;
}

export function grump(x, y) {
  return `<g transform="translate(${x} ${y})"><path class="ln scribble" d="M-14 0c-8 -10 6 -18 12 -10c4 -12 22 -8 18 4c10 2 6 16 -4 12c-6 8 -18 6 -18 -2c-8 4 -14 -2 -8 -4Z"/></g>`;
}
