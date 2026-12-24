#!/usr/bin/env bash
# Zamanlanmış görevin çalıştırdığı komut: ortamı (yoksa) kurar, sonra `python -m app.artifact ...`.
# Boş bir makinede kurulum ~15 sn, embedding modelinin indirilmesi ~10 sn sürer.
set -euo pipefail
cd "$(dirname "$0")/.."
if [ ! -x .venv/bin/python ]; then
  python3 -m venv .venv
  .venv/bin/pip install -q --disable-pip-version-check -r requirements.txt
fi
if [ "${1:-}" = gorsel ] && [ ! -x .venv-blender/bin/python ]; then   # yalnızca görsel adımı Blender ister (~400 MB)
  python3 -m venv .venv-blender
  .venv-blender/bin/pip install -q --disable-pip-version-check bpy==5.3.1 pillow==13.0.0
fi
export HF_HUB_DISABLE_PROGRESS_BARS=1
exec .venv/bin/python -m app.artifact "$@"
