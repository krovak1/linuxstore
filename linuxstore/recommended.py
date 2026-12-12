"""Doporučené „must-have“ aplikace (pořadí = důležitost) a výpočet doporučeného skóre.

Každý řádek = jedna aplikace, aliasy oddělené „|“: název (porovnává se bez mezer a znaků),
Flatpak ID, ID balíčku, winget ID, Chocolatey ID…
"""
import re

LINUX = """
firefox|org.mozilla.firefox|mozillafirefox
googlechrome|com.google.chrome|google-chrome-stable|chrome
chromium|org.chromium.chromium|chromiumbrowser
brave|bravebrowser|com.brave.browser|brave-browser
libreoffice|org.libreoffice.libreoffice|libreoffice-writer|libreofficewriter
thunderbird|org.mozilla.thunderbird|mozillathunderbird
vlc|vlcmediaplayer|org.videolan.vlc
obsstudio|com.obsproject.studio|obs-studio|obs
steam|com.valvesoftware.steam
gimp|org.gimp.gimp|gnuimagemanipulationprogram
spotify|com.spotify.client
discord|com.discordapp.discord
visualstudiocode|code|com.visualstudio.code|vscode
telegram|telegramdesktop|org.telegram.desktop|telegram-desktop
kdenlive|org.kde.kdenlive
krita|org.kde.krita
inkscape|org.inkscape.inkscape
audacity|org.audacityteam.audacity
blender|org.blender.blender
onlyoffice|onlyofficedesktopeditors|org.onlyoffice.desktopeditors
bitwarden|com.bitwarden.desktop
keepassxc|org.keepassxc.keepassxc
qbittorrent|org.qbittorrent.qbittorrent
handbrake|fr.handbrake.ghb
lutris|net.lutris.lutris
heroicgameslauncher|com.heroicgameslauncher.hgl|heroic
bottles|com.usebottles.bottles
protonupqt|net.davidotek.pupgui2
signal|signaldesktop|org.signal.signal
zoom|us.zoom.zoom
flatseal|com.github.tchx84.flatseal
mpv|io.mpv.mpv
celluloid|io.github.celluloid_player.celluloid
shotcut|org.shotcut.shotcut
darktable|org.darktable.darktable
obsidian|md.obsidian.obsidian
vscodium|com.vscodium.codium|codium
timeshift
bleachbit|org.bleachbit.bleachbit
syncthing|syncthingtray|com.github.zocker_160.syncthingy
nextcloud|nextclouddesktop|com.nextcloud.desktopclient.nextcloud
calibre|com.calibre_ebook.calibre
okular|org.kde.okular
gwenview|org.kde.gwenview
kdeconnect|org.kde.kdeconnect
rustdesk|com.rustdesk.rustdesk
anydesk|com.anydesk.anydesk
remmina|org.remmina.remmina
virtualbox|oraclevmvirtualbox
boxes|gnomeboxes|org.gnome.boxes
virtmanager|virt-manager|org.virt_manager.virt-manager
gparted
missioncenter|io.missioncenter.missioncenter
extensionmanager|com.mattjakeman.extensionmanager
teamsforlinux|com.github.ismaelmartinez.teams_for_linux
slack|com.slack.slack
element|im.riot.riot
joplin|net.cozic.joplin_desktop
freetube|io.freetubeapp.freetube
stremio|com.stremio.stremio
strawberry|org.strawberrymusicplayer.strawberry
filezilla|org.filezillaproject.filezilla
peazip|io.github.peazip.peazip
transmission|com.transmissionbt.transmission
foliate|com.github.johnfactotum.foliate
kate|org.kde.kate
"""

WINDOWS = """
firefox|mozillafirefox|mozilla.firefox
googlechrome|google.chrome|chrome
brave|brave.brave|bravebrowser
7zip|7zip.7zip
vlc|vlcmediaplayer|videolan.vlc
notepadplusplus|notepad++|notepad++.notepad++
libreoffice|thedocumentfoundation.libreoffice|libreoffice-fresh|libreoffice-still
powertoys|microsoft.powertoys|microsoftpowertoys
adobeacrobatreader|adobereader|adobe.acrobat.reader.64-bit|adobeacrobatreaderdc
everything|voidtools.everything
steam|valve.steam
discord|discord.discord
spotify|spotify.spotify
telegram|telegramdesktop|telegram.telegramdesktop
zoom|zoom.zoom|zoomworkplace
obsstudio|obsproject.obsstudio|obs-studio
gimp|gimp.gimp
visualstudiocode|microsoft.visualstudiocode|vscode
git|git.git
python|python3|python.python.3.12|python.python.3.13
qbittorrent|qbittorrent.qbittorrent
sharex|sharex.sharex
paintnet|dotpdn.paintdotnet|paint.net
irfanview|irfanskiljan.irfanview
klitecodecpackstandard|k-litecodecpackfull|codecguide.k-litecodecpack.standard|k-litecodecpack
audacity|audacity.audacity
handbrake|handbrake.handbrake
thunderbird|mozilla.thunderbird|mozillathunderbird
sumatrapdf|sumatrapdf.sumatrapdf
bitwarden|bitwarden.bitwarden
keepassxc|keepassxcteam.keepassxc
windowsterminal|microsoft.windowsterminal|microsoft-windows-terminal
winscp|winscp.winscp
putty|putty.putty
filezilla|tim.kosse.filezilla|filezilla.client
rufus|rufus.rufus
ventoy|ventoy.ventoy
crystaldiskinfo|crystaldewworld.crystaldiskinfo
hwinfo|realix.hwinfo
cpuz|cpuid.cpu-z
revouninstaller|revouninstaller.revouninstaller
malwarebytes|malwarebytes.malwarebytes
anydesk|anydesk.anydesk
teamviewer|teamviewer.teamviewer
rustdesk|rustdesk.rustdesk
epicgameslauncher|epicgames.epicgameslauncher
goggalaxy|gog.galaxy
greenshot|greenshot.greenshot
nodejs|openjs.nodejs.lts|nodejs-lts|nodejs.install
microsoftteams|microsoft.teams|teams
signal|openwhispersystems.signal|signaldesktop
blender|blenderfoundation.blender|blender.blender
inkscape|inkscape.inkscape
krita|kde.krita
calibre|calibre.calibre
obsidian|obsidian.obsidian
"""


def _norm(s):
    return re.sub(r"[^a-z0-9.+_-]", "", s.lower())


def _keys(text):
    m = {}
    for rank, line in enumerate(l for l in text.strip().splitlines() if l.strip()):
        for alias in line.split("|"):
            a = _norm(alias.strip())
            if a:
                m.setdefault(a, rank)
                m.setdefault(re.sub(r"[^a-z0-9]", "", a), rank)
    return m


_MAPS = {"linux": _keys(LINUX), "windows": _keys(WINDOWS)}


def curated_rank(entry, platform="linux"):
    """Pořadí v doporučeném seznamu (0 = nejdůležitější), nebo None."""
    m = _MAPS[platform]
    pid = entry.id.lower()
    cands = [pid, entry.merge_key, pid.split("/")[-1]]
    if "." in pid:
        last = pid.rsplit(".", 1)[-1]
        if re.sub(r"[^a-z0-9]", "", last) == entry.merge_key:     # org.mozilla.firefox + „Firefox“
            cands.append(last)
    best = None
    for c in cands:
        r = m.get(c)
        if r is None:
            r = m.get(re.sub(r"[^a-z0-9]", "", c))
        if r is not None and (best is None or r < best):
            best = r
    return best
