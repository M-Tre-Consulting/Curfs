// Curfs AI nel player della TV: una riga accanto al titolo.
//
// Quando si mette in pausa, il server (tv/server/curfs-ai.py, dietro /ai/ su
// nginx) guarda il punto esatto (sottotitoli, audio degli ultimi minuti,
// fotogrammi, trama da TVmaze/Wikipedia) e chiede a Gemini una frase breve con
// emoji, un colore e uno stile (testo colorato, sottolineato o evidenziato).
// Mentre pensa: scintilla che pulsa e tre puntini; poi le parole entrano una
// alla volta.
//
// Per non chiamarlo di continuo: una frase vale per 10 minuti di video da dove
// è nata. Pause dentro quel tratto mostrano la stessa frase; dopo (o saltando
// lontano) alla pausa successiva se ne crea una nuova. L'ultima frase di ogni
// episodio e le precedenti (per non ripetersi) restano sulla TV in localStorage.

import { t, lang } from './i18n.js';

const WINDOW = 600;          // secondi di video coperti da una frase
const START_DELAY = 450;     // una pausa toccata per sbaglio e subito tolta non costa niente
const EMOJI_CDN = 'https://cdn.jsdelivr.net/gh/jdecked/twemoji@15.1.0/assets/svg/';

let disabled = false;        // server senza chiave (o senza Curfs AI): niente chip per questa sessione
let checked = null;

/** Una volta per sessione: il server ha Curfs AI e la chiave? */
function check() {
  if (!checked) {
    checked = fetch('/ai/health', { cache: 'no-store' })
      .then((r) => (r.ok ? r.json() : null))
      .then((j) => { if (!j || !j.key) disabled = true; })
      .catch(() => { disabled = true; });
  }
  return checked;
}

function load(id) {
  try { return JSON.parse(localStorage.getItem('curfs.ai.' + id)) || {}; } catch { return {}; }
}
function store(id, value) {
  try { localStorage.setItem('curfs.ai.' + id, JSON.stringify(value)); } catch { /* pazienza */ }
}

function rgba(hex, a) {
  const n = parseInt(hex.slice(1), 16);
  return `rgba(${(n >> 16) & 255}, ${(n >> 8) & 255}, ${n & 255}, ${a})`;
}

/** Emoji come immagini Twemoji: il font della TV potrebbe non averle a colori. */
function emojiNodes(h, text) {
  const out = [];
  const parts = typeof Intl !== 'undefined' && Intl.Segmenter
    ? [...new Intl.Segmenter(undefined, { granularity: 'grapheme' }).segment(text)].map((s) => s.segment)
    : [...text];
  for (const g of parts) {
    if (!/\p{Extended_Pictographic}|\p{Regional_Indicator}/u.test(g)) continue;
    let cps = [...g].map((c) => c.codePointAt(0).toString(16));
    if (!cps.includes('200d')) cps = cps.filter((c) => c !== 'fe0f');
    const img = h('img', { class: 'p-ai-emo', alt: g, src: EMOJI_CDN + cps.join('-') + '.svg' });
    img.onerror = () => img.replaceWith(h('span', { class: 'p-ai-emo txt' }, g));
    out.push(img);
  }
  return out.slice(0, 2);
}

const SPARK = 'M12 2.5l1.9 5.6a3 3 0 0 0 1.9 1.9l5.7 2-5.7 2a3 3 0 0 0-1.9 1.9L12 21.5l-1.9-5.6a3 3 0 0 0-1.9-1.9L2.5 12l5.7-2a3 3 0 0 0 1.9-1.9z';

/**
 * Crea il chip. `info()` dà cosa si sta guardando:
 * { id, path, kind, show, title, season, episode, episodeTitle, pos, dur }.
 */
