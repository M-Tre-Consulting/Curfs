// Curfs TV: Libreria, Server (il catalogo, "Cerca" su iPhone e Mac), scheda serie e player.
// DOM semplice, niente framework: sulla TV conta che sia leggero.

import { loadCatalog, allEpisodes } from './catalog.js';
import * as store from './store.js';
import { posterFor } from './posters.js';
import { listProfiles, avatarURL, normalized } from './profiles.js';
import { t, plural, lang } from './i18n.js';
import { focus, focusFirst, focused, move, setScope } from './focus.js';
import { openPlayer } from './player.js';
import { watchRemotePlay } from './remote.js';

const KEY = {
  LEFT: 37, UP: 38, RIGHT: 39, DOWN: 40, OK: 13, BACK: 8, ESC: 27, BACK_WEBOS: 461, BACK_TIZEN: 10009,
  PLAY: 415, PAUSE: 19, PLAY_PAUSE: 179, STOP: 413, FF: 417, RW: 412,
};

const app = document.getElementById('app');
// lastKey: l'ultimo elemento aperto, per ritrovarlo tornando indietro.
// playingKey: l'ultimo episodio/film aperto nel player (anche se ci si è arrivati
// passando al successivo), per selezionarlo tornando nella scheda.
const state = { catalog: null, profiles: null, tab: 'library', editing: false, error: null, lastKey: null, playingKey: null };
const stack = []; // schermate aperte sopra le schede: { render, onKey?, onClose? }

// ---------- utilità

function h(tag, attrs = {}, ...children) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (v == null || v === false) continue;
    if (k === 'class') el.className = v;
    else if (k.startsWith('on')) el[k.toLowerCase()] = v;
    else if (k === 'dataset') { for (const [dk, dv] of Object.entries(v)) if (dv != null && dv !== false) el.dataset[dk] = dv; }
    else el.setAttribute(k, v === true ? '' : v);
  }
  for (const c of children.flat()) if (c != null && c !== false) el.append(c.nodeType ? c : String(c));
  return el;
}

function fmt(seconds) {
  const s = Math.max(0, Math.floor(seconds || 0));
  const hh = Math.floor(s / 3600);
  const mm = Math.floor((s % 3600) / 60);
  const ss = String(s % 60).padStart(2, '0');
  return hh ? `${hh}:${String(mm).padStart(2, '0')}:${ss}` : `${mm}:${ss}`;
}

const code = (season, number) => `S${String(season).padStart(2, '0')}E${String(number).padStart(2, '0')}`;
const titleById = (id) => state.catalog?.titles.find((t) => t.id === id) || null;

function posterArt(title, cls = 'poster') {
  const box = h('div', { class: cls }, h('div', { class: 'poster-fallback' }, title.name));
  const show = (url) => {
    if (!url) return;
    const img = h('img', { alt: '', decoding: 'async', loading: 'lazy' });
    img.onload = () => box.classList.add('loaded');
    img.src = url;
    box.append(img);
  };
  if (title.poster) show(title.poster);
  else posterFor(title.name, title.kind).then(show);
  return box;
}

// ---------- caricamento catalogo

async function refreshCatalog() {
  const firstLoad = !state.catalog;
  try {
    const catalog = await loadCatalog();
    state.catalog = catalog;
    state.error = null;
    store.cacheCatalog(catalog);
    store.indexCatalog(catalog);
  } catch (e) {
    state.error = t('Il server non risponde. Controlla che la TV sia sulla rete di casa.');
  }
  if (await startProfiles()) return;
  if (stack.length) return;
  renderTabs();
  // Al primo avvio la selezione era rimasta sulle schede (il catalogo non
  // c'era ancora): ora va sul primo titolo.
  if (firstLoad && state.catalog) focusFirst(app.querySelector('main'));
}

/**
 * Il server intanto cambia (download finiti, file tolti) e la TV non si "riavvia" quasi mai:
 * prima il catalogo si leggeva solo all'apertura dell'app e i titoli nuovi non comparivano.
 */
let catalogAt = Date.now();
let updating = null;

function updateCatalog() {
  if (!updating) {
    updating = loadCatalog().then((catalog) => {
      catalogAt = Date.now();
      const recovered = !!state.error;
      state.error = null;
      if (!recovered && JSON.stringify(catalog.titles) === JSON.stringify(state.catalog?.titles)) return false;
      state.catalog = catalog;
      store.cacheCatalog(catalog);
      store.indexCatalog(catalog);
      return true;
    }).finally(() => { updating = null; });
  }
  return updating;
}

