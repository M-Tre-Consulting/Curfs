#!/usr/bin/env python3
"""Accende la TV e apre Curfs quando arriva una richiesta da Siri.

L'iPhone scrive `.curfs/play.json` nella cartella dei video (vedi Curfs/Siri); questo
servizio se ne accorge, sveglia la TV e lancia Curfs, che poi legge lo stesso file e fa
partire il titolo (app/js/remote.js).

Usa vidaa-control (MIT, github.com/tombabolewski/vidaa-control) nella stessa cartella.
  curfs-siri.py --pair    abbinamento: chiede il codice mostrato dalla TV
  curfs-siri.py           il servizio
Variabili: CURFS_MEDIA_ROOT, CURFS_TV_HOST, CURFS_TV_MAC, CURFS_TV_APP (curfstv), CURFS_SIRI_DIR.

In standby la TV resta in rete ("fake_sleep"): il Wake-on-LAN non la sveglia, il tasto
POWER sì. POWER però è un interruttore: si manda solo se dice di essere in standby.
"""
import json
import os
import sys
import time
from pathlib import Path

from vidaa import VidaaTV
from vidaa.config import TokenStorage
from vidaa.wol import wake_tv

os.umask(0o077)  # token.json
HOST = os.environ["CURFS_TV_HOST"]
MAC = os.environ["CURFS_TV_MAC"]
APP = os.environ.get("CURFS_TV_APP", "curfstv")
DIR = Path(os.environ.get("CURFS_SIRI_DIR", Path(__file__).resolve().parent))
REQUEST = Path(os.environ.get("CURFS_MEDIA_ROOT", ".")) / ".curfs" / "play.json"
VALID = 120            # s: una richiesta più vecchia non accende più la TV
REFRESH = 24 * 3600    # il permesso della TV scade: lo si rinnova ogni giorno


def log(*parts):
    print(*parts, flush=True)


class TV:
    def __init__(self):
        self.state = {}
        self.apps = []
        self.link = VidaaTV(HOST, mac_address=MAC, use_dynamic_auth=True,
                            storage=TokenStorage(DIR / "token.json"))

    def __enter__(self):
        if not self.link._access_token and not self.link._pending_token_refresh:
            raise RuntimeError("TV non abbinata: curfs-siri.py --pair")
        if not self.link.connect(timeout=4, try_fallback=False):
            raise ConnectionError("la TV non risponde")
        inner = self.link._client.on_message

        def on_message(client, userdata, msg):
            try:
                if msg.topic.endswith("/ui_service/state"):
                    self.state = json.loads(msg.payload)
                elif msg.topic.endswith("/applist"):
                    self.apps = json.loads(msg.payload)
                else:
                    inner(client, userdata, msg)
            except ValueError:
                pass

        self.link._client.on_message = on_message
        self.link._client.subscribe("/remoteapp/mobile/broadcast/ui_service/state")
        return self

    def __exit__(self, *_):
        self.link.disconnect()

    def ask(self, action, payload=""):
        self.link._publish(f"/remoteapp/tv/ui_service/{self.link.client_id}/actions/{action}", payload)

    def wait(self, condition, seconds):
        end = time.time() + seconds
        while time.time() < end:
            if condition():
                return True
            time.sleep(0.1)
        return False

    asleep = property(lambda self: "sleep" in str(self.state.get("statetype")))
    in_curfs = property(lambda self: self.state.get("statetype") == "app"
                        and str(self.state.get("name")).lower() == "curfs")

    def open_curfs(self):
        self.ask("gettvstate")
        if not self.wait(lambda: self.state, 4):
            raise RuntimeError("la TV non dice il suo stato")
        if self.asleep:
            self.link.send_key("KEY_POWER")
            if not self.wait(lambda: not self.asleep, 12):
                raise RuntimeError("la TV non si accende")
        if self.in_curfs:
            return
        for _ in range(4):  # appena accesa il primo lancio può perdersi
            self.ask("launchapp", self.entry())
            if self.wait(lambda: self.in_curfs, 4):
                return
        raise RuntimeError("Curfs non si apre")

    def entry(self):
        """La voce di Curfs nell'elenco della TV (in cache: da appena accesa l'elenco tarda)."""
        cache = DIR / "app.json"
        if not cache.exists():
            self.ask("applist")
            self.wait(lambda: self.apps, 8)
            app = next((a for a in self.apps if a.get("appId") == APP), None)
            if not app:
                raise RuntimeError(f"app {APP} non trovata sulla TV")
            cache.write_text(json.dumps({k: app[k] for k in ("appId", "name", "url", "urlType", "storeType") if k in app}))
        return json.loads(cache.read_text())


def handle():
    end = time.time() + 40
    while True:
        try:
            with TV() as tv:
                tv.open_curfs()
                return log("Curfs aperto sulla TV")
        except ConnectionError as e:  # standby profondo o rete
            if time.time() > end:
                raise
            log(e, "- provo a svegliarla")
            wake_tv(MAC)
            time.sleep(1)


def mtime():
    try:
        return REQUEST.stat().st_mtime
    except OSError:
        return 0


def serve():
    seen, renewed = mtime(), time.time()
    if time.time() - seen < VALID:
        seen = 0  # arrivata mentre il servizio ripartiva
    log("in ascolto su", REQUEST)
    while True:
        now = mtime()
        if now != seen:
            seen = now
            if time.time() - now < VALID:
                try:
                    log("richiesta:", json.loads(REQUEST.read_text()).get("title"))
                    handle()
                except Exception as e:
                    log("ERRORE:", e)
        elif time.time() - renewed > REFRESH:
            renewed = time.time()
            try:
                with TV() as tv:
                    log("permesso rinnovato:", tv.link.refresh_token())
            except Exception as e:
                renewed -= REFRESH - 1800  # TV staccata: riprova tra mezz'ora
                log("rinnovo non riuscito:", e)
        time.sleep(0.5)


def pair():
    link = VidaaTV(HOST, mac_address=MAC, use_dynamic_auth=True, storage=TokenStorage(DIR / "token.json"))
    if not link.connect(timeout=6):
        sys.exit("la TV non risponde")
    link.start_pairing()
    ok = link.authenticate(input("Codice sulla TV (accesa): ").strip())
    time.sleep(3)
    link.disconnect()
    sys.exit(0 if ok else "codice rifiutato")


if __name__ == "__main__":
    pair() if "--pair" in sys.argv else serve()
