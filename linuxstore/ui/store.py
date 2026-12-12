"""Centrální úložiště aplikací – načítání zdrojů na pozadí, filtrování, řazení, slučování."""
import time
import html
from PyQt6.QtCore import QObject, QRunnable, QThreadPool, pyqtSignal

from ..backends import create_backends
from ..core import AppEntry, IS_WIN
from ..recommended import curated_rank


class _TaskSig(QObject):
    done = pyqtSignal(object)
    log = pyqtSignal(str)


class Task(QRunnable):
    def __init__(self, fn, *args):
        super().__init__()
        self.fn, self.args = fn, args
        self.sig = _TaskSig()
        self.setAutoDelete(False)

    def run(self):
        try:
            res = self.fn(*self.args, self.sig.log.emit)
        except Exception as e:  # noqa
            self.sig.log.emit(f"Chyba: {e}")
            res = None
        self.sig.done.emit(res)


class AppStore(QObject):
    changed = pyqtSignal()
    log = pyqtSignal(str)
    busy = pyqtSignal(bool)
    updates_checked = pyqtSignal(int)

    def __init__(self, config):
        super().__init__()
        self.config = config
        self.backends = create_backends(config)
        prio = list(config["priority"] or [])
        if any(b not in prio for b in self.backends):
            config["priority"] = prio + [b for b in self.backends if b not in prio]
        self.entries = {}                       # key -> AppEntry
        self.inst = {b: {} for b in self.backends}
        self.ups = {b: {} for b in self.backends}
        self._checking = set()
        self.last_check = 0
        self.pool = QThreadPool()
        self.pool.setMaxThreadCount(5)
        self._tasks = set()
        self._running = 0

    # ------------------------------------------------------------ pomocné
    def enabled(self, bid):
        b = self.backends[bid]
        return self.config["backends"].get(bid, True) and b.available()

    def _start(self, fn, cb, *args):
        t = Task(fn, *args)
        self._tasks.add(t)
        t.sig.log.connect(self.log)

        def fin(res, t=t):
            self._tasks.discard(t)
            self._running -= 1
            cb(res)
            if self._running == 0:
                self.busy.emit(False)
        t.sig.done.connect(fin)
        self._running += 1
        self.busy.emit(True)
        self.pool.start(t)

    # ------------------------------------------------------------ načítání
    def load_all(self):
        self.entries.clear()
        for bid in self.backends:
            if self.enabled(bid):
                self.load_backend(bid)
        self.changed.emit()

    def load_backend(self, bid):
        b = self.backends[bid]

        def work(log):
            log(f"Načítám {b.label}…")
            return b.load_catalog(log), b.installed()

        def done(res):
            if res:
                self._apply(bid, *res)
                self.refresh_updates(bid)
        self._start(work, done)

    def refresh_state(self, bid):
        """Po instalaci/odebrání – znovu načte nainstalované a aktualizace."""
        if bid not in self.backends or not self.enabled(bid):
            return
        b = self.backends[bid]

        def done(inst):
            if inst is not None:
                cat = [e for e in self.entries.values() if e.backend == bid and not e.extra.get("_inst_only")]
                self._apply(bid, cat, inst)
                self.refresh_updates(bid)
        self._start(lambda log: b.installed(), done)

    def refresh_updates(self, bid):
        b = self.backends[bid]
        self._checking.add(bid)

        def done(ups):
            self._checking.discard(bid)
            if isinstance(ups, dict):
                self.ups[bid] = ups
            else:
                self.ups[bid] = {k: "" for k in (ups or [])}
            self._mark_updates(bid)
            if not self._checking:
                self.last_check = time.time()
                self.updates_checked.emit(self.counts()[2])
            self.changed.emit()
        self._start(lambda log: b.updates(), done)

    def check_updates(self):
        """Ruční / automatická kontrola aktualizací ve všech zdrojích."""
        for bid in self.backends:
            if self.enabled(bid):
                self.refresh_updates(bid)

    def is_ignored(self, e):
        return f"{e.backend}:{e.id}" in (self.config["ignored_updates"] or [])

    def set_ignored(self, e, on):
        ign = set(self.config["ignored_updates"] or [])
        (ign.add if on else ign.discard)(f"{e.backend}:{e.id}")
        self.config["ignored_updates"] = sorted(ign)
        self._mark_updates(e.backend)
        self.changed.emit()

    def _mark_updates(self, bid):
        ups = self.ups.get(bid, {})
        matched = set()
        sys_key = None
        for k, e in list(self.entries.items()):
            if e.backend != bid:
                continue
            if e.id == "__system__":
                sys_key = k
                continue
            avail = e.installed and e.id in ups
            if avail:
                matched.add(e.id)
                e.extra["new_version"] = ups[e.id]
            e.extra["ignored"] = avail and self.is_ignored(e)
            e.update = avail and not e.extra["ignored"]
        if sys_key:
            del self.entries[sys_key]
        # systémové balíčky mimo katalog (knihovny, jádro…) – jedna souhrnná položka
        if bid == "native":
            rest = sorted(set(ups) - matched)
            if rest:
                lis = "".join(f"<li>{html.escape(n)} → {html.escape(ups[n])}</li>" for n in rest[:400])
                more = f"<p>… a dalších {len(rest) - 400}</p>" if len(rest) > 400 else ""
                e = AppEntry(backend="native", id="__system__", name="Systémové aktualizace",
                             summary=f"{len(rest)} balíčků (knihovny, jádro, služby…)",
                             description=f"<p>Aktualizace systémových balíčků, které nejsou samostatné "
                                         f"aplikace:</p><ul>{lis}</ul>{more}",
                             icon="theme:system-software-update", origin="systém", installed=True,
                             categories=["Systém"], version=f"{len(rest)} balíčků",
                             extra={"_inst_only": True, "packages": rest})
                e.extra["ignored"] = self.is_ignored(e)
                e.update = not e.extra["ignored"]
                self.entries[e.key] = e

    def _apply(self, bid, catalog, inst):
        for k in [k for k, e in self.entries.items() if e.backend == bid]:
            del self.entries[k]
        self.inst[bid] = inst or {}
        by_id = {}
        for e in catalog:
            e.installed = False
            e.update = False
            self.entries[e.key] = e
            by_id.setdefault(e.id, []).append(e)
        b = self.backends[bid]
        for app_id, ie in (inst or {}).items():
            matches = by_id.get(app_id, [])
            if ie is not None and ie.origin:
                same = [m for m in matches if m.origin == ie.origin]
                matches = same or matches[:1]
            if matches:
                for m in matches:
                    m.installed = True
                    if ie is not None:
                        m.extra.update({k: v for k, v in ie.extra.items() if k in ("scope", "path")})
                        if ie.version:
                            m.extra["installed_version"] = ie.version
                    elif hasattr(b, "installed_version"):
                        m.extra["installed_version"] = b.installed_version(app_id)
            elif ie is not None:
                ie.installed = True
                ie.extra["_inst_only"] = True
                self.entries[ie.key] = ie
        self._mark_updates(bid)
        self._rank(bid)
        self.changed.emit()

    def load_details(self, entry, cb=None):
        b = self.backends.get(entry.backend)
        if not b or entry.extra.get("_details"):
            return
        entry.extra["_details"] = True

        def done(d):
            if d:
                if d.get("description_md"):
                    from PyQt6.QtGui import QTextDocument
                    doc = QTextDocument()
                    doc.setMarkdown(d.pop("description_md"))
                    html = doc.toHtml()
                    html = html[html.find("<body"):] if "<body" in html else html
                    d["description"] = html
                for k, v in d.items():
                    if not v:
                        continue
                    if k in ("name", "icon") and getattr(entry, k):
                        if k == "icon" and entry.icon.startswith("theme:"):
                            entry.icon = v
                        continue
                    setattr(entry, k, v)
            if cb:
                cb(entry)
            self.changed.emit()
        self._start(lambda log: b.details(entry), done)

    def _rank(self, bid):
        """Doporučení: pořadí v ručním seznamu must-have + percentil oblíbenosti v rámci zdroje."""
        plat = "windows" if IS_WIN else "linux"
        ents = [e for e in self.entries.values() if e.backend == bid]
        vals = sorted(e.extra.get("pop_raw") or 0 for e in ents if (e.extra.get("pop_raw") or 0) > 0)
        n = len(vals)
        import bisect
        for e in ents:
            e.extra["rec"] = None if bid == "web" else curated_rank(e, plat)   # web zástupci nejsou „ta“ aplikace
            v = e.extra.get("pop_raw") or 0
            e.extra["pop"] = (bisect.bisect_left(vals, v) + 1) / n if v > 0 and n else 0.0

    def live_search(self, query):
        for bid, b in self.backends.items():
            if not b.live_search or not self.enabled(bid):
                continue

            def done(res, bid=bid):
                if not res:
                    return
                added = False
                for e in res:
                    if e.key not in self.entries:
                        e.installed = e.id in self.inst[bid]
                        e.update = e.installed and e.id in self.ups[bid] and not self.is_ignored(e)
                        self.entries[e.key] = e
                        added = True
                if added:
                    self._rank(bid)
                    self.changed.emit()
            self._start(lambda log, b=b: b.search(query), done)

    # ------------------------------------------------------------ dotazy
    def origins(self):
        """{backend: [origins]} podle skutečně načtených dat."""
        res = {}
        for e in self.entries.values():
            res.setdefault(e.backend, set()).add(e.origin or "—")
        return {k: sorted(v) for k, v in res.items()}

    def alternatives(self, entry):
        mk = entry.merge_key
        return [e for e in self.entries.values() if e.merge_key == mk and e.key != entry.key]

    def query(self, mode="all", category=None, text="", sources=None, sort="relevance",
              merge=True, only_icon=False):
        text = text.strip().lower()
        disabled = set(self.config["disabled_origins"] or [])
        prio = {b: i for i, b in enumerate(self.config["priority"] or [])}
        res = []
        for e in self.entries.values():
            if not self.config["backends"].get(e.backend, True):
                continue
            if f"{e.backend}/{e.origin or '—'}" in disabled:
                continue
            if mode == "installed" and not e.installed:
                continue
            if mode == "updates" and not e.update:
                continue
            if mode == "ignored" and not e.extra.get("ignored"):
                continue
            if e.id == "__system__" and mode not in ("updates", "ignored"):
                continue
            if category and category not in e.categories:
                continue
            if only_icon and not e.icon and mode == "all":
                continue
            if text and text not in e.name.lower() and text not in e.summary.lower() \
                    and text not in e.id.lower():
                continue
            res.append(e)

        # oblíbenost a doporučení skupiny stejných aplikací (napříč zdroji)
        gpop, grec = {}, {}
        for e in self.entries.values():
            mk = e.merge_key
            p = e.extra.get("pop") or 0.0
            if p > gpop.get(mk, 0.0):
                gpop[mk] = p
            r = e.extra.get("rec")
            if r is not None and (mk not in grec or r < grec[mk]):
                grec[mk] = r

        groups = {}
        if merge and mode not in ("updates", "ignored"):
            for e in res:
                groups.setdefault(e.merge_key, []).append(e)
            res = []
            for g in groups.values():
                g.sort(key=lambda x: (not x.installed, prio.get(x.backend, 9), not x.icon))
                if not g[0].icon:                      # ikonu si půjčit z jiného zdroje (winget nemá ikony)
                    donor = next((x.icon for x in g[1:] if x.icon), "")
                    if donor:
                        g[0].icon = donor
                res.append((g[0], len(g) - 1))
        else:
            res = [(e, 0) for e in res]

        for e, _ in res:
            e.extra["rec_show"] = grec.get(e.merge_key)

        def rel(item):
            e = item[0]
            n = e.name.lower()
            mk = e.merge_key
            if text:
                s = 0 if n == text else 1 if n.startswith(text) else 2 if text in n else 3
            else:
                s = 0
            r = grec.get(mk)
            return (s, r if r is not None else 10_000, -round(gpop.get(mk, 0.0), 3),
                    not e.icon, not (e.screenshots or e.description), n)

        def popular(item):
            e = item[0]
            return (-gpop.get(e.merge_key, 0.0), grec.get(e.merge_key, 10_000), e.name.lower())

        keys = {
            "relevance": rel,
            "popular": popular,
            "name": lambda i: i[0].name.lower(),
            "name_desc": lambda i: i[0].name.lower(),
            "source": lambda i: (prio.get(i[0].backend, 9), i[0].origin, i[0].name.lower()),
            "size": lambda i: (-(i[0].size or 0), i[0].name.lower()),
            "installed": lambda i: (not i[0].installed, i[0].name.lower()),
            "sources_count": lambda i: (-i[1], i[0].name.lower()),
        }
        res.sort(key=keys.get(sort, rel), reverse=(sort == "name_desc"))
        return res

    def counts(self):
        inst = upd = 0
        seen_i, seen_u = set(), set()
        for e in self.entries.values():
            if e.installed and (e.backend, e.id) not in seen_i:
                seen_i.add((e.backend, e.id))
                inst += 1
            if e.update and (e.backend, e.id) not in seen_u:
                seen_u.add((e.backend, e.id))
                upd += 1
        return len(self.entries), inst, upd
