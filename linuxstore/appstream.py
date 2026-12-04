"""Parser AppStream metadat (XML – Flatpak/Fedora/Arch/openSUSE, DEP-11 YAML – Debian/Ubuntu)."""
import os
import gzip
import html
import xml.etree.ElementTree as ET

XML_LANG = "{http://www.w3.org/XML/1998/namespace}lang"
APP_TYPES = ("desktop", "desktop-application", "web-application")


def _open(path):
    if path.endswith(".gz"):
        return gzip.open(path, "rb")
    return open(path, "rb")


def _text_nolang(parent, tag):
    for el in parent.findall(tag):
        if el.get(XML_LANG) in (None, "C"):
            return (el.text or "").strip()
    return ""


def _desc_to_html(desc_el):
    if desc_el is None:
        return ""
    parts = []
    for child in desc_el:
        if child.get(XML_LANG) not in (None, "C"):
            continue
        if child.tag == "p":
            parts.append("<p>" + html.escape("".join(child.itertext()).strip()) + "</p>")
        elif child.tag in ("ul", "ol"):
            items = "".join("<li>" + html.escape("".join(li.itertext()).strip()) + "</li>"
                            for li in child if li.get(XML_LANG) in (None, "C"))
            parts.append(f"<{child.tag}>{items}</{child.tag}>")
    return "".join(parts)


def _resolve_cached(name, width, origin, icon_roots):
    for root in icon_roots:
        root = root.format(origin=origin)
        for sub in (f"{width}x{width}", f"{width}x{width}@2", str(width)):
            p = os.path.join(root, sub, name)
            if os.path.exists(p):
                return p
    return ""


def _pick_icon(comp, origin, icon_roots):
    cached, remote, stock = [], [], ""
    for ic in comp.findall("icon"):
        t = ic.get("type")
        txt = (ic.text or "").strip()
        if not txt:
            continue
        if t == "cached":
            cached.append((int(ic.get("width") or 64), txt))
        elif t == "remote":
            remote.append((int(ic.get("width") or 64), txt))
        elif t == "stock":
            stock = txt
        elif t == "local" and os.path.exists(txt):
            return txt
    for w, name in sorted(cached, key=lambda x: -x[0]):
        p = _resolve_cached(name, w, origin, icon_roots)
        if p:
            return p
    if remote:
        return sorted(remote, key=lambda x: -x[0])[0][1]
    if stock:
        return "theme:" + stock
    return ""


def parse_xml(path, icon_roots):
    """Vrátí seznam slovníků s metadaty aplikací."""
    out = []
    try:
        fh = _open(path)
    except Exception:
        return out
    origin = ""
    try:
        for event, el in ET.iterparse(fh, events=("start", "end")):
            if event == "start" and el.tag == "components":
                origin = el.get("origin", "")
                continue
            if event != "end" or el.tag != "component":
                continue
            if el.get("type", "desktop") not in APP_TYPES:
                el.clear()
                continue
            cid = (el.findtext("id") or "").strip()
            name = _text_nolang(el, "name")
            if not cid or not name:
                el.clear()
                continue
            shots = []
            for sc in el.findall("screenshots/screenshot"):
                imgs = sc.findall("image")
                src = [i for i in imgs if i.get("type") == "source"] or imgs
                if src and src[0].text:
                    shots.append(src[0].text.strip())
            rel = el.find("releases/release")
            dev = _text_nolang(el, "developer_name") or (el.findtext("developer/name") or "").strip()
            homepage = ""
            for u in el.findall("url"):
                if u.get("type") == "homepage":
                    homepage = (u.text or "").strip()
            launch = ""
            for la in el.findall("launchable"):
                if la.get("type") == "desktop-id":
                    launch = (la.text or "").strip()
            out.append({
                "id": cid,
                "name": name,
                "summary": _text_nolang(el, "summary"),
                "description": _desc_to_html(el.find("description")),
                "icon": _pick_icon(el, origin, icon_roots),
                "categories": [c.text for c in el.findall("categories/category") if c.text],
                "developer": dev,
                "license": (el.findtext("project_license") or "").strip(),
                "homepage": homepage,
                "version": rel.get("version", "") if rel is not None else "",
                "screenshots": shots[:6],
                "pkgname": (el.findtext("pkgname") or "").strip(),
                "bundle": (el.findtext("bundle") or "").strip(),
                "launchable": launch,
                "origin": origin,
            })
            el.clear()
    except ET.ParseError:
        pass
    finally:
        fh.close()
    return out


def parse_dep11(path, icon_roots):
    """Debian/Ubuntu DEP-11 YAML (vyžaduje python3-yaml)."""
    try:
        import yaml
    except ImportError:
        return []
    Loader = getattr(yaml, "CSafeLoader", yaml.SafeLoader)
    out = []
    try:
        with _open(path) as fh:
            docs = yaml.load_all(fh, Loader=Loader)
            header = next(docs, {}) or {}
            origin = header.get("Origin", "")
            media = header.get("MediaBaseUrl", "")
            for d in docs:
                if not isinstance(d, dict) or d.get("Type") not in APP_TYPES:
                    continue
                loc = lambda k: (d.get(k) or {}).get("C", "") if isinstance(d.get(k), dict) else ""  # noqa
                icon = ""
                ic = d.get("Icon") or {}
                for c in sorted(ic.get("cached", []) or [], key=lambda x: -int(x.get("width", 0))):
                    icon = _resolve_cached(c.get("name", ""), int(c.get("width", 64)), origin, icon_roots)
                    if icon:
                        break
                if not icon and ic.get("remote"):
                    u = ic["remote"][0].get("url", "")
                    icon = u if u.startswith("http") else (media.rstrip("/") + "/" + u if media else "")
                if not icon and ic.get("stock"):
                    icon = "theme:" + ic["stock"]
                shots = []
                for s in d.get("Screenshots", []) or []:
                    u = (s.get("source-image") or {}).get("url", "")
                    if u:
                        shots.append(u if u.startswith("http") else media.rstrip("/") + "/" + u)
                out.append({
                    "id": d.get("ID", ""), "name": loc("Name"), "summary": loc("Summary"),
                    "description": loc("Description"), "icon": icon,
                    "categories": d.get("Categories", []) or [],
                    "developer": loc("DeveloperName"), "license": d.get("ProjectLicense", ""),
                    "homepage": (d.get("Url") or {}).get("homepage", ""), "version": "",
                    "screenshots": shots[:6], "pkgname": d.get("Package", ""), "bundle": "",
                    "launchable": ((d.get("Launchable") or {}).get("desktop-id") or [""])[0],
                    "origin": origin,
                })
    except Exception:
        pass
    return [a for a in out if a["id"] and a["name"]]