const playerOpen = () => stack.some((s) => s.player);

/** Ridisegna quello che si vede, se si può (non sopra una finestra di conferma o al player). */
function refreshScreen() {
  const top = stack[stack.length - 1];
  if (top) { if (top.live) top.render(); return; }
  const scroll = app.querySelector('main')?.scrollTop || 0;
  renderTabs();
  const main = app.querySelector('main');
  if (main && scroll) main.scrollTop = scroll;
}

/** Ogni 20 s, e subito quando si torna sull'app: minutaggio e catalogo aggiornati. */
let checking = false;
async function keepFresh(force = false) {
  if (checking || document.visibilityState !== 'visible' || !store.activeProfile() || playerOpen()) return;
  checking = true;
  try {
    const jobs = [];
    if (force || store.pullAge() > 45000) jobs.push(store.pull().catch(() => false));
    if (force || Date.now() - catalogAt > 300000) jobs.push(updateCatalog().catch(() => false));
    if ((await Promise.all(jobs)).some(Boolean) && !playerOpen()) refreshScreen();
  } finally { checking = false; }
}

// ---------- profili (si creano da iPhone/Mac, qui si sceglie soltanto)
// Obbligatori: senza un profilo si vede solo "Chi guarda?".

/**
 * Dopo il catalogo: elenco dei profili e minutaggio di quello scelto.
 * Restituisce true se è aperta la scelta del profilo (niente schede sotto).
 */
async function startProfiles() {
  try {
    state.profiles = await listProfiles();
    state.profilesError = null;
  } catch {
    state.profilesError = t('Non riesco a leggere i profili dal server.');
  }
  const current = store.activeProfile();
  if (current && state.profiles) {
    const fresh = state.profiles.find((p) => p.id === current.id);
    if (!fresh) {
      store.setProfile(null); // cancellato da iPhone/Mac: se ne sceglie un altro
    } else {
      store.refreshProfile(fresh);
      await store.pull().catch(() => {});
    }
  }
  if (store.activeProfile()) return false;
  // Senza profilo (e anche server irraggiungibile: si riprova da lì).
  if (stack[stack.length - 1]?.picker) stack[stack.length - 1].render();
  else openProfilePicker(true);
  return true;
}

function avatar(profile, cls) {
  const box = h('div', { class: cls }, h('span', {}, initials(profile?.name)));
  const url = avatarURL(profile);
  if (url) {
    const img = h('img', { alt: '', decoding: 'async' });
    img.onload = () => box.classList.add('loaded');
    img.src = url;
    box.append(img);
  }
  return box;
}

function initials(name) {
  const letters = String(name || '').split(/\s+/).filter(Boolean).slice(0, 2).map((w) => w[0]).join('');
  return letters ? letters.toUpperCase() : '?';
}

function profileButton() {
  const profile = store.activeProfile();
  if (!profile) return null;
  return h('button', { class: 'f profile-pill', dataset: { key: 'profile' }, onclick: () => openProfilePicker(false) },
    avatar(profile, 'avatar small'), h('span', { class: 'profile-pill-name' }, profile.name));
}

/** `required`: all'avvio senza profilo, Indietro chiude l'app invece di tornare alle schede. */
function openProfilePicker(required) {
  const choose = (profile) => {
    if (profile.id !== store.activeProfile()?.id) {
      store.flush().catch(() => {}); // quello che manca al profilo di prima (se non arriva resta sulla TV)
      store.setProfile(profile);
      state.lastKey = null;
    }
    pop();
    store.pull().catch(() => {}).then(() => { if (!stack.length) renderTabs(); });
  };
  const retry = () => { state.profiles = null; state.profilesError = null; render(); refreshCatalog(); };
  const render = () => {
    const current = store.activeProfile();
    const list = state.profiles || [];
    let body;
    if (!state.profiles && !state.profilesError) {
      body = h('div', { class: 'spinner' });
    } else if (!list.length) {
      body = h('div', { class: 'profiles-empty' },
        h('p', {}, state.profilesError || t('Sul server non c’è ancora nessun profilo.')),
        h('p', {}, t('Crea il tuo dall’app Curfs su iPhone o Mac (in alto nella Libreria), poi riprova.')),
        h('button', { class: 'f pill primary', dataset: { key: 'retry', autofocus: true }, onclick: retry }, t('Riprova')));
    } else {
      body = h('div', { class: 'profile-row' }, list.map((p) => h('button', {
        class: 'f profile', dataset: { key: 'p-' + p.id, autofocus: current?.id === p.id || null },
        onclick: () => choose(p),
      }, avatar(p, 'avatar'), h('div', { class: 'profile-name' }, p.name))));
    }
    app.replaceChildren(h('div', { class: 'profiles' },
      h('h1', {}, t('Chi guarda?')),
      body,
      list.length ? h('p', { class: 'hint' }, t('I profili si creano dall’app Curfs su iPhone o Mac. Riprendi da dove eri rimasto anche lì.')) : null));
    focusFirst(app);
  };
  push({
    picker: true,
    render,
    onKey: (k) => {
      if (!isBack(k)) return false;
      if (required || !store.activeProfile()) window.close();
      else pop();
      return true;
    },
  });
}

