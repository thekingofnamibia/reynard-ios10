<p align="center">
  <img width="120" src="assets/logo.png" alt="Reynard logo" />
</p>

# Reynard for iOS 10

Reynard is an independent Gecko-based web browser for jailbroken arm64 iOS 10 devices. It packages Firefox's Gecko 156 engine in a native iOS app, so older hardware can render modern web pages. The test target is an iPad Air 1 (iPad4,1) on iOS 10.3.3.

Builds and the installable IPA are on the [Releases](https://github.com/thekingofnamibia/reynard-ios10/releases) page. The newest local build is `dist/Reynard-Jailbroken.ipa`: 156,065,429 bytes with SHA-256 `c8caf92b60da07fac0b70a80f96fb33732c1ce4f5fe15f315d90b1c99de607ac`. It includes the WebRender glyph-mapping fix for system and downloaded web fonts. The `v0.1.0-ios10` release asset is still the previous build: 156,067,915 bytes with SHA-256 `6cd32f033a692d1efa9c8e83fee00a12c6aea21fe19bb9b7c9a345b14b5d8f87`.

> [!WARNING]
> This is an experimental jailbroken build. It runs without a sandbox and uses private entitlements. Do not use it for banking, email, or other sensitive accounts. It cannot be installed from the App Store or TestFlight.

## Project status

| Area | State |
| --- | --- |
| Gecko engine | Built for `aarch64-apple-ios` with deployment target 10.0. |
| App | Built with xtool 2.0.0-beta.5 for `arm64-apple-ios10.0`. |
| Device test | Confirmed on iPad Air 1 (iPad4,1), iOS 10.3.3 (14G60) on 2026-12-26. The app installs, launches, and displays web pages. |
| Static checks | `python3 tools/development/check-ios10-gates.py` passes 160 checks with 2 toolchain warnings. `--strict` still fails on those warnings. |
| System-font glyph fix | Added to the engine source: CoreText shaping and measurement keep the font descriptor for system-font faces that have no variation dictionary. The new local IPA includes it; it is not yet checked on the iPad. |
| Toolbar offset backport | Backported upstream 9593607 for fixed/sticky elements, menus, pickers, viewport sizing, anchor jumps, snapping, and scroll restoration being offset by the toolbar. The new local IPA includes it; it is not checked on the iPad. |
| Unverified features | JIT behavior, media playback/WebGL, networking/TLS details, the Helper extension acceptance, and the new UI/network fixes on the device. |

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

Gecko output is written to `engine/firefox/obj-aarch64-apple-ios/dist/`.

#### Low-memory WSL XUL link

ThinLTO linking of `XUL` can need more RAM than a small WSL host has. Use the wrapper in `tools/development/wsl/` to link native objects instead:

```bash
mkdir -p "$HOME/wsl-tools"
cp tools/development/wsl/clang tools/development/wsl/clang++ "$HOME/wsl-tools/"
chmod +x "$HOME/wsl-tools/clang" "$HOME/wsl-tools/clang++"
export PATH="$HOME/wsl-tools:$PATH"

# Run the Gecko build. If XUL is not linked yet, the wrapper saves the link
# command and asks for the native-object conversion.
cd engine/firefox
./mach build -j1
# Only when the wrapper reports that it captured xul-raw.args:
cd -
python3 tools/development/wsl/convert-xul-native.py
cd engine/firefox && ./mach build -j1
cd -
```

The wrapper needs the real clang, `ld64.lld`, and `libclang_rt.ios.a` from the xtool toolchain. Set `WSL_REAL_CLANG`, `LD64_LLD`, `WSL_CLANG_RT`, `WSL_SDK`, `WSL_PLATFORM_VERSION`, and `WSL_XUL_WORK` if your paths differ from the defaults. The wrapper and the converter use the same work directory: `$HOME/.cache/reynard-wsl-xul` by default, or `WSL_XUL_WORK` if set. Export `WSL_XUL_WORK` to use another folder; both scripts read it.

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

### 3. Sign, patch, and package

Run the WSL packaging script. It copies the Swift runtime dylibs into the app, adds the JIT helper, signs with `ldid`, runs the iOS 10 binary and resource steps, and writes `dist/Reynard-Jailbroken.ipa`:

```bash
tools/release/package-ios10-wsl.sh
```

Use `--app PATH` to point at another `Reynard.app`, `--out FILE` for another IPA path, and `--work DIR` for another staging folder. Set `LDID` or `SWIFT_RUNTIME` if `ldid` is not in `PATH` or the Swift runtime is in another place. `patch-ios10-binaries.py` rewrites and re-verifies the CodeDirectory signatures after patching. `prepare-ios10-resources.py` removes `Assets.car`, writes loose PNGs, installs the compiled `LaunchScreen.storyboardc`, and sets software WebRender and local WebExtensions in `mobile.js`.

### macOS/Xcode archive route

```bash
./tools/release/build-app.sh --no-signing
./tools/release/create-ipa.sh --jailbroken
```

`create-ipa.sh` expects `dist/Reynard.xcarchive` and runs both iOS 10 helper scripts before signing and packaging.

## Install on the iPad

1. Download `Reynard-Jailbroken.ipa` from [Releases](https://github.com/thekingofnamibia/reynard-ios10/releases), or build it from source below. The release asset includes the earlier post-release fixes in this README.
2. Copy the IPA to the device with Filza, SSH, or `ideviceinstaller`.
3. Install it with Filza or your jailbreak installer. AppSync Unified must allow the signed package.
4. Launch the app. If launch fails, collect the crash report from `/var/mobile/Library/Logs/CrashReporter/` and the syslog before changing the package.

The package uses bundle ID `reynard.bemly.moe` and is signed with entitlements from:

- `browser/Reynard/Entitlements/Reynard.private.entitlements`
- `browser/Helper/Entitlements/Reynard-Helper.private.entitlements`
- `browser/Reynard/JIT/Unsandboxed/ptrace_jit.entitlements`

## Capture device logs

Use the log helper to save the iPad syslog and crash reports for a bug report:

```bash
# Put libimobiledevice tools in PATH, or point LIBIDEVICE_BIN at the folder.
tools/device/capture-ios10-logs.sh --out logs --duration 60 --match Reynard
```

The script saves `device-info-*.txt`, copies crash reports (without deleting them from the device) to `logs/crash/`, and writes `logs/syslog-*.log`. Use `--udid UDID` to choose one device. On Windows Git Bash, set `LIBIDEVICE_BIN` to the folder that contains `idevicesyslog.exe`, `idevicecrashreport.exe`, and `ideviceinfo.exe`.

## Verification

```bash
python3 tools/development/check-ios10-gates.py
python3 tools/development/check-ios10-gates.py --strict
```

The normal run passes 160 static checks and reports 2 toolchain warnings. `--strict` treats the warnings as failures. They come from building with xtool's newer Swift compiler and Xcode 27.3 SDK while targeting iOS 10, which Apple does not support.

For technical build and device notes, see `docs/IOS10_GATES.md` and `docs/IOS10_ENGINE_AUDIT.md`.

## Repository layout

```text
browser/                  Xcode project, app sources, resources, GeckoView bridge,
                          diagnostics, and JIT helpers
engine/firefox/           Mozilla Firefox 156 submodule (Gecko source)
engine/release.txt        Pinned Gecko release tag
patches/                  One-file Gecko patches for this port (MPL-2.0)
tools/development/        Gecko update, patch, build, static-check, and helper scripts
tools/development/wsl/    Low-memory WSL compiler wrapper and native XUL link converter
tools/device/             iPad log and crash-report capture helper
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
