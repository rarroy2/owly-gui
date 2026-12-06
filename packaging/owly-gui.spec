%global app_id io.github.rarroy2.OwlyGui
%global ext_uuid owly-gui@rarroy2.github.io

Name:           owly-gui
Version:        0.1.1
Release:        1%{?dist}
Summary:        Ventana GNOME para enviar y recibir archivos con AirDrop

License:        MIT
URL:            https://github.com/rarroy2/owly-gui
Source0:        %{name}-%{version}.tar.gz

BuildArch:      noarch

Requires:       owly >= 0.4.3
Requires:       python3-gobject
Requires:       gtk4
Requires:       libadwaita
Requires:       gnome-shell

%description
Owly-GUI abre una ventana pequeña para enviar y recibir archivos entre un
iPhone y un portátil Linux mediante AirDrop. Usa el comando owly instalado y
su servicio owlyd; no modifica ninguno de los dos.

La radio se enciende al abrir la ventana y se apaga al cerrarla. En las
tarjetas que funcionan en modo exclusivo, la Wi-Fi se desconecta mientras la
radio está activa.

Incluye una extensión de GNOME Shell que añade el botón Owly a Quick Settings.

%prep
%setup -q

%build

%install
install -d %{buildroot}%{_datadir}/owly-gui
cp -a owly_gui %{buildroot}%{_datadir}/owly-gui/
find %{buildroot}%{_datadir}/owly-gui -type d -name __pycache__ -prune -exec rm -rf {} +

install -d %{buildroot}%{_bindir}
cat > %{buildroot}%{_bindir}/owly-gui <<EOF
#!/usr/bin/python3
import sys
sys.path.insert(0, "%{_datadir}/owly-gui")
from owly_gui.app import main
sys.exit(main())
EOF
chmod 0755 %{buildroot}%{_bindir}/owly-gui

install -d %{buildroot}%{_datadir}/applications %{buildroot}%{_datadir}/metainfo
sed "s|^Exec=owly-gui|Exec=%{_bindir}/owly-gui|" \
    data/%{app_id}.desktop > %{buildroot}%{_datadir}/applications/%{app_id}.desktop
install -Dpm0644 data/%{app_id}.metainfo.xml \
    %{buildroot}%{_datadir}/metainfo/%{app_id}.metainfo.xml

install -Dpm0644 data/icons/hicolor/scalable/apps/%{app_id}.svg \
    %{buildroot}%{_datadir}/icons/hicolor/scalable/apps/%{app_id}.svg
install -Dpm0644 data/icons/hicolor/scalable/actions/owly-symbolic.svg \
    %{buildroot}%{_datadir}/icons/hicolor/scalable/actions/owly-symbolic.svg

install -d %{buildroot}%{_datadir}/gnome-shell/extensions/%{ext_uuid}
cp -a extension/. %{buildroot}%{_datadir}/gnome-shell/extensions/%{ext_uuid}/

%post
if [ -x %{_bindir}/gtk-update-icon-cache ]; then
    %{_bindir}/gtk-update-icon-cache -q -t -f %{_datadir}/icons/hicolor 2>/dev/null || :
fi
if [ -x %{_bindir}/update-desktop-database ]; then
    %{_bindir}/update-desktop-database %{_datadir}/applications 2>/dev/null || :
fi

%postun
if [ -x %{_bindir}/gtk-update-icon-cache ]; then
    %{_bindir}/gtk-update-icon-cache -q -t -f %{_datadir}/icons/hicolor 2>/dev/null || :
fi

%files
%license LICENSE
%doc README.md
%{_bindir}/owly-gui
%{_datadir}/owly-gui
%{_datadir}/applications/%{app_id}.desktop
%{_datadir}/metainfo/%{app_id}.metainfo.xml
%{_datadir}/icons/hicolor/scalable/apps/%{app_id}.svg
%{_datadir}/icons/hicolor/scalable/actions/owly-symbolic.svg
%{_datadir}/gnome-shell/extensions/%{ext_uuid}

%changelog
* Sun Dec 06 2026 Raúl Arroyo <raul.arroyo3@alu.uclm.es> - 0.1.1-1
- Soporte para GNOME Shell 51.

* Tue Dec 01 2026 Raúl Arroyo <raul.arroyo3@alu.uclm.es> - 0.1.0-1
- Primera versión: radio al abrir/cerrar, envío, recepción y extensión GNOME.