// ---------- schede principali (barra a sinistra: Libreria, Server)

const ICONS = {
  library: '<svg viewBox="0 0 24 24"><rect x="3" y="4" width="4" height="16" rx="1.2"/><rect x="9" y="4" width="4" height="16" rx="1.2"/><path d="M15.2 5.4l3.7-1 4 15-3.7 1z"/></svg>',
  search: '<svg viewBox="0 0 24 24"><rect x="3" y="3.5" width="18" height="7" rx="2"/><rect x="3" y="13.5" width="18" height="7" rx="2"/><circle cx="7" cy="7" r="1.3" class="dot"/><circle cx="7" cy="17" r="1.3" class="dot"/></svg>',
};

function renderTabs() {
  const previous = focused()?.dataset.key || state.lastKey;
  const libraryCount = recentTitles().length;
  app.replaceChildren(h('div', { class: 'shell' },
    h('aside', { class: 'side', dataset: { zone: 'nav' } },
      h('div', { class: 'brand' }, 'Curfs'),
      h('nav', { class: 'side-nav' },
        navButton('library', t('Libreria'), state.catalog ? plural(libraryCount, '1 titolo', '{n} titoli') : ''),
        navButton('search', t('Server'), state.catalog ? plural(state.catalog.titles.length, '1 titolo', '{n} titoli') : ''),
        ...extraTabs.map((x) => navButton(x.id, x.label, x.sub?.() || '', x.icon))),
      state.tab === 'library' && libraryCount
        ? h('button', { class: `f pill side-edit ${state.editing ? 'danger' : ''}`, dataset: { key: 'edit' }, onclick: toggleEdit },
          state.editing ? t('Fine') : t('Modifica'))
        : null,
      h('div', { class: 'side-bottom' },
        profileButton(),
        // Firma M-Tre: senza la classe `f`, quindi il telecomando la salta e non si sceglie.
        h('div', { class: 'credit' }, h('img', { src: 'mtre-logo.png', alt: '' }), h('span', {}, 'M-Tre Consulting')))),
    h('main', { class: 'scroll', dataset: { zone: 'main' } }, state.tab === 'library' ? libraryView()
      : (extraTabs.find((x) => x.id === state.tab)?.view() || searchView()))));
  const again = previous && app.querySelector(`.f[data-key="${CSS.escape(previous)}"]`);
  if (again) focus(again);
  else focusFirst(app.querySelector('main'));
  if (!focused()) focusFirst(app);
}

function navButton(tab, label, sub, svg) {
  const icon = h('span', { class: 'nav-icon' });
  icon.innerHTML = ICONS[tab] || svg || '';
  return h('button', {
    class: `f nav-item ${state.tab === tab ? 'active' : ''}`, dataset: { key: 'tab-' + tab },
    onclick: () => { openTab(tab); toContent(); },
  }, icon, h('span', { class: 'nav-text' }, h('span', { class: 'nav-label' }, label), sub && h('span', { class: 'nav-sub' }, sub)));
}

function openTab(tab) {
  if (state.tab !== tab) state.mainKey = null;
  state.tab = tab;
  state.editing = false;
  renderTabs();
}

function toggleEdit() {
  state.editing = !state.editing;
  renderTabs();
}

function libraryIdsWithTitles() {
  return store.libraryIds().map(titleById).filter(Boolean);
}

const recencyOf = (t) => store.lastPlayed(t.kind === 'series' ? allEpisodes(t).map((e) => e.id) : [t.id])?.at || 0;

/**
 * Contenuti recenti (2026-11-28, come su iPhone e Mac): i titoli della
 * libreria già guardati, dal più recente. Quelli solo aggiunti e mai aperti
 * stanno su Server; quelli tolti dal server non ci sono (sono nel catalogo).
 */
