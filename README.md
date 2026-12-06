# Owly-GUI

Una ventana pequeña para [owly](https://github.com/t4t5/owly): AirDrop entre
un iPhone y Linux sin escribir comandos.

El botón **Owly** de Quick Settings abre la ventana. Al abrirla se enciende
la radio y al cerrarla con la X se apaga. Dentro hay dos pestañas:

- **Enviar**: añadir archivos, elegir el iPhone que aparece en la lista y
  enviarlos con barra de progreso.
- **Recibir**: la ventana se queda escuchando; cuando el iPhone manda algo,
  aparece un diálogo para aceptar o rechazar, y los archivos quedan en la
  carpeta elegida.

No es un fork de owly y no modifica su código. Usa el comando `owly` instalado
y su servicio `owlyd`.

## Requisitos

- Fedora con GNOME Shell 45–51 (probado en GNOME 51.1).
- `owly` 0.4.3 o posterior, con `owlyd` funcionando.
- Python 3 con PyGObject, GTK 4 y libadwaita.

```bash
sudo dnf install python3-gobject gtk4 libadwaita
sudo systemctl enable --now owlyd
owly doctor
```

En la tarjeta Intel 9560 (`8086:a370`) que se usó para probarlo, `owly doctor`
dice `exclusive`: mientras la radio está activa, **la Wi-Fi se desconecta**.
La ventana lo avisa con un banner. Al cerrarla, owly y la propia ventana
intentan restaurar la Wi-Fi.

## Instalación

Para el usuario actual, sin root:

```bash
./install.sh
```

Instala en `~/.local`:

- `~/.local/bin/owly-gui`
- `~/.local/share/owly-gui/`
- el lanzador y los iconos
- `~/.local/share/gnome-shell/extensions/owly-gui@rarroy2.github.io/`

Después **cierra sesión y vuelve a entrar** para que GNOME cargue la
extensión. También puedes ejecutar `owly-gui` directamente.

Para instalarlo en `/usr`:

```bash
sudo ./install.sh --system
```

o construir el RPM:

```bash
make rpm
sudo dnf install dist/rpmbuild/RPMS/noarch/owly-gui-*.rpm
```

El RPM no sustituye a `owly`: solo añade `owly-gui`, la extensión y sus
iconos. Puedes seguir actualizando owly con `dnf`.

## Uso

1. Pon el iPhone desbloqueado y AirDrop en **Todos durante 10 minutos**.
2. Pulsa **Owly** en Quick Settings. La ventana mostrará “Encendiendo
   radio…”; en modo exclusivo la Wi-Fi se caerá unos segundos.
3. En **Enviar**, añade archivos, selecciona el iPhone y pulsa **Enviar**.
4. Para recibir, deja la ventana abierta. Cuando el iPhone intente enviar
   algo, aparecerá el diálogo con el remitente, los archivos y una cuenta
   atrás de 15 segundos.
5. Cierra con la X. Se cancela lo que esté en curso, se apaga la radio y se
   intenta recuperar la Wi-Fi.

Si cierras mientras hay una transferencia, la ventana pide confirmación.

## Cómo funciona

```
Quick Settings (extensión GNOME)
        │ clic
        ▼
owly-gui (GTK4 + libadwaita)
   ├── owly radio up        radio mientras la ventana está abierta
   ├── owly browse          lista de receptores cercanos
   ├── owly send            envío con progreso
   └── owly receive         recepción con aceptar/rechazar
```

- La radio la lleva `owly radio up`, no llamadas directas a D-Bus: así se
  conserva la restauración de Wi-Fi con `nmcli` y el llavero del usuario.
- Los parsers de la salida de owly están aislados en
  `owly_gui/parse.py` y cubiertos por tests. Si owly cambia el formato, solo
  hay que tocar ese archivo.
- La app no necesita root. `owlyd` ya corre como servicio del sistema y la
  política polkit de owly permite a un usuario local activo usar la radio.
- El receptor se inicia automáticamente cuando la radio está lista, para que
  puedas recibir aunque estés en la pestaña Enviar.
- Todos los procesos hijos usan `PR_SET_PDEATHSIG`: si la ventana se cierra,
  se cae o se mata, `owly radio up`, `browse` y `receive` reciben `SIGTERM` y
  la radio se libera sin dejar la Wi-Fi caída.

## Desarrollo

```bash
make check        # compila, tests, extensión y spec
make test         # solo tests de los parsers
make run-safe     # abre la ventana sin tocar la radio
make run          # uso normal (enciende la radio)
make install      # instala en ~/.local
make rpm          # construye el RPM en dist/
```

La opción `--no-radio` es útil para trabajar en la interfaz sin desconectar
la Wi-Fi:

```bash
python3 -m owly_gui --no-radio
```

## Problemas frecuentes

**No aparece el botón en Quick Settings.**
Cierra sesión y vuelve a entrar. Comprueba que la extensión está habilitada:

```bash
gnome-extensions list | grep owly-gui
gnome-extensions enable owly-gui@rarroy2.github.io
```

**La radio no arranca.**
```bash
systemctl status owlyd
owly doctor
```
Si `owly doctor` dice que la tarjeta no está soportada, Owly-GUI no puede
hacer nada: es una limitación del driver.

**El iPhone no aparece.**
Debe estar desbloqueado, con AirDrop en “Todos durante 10 minutos” y
Bluetooth activo. El primer descubrimiento puede tardar 10–20 segundos.

**No llegan archivos.**
El firewall tiene que permitir TCP 8771 en `awdl0`. En Fedora, la zona
`FedoraWorkstation` abre ese rango por defecto; si has cambiado la
configuración, revisa `firewall-cmd --list-all`.

**La Wi-Fi no vuelve al cerrar.**
owly intenta restaurarla y la ventana hace un segundo intento con `nmcli`.
Si aun así no vuelve:
```bash
nmcli connection show --active
nmcli connection up uuid <UUID> ifname <interfaz>
```

**Ver errores de la extensión.**
```bash
journalctl --user -f -o cat /usr/bin/gnome-shell
```

## Licencia

MIT. Consulta [LICENSE](LICENSE).
