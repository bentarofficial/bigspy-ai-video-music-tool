/* Illustrated voice portraits (flat SVG, drawn in code – no photos of real people).
 * Each preset voice has a hand-picked look in PROFILES; other voices get a stable look from a hash. */

const SKIN = ["#f6d5b8", "#eec39f", "#e0ac84", "#c98e66", "#a8714f"];
const HAIR = { black: "#1d1a1f", dark: "#3b2a22", brown: "#6b4430", chestnut: "#8a4f2a", gray: "#9aa0a8", white: "#d9dbe0", plum: "#4b2a4a" };

// g: gender (m/f), h: hair style, hc: hair colour, s: skin index, o: outfit, c: outfit colour,
// a: accessory (glasses | headphones | headset | earrings | none), b: beard, hue: background hue
const PROFILES = {
  "Adam bựa":      { g: "m", h: "quiff",    hc: "black",    s: 1, o: "hoodie", c: "#ff7a45", a: "headphones", hue: 18 },
  "Trúc Ly":       { g: "f", h: "long",     hc: "black",    s: 0, o: "blouse", c: "#ff8fb1", a: "earrings",   hue: 330 },
  "Thiện Minh":    { g: "m", h: "side",     hc: "dark",     s: 1, o: "sweater",c: "#b5763a", a: "glasses",    hue: 32 },
  "Mai Anh":       { g: "f", h: "bob",      hc: "dark",     s: 0, o: "blazer", c: "#2f4b8f", a: "earrings",   hue: 220 },
  "Hải Đăng":      { g: "m", h: "short",    hc: "black",    s: 2, o: "tee",    c: "#2bb3a3", a: "none",       hue: 172 },
  "Thùy Dung":     { g: "f", h: "ponytail", hc: "dark",     s: 1, o: "blazer", c: "#7b3fa0", a: "earrings",   hue: 275 },
  "Thiền Tâm Đức": { g: "m", h: "buzz",     hc: "gray",     s: 2, o: "robe",   c: "#c98a2b", a: "glasses",    hue: 40 },
  "Ngọc Huyền":    { g: "f", h: "wavy",     hc: "chestnut", s: 0, o: "blouse", c: "#f2c14e", a: "none",       hue: 45 },
  "Quang Sơn":     { g: "m", h: "curly",    hc: "black",    s: 3, o: "tee",    c: "#4f8cff", a: "headphones", hue: 210 },
  "Ngọc Trân":     { g: "f", h: "bun",      hc: "black",    s: 1, o: "blouse", c: "#34c38f", a: "earrings",   hue: 150 },
  "Minh Đức":      { g: "m", h: "side",     hc: "black",    s: 1, o: "blazer", c: "#28344f", a: "none",       hue: 228 },
  "Phạm Tuyên":    { g: "m", h: "side",     hc: "gray",     s: 2, o: "sweater",c: "#6b7a4b", a: "glasses",    b: 1, hue: 90 },
  "Thái Sơn":      { g: "m", h: "short",    hc: "dark",     s: 3, o: "sweater",c: "#8c3b3b", a: "none",       b: 1, hue: 5 },
  "Xuân Vĩnh":     { g: "m", h: "quiff",    hc: "brown",    s: 1, o: "tee",    c: "#ffb020", a: "headset",    hue: 38 },
  "Thanh Bình":    { g: "m", h: "short",    hc: "gray",     s: 2, o: "sweater",c: "#3d6b8c", a: "glasses",    hue: 200 },
  "Ngọc Linh":     { g: "f", h: "long",     hc: "plum",     s: 0, o: "sweater",c: "#9b6bd3", a: "none",       hue: 265 },
  "Đoan Trang":    { g: "f", h: "bob",      hc: "black",    s: 1, o: "tee",    c: "#ff6b6b", a: "headphones", hue: 355 },
  "Thục Đoan":     { g: "f", h: "wavy",     hc: "dark",     s: 2, o: "sweater",c: "#c7773b", a: "earrings",   hue: 25 },
  "Minh Triết":    { g: "m", h: "slick",    hc: "black",    s: 2, o: "blazer", c: "#1f3a5f", a: "glasses",    hue: 215 },
  "Mỹ Duyên":      { g: "f", h: "ponytail", hc: "brown",    s: 1, o: "cardigan",c: "#e88aa8", a: "none",      hue: 340 },
  "Quỳnh Anh":     { g: "f", h: "bun",      hc: "chestnut", s: 0, o: "cardigan",c: "#7fb069", a: "glasses",   hue: 110 },
  "Đức Trí":       { g: "m", h: "curly",    hc: "dark",     s: 3, o: "cardigan",c: "#5b6c8f", a: "none",      b: 1, hue: 235 },
  "Kim Thanh":     { g: "f", h: "long",     hc: "black",    s: 2, o: "cardigan",c: "#d4a24c", a: "earrings",  hue: 48 },
  "Adam":          { g: "m", h: "buzz",     hc: "black",    s: 4, o: "hoodie", c: "#3fb6ff", a: "headset",    hue: 195 },
  "Quốc Tuấn":     { g: "m", h: "slick",    hc: "dark",     s: 1, o: "tee",    c: "#22c55e", a: "none",       hue: 140 },
};

