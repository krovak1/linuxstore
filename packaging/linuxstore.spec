Name:           linuxstore
Version:        @VERSION@
Release:        1%{?dist}
Summary:        Linux Store - obchod s aplikacemi (Flatpak, Snap, AppImage, RPM, Web)
License:        MIT
BuildArch:      noarch
Source0:        %{name}-%{version}.tar.gz
%if 0%{?suse_version}
Requires:       python3, python3-PyQt6, polkit, xdg-utils
Recommends:     flatpak, python3-PyYAML
%else
Requires:       python3, python3-pyqt6, polkit, xdg-utils
Recommends:     flatpak, appstream-data, python3-pyyaml
%endif

%description
Vlastní správce aplikací s tmavým GUI: Flatpak, Snap, AppImage, systémové balíčky
a webové aplikace na jednom místě, s filtrováním zdrojů, řazením a slučováním duplicit.

%prep
%setup -q

%install
mkdir -p %{buildroot}/opt/linuxstore
cp -r linuxstore %{buildroot}/opt/linuxstore/
find %{buildroot}/opt/linuxstore -name __pycache__ -prune -exec rm -rf {} +
mkdir -p %{buildroot}%{_bindir}
cat > %{buildroot}%{_bindir}/linuxstore <<'L'
#!/bin/sh
PYTHONPATH=/opt/linuxstore exec python3 -m linuxstore "$@"
L
chmod 755 %{buildroot}%{_bindir}/linuxstore
install -Dm644 data/linuxstore.desktop %{buildroot}%{_datadir}/applications/linuxstore.desktop
install -Dm644 data/linuxstore.svg %{buildroot}%{_datadir}/icons/hicolor/scalable/apps/linuxstore.svg

%post
update-desktop-database -q %{_datadir}/applications &>/dev/null || :

%postun
update-desktop-database -q %{_datadir}/applications &>/dev/null || :

%files
/opt/linuxstore
%{_bindir}/linuxstore
%{_datadir}/applications/linuxstore.desktop
%{_datadir}/icons/hicolor/scalable/apps/linuxstore.svg
