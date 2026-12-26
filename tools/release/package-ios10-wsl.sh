#!/bin/bash
# Package a built Reynard.app into the jailbroken iOS 10 IPA on WSL/Linux.
#
# This automates the steps in README.md: add the Swift runtime dylibs, add the
# JIT helper, sign with ldid, apply the iOS 10 binary and resource fixes, and
# write the IPA.
#
# Usage:
#   tools/release/package-ios10-wsl.sh [--app PATH] [--out FILE] [--work DIR]
#
# Environment:
#   LDID          ldid executable (default: ldid in PATH)
#   SWIFT_RUNTIME Swift iphoneos runtime directory (default: xtool's Xcode)

set -euo pipefail

SCRIPT_DIR="$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)"
ROOT_DIR="$(CDPATH= cd -- "$SCRIPT_DIR/../.." && pwd)"

APP="$ROOT_DIR/browser/xtool/Reynard.app"
OUT="$ROOT_DIR/dist/Reynard-Jailbroken.ipa"
WORK="$ROOT_DIR/dist/ipa-work"

usage() {
	sed -n '2,14p' "$0"
}

while [ $# -gt 0 ]; do
	case "$1" in
		--app)
			APP="$2"
			shift 2
			;;
		--out)
			OUT="$2"
			shift 2
			;;
		--work)
			WORK="$2"
			shift 2
			;;
		-h|--help)
			usage
			exit 0
			;;
		*)
			echo "Unknown argument: $1" >&2
			usage >&2
			exit 2
			;;
	esac
done

if [ ! -d "$APP" ]; then
	echo "Missing app bundle: $APP" >&2
	echo "Build it first in browser/ with: xtool dev build --scheme Reynard --configuration release --triple arm64-apple-ios10.0" >&2
	exit 1
fi

LDID="${LDID:-$(command -v ldid || true)}"
if [ -z "$LDID" ] || [ ! -x "$LDID" ]; then
	echo "ldid not found. Install ldid or set LDID=/path/to/ldid." >&2
	exit 1
fi

SWIFT_RUNTIME="${SWIFT_RUNTIME:-$HOME/.config/xtool/components/xcode/Xcode.app/Contents/Developer/Toolchains/XcodeDefault.xctoolchain/usr/lib/swift-5.0/iphoneos}"
if [ ! -d "$SWIFT_RUNTIME" ]; then
	echo "Swift runtime directory not found: $SWIFT_RUNTIME" >&2
	echo "Set SWIFT_RUNTIME to the iphoneos swift-5.0 directory." >&2
	exit 1
fi

BROWSER="$ROOT_DIR/browser"
mkdir -p "$WORK" "$(dirname -- "$OUT")"
rm -rf "$WORK/Payload"
mkdir -p "$WORK/Payload"

echo "=== copy app ==="
cp -a "$APP" "$WORK/Payload/Reynard.app"
STAGE="$WORK/Payload/Reynard.app"

echo "=== add Swift runtime and JIT helper ==="
cp -f "$SWIFT_RUNTIME"/libswift*.dylib "$STAGE/Frameworks/"
rm -f "$STAGE/Frameworks/libswiftXCTest.dylib"
cp -p "$STAGE/ptrace_jit" "$STAGE/jb_ptrace_jit"
chmod 0755 "$STAGE/jb_ptrace_jit"

echo "=== sign ==="
"$LDID" -S"$BROWSER/Reynard/JIT/Unsandboxed/ptrace_jit.entitlements" \
	"$STAGE/jb_ptrace_jit" "$STAGE/ptrace_jit"
"$LDID" -S "$STAGE/Frameworks/XUL"
"$LDID" -S "$STAGE/Frameworks/GeckoView.framework/GeckoView"
for f in "$STAGE/Frameworks"/*.dylib; do
	if [ -f "$f" ]; then
		"$LDID" -S "$f"
	fi
done
if [ -f "$STAGE/PlugIns/OpenIn.appex/OpenIn" ]; then
	"$LDID" -S "$STAGE/PlugIns/OpenIn.appex/OpenIn"
fi
if [ -f "$STAGE/PlugIns/Reynard Helper.appex/Reynard Helper" ]; then
	"$LDID" -S"$BROWSER/Helper/Entitlements/Reynard-Helper.private.entitlements" \
		"$STAGE/PlugIns/Reynard Helper.appex/Reynard Helper"
fi
"$LDID" -S"$BROWSER/Reynard/Entitlements/Reynard.private.entitlements" \
	"$STAGE/Reynard"

echo "=== patch binaries ==="
python3 "$ROOT_DIR/tools/release/patch-ios10-binaries.py" "$STAGE"

echo "=== prepare resources ==="
python3 "$ROOT_DIR/tools/release/prepare-ios10-resources.py" "$STAGE"

echo "=== zip ==="
rm -f "$OUT"
(cd "$WORK" && zip -r -q "$OUT" Payload -x "._*" -x ".DS_Store" -x "__MACOSX/*")

echo "=== result ==="
ls -l "$OUT"
if command -v sha256sum >/dev/null 2>&1; then
	sha256sum "$OUT"
else
	shasum -a 256 "$OUT"
fi