export function createAI(h, info) {
  const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
  svg.setAttribute('viewBox', '0 0 24 24');
  const p = document.createElementNS('http://www.w3.org/2000/svg', 'path');
  p.setAttribute('d', SPARK);
  svg.append(p);
  const spark = h('span', { class: 'p-ai-spark' }, svg);
  const body = h('span', { class: 'p-ai-body' });
  const el = h('div', { class: 'p-ai' }, spark, body);

  let shownFor = null;   // id+pos della frase in vista
  let timer = 0;
  let ticket = 0;
  let busy = null;       // id dell'episodio per cui si sta chiedendo

  function setVisible(on) {
    el.classList.toggle('on', on);
    el.parentElement?.classList.toggle('has-ai', on);
  }

  function paintLoading() {
    shownFor = null;
    el.className = 'p-ai on loading';
    el.style.removeProperty('--ai');
    el.style.removeProperty('--ai-bg');
    body.replaceChildren(
      h('span', { class: 'p-ai-wait' }, t('Curfs AI sta guardando la scena')),
      h('span', { class: 'p-ai-dots' }, h('i'), h('i'), h('i')));
    setVisible(true);
  }

  function paintLine(line, key, animate) {
    if (shownFor === key && el.classList.contains('on')) return;
    shownFor = key;
    el.className = `p-ai on ${line.style || 'color'}${animate ? ' fresh' : ''}`;
    el.style.setProperty('--ai', line.color || '#b388ff');
    el.style.setProperty('--ai-bg', rgba(line.color || '#b388ff', 0.24));
    const words = String(line.text || '').split(/\s+/).filter(Boolean);
    const text = h('span', { class: 'p-ai-text' });
    words.forEach((w, i) => {
      const span = h('span', { class: 'w', style: animate ? `animation-delay:${180 + i * 75}ms` : '' }, w);
      text.append(span, ' ');
    });
    if (animate) text.style.setProperty('--line-delay', `${180 + words.length * 75 + 100}ms`);
    body.replaceChildren(...emojiNodes(h, line.emoji || ''), text);
    setVisible(true);
  }

  function hide() {
    shownFor = null;
    setVisible(false);
  }

  /** La frase valida per questo punto, se c'è. */
  function valid(i) {
    const s = load(i.id);
    if (!s.line || typeof s.pos !== 'number') return null;
    return i.pos >= s.pos - 30 && i.pos - s.pos < WINDOW ? s : null;
  }

  /** OSD mostrato o tempo cambiato: frase del tratto, caricamento, o niente. */
  function refresh() {
    const i = info();
    if (!i) { hide(); return; }
    if (busy === i.id) { if (!el.classList.contains('loading')) paintLoading(); return; }
    const s = valid(i);
    if (s) paintLine(s.line, i.id + '@' + s.pos, false); else hide();
  }

  /** Pausa: frase nuova se fuori dal tratto dell'ultima. */
  function onPause() {
    clearTimeout(timer);
    if (disabled) return;
    const i = info();
    if (!i || !(i.dur > 0) || i.pos < 3) return;
    if (valid(i)) { refresh(); return; }
    if (busy) return;
    timer = setTimeout(() => check().then(() => {
      const again = info();
      if (!disabled && again && again.id === i.id && !busy) request(again);
    }), START_DELAY);
  }

  /** Ripartito prima che la richiesta partisse: niente. */
  function onPlay() {
    clearTimeout(timer);
  }

  function request(i) {
    const mine = ++ticket;
    busy = i.id;
    paintLoading();
    const saved = load(i.id);
    const ctrl = typeof AbortController !== 'undefined' ? new AbortController() : null;
    const abort = setTimeout(() => ctrl?.abort(), 70000);
    fetch('/ai/moment', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        path: i.path, kind: i.kind, show: i.show, title: i.title, season: i.season, episode: i.episode,
        episodeTitle: i.episodeTitle, pos: Math.round(i.pos), dur: Math.round(i.dur), lang,
        previous: saved.previous || [],
      }),
      signal: ctrl?.signal,
    })
      .then((res) => {
        if (res.status === 503) disabled = true;
        return res.ok ? res.json() : null;
      })
      .catch(() => null)
      .then((line) => {
        clearTimeout(abort);
        if (busy === i.id) busy = null;
        if (line && line.text) {
          const previous = [...(saved.previous || []), line.text].slice(-6);
          store(i.id, { pos: Math.round(i.pos), line, previous, at: Date.now() });
        }
        if (mine !== ticket) return;
        const now = info();
        if (!now || now.id !== i.id) return;
        if (line && line.text) paintLine(line, i.id + '@' + Math.round(i.pos), true);
        else hide();
      });
  }

  /** Cambio episodio o chiusura: niente frase vecchia, niente richiesta pendente da mostrare. */
  function reset() {
    clearTimeout(timer);
    ticket++;
    busy = null;
    hide();
  }

  check();
  return { el, onPause, onPlay, refresh, reset };
}
