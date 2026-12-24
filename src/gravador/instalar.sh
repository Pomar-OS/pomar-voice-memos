#!/usr/bin/env bash
# Gravador do Pomar OS (o Memos de Voz do macOS). Idempotente.
#   /usr/local/bin/macbook-gravador                         o app
#   /usr/local/share/pomar/gravador/gravador_dados.py        os dados (índice, onda, edição)
#   /usr/local/share/applications/macbook-gravador.desktop e o ícone em hicolor
# Grava pelo pw-record (pipewire-bin), converte para AAC (.m4a) pelo ffmpeg e toca pelo QtMultimedia.
# As gravações de cada usuário ficam em ~/.local/share/pomar/gravador (não são apagadas ao remover).
# Uso (root): instalar.sh [usuário]        instalar.sh --remover
set -euo pipefail
AQUI=$(cd "$(dirname "$0")" && pwd)
[ "$(id -u)" = 0 ] || { echo "ERRO: execute como root" >&2; exit 1; }
APPS=/usr/local/share/applications
ICO=/usr/local/share/icons/hicolor/scalable/apps
LIB=/usr/local/share/pomar/gravador
if [ "${1:-}" = --remover ]; then
  rm -rf /usr/local/bin/macbook-gravador "$LIB" "$APPS/macbook-gravador.desktop" "$ICO/macbook-gravador.svg"
  update-desktop-database "$APPS" 2>/dev/null || true
  echo "gravador: removido (as gravações dos usuários ficam)"; exit 0
fi
# pipewire-bin (pw-record), ffmpeg (AAC e Melhorar Gravação), QtMultimedia + GStreamer (tocar .m4a)
faltam=""
for p in pipewire-bin ffmpeg python3-pyqt5.qtmultimedia gstreamer1.0-plugins-good gstreamer1.0-libav; do
  dpkg -s "$p" >/dev/null 2>&1 || faltam="$faltam $p"
done
if [ -n "$faltam" ]; then
  DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends $faltam >/dev/null \
    || echo "AVISO: gravador: não instalou$faltam" >&2
fi
install -Dm755 "$AQUI/gravador.py" /usr/local/bin/macbook-gravador
install -Dm644 "$AQUI/gravador_dados.py" "$LIB/gravador_dados.py"
install -Dm644 "$AQUI/macbook-gravador.desktop" "$APPS/macbook-gravador.desktop"
install -Dm644 "$AQUI/macbook-gravador.svg" "$ICO/macbook-gravador.svg"
python3 -m py_compile /usr/local/bin/macbook-gravador "$LIB/gravador_dados.py"
rm -rf /usr/local/bin/__pycache__
gtk-update-icon-cache -q /usr/local/share/icons/hicolor 2>/dev/null || true
update-desktop-database "$APPS" 2>/dev/null || true
echo "gravador: instalado"
