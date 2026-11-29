/* Planning de la troupe — application web (aucune dépendance).
 *
 * Données : data/<personne>/<AAAA-MM>.enc.json, chiffrées (voir tools/crypto_tool.py).
 * Déchiffrement : mot de passe -> PBKDF2 -> AES-GCM -> clé privée RSA-OAEP -> clé AES du fichier.
 */
'use strict';

const PEOPLE = [
  { id: 'gregoire', name: 'Grégoire', cls: 'g', none: 'Pas de poste au planning' },
  { id: 'camille', name: 'Camille', cls: 'c', none: 'Pas de poste au planning' },
  { id: 'suzanne', name: 'Suzanne', cls: 's', none: 'Pas de crèche' },
];
const JOURS = ['lundi', 'mardi', 'mercredi', 'jeudi', 'vendredi', 'samedi', 'dimanche'];
const MOIS = ['janvier', 'février', 'mars', 'avril', 'mai', 'juin', 'juillet', 'août', 'septembre', 'octobre', 'novembre', 'décembre'];
const MOIS_C = ['janv.', 'févr.', 'mars', 'avr.', 'mai', 'juin', 'juil.', 'août', 'sept.', 'oct.', 'nov.', 'déc.'];
const PERIOD = { jour: '', matin: 'matin', 'apres-midi': 'après-midi', nuit: 'nuit', '24h': '24 h' };
const HOT = new Set(['garde', 'astreinte']);

const state = {
  view: 'day',
  date: today(),
  hidden: new Set(),
  data: {},          // person -> 'YYYY-MM-DD' -> {e, src, rec}
  manifest: null,
};
const $ = (s) => document.querySelector(s);

/* ---------- Stockage local (préférences, clé) ---------- */
function lsGet(k, d) { try { const v = localStorage.getItem(k); return v === null ? d : JSON.parse(v); } catch { return d; } }
function lsSet(k, v) { try { localStorage.setItem(k, JSON.stringify(v)); } catch { /* ignore */ } }

function idb() {
  return new Promise((res, rej) => {
    const r = indexedDB.open('troupe', 1);
    r.onupgradeneeded = () => r.result.createObjectStore('keys');
    r.onsuccess = () => res(r.result);
    r.onerror = () => rej(r.error);
  });
}
async function keyGet() {
  try {
    const db = await idb();
    return await new Promise((res) => {
      const q = db.transaction('keys').objectStore('keys').get('priv');
      q.onsuccess = () => res(q.result || null); q.onerror = () => res(null);
    });
  } catch { return null; }
}
async function keyPut(k) {
  try {
    const db = await idb();
    await new Promise((res) => { const t = db.transaction('keys', 'readwrite'); t.objectStore('keys').put(k, 'priv'); t.oncomplete = res; t.onerror = res; });
  } catch { /* ignore */ }
}
async function keyDel() {
  try {
    const db = await idb();
    await new Promise((res) => { const t = db.transaction('keys', 'readwrite'); t.objectStore('keys').delete('priv'); t.oncomplete = res; t.onerror = res; });
  } catch { /* ignore */ }
}

/* ---------- Crypto ---------- */
const b64d = (s) => Uint8Array.from(atob(s), (c) => c.charCodeAt(0));

async function getJSON(url) {
  const r = await fetch(url, { cache: 'no-cache' });
  if (!r.ok) throw new Error(`${url} : HTTP ${r.status}`);
  return r.json();
}

async function unlockPrivateKey(password) {
  const keys = await getJSON('crypto/keys.json');
  const enc = keys.privateKeyEnc;
  const base = await crypto.subtle.importKey('raw', new TextEncoder().encode(password), 'PBKDF2', false, ['deriveKey']);
  const aes = await crypto.subtle.deriveKey(
    { name: 'PBKDF2', hash: 'SHA-256', salt: b64d(enc.salt), iterations: enc.iter },
    base, { name: 'AES-GCM', length: 256 }, false, ['decrypt']);
  const der = await crypto.subtle.decrypt({ name: 'AES-GCM', iv: b64d(enc.iv) }, aes, b64d(enc.ct));
  // non extractible : la clé ne peut pas être relue depuis le stockage, seulement utilisée
  return crypto.subtle.importKey('pkcs8', der, { name: 'RSA-OAEP', hash: 'SHA-256' }, false, ['decrypt']);
}

