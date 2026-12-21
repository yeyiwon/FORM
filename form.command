#!/bin/zsh
set -eu
export FORM_BLENDER="${FORM_BLENDER:-/Applications/Blender.app/Contents/MacOS/Blender}"
py="${FORM_BLENDER:h:h}/Resources/5.2/python/bin/python3.13"
if [[ ! -x "$py" || ! -x "$FORM_BLENDER" ]]; then
  echo 'Blender 5.2 for Apple Silicon is required. Set FORM_BLENDER if installed elsewhere.'
  exit 1
fi
exec "$py" -EsB "${0:A:h}/start.py" "$@"