function recentTitles() {
  return libraryIdsWithTitles()
    .filter((t) => recencyOf(t) > 0)
    .sort((a, b) => recencyOf(b) - recencyOf(a));
}

/** Libreria: Continua a guardare, Contenuti recenti, da scoprire sul server. */
function libraryView() {
  if (!state.catalog) return loadingView();
  const titles = recentTitles();
  if (!titles.length) {
    const suggestions = suggestedTitles(6);
    return h('div', {},
      h('div', { class: 'empty' },
        h('h2', {}, t('Non hai ancora guardato niente')),
        h('p', {}, t('Scegli qualcosa su Server: lo ritrovi qui.')),
        state.error && h('p', { class: 'error' }, state.error)),
      suggestions.length && h('h2', { class: 'section' }, t('Da scoprire sul server')),
      suggestions.length && h('div', { class: 'grid' }, suggestions.map((t) => card(t))));
  }
  if (state.editing) {
    return h('div', {},
      h('p', { class: 'hint' }, t('Premi OK su un titolo per toglierlo dalla libreria.')),
      h('div', { class: 'grid' }, titles.map((t) => card(t, { library: true }))));
  }
  const resume = continueTarget();
  const suggestions = suggestedTitles(6);
  return h('div', {},
    resume && continueHero(resume),
    h('h2', { class: 'section' }, t('Contenuti recenti')),
    h('div', { class: 'grid' }, titles.map((t) => card(t, { library: true }))),
    suggestions.length && h('h2', { class: 'section' }, t('Da scoprire sul server')),
    suggestions.length && h('div', { class: 'grid' }, suggestions.map((t) => card(t))));
}

/**
 * Cosa riprendere all'apertura: l'episodio o il film lasciato a metà più di
 * recente; se l'ultimo episodio era finito, il successivo della serie.
 */
function continueTarget() {
  let best = null;
  for (const title of libraryIdsWithTitles()) {
    const eps = title.kind === 'series' ? allEpisodes(title) : null;
    const last = store.lastPlayed(eps ? eps.map((e) => e.id) : [title.id]);
    if (!last || (best && last.at <= best.last.at)) continue;
    if (eps) {
      const i = eps.findIndex((e) => e.id === last.id);
      const ep = last.done ? eps[i + 1] : eps[i];
      if (ep) best = { title, ep, last, next: last.done };
    } else if (!last.done) {
      best = { title, ep: null, last, next: false };
    }
  }
  return best;
}

function continueHero(c) {
  const p = c.next ? null : c.last;
  const left = p && p.dur ? Math.max(1, Math.round((p.dur - p.pos) / 60)) : 0;
  return h('button', {
    class: 'f hero-card', dataset: { key: 'continue', autofocus: true },
    onclick: () => { state.lastKey = 'continue'; play(c.title, c.ep); },
  },
  posterArt(c.title, 'poster hero-poster'),
  h('div', { class: 'hero-info' },
    h('div', { class: 'hero-label' }, c.next ? t('Prossimo episodio') : t('Continua a guardare')),
    h('div', { class: 'hero-title' }, c.title.name),
    c.ep && h('div', { class: 'hero-sub' }, `${code(c.ep.season, c.ep.number)} · ${c.ep.title}`),
    p?.dur ? h('div', { class: 'hero-bar' }, h('i', { style: `width:${(p.pos / p.dur * 100).toFixed(1)}%` })) : null,
    h('div', { class: 'hero-hint' }, left ? t('▶  OK per riprendere · mancano {n} min', { n: left }) : t('▶  OK per guardarlo'))));
}

/** Titoli del catalogo mai iniziati e non in libreria; l'ordine cambia una volta al giorno. */
function suggestedTitles(count) {
  const day = Math.floor(Date.now() / 86400000);
  const score = (id) => {
    let x = day;
    for (let i = 0; i < id.length; i++) x = (x * 31 + id.charCodeAt(i)) >>> 0;
    return x;
  };
  return (state.catalog?.titles || [])
    .filter((t) => !store.inLibrary(t.id)
      && !store.lastPlayed(t.kind === 'series' ? allEpisodes(t).map((e) => e.id) : [t.id]))
    .sort((a, b) => score(a.id) - score(b.id))
    .slice(0, count);
}