async function decryptBlob(blob, priv) {
  const raw = await crypto.subtle.decrypt({ name: 'RSA-OAEP' }, priv, b64d(blob.k));
  const k = await crypto.subtle.importKey('raw', raw, 'AES-GCM', false, ['decrypt']);
  const pt = await crypto.subtle.decrypt({ name: 'AES-GCM', iv: b64d(blob.iv) }, k, b64d(blob.ct));
  return JSON.parse(new TextDecoder().decode(pt));
}

async function loadAll(priv) {
  state.manifest = await getJSON('data/manifest.json');
  const jobs = [];
  for (const p of PEOPLE) {
    state.data[p.id] = {};
    for (const m of state.manifest.months[p.id] || []) {
      jobs.push(getJSON(`data/${p.id}/${m}.enc.json`)
        .then((b) => decryptBlob(b, priv))
        .then((d) => Object.assign(state.data[p.id], d.days)));
    }
  }
  await Promise.all(jobs);
}

/* ---------- Dates ---------- */
function today() { const d = new Date(); d.setHours(12, 0, 0, 0); return d; }
function iso(d) { return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`; }
function addDays(d, n) { const x = new Date(d); x.setDate(x.getDate() + n); return x; }
function dow(d) { return (d.getDay() + 6) % 7; } // 0 = lundi
function monday(d) { return addDays(d, -dow(d)); }
function sameDay(a, b) { return iso(a) === iso(b); }
function fromIso(s) { const [y, m, d] = s.split('-').map(Number); return new Date(y, m - 1, d, 12); }

/* ---------- Mise en forme ---------- */
function hm(t) { if (!t) return ''; const [h, m] = t.split(':'); return m === '00' ? `${+h}h` : `${+h}h${m}`; }
function hours(e, long) {
  if (!e.start && !e.end) return '';
  const overnight = e.start && e.end && e.end <= e.start;
  if (overnight) return `${hm(e.start)} → ${hm(e.end)}${long ? ' le lendemain' : ''}`;
  return `${hm(e.start) || '?'}–${hm(e.end) || '?'}`;
}

function shortCode(e) {
  const p = { matin: ' m', 'apres-midi': ' ap', nuit: ' nuit' }[e.period] || '';
  switch (e.type) {
    case 'creche': return hours(e) || 'Crèche';
    case 'garde': return e.label.includes('pédia') ? 'G. péd' : 'Garde';
    case 'astreinte': return 'Astr.';
    case 'conge': return 'Congé';
    case 'repos': return 'Repos';
    case 'ferme': return 'Fermée';
    case 'absent': return 'Absente';
    case 'cours': return 'Cours' + p;
    case 'bloc': return e.label.replace('Bloc ', 'B') + p;
    case 'rea': return e.label.replace('Réa ', 'R') + p;
    case 'consult': return 'Cs' + p;
    default: return e.label + p;
  }
}
function tagText(e) {
  return { rea: 'Réa', bloc: 'Bloc', garde: 'Garde', astreinte: 'Astreinte', consult: 'Consult', radio: 'Radio',
    soins: 'Soins', cours: 'Cours', conge: 'Congé', repos: 'Repos', creche: 'Crèche', ferme: 'Fermée',
    absent: 'Absente', autre: 'Autre' }[e.type] || e.type;
}
function esc(s) { return String(s).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c])); }

function dayInfo(pid, d) { return state.data[pid] && state.data[pid][iso(d)]; }
function visible() { return PEOPLE.filter((p) => !state.hidden.has(p.id)); }

/* ---------- Vues ---------- */
function renderDay() {
  const d = state.date;
  const cards = visible().map((p) => {
    const info = dayInfo(p.id, d);
    let body;
    if (!info) body = '<div class="nodata">Planning pas encore reçu pour ce jour</div>';
    else if (!info.e.length) body = `<div class="empty">${p.none}</div>`;
    else {
      body = info.e.map((e) => {
        const sub = [PERIOD[e.period || 'jour'], hours(e, true), e.note].filter(Boolean).join(' · ');
        return `<div class="entry"><span class="tag${HOT.has(e.type) ? ' hot' : ''}">${esc(tagText(e))}</span>
          <div><div class="main">${esc(e.type === 'creche' ? `Crèche ${hours(e)}` : e.label)}</div>
          ${sub && e.type !== 'creche' ? `<div class="sub">${esc(sub)}</div>` : ''}</div></div>`;
      }).join('');
    }
    const src = info ? `<div class="src">Source : ${esc(info.src)}</div>` : '';
    return `<article class="card ${p.cls}"><h2><span class="av">${p.name[0]}</span><span class="who">${p.name}</span></h2>${body}${src}</article>`;
  }).join('');
  return `<div class="cards">${cards}</div>`;
}

function summary(p, d) {
  const info = dayInfo(p.id, d);
  if (!info) return '<span class="txt none">—</span>';
  if (!info.e.length) return `<span class="txt none">${p.id === 'suzanne' ? 'pas de crèche' : 'pas de poste'}</span>`;
  return `<span class="txt">${info.e.map((e) => {
    const t = e.type === 'creche' ? `Crèche ${hours(e)}`
      : HOT.has(e.type) ? e.label
      : e.label + (hours(e) ? ` ${hours(e)}` : PERIOD[e.period || 'jour'] ? ` (${PERIOD[e.period]})` : '');
    return HOT.has(e.type) ? `<b class="hot">${esc(t)}</b>` : esc(t);
  }).join(' + ')}</span>`;
}

function renderWeek() {
  const start = monday(state.date);
  const t = today();
  let html = '<div class="week">';
  for (let i = 0; i < 7; i++) {
    const d = addDays(start, i);
    const lines = visible().map((p) => `<div class="wl ${p.cls}"><span class="pdot"></span>${summary(p, d)}</div>`).join('');
    html += `<div class="wday${sameDay(d, t) ? ' today' : ''}${i >= 5 ? ' weekend' : ''}" data-go="${iso(d)}">
      <div class="wdate"><div class="dn">${JOURS[i].slice(0, 3)}.</div><div class="dd">${d.getDate()}</div></div>
      <div class="wlines">${lines}</div></div>`;
  }
  return html + '</div>';
}

function renderMonth() {
  const d = state.date;
  const first = new Date(d.getFullYear(), d.getMonth(), 1, 12);
  const start = monday(first);
  const t = today();
  let cells = '';
  for (let i = 0; i < 42; i++) {
    const x = addDays(start, i);
    if (i >= 35 && x.getMonth() !== d.getMonth()) break;
    const bars = visible().map((p) => {
      const info = dayInfo(p.id, x);
      if (!info || !info.e.length) return '';
      return info.e.map((e) => `<div class="bar ${p.cls}${HOT.has(e.type) ? ' hot' : ''}${e.type === 'creche' ? ' wrap' : ''}" title="${esc(p.name + ' : ' + e.label)}">${esc(shortCode(e))}</div>`).join('');
    }).join('');
    cells += `<div class="mcell${x.getMonth() !== d.getMonth() ? ' out' : ''}${sameDay(x, t) ? ' today' : ''}" data-go="${iso(x)}">
      <div class="num">${x.getDate()}</div>${bars}</div>`;
  }
  const head = JOURS.map((j) => `<div>${j.slice(0, 3)}</div>`).join('');
  const legend = visible().map((p) => `<span><span class="dot ${p.cls}" style="display:inline-block;width:8px;height:8px;border-radius:50%"></span> ${p.name}</span>`).join('')
    + '<span>B = bloc · R = réa · Cs = consult · m / ap = matin / après-midi</span>';
  return `<div class="month"><div class="mhead">${head}</div><div class="mgrid">${cells}</div></div><div class="legend">${legend}</div>`;
}

function periodLabel() {
  const d = state.date;
  if (state.view === 'day') return `${JOURS[dow(d)]} ${d.getDate()} ${MOIS[d.getMonth()]}${d.getFullYear() !== today().getFullYear() ? ' ' + d.getFullYear() : ''}`;
  if (state.view === 'week') {
    const a = monday(d), b = addDays(a, 6);
    return a.getMonth() === b.getMonth()
      ? `${a.getDate()} – ${b.getDate()} ${MOIS[b.getMonth()]}`
      : `${a.getDate()} ${MOIS_C[a.getMonth()]} – ${b.getDate()} ${MOIS_C[b.getMonth()]}`;
  }
  return `${MOIS[d.getMonth()]} ${d.getFullYear()}`;
}

function render() {
  document.querySelectorAll('.seg button').forEach((b) => b.setAttribute('aria-selected', String(b.dataset.view === state.view)));
  document.querySelectorAll('.chip').forEach((b) => b.setAttribute('aria-pressed', String(!state.hidden.has(b.dataset.person))));
  $('#period-label').textContent = periodLabel();
  $('#view').innerHTML = { day: renderDay, week: renderWeek, month: renderMonth }[state.view]();
  if (state.manifest && state.manifest.updated) {
    const u = new Date(state.manifest.updated);
    $('#updated').textContent = `Données mises à jour le ${u.toLocaleDateString('fr-FR')} à ${u.toLocaleTimeString('fr-FR', { hour: '2-digit', minute: '2-digit' })}`;
  }
}

function move(n) {
  const d = state.date;
  if (state.view === 'day') state.date = addDays(d, n);
  else if (state.view === 'week') state.date = addDays(d, 7 * n);
  else state.date = new Date(d.getFullYear(), d.getMonth() + n, 1, 12);
  render();
}

/* ---------- Démarrage ---------- */
function bindUI() {
  document.querySelectorAll('.seg button').forEach((b) => b.addEventListener('click', () => {
    state.view = b.dataset.view; lsSet('view', state.view); render();
  }));
  document.querySelectorAll('.chip').forEach((b) => b.addEventListener('click', () => {
    const id = b.dataset.person;
    state.hidden.has(id) ? state.hidden.delete(id) : state.hidden.add(id);
    lsSet('hidden', [...state.hidden]); render();
  }));
  $('#prev').addEventListener('click', () => move(-1));
  $('#next').addEventListener('click', () => move(1));
  $('#today').addEventListener('click', () => { state.date = today(); render(); });
  $('#period-label').addEventListener('click', () => { state.date = today(); render(); });
  $('#view').addEventListener('click', (ev) => {
    const el = ev.target.closest('[data-go]');
    if (!el) return;
    state.date = fromIso(el.dataset.go); state.view = 'day'; lsSet('view', 'day'); render();
    window.scrollTo({ top: 0 });
  });
  // balayage gauche / droite
  let x0 = null, y0 = null;
  const v = $('#view');
  v.addEventListener('touchstart', (e) => { x0 = e.touches[0].clientX; y0 = e.touches[0].clientY; }, { passive: true });
  v.addEventListener('touchend', (e) => {
    if (x0 === null) return;
    const dx = e.changedTouches[0].clientX - x0, dy = e.changedTouches[0].clientY - y0;
    if (Math.abs(dx) > 60 && Math.abs(dx) > 1.5 * Math.abs(dy)) move(dx < 0 ? 1 : -1);
    x0 = null;
  });
  document.addEventListener('keydown', (e) => {
    if (e.target.tagName === 'INPUT') return;
    if (e.key === 'ArrowLeft') move(-1);
    if (e.key === 'ArrowRight') move(1);
  });
  $('#lock-btn').addEventListener('click', async () => { await keyDel(); location.reload(); });
}

async function showApp(priv) {
  $('#loading').hidden = false;
  await loadAll(priv);
  $('#loading').hidden = true;
  $('#lock').hidden = true;
  $('#app').hidden = false;
  render();
}

async function main() {
  state.view = lsGet('view', 'day');
  if (!['day', 'week', 'month'].includes(state.view)) state.view = 'day';
  state.hidden = new Set(lsGet('hidden', []));
  if (location.hash === '#semaine') state.view = 'week';
  if (location.hash === '#mois') state.view = 'month';
  bindUI();

  if (!window.crypto || !crypto.subtle) {
    $('#loading').textContent = 'Ce navigateur ne permet pas le déchiffrement (HTTPS requis).';
    return;
  }

  const saved = await keyGet();
  if (saved) {
    try { await showApp(saved); return; } catch (e) { console.warn(e); await keyDel(); }
  }
  $('#loading').hidden = true;
  $('#lock').hidden = false;
  $('#pw').focus();
  $('#lock-form').addEventListener('submit', async (ev) => {
    ev.preventDefault();
    const btn = $('#unlock-btn');
    btn.disabled = true; btn.textContent = 'Déchiffrement…'; $('#lock-err').textContent = '';
    try {
      const priv = await unlockPrivateKey($('#pw').value.trim().toLowerCase());
      if ($('#remember').checked) await keyPut(priv);
      await showApp(priv);
    } catch (e) {
      console.warn(e);
      $('#lock-err').textContent = e instanceof DOMException || e.name === 'OperationError'
        ? 'Mot de passe incorrect.' : `Erreur : ${e.message}`;
    } finally {
      btn.disabled = false; btn.textContent = 'Déverrouiller';
    }
  });
}

if ('serviceWorker' in navigator && location.protocol === 'https:') {
  navigator.serviceWorker.register('sw.js').catch(() => {});
}
main();
