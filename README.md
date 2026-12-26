<p align="center">
  <img width="120" src="assets/logo.png" alt="Reynard logo" />
</p>

# Reynard for iOS 10

Reynard is an independent Gecko-based web browser for jailbroken arm64 iOS 10 devices. It packages Firefox's Gecko 156 engine in a native iOS app, so older hardware can render modern web pages. The test target is an iPad Air 1 (iPad4,1) on iOS 10.3.3.

Builds and the installable IPA are on the [Releases](https://github.com/thekingofnamibia/reynard-ios10/releases) page.

> [!WARNING]
> This is an experimental jailbroken build. It runs without a sandbox and uses private entitlements. Do not use it for banking, email, or other sensitive accounts. It cannot be installed from the App Store or TestFlight.

## Project status

| Area | State |
| --- | --- |
| Gecko engine | Built for `aarch64-apple-ios` with deployment target 10.0. |
| App | Built with xtool 2.0.0-beta.5 for `arm64-apple-ios10.0`. |
| Device test | Confirmed on iPad Air 1 (iPad4,1), iOS 10.3.3 (14G60) on 2026-12-26. The app installs, launches, and displays web pages. |
| Static checks | `python3 tools/development/check-ios10-gates.py` passes 132 checks with 2 toolchain warnings. `--strict` still fails on those warnings. |
| Known open issue | Text drawn with iOS system fonts can show wrong glyphs on some pages. |
| Unverified features | JIT behavior, media playback, networking/TLS details, and Helper extension acceptance. |

## Port features

- **Gecko 156 on arm64 iOS 10.0+.** The app links Gecko directly instead of using the WebKit bundled with iOS 10.
- **iOS 10 UI compatibility layer.** Fallbacks cover newer UIKit APIs, safe areas, colors, menus, and hidden newer features.
- **Device binary and resource fixes.** Release packaging patches `XUL`, `libswiftCoreMedia.dylib`, and `libmozglue.dylib` for missing iOS 10 symbols and selectors. It also installs loose PNG resources, a compiled launch storyboard, software WebRender defaults, and local WebExtensions.
- **JIT helper support.** The app includes pairing-based JIT helpers and a `jb_ptrace_jit` helper for jailbroken devices.

## Requirements

### Device

- arm64 iOS 10.0 or newer.
- Jailbreak with AppSync Unified, or another installer that accepts ad-hoc signed apps with private entitlements.
- A way to transfer the IPA, such as Filza, SSH, or `ideviceinstaller`.

32-bit iOS 10 devices are not supported.

### Build host

- macOS or Linux/WSL with `xtool` 2.0.0-beta.5, a Swift 6.4.3 toolchain, Xcode components for xtool, Rust with the `aarch64-apple-ios` target, Node.js, Python 3, and `ldid`.
- The verified build was produced on WSL Ubuntu 24.04. A macOS/Xcode archive path is also included, but the current scripts have not been verified for iOS 10 on a recent Xcode version.

## Build from source

### 1. Clone and prepare the source

```bash
git clone --recursive https://github.com/thekingofnamibia/reynard-ios10.git
cd reynard-ios10

./tools/development/update-gecko.sh
./tools/development/apply-patches.sh
./tools/development/build-idevice.sh
./tools/development/build-gecko.sh
```

`engine/release.txt` pins Firefox `FIREFOX_156_0_RELEASE`. The files under `patches/` are one-file patches for that release. `build-idevice.sh` creates the ignored JIT helper library `browser/Reynard/JIT/RPPairing/libidevice_ffi.a`.

Gecko output is written to `engine/firefox/obj-aarch64-apple-ios/dist/`. On a low-memory WSL host, linking `XUL` with ThinLTO may need more memory than is available; a local no-LTO/native-object link wrapper was used for the tested build and is not part of the repository.

### 2. Build the app with xtool

```bash
cd browser
xtool dev build \
  --scheme Reynard \
  --configuration release \
  --triple arm64-apple-ios10.0 \
  --verbose
cd ..
```

The app is written to `browser/xtool/Reynard.app`.

### 3. Add the Swift runtime and JIT helper

```bash
APP="$PWD/browser/xtool/Reynard.app"
SWIFT_RUNTIME="$HOME/.config/xtool/components/xcode/Xcode.app/Contents/Developer/Toolchains/XcodeDefault.xctoolchain/usr/lib/swift-5.0/iphoneos"

cp -f "$SWIFT_RUNTIME"/libswift*.dylib "$APP/Frameworks/"
rm -f "$APP/Frameworks/libswiftXCTest.dylib"

cp -p "$APP/ptrace_jit" "$APP/jb_ptrace_jit"
chmod 0755 "$APP/jb_ptrace_jit"
```

### 4. Sign, patch, and package

Sign the main app and bundled binaries with `ldid`:

```bash
BROWSER="$PWD/browser"

ldid -S"$BROWSER/Reynard/JIT/Unsandboxed/ptrace_jit.entitlements" \
  "$APP/jb_ptrace_jit" "$APP/ptrace_jit"
ldid -S "$APP/Frameworks/XUL"
ldid -S "$APP/Frameworks/GeckoView.framework/GeckoView"
for f in "$APP/Frameworks"/*.dylib; do
  ldid -S "$f"
done
ldid -S "$APP/PlugIns/OpenIn.appex/OpenIn"
ldid -S"$BROWSER/Helper/Entitlements/Reynard-Helper.private.entitlements" \
  "$APP/PlugIns/Reynard Helper.appex/Reynard Helper"
ldid -S"$BROWSER/Reynard/Entitlements/Reynard.private.entitlements" \
  "$APP/Reynard"
```

Then run the iOS 10 binary and resource steps, and create the IPA:

```bash
WORK=/tmp/reynard-ipa-work
OUT="$PWD/dist/Reynard-Jailbroken.ipa"
rm -rf "$WORK"
mkdir -p "$WORK/Payload" "$PWD/dist"
cp -a "$APP" "$WORK/Payload/Reynard.app"

python3 tools/release/patch-ios10-binaries.py "$WORK/Payload/Reynard.app"
python3 tools/release/prepare-ios10-resources.py "$WORK/Payload/Reynard.app"

(cd "$WORK" && zip -r -q "$OUT" Payload -x "._*" -x ".DS_Store" -x "__MACOSX/*")
```

`patch-ios10-binaries.py` rewrites and re-verifies the CodeDirectory signatures after patching. `prepare-ios10-resources.py` removes `Assets.car`, writes loose PNGs, installs the compiled `LaunchScreen.storyboardc`, and sets software WebRender and local WebExtensions in `mobile.js`.

### macOS/Xcode archive route

```bash
./tools/release/build-app.sh --no-signing
./tools/release/create-ipa.sh --jailbroken
```

`create-ipa.sh` expects `dist/Reynard.xcarchive` and runs both iOS 10 helper scripts before signing and packaging.

## Install on the iPad

1. Download `Reynard-Jailbroken.ipa` from [Releases](https://github.com/thekingofnamibia/reynard-ios10/releases), or build it from source below.
2. Copy the IPA to the device with Filza, SSH, or `ideviceinstaller`.
3. Install it with Filza or your jailbreak installer. AppSync Unified must allow the signed package.
4. Launch the app. If launch fails, collect the crash report from `/var/mobile/Library/Logs/CrashReporter/` and the syslog before changing the package.

The package uses bundle ID `reynard.bemly.moe` and is signed with entitlements from:

- `browser/Reynard/Entitlements/Reynard.private.entitlements`
- `browser/Helper/Entitlements/Reynard-Helper.private.entitlements`
- `browser/Reynard/JIT/Unsandboxed/ptrace_jit.entitlements`

## Verification

```bash
python3 tools/development/check-ios10-gates.py
python3 tools/development/check-ios10-gates.py --strict
```

The normal run passes 132 static checks and reports 2 toolchain warnings. `--strict` treats the warnings as failures. They come from building with xtool's newer Swift compiler and Xcode 27.3 SDK while targeting iOS 10, which Apple does not support.

For technical build and device notes, see `docs/IOS10_GATES.md` and `docs/IOS10_ENGINE_AUDIT.md`.

## Repository layout

```text
browser/                  Xcode project, app sources, resources, GeckoView bridge,
                          diagnostics, and JIT helpers
engine/firefox/           Mozilla Firefox 156 submodule (Gecko source)
engine/release.txt        Pinned Gecko release tag
patches/                  One-file Gecko patches for this port (MPL-2.0)
tools/development/        Gecko update, patch, build, static-check, and helper scripts
tools/release/            iOS 10 binary patcher, resource preparation, and IPA scripts
support/idevice/          Pairing and JIT helper submodule dependency
docs/                     iOS 10 gate list and engine compatibility audit
assets/                   Logo
dist/                     Local build output (ignored by git)
.github/workflows/        Static check workflow
```

## License and attribution

- App source code is licensed under **GPL-3.0** (`LICENSE`).
- Files under `patches/` modify Gecko and are licensed under **MPL-2.0** (`LICENSE.firefox`).
- Gecko is from the `mozilla-firefox/firefox` submodule. Firefox and Gecko are trademarks of the Mozilla Foundation. This project is not affiliated with or endorsed by Mozilla.
- `support/idevice` is the `jkcoxson/idevice` submodule used to build the JIT helper library.
- The app sources are derived from the GPL-3.0 Reynard project by Minh Ton and its iOS 12 port by CounterGD-2. Original copyright notices remain in the source files.