function searchView() {
  if (!state.catalog) return loadingView();
  if (!state.catalog.titles.length) return h('div', { class: 'empty' }, h('h2', {}, t('Nessun video sul server')));
  const series = state.catalog.titles.filter((t) => t.kind === 'series');
  const movies = state.catalog.titles.filter((t) => t.kind === 'movie');
  return h('div', {},
    state.error && h('p', { class: 'error' }, state.error),
    series.length && h('h2', { class: 'section' }, t('Serie TV')),
    series.length && h('div', { class: 'grid' }, series.map((t) => card(t))),
    movies.length && h('h2', { class: 'section' }, t('Film')),
    movies.length && h('div', { class: 'grid' }, movies.map((t) => card(t))));
}

function loadingView() {
  return h('div', { class: 'empty' },
    state.error ? h('p', { class: 'error' }, state.error) : h('div', { class: 'spinner' }));
}

function card(title, { library = false } = {}) {
  const ids = title.kind === 'series' ? allEpisodes(title).map((e) => e.id) : [title.id];
  const last = store.lastPlayed(ids);
  const progress = title.kind === 'movie' && last && !last.done && last.dur ? last.pos / last.dur : 0;
  return h('button', {
    class: `f card ${library && state.editing ? 'editing' : ''}`, dataset: { key: title.id },
    onclick: () => {
      state.lastKey = title.id;
      if (library && state.editing) return confirmRemove(title);
      if (title.kind === 'series') openSeries(title);
      else play(title, null);
    },
  },
  posterArt(title),
  progress > 0 && h('div', { class: 'bar' }, h('i', { style: `width:${(progress * 100).toFixed(1)}%` })),
  !library && store.inLibrary(title.id) && h('span', { class: 'badge' }, '✓'),
  library && state.editing && h('span', { class: 'remove' }, '✕'),
  h('div', { class: 'card-title' }, title.name));
}

function confirmRemove(title) {
  dialog(t('Togliere "{t}" dalla libreria?', { t: title.name }), t('Si toglie dalla libreria del profilo, anche su iPhone e Mac. I video sul server restano.'), [
    { label: t('Rimuovi'), danger: true, action: () => { store.removeFromLibrary(title); if (!recentTitles().length) state.editing = false; renderTabs(); } },
    { label: t('Annulla'), action: () => renderTabs() },
  ]);
}

// ---------- finestra di conferma

function dialog(text, detail, buttons) {
  const layer = h('div', { class: 'dialog-layer' },
    h('div', { class: 'dialog' },
      h('h2', {}, text),
      detail && h('p', {}, detail),
      h('div', { class: 'row' }, buttons.map((b, i) => h('button', {
        class: `f pill ${b.danger ? 'danger' : ''}`, dataset: { autofocus: i === buttons.length - 1 || null },
        onclick: () => { close(); b.action(); },
      }, b.label)))));
  const close = () => { layer.remove(); setScope(null); stack.pop(); };
  stack.push({ onKey: (k) => { if (isBack(k)) { close(); buttons[buttons.length - 1].action(); return true; } return false; } });
  document.body.append(layer);
  setScope(layer);
  focusFirst(layer);
}

// ---------- scheda serie

/** L'episodio da cui riprendere una serie: l'ultimo toccato, o il successivo se era finito. */
function resumeOf(episodes) {
  const last = store.lastPlayed(episodes.map((e) => e.id));
  if (!last) return { ep: episodes[0], label: t('Guarda {c}', { c: code(episodes[0].season, episodes[0].number) }) };
  const i = episodes.findIndex((e) => e.id === last.id);
  if (last.done && episodes[i + 1]) return { ep: episodes[i + 1], label: t('Guarda {c}', { c: code(episodes[i + 1].season, episodes[i + 1].number) }) };
  return { ep: episodes[i], label: t(last.done ? 'Rivedi {c}' : 'Riprendi {c}', { c: code(episodes[i].season, episodes[i].number) }) };
}