const PURPOSES = {
  "tự nhiên": ["Review", "Vlog", "Quảng cáo"],
  "kể chuyện": ["Kể chuyện", "Sách nói"],
  "tin tức": ["Đọc tin", "Thuyết minh"],
  "đọc truyện": ["Đọc truyện", "Sách nói"],
};

function _hash(s) { let h = 2166136261; for (const c of String(s)) { h ^= c.codePointAt(0); h = Math.imul(h, 16777619); } return h >>> 0; }
function _pick(arr, n) { return arr[n % arr.length]; }

function voiceProfile(v, seed = 0) {
  if (PROFILES[v.id] && !seed) return PROFILES[v.id];
  const n = _hash(v.id + "#" + seed);
  const g = v.gender === "Nữ" ? "f" : v.gender === "Nam" ? "m" : (n & 1 ? "f" : "m");
  return {
    g,
    h: _pick(g === "f" ? ["long", "bob", "ponytail", "bun", "wavy"] : ["short", "side", "quiff", "buzz", "curly", "slick"], n >> 3),
    hc: _pick(["black", "dark", "brown", "chestnut", "plum"], n >> 7),
    s: (n >> 11) % SKIN.length,
    o: _pick(["tee", "hoodie", "sweater", "blouse", "cardigan", "blazer"], n >> 14),
    c: `hsl(${(n >> 17) % 360} 65% 58%)`,
    a: _pick(["none", "glasses", "headphones", "earrings", "none", "headset"], n >> 21),
    b: g === "m" && (n >> 25) % 4 === 0 ? 1 : 0,
    hue: (n >> 9) % 360,
  };
}

function voiceDescription(v) {
  if (v.kind === "cloned") return "Giọng bạn đã clone từ file mẫu.";
  const who = v.gender === "Nữ" ? "Giọng nữ" : v.gender === "Nam" ? "Giọng nam" : "Giọng";
  const where = v.region ? ` miền ${v.region}` : "";
  const style = v.style ? `, phong cách ${v.style}` : "";
  const use = (PURPOSES[v.style] || []).join(", ").toLowerCase();
  return `${who}${where}${style}.${use ? " Hợp với " + use + "." : ""}`;
}
function voicePurposes(v) { return PURPOSES[v.style] || []; }

function _shade(hex, amt) {
  if (!hex.startsWith("#")) return hex;
  const n = parseInt(hex.slice(1), 16);
  const ch = (x) => Math.max(0, Math.min(255, Math.round(x + amt)));
  return `rgb(${ch(n >> 16)},${ch((n >> 8) & 255)},${ch(n & 255)})`;
}

