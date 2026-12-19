#!/bin/sh
# Compila o Tailwind com o daisyUI. Não precisa de Node.
set -e
cd "$(dirname "$0")/.."
scripts/bin/tailwindcss -i static/css/entrada.css -o static/css/app.css --minify