function openSeries(title) {
  const screen = { title, season: null, lastKey: null };
  let episodes = allEpisodes(title);
  const resumeTarget = () => resumeOf(episodes);

  // Stagioni in colonna a sinistra, episodi a destra: su/giù tra le stagioni
  // mostra subito i loro episodi (senza OK), destra entra negli episodi.
  let episodesBox = null;
  let seasonTimer = 0;
  const episodeRows = (season) => season.episodes.map((e) => {
    const p = store.progressOf(e.id);
    return h('button', { class: 'f episode', dataset: { key: e.id }, onclick: () => { screen.lastKey = e.id; play(title, { ...e, season: season.number }); } },
      h('span', { class: 'ep-code' }, code(season.number, e.number)),
      h('span', { class: 'ep-title' }, e.title),
      // Barra sempre visibile, come su iPhone: vuota, a metà, o piena viola
      // con la ✓ se l'episodio è finito.
      p?.done
        ? h('span', { class: 'ep-bar done' }, h('i', {}), h('b', {}, '✓'))
        : h('span', { class: 'ep-bar' }, h('i', { style: `width:${p?.dur ? (p.pos / p.dur * 100).toFixed(1) : 0}%` })));
  });
  const showSeason = (number) => {
    clearTimeout(seasonTimer);
    if (screen.season === number) return;
    screen.season = number;
    for (const b of app.querySelectorAll('.season-item')) b.classList.toggle('active', b.dataset.key === 'season-' + number);
    const season = title.seasons.find((s) => s.number === number);
    if (season && episodesBox) { episodesBox.replaceChildren(...episodeRows(season)); episodesBox.scrollTop = 0; }
  };

  const render = () => {
    // Il catalogo può essere stato riletto mentre la scheda era aperta (episodio appena arrivato).
    const fresh = titleById(title.id);
    if (fresh && fresh !== title) { title = fresh; episodes = allEpisodes(title); }
    const scroll = episodesBox?.isConnected ? episodesBox.scrollTop : 0;
    const fromEpisode = screen.lastKey && screen.lastKey !== 'resume';
    const previous = (fromEpisode && state.playingKey) || screen.lastKey || focused()?.dataset.key;
    screen.lastKey = null;
    const target = resumeTarget();
    if (screen.season == null) screen.season = target.ep.season;
    // Tornando dal player su un episodio di un'altra stagione, mostra quella.
    const playing = fromEpisode && episodes.find((e) => e.id === state.playingKey);
    if (playing) screen.season = playing.season;
    const season = title.seasons.find((s) => s.number === screen.season) || title.seasons[0];
    const added = store.inLibrary(title.id);
    app.replaceChildren(h('div', { class: 'detail scroll' },
      h('div', { class: 'hero' },
        posterArt(title, 'poster big'),
        h('div', { class: 'hero-text' },
          h('h1', {}, title.name),
          h('p', { class: 'meta' }, `${plural(title.seasons.length, '1 stagione', '{n} stagioni')} · ${plural(episodes.length, '1 episodio', '{n} episodi')}`),
          h('div', { class: 'row' },
            h('button', { class: 'f pill primary', dataset: { key: 'resume', autofocus: true }, onclick: () => { screen.lastKey = 'resume'; play(title, target.ep); } }, '▶  ' + target.label),
            h('button', {
              class: 'f pill', dataset: { key: 'add' },
              onclick: () => { added ? store.removeFromLibrary(title) : store.addToLibrary(title.id); render(); },
            }, added ? t('✓  In libreria') : t('+  Aggiungi alla libreria'))))),
      h('div', { class: `season-body ${title.seasons.length > 1 ? '' : 'single'}`, dataset: { pin: title.seasons.length > 1 } },
        title.seasons.length > 1 && h('div', { class: 'season-list' }, title.seasons.map((s) => {
          const item = h('button', {
            class: `f season-item ${s.number === season.number ? 'active' : ''}`, dataset: { key: 'season-' + s.number },
            onclick: () => { showSeason(s.number); toEpisodes(); },
          },
          h('span', { class: 'season-name' }, t('Stagione {n}', { n: s.number })),
          h('span', { class: 'season-count' }, plural(s.episodes.length, '1 episodio', '{n} episodi')));
          // Arrivandoci con le frecce: episodi di questa stagione dopo un attimo
          // (scorrendo veloce non si ridisegna a ogni stagione attraversata).
          item.arrive = () => { clearTimeout(seasonTimer); seasonTimer = setTimeout(() => showSeason(s.number), 140); };
          return item;
        })),
        episodesBox = h('div', { class: 'episodes' }, episodeRows(season)))));
    const again = previous && app.querySelector(`.f[data-key="${CSS.escape(previous)}"]`);
    if (scroll) episodesBox.scrollTop = scroll;
    again ? focus(again) : focusFirst(app);
  };

  const activeSeason = () => app.querySelector('.season-item.active');
  // Negli episodi: l'ultimo guardato di quella stagione, sennò il primo.
  const toEpisodes = () => {
    showSeason(Number(focused()?.dataset.key?.slice(7)) || screen.season);
    const season = title.seasons.find((s) => s.number === screen.season);
    const last = season && store.lastPlayed(season.episodes.map((e) => e.id));
    const row = last && episodesBox.querySelector(`.f[data-key="${CSS.escape(last.id)}"]`);
    row ? focus(row) : focusFirst(episodesBox);
  };

  push({
    live: true,
    render,
    onKey: (k) => {
      const f = focused();
      // Su/giù restano nella colonna (stagioni o episodi): solo dalla prima
      // riga si sale ai pulsanti in alto.
      const column = f?.classList.contains('season-item') || f?.classList.contains('episode');
      if (column && (k === KEY.UP || k === KEY.DOWN)) {
        const next = k === KEY.UP ? f.previousElementSibling : f.nextElementSibling;
        if (next) { focus(next); next.arrive?.(); } else if (k === KEY.UP) move('up');
        return true;
      }
      if (k === KEY.RIGHT && f?.classList.contains('season-item')) { toEpisodes(); return true; }
      // Dagli episodi a sinistra: sulla stagione che si sta guardando.
      if (k === KEY.LEFT && f?.classList.contains('episode') && activeSeason()) { focus(activeSeason()); return true; }
      return false;
    },
    onClose: () => clearTimeout(seasonTimer),
  });
}

