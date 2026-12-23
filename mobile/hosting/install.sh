#!/usr/bin/env bash
# Instala o actualiza una copia aislada de los recursos de descarga.
set -euo pipefail
umask 077
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)
base="$HOME/.local/share/boviscale-apk"
units="$HOME/.config/systemd/user"
iface=${1:-wlan0}
[[ $iface =~ ^[a-zA-Z0-9][a-zA-Z0-9_.-]{0,14}$ ]] || exit 2
profile=$(LC_ALL=C /usr/bin/nmcli -g GENERAL.CON-UUID device show "$iface")
[[ $profile =~ ^[a-fA-F0-9-]{36}$ ]] || { echo "Conecta primero la red Wi-Fi del rancho." >&2; exit 2; }
cd "$here"
ip=$(/usr/bin/python3 -B -c '
from serve_apk import current_address
import sys
address = current_address(*sys.argv[1:])
if address is None:
    sys.exit("La conexión necesita una red Wi-Fi privada con IPv4.")
print(address.ip)
' "$iface" "$profile")
/usr/bin/python3 -B -c 'from serve_apk import verified_routes; verified_routes("../downloads")'
install -d -m 700 "$base" "$base/downloads"
mkdir -p "$units"
install -m 600 "$here"/../downloads/{BoviScale-Campo.apk,SHA256SUMS} "$base/downloads/"
install -m 600 "$here/serve_apk.py" "$base/"
printf 'INTERFACE=%s\nPROFILE=%s\n' "$iface" "$profile" > "$base/wifi.env"
install -m 600 "$here/boviscale-apk.service" "$units/"
systemctl --user daemon-reload
systemctl --user enable boviscale-apk.service
systemctl --user restart boviscale-apk.service
printf 'Descarga por Wi-Fi en http://%s:8768/\n' "$ip"