function portraitSVG(v, seed = 0) {
  const p = voiceProfile(v, seed);
  // Unique per drawing: the same voice can be on screen twice (and a hidden copy would break url(#id)).
  const id = "p" + (_hash(v.id + seed) % 1e8) + "_" + (portraitSVG._n = (portraitSVG._n || 0) + 1);
  const skin = SKIN[p.s] || SKIN[1], skinD = _shade(skin, -28);
  const hair = HAIR[p.hc] || HAIR.black, hairL = _shade(hair, 30);
  const cloth = p.c, clothD = _shade(cloth, -35);
  const out = [];
  out.push(`<svg viewBox="0 0 100 100" xmlns="http://www.w3.org/2000/svg" class="portrait" aria-hidden="true">
  <defs><linearGradient id="${id}" x1="0" y1="0" x2="1" y2="1">
    <stop offset="0" stop-color="hsl(${p.hue} 75% 70%)"/><stop offset="1" stop-color="hsl(${(p.hue + 40) % 360} 70% 48%)"/></linearGradient>
    <clipPath id="${id}c"><rect width="100" height="100" rx="22"/></clipPath></defs>
  <g clip-path="url(#${id}c)"><rect width="100" height="100" fill="url(#${id})"/>
  <circle cx="82" cy="18" r="22" fill="#fff" opacity=".12"/><circle cx="12" cy="92" r="26" fill="#000" opacity=".07"/>`);

  // hair behind the head
  const back = {
    long: `M29 44 C27 20 73 20 71 44 L74 84 C62 90 38 90 26 84 Z`,
    wavy: `M29 44 C27 20 73 20 71 44 C76 56 70 64 75 74 C70 86 30 86 25 74 C30 64 24 56 29 44 Z`,
    bob: `M29 43 C27 21 73 21 71 43 L72 62 C66 67 34 67 28 62 Z`,
    ponytail: `M66 34 C82 38 84 60 74 74 C75 58 71 46 63 41 Z`,
    bun: `M50 21 m-8.5 0 a8.5 8 0 1 0 17 0 a8.5 8 0 1 0 -17 0`,
  }[p.h];
  if (back) out.push(`<path d="${back}" fill="${hair}"/>`);

  // body + outfit
  out.push(`<path d="M12 100 C14 77 31 69 50 69 C69 69 86 77 88 100 Z" fill="${cloth}"/>`);
  out.push(`<path d="M43 58 h14 v13 c0 4 -14 4 -14 0 Z" fill="${skinD}"/>`);
  if (p.o === "blazer") out.push(`<path d="M42 70 L50 86 L58 70 L54 69 L50 77 L46 69 Z" fill="#fff"/><path d="M50 77 l-2.6 4 l2.6 11 l2.6 -11 Z" fill="${_shade(cloth, 60)}"/><path d="M30 76 L42 70 L48 92 Z M70 76 L58 70 L52 92 Z" fill="${clothD}" opacity=".55"/>`);
  if (p.o === "hoodie") out.push(`<path d="M34 72 C38 64 62 64 66 72 C60 76 40 76 34 72 Z" fill="${clothD}"/><path d="M46 76 v10 M54 76 v10" stroke="#fff" stroke-width="1.6" stroke-linecap="round" opacity=".8"/>`);
  if (p.o === "sweater") out.push(`<path d="M41 70 C44 76 56 76 59 70" fill="none" stroke="${clothD}" stroke-width="4" stroke-linecap="round"/><path d="M20 92 h60" stroke="${clothD}" stroke-width="2" opacity=".5"/>`);
  if (p.o === "cardigan") out.push(`<path d="M46 70 L50 100 L54 70" fill="#fff" opacity=".85"/><circle cx="50" cy="84" r="1.3" fill="${clothD}"/><circle cx="50" cy="92" r="1.3" fill="${clothD}"/>`);
  if (p.o === "blouse") out.push(`<path d="M42 70 L50 79 L58 70" fill="none" stroke="${_shade(cloth, 50)}" stroke-width="3" stroke-linejoin="round"/>`);
  if (p.o === "tee") out.push(`<path d="M42 70 C45 74 55 74 58 70" fill="none" stroke="${clothD}" stroke-width="2.5" stroke-linecap="round"/>`);
  if (p.o === "robe") out.push(`<path d="M40 70 L56 100 M60 70 L48 84" stroke="${clothD}" stroke-width="4" stroke-linecap="round"/>`);

  // head
  out.push(`<ellipse cx="33.5" cy="46" rx="3.6" ry="4.6" fill="${skinD}"/><ellipse cx="66.5" cy="46" rx="3.6" ry="4.6" fill="${skinD}"/>`);
  out.push(`<ellipse cx="50" cy="44" rx="16.5" ry="19.5" fill="${skin}"/>`);
  if (p.b) out.push(`<path d="M34.5 47 C36 62 44 66 50 66 C56 66 64 62 65.5 47 C62 56 57 58 50 58 C43 58 38 56 34.5 47 Z" fill="${hair}" opacity=".9"/>`);
  // face
  out.push(`<circle cx="43.5" cy="45" r="1.9" fill="#2a2130"/><circle cx="56.5" cy="45" r="1.9" fill="#2a2130"/>`);
  out.push(`<path d="M40 40.5 q3.5 -2.2 7 0 M53 40.5 q3.5 -2.2 7 0" stroke="${_shade(hair, 10)}" stroke-width="1.5" fill="none" stroke-linecap="round"/>`);
  out.push(`<path d="M45 53.5 Q50 ${p.b ? 56.5 : 57.5} 55 53.5" stroke="#8a3b3b" stroke-width="1.7" fill="none" stroke-linecap="round"/>`);
  if (p.g === "f") out.push(`<circle cx="40" cy="51" r="2.6" fill="#ff7a8a" opacity=".25"/><circle cx="60" cy="51" r="2.6" fill="#ff7a8a" opacity=".25"/>`);

  // hair in front
  const front = {
    short: `M33 41 C32 24 68 24 67 41 C64 33 58 30 50 31 C42 30 36 33 33 41 Z`,
    side: `M32.5 42 C30 21 70 20 67.5 40 C62 31 52 33 40 30 C37 33 34.5 37 32.5 42 Z`,
    quiff: `M33 41 C30 21 45 14 61 19 C71 23 70 33 67 41 C63 31 53 29 44 31 C39 32 35 35 33 41 Z`,
    buzz: `M34 38 C35 26 65 26 66 38 C60 33 40 33 34 38 Z`,
    slick: `M33 40 C32 23 68 22 67 40 C66 33 60 28 46 29 C40 30 35 34 33 40 Z`,
    curly: `M33 41 C29 30 33 22 40 22 C42 17 50 16 54 20 C60 17 68 21 67 29 C71 33 69 38 67 41 C62 32 40 32 33 41 Z`,
    long: `M33 43 C32 25 68 23 67 43 C62 33 50 29 40 35 C37 37 34.5 40 33 43 Z`,
    wavy: `M33 43 C32 25 68 23 67 43 C63 31 52 31 44 33 C39 35 35 38 33 43 Z`,
    bob: `M33 44 C32 24 68 24 67 44 C66 36 60 30 53 30 C47 34 40 33 33 44 Z`,
    ponytail: `M33 41 C32 24 68 24 67 41 C62 32 52 29 42 31 C38 33 35 36 33 41 Z`,
    bun: `M33 41 C32 25 68 25 67 41 C62 33 54 30 50 30 C46 30 38 33 33 41 Z`,
  }[p.h] || "";
  if (front) out.push(`<path d="${front}" fill="${hair}"/><path d="${front}" fill="none" stroke="${hairL}" stroke-width=".8" opacity=".5"/>`);
  if (p.h === "curly") out.push(`<g fill="${hairL}" opacity=".35"><circle cx="42" cy="25" r="2"/><circle cx="52" cy="22" r="2"/><circle cx="61" cy="26" r="2"/></g>`);

  // accessories
  if (p.a === "glasses") out.push(`<g fill="none" stroke="#1b1b24" stroke-width="1.5"><rect x="37.5" y="41" width="11" height="8" rx="3"/><rect x="51.5" y="41" width="11" height="8" rx="3"/><path d="M48.5 44.5 h3"/></g>`);
  if (p.a === "headphones" || p.a === "headset") {
    out.push(`<path d="M31 46 C29 18 71 18 69 46" fill="none" stroke="#20232e" stroke-width="3.6" stroke-linecap="round"/>`);
    out.push(`<rect x="27" y="40" width="8" height="13" rx="3.5" fill="#20232e"/><rect x="65" y="40" width="8" height="13" rx="3.5" fill="#20232e"/>`);
    out.push(`<rect x="28.5" y="42" width="5" height="9" rx="2.5" fill="${cloth}"/><rect x="66.5" y="42" width="5" height="9" rx="2.5" fill="${cloth}"/>`);
    if (p.a === "headset") out.push(`<path d="M31 51 C33 60 39 60 43 58" fill="none" stroke="#20232e" stroke-width="2" stroke-linecap="round"/><circle cx="44" cy="57.6" r="2.2" fill="#20232e"/>`);
  }
  if (p.a === "earrings") out.push(`<circle cx="33.5" cy="53" r="1.8" fill="#ffd166"/><circle cx="66.5" cy="53" r="1.8" fill="#ffd166"/>`);
  out.push(`</g></svg>`);
  return out.join("");
}