// ---------- player (player.js)

let opening = false;

async function play(title, episode) {
  if (opening) return;
  // Si riparte dal punto giusto anche se nel frattempo si è andati avanti su iPhone o Mac
  // (al massimo un attimo: se il server non risponde si parte con quello che si sa).
  if (store.pullAge() > 5000) {
    opening = true;
    await Promise.race([store.pull().catch(() => {}), new Promise((r) => setTimeout(r, 1200))]);
    opening = false;
  }
  openPlayer(title, episode, {
    h, fmt, code, push, pop, isBack, state, audioCode, trackName,
    episodes: title.kind === 'series' ? allEpisodes(title) : [],
  });
}

// ---------- avvio a voce da iPhone/HomePod (remote.js)

/** Chiude tutto, passa al profilo chiesto e fa partire il titolo da dove quel profilo era rimasto. */
async function playRequested(request) {
  const find = () => state.catalog?.titles.find((x) => normalized(x.name) === normalized(request.title));
  if (!find()) await updateCatalog().catch(() => {}); // arrivato sul server da poco
  const wanted = request.profile && request.profile !== store.activeProfile()?.id
    ? (state.profiles || await listProfiles().catch(() => [])).find((p) => p.id === request.profile) : null;
  const title = find();
  if (!title || (request.profile && !wanted && request.profile !== store.activeProfile()?.id)) return;
  while (stack.length) { // il player salva il minutaggio (del profilo di prima) chiudendosi
    const top = stack[stack.length - 1];
    if (top.close) top.close(); else stack.pop();
  }
  if (wanted) {
    store.flush().catch(() => {});
    store.setProfile(wanted);
  }
  if (!store.activeProfile()) { openProfilePicker(true); return; }
  await Promise.race([store.pull().catch(() => {}), new Promise((r) => setTimeout(r, 3000))]);
  renderTabs();
  await play(title, title.kind === 'series' ? resumeOf(allEpisodes(title)).ep : null);
}

// ---------- lingue delle tracce audio

const ISO3 = { ita: 'it', eng: 'en', spa: 'es', fra: 'fr', fre: 'fr', deu: 'de', ger: 'de', por: 'pt', jpn: 'ja', rus: 'ru', zho: 'zh', chi: 'zh', kor: 'ko', nld: 'nl', dut: 'nl' };

/** "ita" / "it-IT" / "it" → "it"; vuoto o "und" → "". */
function audioCode(language) {
  const base = String(language || '').toLowerCase().split('-')[0];
  if (!base || base === 'und') return '';
  return ISO3[base] || base;
}

function trackName(track, index) {
  const code = audioCode(track.language);
  let name = '';
  try { if (code) name = new Intl.DisplayNames([lang], { type: 'language' }).of(code) || ''; } catch { /* lingua sconosciuta */ }
  if (name) name = name[0].toLocaleUpperCase() + name.slice(1);
  // Le etichette tecniche che i convertitori lasciano nel file ("SoundHandler") non servono.
  const label = /handler|media file|^sound$/i.test(track.label || '') ? '' : track.label;
  if (label && label !== name) name = name ? `${name} · ${label}` : label;
  return name || t('Traccia {n}', { n: index + 1 });
}

// ---------- pila delle schermate

function push(screen) {
  stack.push(screen);
  screen.render();
}

function pop() {
  stack.pop()?.onClose?.();
  const top = stack[stack.length - 1];
  if (top?.render) top.render();
  else renderTabs();
}

