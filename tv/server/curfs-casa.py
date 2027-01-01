#!/usr/bin/env python3
"""Curfs nell'app Casa di Apple: un interruttore per ogni titolo del server.

"Ehi Siri, accendi True Detective con Bru" da un HomePod: nessun iPhone di mezzo. Ogni
titolo c'è da solo (profilo già scelto sulla TV) e "con" ogni profilo. L'interruttore scrive
`.curfs/play.json` e torna spento; TV e avvio li fa curfs-siri.py, come per l'app iPhone.

Serve HAP-python (pip install HAP-python). Il codice per aggiungerlo a Casa è nel log.
Variabili: CURFS_MEDIA_ROOT, CURFS_CASA_IP (IP di casa), CURFS_CASA_PORT, CURFS_SIRI_DIR.
"""
import json
import logging
import os
import re
import unicodedata
import uuid
from pathlib import Path

from pyhap.accessory import Accessory, Bridge
from pyhap.accessory_driver import AccessoryDriver
from pyhap.const import CATEGORY_SWITCH
from pyhap.iid_manager import IIDManager

ROOT = Path(os.environ["CURFS_MEDIA_ROOT"])
DIR = Path(os.environ.get("CURFS_SIRI_DIR", Path(__file__).resolve().parent))
VIDEO = {".mp4", ".m4v", ".mov"}
READY_AFTER = 90  # s
LIMIT = 1000
log = logging.getLogger("curfs-casa")


def spoken(name):
    """Nome valido per Casa (lettere, cifre, spazi, apostrofi) e dicibile, senza "(anno)"."""
    name = re.sub(r"\s*\((19|20)\d{2}\)\s*$", "", name).replace("&", " e ").replace("’", "'")
    name = "".join(c if c.isalnum() or c in " '" else " " for c in unicodedata.normalize("NFC", name))
    return " ".join(name.split()).strip("' ")


def titles():
    """Serie (cartelle con dentro dei video) e film (file) nella cartella dei video."""
    found = []
    for entry in sorted(ROOT.iterdir()):
        if entry.name.startswith(".") or ".faststart-tmp." in entry.name:
            continue
        if entry.is_dir():
            if any(f.suffix.lower() in VIDEO for f in entry.rglob("*")):
                found.append(entry.name)
        elif entry.suffix.lower() in VIDEO:
            found.append(entry.stem)
    return found


def profiles():
    return [json.loads(p.read_text()) for p in sorted((ROOT / ".curfs/profiles").glob("*/profile.json"))]


def wanted():
    """{chiave stabile: (nome in Casa, titolo, id profilo o None)}"""
    names, people = titles(), profiles()
    result = {f"|{t}": (spoken(t), t, None) for t in names}
    for p in people:
        result.update({f"{p['id']}|{t}": (f"{spoken(t)} con {spoken(p['name'])}", t, p["id"]) for t in names})
    return dict(list(result.items())[:LIMIT])


def request(title, profile):
    body = {"id": str(uuid.uuid4()), "title": title, **({"profile": profile} if profile else {})}
    target = ROOT / ".curfs/play.json"
    tmp = target.with_name(".play.json.tmp")
    tmp.write_text(json.dumps(body, ensure_ascii=False))
    tmp.chmod(0o644)
    tmp.replace(target)


class StableIDs(IIDManager):
    """Casa riconosce un interruttore dal suo numero: dipende dal titolo, non dall'ordine."""

    def get_iid_for_obj(self, obj):
        service = getattr(obj, "service", None) or obj
        if not isinstance(service.unique_id, int):
            return super().get_iid_for_obj(obj)  # informazioni dell'accessorio: da 1 a 19
        return service.unique_id * 10 + (0 if obj is service else 1 + service.characteristics.index(obj))


