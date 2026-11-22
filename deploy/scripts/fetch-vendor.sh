#!/bin/bash
# Re-creates app/static/vendor (Bootstrap, Bootstrap Icons, Chart.js, Plus Jakarta Sans)
# from npm. Used when the project is copied without the vendor folder (e.g. into CloudShell).
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
V="$ROOT/app/static/vendor"
TMP=$(mktemp -d)
( cd "$TMP" && npm init -y >/dev/null && npm i -s --no-audit --no-fund \
    bootstrap@5.3.3 bootstrap-icons@1.11.3 chart.js@4.4.1 @fontsource/plus-jakarta-sans@5.0.20 >/dev/null )
N="$TMP/node_modules"
mkdir -p "$V/bootstrap" "$V/bootstrap-icons/fonts" "$V/chartjs" "$V/fonts/files"
cp "$N/bootstrap/dist/css/bootstrap.min.css" "$N/bootstrap/dist/js/bootstrap.bundle.min.js" "$N/bootstrap/LICENSE" "$V/bootstrap/"
cp "$N/bootstrap-icons/font/bootstrap-icons.min.css" "$N/bootstrap-icons/LICENSE" "$V/bootstrap-icons/"
cp "$N/bootstrap-icons/font/fonts/bootstrap-icons.woff2" "$N/bootstrap-icons/font/fonts/bootstrap-icons.woff" "$V/bootstrap-icons/fonts/"
cp "$N/chart.js/dist/chart.umd.js" "$V/chartjs/chart.umd.min.js"
cp "$N/chart.js/LICENSE.md" "$V/chartjs/"
: > "$V/fonts/plus-jakarta-sans.css"
for w in 400 500 600 700 800; do
  cp "$N/@fontsource/plus-jakarta-sans/files/plus-jakarta-sans-latin-$w-normal.woff2" "$V/fonts/files/"
  echo "@font-face{font-family:'Plus Jakarta Sans';font-style:normal;font-display:swap;font-weight:$w;src:url(files/plus-jakarta-sans-latin-$w-normal.woff2) format('woff2');}" >> "$V/fonts/plus-jakarta-sans.css"
done
rm -rf "$TMP"
echo "Vendor assets ready in $V"
