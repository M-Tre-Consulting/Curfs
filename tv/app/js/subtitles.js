// Sottotitoli nel player della TV.
//
// Il browser della TV non legge le tracce di testo dentro gli mp4: le estrae il
// server (tv/server/curfs-ai.py, /ai/subs) e qui si mostrano sopra il video.
// Spenti di partenza ogni volta che si apre il player; se si accendono restano
// accesi passando all'episodio dopo, nella stessa lingua se c'è.

const TICK = 100; // ms: `timeupdate` arriva ogni 250 ms, troppo poco per stare a tempo

async function getJSON(params) {
  const res = await fetch('/ai/subs?' + new URLSearchParams(params), { cache: 'no-store' });
  if (!res.ok) throw new Error('subs ' + res.status);
  return res.json();
}

export function createSubtitles(h, video) {
  const el = h('div', { class: 'p-subs' });
  let selected = null;  // traccia accesa: { index, lang, forced }
  let wanted = null;    // quella scelta dall'utente, da ritrovare negli episodi dopo
  let cues = [];        // [[inizio, fine, testo], ...] in ordine di inizio
  let shown = '';
  let timer = 0;
  let request = 0;      // le risposte arrivate tardi (altra traccia o altro episodio) si buttano
  let listed = { path: null, promise: null };

  function show(text) {
    if (text === shown) return;
    shown = text;
    el.textContent = text;
  }

  function paint() {
    const time = video.currentTime || 0;
    let lo = 0;
    let hi = cues.length;
    while (lo < hi) { const mid = (lo + hi) >> 1; if (cues[mid][0] <= time) lo = mid + 1; else hi = mid; }
    // Più battute insieme capitano (due che parlano, un cartello): si guardano le ultime iniziate.
    show(cues.slice(Math.max(0, lo - 5), lo).filter((c) => c[1] > time).map((c) => c[2]).join('\n'));
  }

  function clear() {
    request += 1;
    clearInterval(timer);
    cues = [];
    show('');
  }

  function list(path) {
    if (listed.path !== path) {
      const promise = getJSON({ path }).then((j) => j.tracks || []);
      listed = { path, promise };
      promise.catch(() => { if (listed.promise === promise) listed = { path: null, promise: null }; });
    }
    return listed.promise;
  }

  /** Scelta dell'utente: una traccia di `path`, null = spenti. */
  function select(path, track) {
    wanted = track;
    return start(path, track);
  }

  async function start(path, track) {
    clear();
    selected = track;
    if (!track) return;
    const mine = request;
    try {
      const j = await getJSON({ path, track: track.index });
      if (mine !== request) return;
      cues = j.cues || [];
      timer = setInterval(paint, TICK);
      paint();
    } catch (e) {
      if (mine !== request) return;
      selected = null;
      throw e;
    }
  }

  /** Cambio di video: se erano accesi, stessa lingua anche qui (se c'è). */
  async function follow(path) {
    clear();
    selected = null;
    if (!wanted) return;
    const mine = request;
    try {
      const same = (await list(path)).filter((x) => x.lang === wanted.lang);
      if (mine !== request) return;
      await start(path, same.find((x) => x.forced === wanted.forced) || same[0] || null);
    } catch { /* niente sottotitoli: il video va lo stesso */ }
  }

  function stop() {
    clear();
    selected = wanted = null;
  }

  return { el, list, select, follow, stop, get selected() { return selected; } };
}
