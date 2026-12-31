#!/bin/bash
# Copies the page into the website repository: demo/web/pack.sh <path to the website repository>
set -e
cd "$(dirname "$0")"; T="$1/public/backburn"; mkdir -p "$T"
cp page.html page.md backburn.css app.js forecast.js "$T/"; [ -f card.jpg ] && cp card.jpg "$T/"
rm -rf "$T/data"; cp -R data "$T/data"; du -sh "$T"
