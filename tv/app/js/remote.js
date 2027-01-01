// "Ehi Siri, avvia … su Curfs": l'iPhone (Curfs/Siri) lascia la richiesta sul server in
// /media/.curfs/play.json, il servizio server/curfs-siri.py accende la TV e apre Curfs, e
// qui si legge cosa far partire. La TV non scrive niente: ricorda solo l'ultima eseguita.
//
//   { id, title, profile? }   title = nome del titolo nel catalogo, profile = id del profilo

import { MEDIA } from './catalog.js';

const DONE_KEY = 'curfs.remotePlay.done';
const VALID_MS = 3 * 60 * 1000;

/** La richiesta ancora da eseguire, o null. L'età la dà il server: l'orologio della TV può sbagliare. */
async function pending() {
  const res = await fetch(MEDIA + '.curfs/play.json', { cache: 'no-store' });
  if (!res.ok) return null;
  const age = Date.parse(res.headers.get('Date')) - Date.parse(res.headers.get('Last-Modified'));
  if (!(age < VALID_MS)) return null;
  const request = await res.json();
  return request?.id && request.title && request.id !== localStorage.getItem(DONE_KEY) ? request : null;
}

/** Controlla subito e poi ogni 2 s; `run(request)` fa partire il titolo. */
export function watchRemotePlay(run) {
  let busy = false;
  const check = async () => {
    if (busy || document.visibilityState !== 'visible') return;
    busy = true;
    try {
      const request = await pending();
      if (request) {
        localStorage.setItem(DONE_KEY, request.id); // una volta sola, anche se qualcosa va storto
        await run(request);
      }
    } catch { /* server che non risponde: si riprova */ } finally { busy = false; }
  };
  check();
  setInterval(check, 2000);
}
