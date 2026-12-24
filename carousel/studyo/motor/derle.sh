#!/usr/bin/env bash
# motor.js'i three.js ve three-gpu-pathtracer (ikisi de MIT) ile tek dosyada toplar: data/motor.js
set -euo pipefail
cd "$(dirname "$0")"; kok=$(cd ../../.. && pwd); is=$(mktemp -d); trap 'rm -rf "$is"' EXIT
cp motor.js harfler.json "$is"; cd "$is"; npm init -y >/dev/null
npm i --silent three@0.170.0 three-mesh-bvh@0.7.8 three-gpu-pathtracer@0.0.23 esbuild@0.27
mkdir -p "$kok/data"; npx esbuild motor.js --bundle --minify --format=iife --global-name=Motor --log-level=warning --outfile="$kok/data/motor.js"