/** Dal contenuto alla barra a sinistra: sulla scheda in cui si è, non su quella più vicina. */
function toNav() {
  const from = focused();
  const main = from?.closest('[data-zone="main"]');
  if (!main) return;
  state.mainKey = from.dataset.key || null;
  const tab = app.querySelector(`[data-key="tab-${state.tab}"]`);
  if (tab) focus(tab);
}

/**
 * Dalla barra al contenuto: dove si era, altrimenti il primo elemento. Da
 * una scheda non aperta (ci si è solo passati sopra) prima la apre.
 */
function toContent() {
  const from = focused();
  if (!from?.closest('[data-zone="nav"]')) return;
  const tab = (from.dataset.key || '').startsWith('tab-') ? from.dataset.key.slice(4) : null;
  if (tab && tab !== state.tab) openTab(tab);
  const main = app.querySelector('main');
  if (!main) return;
  const again = state.mainKey && main.querySelector(`.f[data-key="${CSS.escape(state.mainKey)}"]`);
  if (again) focus(again);
  else focusFirst(main);
}

function isBack(k) {
  return k === KEY.BACK || k === KEY.ESC || k === KEY.BACK_WEBOS || k === KEY.BACK_TIZEN;
}

document.addEventListener('keydown', (e) => {
  const k = e.keyCode;
  if (opening) { e.preventDefault(); return; } // il player sta per aprirsi
  const top = stack[stack.length - 1];
  if (top?.onKey && top.onKey(k)) { e.preventDefault(); return; }
  switch (k) {
    case KEY.LEFT: if (!move('left')) toNav(); break;
    case KEY.RIGHT: if (!move('right')) toContent(); break;
    case KEY.UP:
    case KEY.DOWN:
      // `arrive`: elementi che reagiscono quando ci si passa sopra (le stagioni).
      if (move(k === KEY.UP ? 'up' : 'down')) focused()?.arrive?.();
      break;
    case KEY.OK: focused()?.click(); break;
    default:
      if (!isBack(k)) return;
      if (stack.length) pop();
      else if (state.editing) toggleEdit();
      else if (state.tab !== 'library') { state.tab = 'library'; renderTabs(); }
      else window.close(); // VIDAA: Indietro dalla Libreria chiude l'app
  }
  e.preventDefault();
});

// ---------- schede in più (estensione facoltativa)
// Un file `extensions.js` accanto all'app, se c'è, può aggiungere schede alla barra a sinistra
// (la versione pubblica non ne ha). Riceve gli strumenti dell'app per costruirle.

const extraTabs = [];

function loadExtensions() {
  import('./extensions.js').then((m) => m.install?.({
    h, t, push, pop, focus, focusFirst, focused, isBack, store, dialog,
    isTop: (screen) => stack[stack.length - 1] === screen,
    refreshCatalog: () => updateCatalog().catch(() => false),
    profileId: () => store.activeProfile()?.id || null,
    // un titolo del catalogo del server, per nome: aprirlo (serie) o farlo partire (film)
    // (senza contare maiuscole, punteggiatura e "(anno)" finale; se l'anno c'è da entrambe le parti deve combaciare)
    findInCatalog: (name, kind = null, year = null) => {
      const yearOf = (s) => String(s || '').match(/(?:19|20)\d{2}/)?.[0];
      return state.catalog?.titles.find((x) => {
        if ((kind && x.kind !== kind) || normalized(x.name) !== normalized(name)) return false;
        const mine = x.name.match(/\(((?:19|20)\d{2})\)\s*$/)?.[1];
        return !mine || !yearOf(year) || mine === yearOf(year);
      }) || null;
    },
    playEpisode: (title, id) => { const e = allEpisodes(title).find((x) => x.id === id); if (e) play(title, e); },
    openTitle: (title) => { if (title.kind === 'series') openSeries(title); else play(title, null); },
    addTab: (tab) => { extraTabs.push(tab); if (!stack.length) renderTabs(); },
    rerender: refreshScreen,
  })).catch(() => {});
}

// ---------- avvio

state.catalog = store.cachedCatalog();
store.indexCatalog(state.catalog);
if (!store.libraryIds().length) state.tab = 'search';
if (store.activeProfile()) renderTabs();
else openProfilePicker(true);
refreshCatalog().finally(() => watchRemotePlay(playRequested));
loadExtensions();

// Tornando sull'app (o riaccendendo la TV) il minutaggio può essere cambiato
// su iPhone o Mac.
document.addEventListener('visibilitychange', () => {
  if (document.visibilityState === 'visible') keepFresh(true);
});
setInterval(() => keepFresh(), 20000);
