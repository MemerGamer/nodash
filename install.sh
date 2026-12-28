#!/bin/bash

set -euo pipefail

REPO="MemerGamer/nodash"
VERSION="v2.0.0"
FILENAME="nodash-linux-$VERSION"
URL="https://github.com/$REPO/releases/download/$VERSION"
INSTALL_PATH="${NODASH_INSTALL_PATH:-/usr/local/bin/nodash}"

# Everything is in a function, so that a download of this script that breaks off runs nothing.
main() {
  if [ "$(uname -sm)" != "Linux x86_64" ]; then
    echo "❌ nodash has a ready-made program for Linux on x86-64 only." >&2
    exit 1
  fi

  dir=$(mktemp -d)
  trap 'rm -rf -- "$dir"' EXIT

  echo "📦 Downloading nodash $VERSION..."
  curl -fsSL --proto '=https' "$URL/$FILENAME" -o "$dir/$FILENAME"
  curl -fsSL --proto '=https' "$URL/SHA256SUMS" -o "$dir/SHA256SUMS"

  echo "🔐 Checking the download..."
  if ! (cd "$dir" && grep -E "^[0-9a-f]{64} [ *]$FILENAME\$" SHA256SUMS | sha256sum -c --quiet -); then
    echo "❌ The download does not match its published checksum. Nothing was installed." >&2
    exit 1
  fi

  target=$(dirname "$INSTALL_PATH")
  if [ -w "$target" ]; then
    echo "🚚 Installing to $INSTALL_PATH..."
    install -m 755 "$dir/$FILENAME" "$INSTALL_PATH"
  else
    echo "🚚 Installing to $INSTALL_PATH (requires sudo)..."
    sudo install -m 755 "$dir/$FILENAME" "$INSTALL_PATH"
  fi

  echo "✅ nodash $VERSION installed successfully!"
  echo "👉 Run with: nodash"
  echo "🔄 To update nodash, run: nodash update"
}

main
