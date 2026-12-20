# Linux Store / WinStore 2.0.1

Vlastní obchod s aplikacemi pro Linux (PyQt6, tmavé GUI). Jedno místo pro:

| Zdroj | Odkud bere katalog | Instalace |
|---|---|---|
| **Flatpak** | lokální AppStream data všech remote (flathub, fedora, flathub-beta, kdeapps…) | `flatpak install` (system/user) |
| **Systém** | AppStream metadata distribuce (Fedora, RPM Fusion, Debian/Ubuntu DEP-11, Arch, openSUSE) | `pkexec dnf / apt-get / pacman / zypper` |
| **Snap** | snapd REST API (všechny sekce + živé hledání ve Snap Store) | `snap install` (+ `--classic`) |
| **AppImage** | AppImageHub (~1500 aplikací), stahování z GitHub Releases podle architektury | `~/Applications` + položka v menu |
| **Web aplikace** | vestavěný katalog (WhatsApp, Teams, Outlook, Spotify, Mapy.cz…) + vlastní weby | samostatné okno Chromia/Chrome/Brave/Edge s vlastním profilem a ikonou |

## WinStore – verze pro Windows 10/11 (novinka 1.3)
Stejná aplikace, místo linuxových zdrojů používá **winget** a **Chocolatey**.
- **winget**: celý oficiální katalog (index winget-pkgs), podrobnosti a ikony se dotahují z manifestů při otevření detailu
- **Chocolatey**: ~2000 nejstahovanějších balíčků s ikonami a popisy + živé hledání v celém repozitáři
- **Chocolatey se nainstaluje samo** – při prvním spuštění (jedno potvrzení UAC), nebo při první instalaci balíčku z Chocolatey
- operace Chocolatey běží jako správce (jedno UAC okno na úlohu, hromadná instalace = jedno okno)
- aktualizace z obou zdrojů, ignorování, *Aktualizovat vše*, notifikace v oznamovací oblasti
- instalace ze souboru: **.msi, .exe, .msix/.appx, .nupkg** (tlačítko, nebo přetažení do okna)
- stáhnout: `WinStore-Setup-<verze>.exe` (instalátor) nebo `WinStore-portable-<verze>.zip` z Releases
- sestavení na Windows: `build-windows.bat`, spuštění ze zdrojů: `spustit.bat`

## Instalace ze souboru (Linux)
- **Dvojklik na .rpm / .deb / .flatpakref / .flatpak / .snap** v Dolphinu otevře Linux Store
  (přiřazení se nastaví automaticky při prvním spuštění, ručně v *Nastavení → Vlastní balíčky*)
- Tlačítko **📦 Ze souboru**, nebo soubory přetáhnout myší do okna; víc souborů najednou
- Náhled balíčku: název, verze, popis, závislosti, architektura, stav (nové / aktualizace / už nainstalováno / nekompatibilní)
- Běží jen jedno okno – další otevřené soubory se pošlou do již spuštěného Linux Store
- **Složky s vlastními balíčky** jako zdroj „Vlastní balíčky“ – nejnovější verze, aktualizace, hromadná instalace

| Soubor | Fedora / RHEL | Fedora Atomic | openSUSE | Debian / Ubuntu / Mint / Neon | Arch / Manjaro / EndeavourOS |
|---|---|---|---|---|---|
| .rpm | dnf | rpm-ostree | zypper | přes `alien` | – |
| .deb | přes `alien` | – | přes `alien` | apt (řeší závislosti) | přes `debtap` |
| .pkg.tar.zst | – | – | – | – | pacman -U |
| .flatpakref / .flatpak | flatpak | flatpak | flatpak | flatpak | flatpak |
| .snap | snap --dangerous | snap | snap | snap | snap |
| .AppImage | integrace do menu | ✔ | ✔ | ✔ | ✔ |

## Podporované distribuce
dnf (Fedora, RHEL, Alma, Rocky) · rpm-ostree (Fedora Kinoite/Silverblue) · zypper (openSUSE Tumbleweed/Leap) ·
apt (Debian, Ubuntu, Kubuntu, KDE Neon, Mint) · pacman (Arch, Manjaro, EndeavourOS) + **AUR** přes pamac / paru / yay
(živé hledání v AUR, aktualizace AUR balíčků).

## Funkce
- **Jednotný vzhled se Strážcem, Čističem a Stahovačem** – motivy Tmavý, Světlý, **Mušle** a Šedý, tyrkysově-modrý
  přechod, písmo Inter, postranní panel s logem, ikonami a volbou vzhledu, nové logo. Filtr zdrojů je v Nastavení
  (hned pod Zdroji aplikací), Nastavení je v horní části menu vedle Objevovat / Nainstalované / Aktualizace.
- **Hlídač aktualizací na pozadí** (Linux, jako Discover) – po přihlášení se spustí `linuxstore --tray`, pravidelně
  kontroluje aktualizace ve všech zdrojích (interval z Nastavení, výchozí 6 h), při nových ukáže upozornění
  a ikonu s počtem v oznamovací oblasti; kliknutí otevře stránku Aktualizace. Bez aktualizací je ikona skrytá
  (lze změnit). Zapnutí/vypnutí v Nastavení.
- **Výchozí obchod s aplikacemi** (Linux) – Linux Store se otevře místo Discover / GNOME Software / Pamac
  (nabídka Start, „Spravovat software“, odkazy `appstream://` z webu), dvojklik na .rpm .deb .pkg.tar.zst .flatpakref
  .snap ho otevře a po přihlášení upozorní na aktualizace. Ptá se při prvním spuštění, vrátit jde v Nastavení.
