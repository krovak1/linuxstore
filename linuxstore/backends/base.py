"""Základní rozhraní zdroje aplikací."""


class Op:
    """Operace pro frontu úloh – buď externí příkaz (cmd), nebo Python funkce (func).

    func(log, progress) – log(str), progress(int 0-100 | -1); chybu signalizuje výjimkou.
    """

    def __init__(self, title, cmd=None, func=None, backend=None):
        self.title = title
        self.cmd = cmd
        self.func = func
        self.backend = backend


class Backend:
    id = ""
    label = ""
    color = "#888888"
    live_search = False

    def __init__(self, config):
        self.config = config

    # --- dostupnost
    def available(self):
        return True

    def unavailable_hint(self):
        return ""

    # --- data (volá se z pracovního vlákna)
    def load_catalog(self, log=print):
        return []

    def installed(self):
        """Vrátí dict id -> AppEntry|None pro nainstalované položky."""
        return {}

    def updates(self):
        return set()

    def search(self, query):
        return []

    def origins(self):
        return []

    # --- operace
    def install(self, app):
        raise NotImplementedError

    def remove(self, app):
        raise NotImplementedError

    def update(self, app):
        return None

    def update_all(self):
        return None

    # hromadné operace – vrací [(Op, [apps])]; zdroje mohou slučovat do jednoho příkazu
    def install_many(self, apps):
        return [(self.install(a), [a]) for a in apps]

    def update_many(self, apps):
        return [(self.update(a), [a]) for a in apps]

    def remove_many(self, apps):
        return [(self.remove(a), [a]) for a in apps]

    def launch(self, app):
        return False

    def setup_op(self):
        """Op, která zdroj nainstaluje (když chybí). None = není k dispozici."""
        return None

    def details(self, app):
        """Doplňující údaje načtené až při otevření detailu (dict polí AppEntry)."""
        return None