class TitleBox(Accessory):
    """Un accessorio solo con dentro gli interruttori: sta in una stanza, e i titoli nuovi ci nascono già."""
    category = CATEGORY_SWITCH

    def __init__(self, driver, aid, pressed):
        super().__init__(driver, "Curfs", aid=aid, iid_manager=StableIDs())
        self.set_info_service(manufacturer="Curfs", model="Titoli", serial_number=f"curfs-{aid}")
        self.pressed = pressed
        self.switches = {}

    def add(self, number, name, target):
        service = self.add_preload_service("Switch", ["Name", "ConfiguredName"], unique_id=number)
        service.configure_char("Name", value=name)
        service.configure_char("ConfiguredName", value=name)
        on = service.get_characteristic("On")

        def switched(value):
            if value:
                self.pressed(number, name, target)
                self.driver.loop.call_later(1.5, on.set_value, False)

        on.setter_callback = switched
        self.switches[number] = service

    def remove(self, number):
        service = self.switches.pop(number)
        self.services.remove(service)
        for obj in (service, *service.characteristics):
            self.iid_manager.remove_obj(obj)


class CurfsBridge(Bridge):
    def __init__(self, driver):
        super().__init__(driver, "Curfs")
        self.set_info_service(manufacturer="Curfs", model="Curfs TV", serial_number="curfs")
        self.ids_file = DIR / "casa-ids.json"
        # Un titolo tiene sempre lo stesso numero: Casa ci lega stanze e scene.
        self.ids = json.loads(self.ids_file.read_text()) if self.ids_file.exists() else {}
        self.shown = {}
        self.waiting = []
        # Casa fa confermare uno per uno gli accessori che trova al collegamento: ci si presenta
        # vuoti e gli interruttori arrivano dopo, da soli (READY_AFTER s dal collegamento).
        self.paired_for = READY_AFTER if driver.state.paired else 0
        if driver.state.paired:
            self.sync()

    def sync(self):
        now = wanted()
        if now == self.shown:
            return False
        for key in [k for k in self.shown if now.get(k) != self.shown[k]]:
            self.box(self.ids[key]).remove(self.ids[key])
        for key, (name, title, profile) in now.items():
            if self.shown.get(key) != now[key]:
                number = self.ids.setdefault(key, max(self.ids.values(), default=1) + 1)
                self.box(number).add(number, name, (title, profile))
        self.shown = now
        self.ids_file.write_text(json.dumps(self.ids, ensure_ascii=False))
        log.info("%d interruttori", len(now))
        return True

    def box(self, number):
        """HomeKit regge 100 servizi per accessorio: oltre 90 numeri se ne apre un altro."""
        aid = 1000 + number // 90
        if aid not in self.accessories:
            self.add_accessory(TitleBox(self.driver, aid, self.pressed))
        return self.accessories[aid]

    def pressed(self, *switch):
        self.waiting.append(switch)
        if len(self.waiting) == 1:
            self.driver.loop.call_later(0.7, self.play)

    def play(self):
        # "Accendi tutto" li accende tutti insieme: non è la richiesta di un titolo.
        pressed, self.waiting = {s[0]: s for s in self.waiting}, []
        if len(pressed) != 1:
            return log.info("ignorati %d interruttori insieme", len(pressed))
        _, name, target = next(iter(pressed.values()))
        log.info("avvio: %s", name)
        request(*target)

    @Accessory.run_at_interval(30)
    async def run(self):
        if not self.driver.state.paired:
            self.paired_for = 0
            return
        if self.paired_for < READY_AFTER:
            self.paired_for += 30
            return
        try:
            if self.sync():
                self.driver.config_changed()
        except OSError as e:  # disco non montato: si tengono quelli di prima
            log.warning("cartella dei video illeggibile: %s", e)


def main():
    logging.basicConfig(level=logging.INFO, format="%(name)s: %(message)s")
    logging.getLogger("pyhap").setLevel(logging.WARNING)
    os.umask(0o077)
    driver = AccessoryDriver(address=os.environ["CURFS_CASA_IP"], port=int(os.environ.get("CURFS_CASA_PORT", 51888)),
                             persist_file=str(DIR / "casa-state.json"))
    if Path(driver.persist_file).exists():
        driver.load()  # prima del ponte: deve sapere se è già collegato a Casa
    driver.add_accessory(CurfsBridge(driver))
    if not driver.state.paired:
        log.info("codice per Casa: %s", driver.state.pincode.decode())
    driver.start()


if __name__ == "__main__":
    main()