- **Přeinstalace** – instalace stejné verze .rpm / .deb / .pkg.tar.zst balíček přeinstaluje (dřív „Nothing to do“),
  starší verze = downgrade (s potvrzením).
- **Manjaro / Arch** – operace s repozitáři přes **pamac** (když je nainstalovaný), .pkg.tar.zst přes pacman -U,
  **PKGBUILD** ze souboru i z GitHubu se sestaví přes makepkg (závislosti a instalaci potvrdí heslo), AUR přes pamac/paru/yay.
- **GitHub: instalace ze zdrojových kódů** (všechny distribuce) – když vydání nemá balíček (nebo na přání tlačítkem
  *🔧 Sestavit ze zdrojů*): build-rpm.sh / build-deb.sh / PKGBUILD → normální balíček, jinak meson, cmake,
  configure+make, cargo, python (pipx/pip), go, install.sh, Makefile. Chybějící nástroje se doinstalují.
  Režim v Nastavení: hotový balíček → zdroje (výchozí) / jen balíčky / vždy ze zdrojů.
- **Doporučené = opravdu doporučené** – nahoře ručně vybrané must-have aplikace (zvlášť pro Linux a Windows,
  ★ doporučeno), dál podle skutečné oblíbenosti: instalace z Flathubu za poslední měsíc, stažení z Chocolatey,
  hlasy v AUR, hvězdy na GitHubu (u sloučených aplikací se bere nejlepší zdroj). Nové řazení **Nejoblíbenější**.
- **GitHub jako zdroj aplikací** – výchozí jsou všechny repozitáře účtu **krovak1**; přes **＋ GitHub** (nebo Nastavení)
  lze přidat další repozitář (`vlastnik/repo`, URL) nebo celý účet. Z posledního Release se vybere balíček pro tento
  systém (RPM / DEB / Arch / AppImage, na Windows instalátor), funguje instalace, aktualizace i odebrání,
  v detailu je README a novinky vydání. Šetří limit GitHub API (1 dotaz na repozitář, cache 6 h, podmíněné dotazy ETag) a když limit dojde,
  načte vydání přímo z webu GitHubu. Volitelný token zvýší limit API z 60 na 5000 dotazů/h.
- **Odinstalace všech aplikací z RPM / DEB / pacman** – v *Nainstalovaných* je každá aplikace, která má položku
  v nabídce (i vlastní RPM jako NetPanel, aplikace mimo katalog). Před odebráním se ukáže, co dalšího správce
  balíčků smaže (závislosti), a varování u důležitých systémových balíčků.
- **Fajfka na každé kartě** (vlevo dole) → hromadný výběr, lišta dole: *Instalovat vybrané*, *Aktualizovat*, *Odebrat*.
  Balíčky ze stejného zdroje se instalují jedním příkazem (jedno zadání hesla pro dnf/apt).
- **Šipka dolů** (vpravo dole) – jedním klikem začne stahování/instalace; oranžová = aktualizace, zelená ▶ = spustit
- **Správa aktualizací**: verze *stará → nová*, aktualizace vybraných / všech, ruční *Zkontrolovat*,
  automatická kontrola každých N hodin + systémová notifikace, ignorování aktualizací (detail aplikace),
  souhrnná položka *Systémové aktualizace* pro knihovny/jádro mimo katalog
- Mřížka / seznam, kategorie, hledání napříč všemi zdroji (Ctrl+F)
- **Filtr zdrojů** v postranním panelu – zapínání celých zdrojů i jednotlivých repozitářů (flathub vs. fedora apod.)
- Řazení: doporučené, název A→Z / Z→A, podle zdroje, nainstalované nahoře, nejvíce zdrojů, velikost
- **Slučování duplicit** – stejná aplikace z více zdrojů = jedna karta (`+2`), v detailu přepínač zdroje; priorita zdrojů nastavitelná
- Detail: ikona, screenshoty, popis, licence, verze (dostupná i nainstalovaná), web
- Nainstalované, Aktualizace (s tlačítkem *Aktualizovat vše* pro všechny zdroje)
- Fronta úloh s logem, průběhem a přerušením
- Správa Flatpak repozitářů (přidání Flathub/Beta/KDE/GNOME nightly/vlastní, povolení vypnutého Flathubu na Fedoře, odebrání)
- Instalace podpory jedním klikem (flatpak, snapd, appstream-data), import AppImage ze souboru, vlastní webová aplikace

## Spuštění
```bash
sudo dnf install python3-pyqt6 appstream-data   # Fedora
./spustit.sh
```
Instalace do systému: `./install.sh` (do /opt/linuxstore, příkaz `linuxstore`), odinstalace `./uninstall.sh`.

## Balíčky
- `./build-rpm.sh` → `dist/linuxstore-2.0.1-1.noarch.rpm` (potřebuje `rpm-build`)
- `./build-deb.sh` → `dist/linuxstore_2.0.1_all.deb`
- `./build-arch.sh` → balíček pro Arch/Manjaro (`packaging/PKGBUILD`)
- `./nahraj\ na\ git.sh` – nahraje na GitHub (krovak1/linuxstore)

## Data
- nastavení: `~/.config/linuxstore/config.json`
- cache katalogů a ikon: `~/.cache/linuxstore/`
- evidence AppImage a webových aplikací: `~/.local/share/linuxstore/`

Tip: GitHub API má limit 60 dotazů/h; pro hodně AppImage aktualizací nastavte `GITHUB_TOKEN`.

## Řešení potíží
Log: `~/.cache/linuxstore/linuxstore.log` (spuštění, předané soubory, instalační příkazy, chyby).
