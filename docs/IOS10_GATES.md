# iOS 10 Compatibility Gates

Status: **device launch confirmed on iPad Air 1 (iOS 10.3.3); the newest local build adds the WebRender glyph-mapping fix and awaits device test (2026-12-27).** Gecko 156 built successfully for `aarch64-apple-ios10.0`, xtool 2.0.0-beta.5 built the app, and the newest local IPA is `dist/Reynard-Jailbroken.ipa` (156,065,429 bytes, SHA-256 `c8caf92b60da07fac0b70a80f96fb33732c1ce4f5fe15f315d90b1c99de607ac`). It includes the WebRender glyph-mapping fix and the post-release fixes listed below, including the upstream 9593607 toolbar offset backport, and passes 160 static checks with 2 toolchain warnings. The `v0.1.0-ios10` GitHub release asset remains the previous build (156,067,915 bytes, SHA-256 `6cd32f033a692d1efa9c8e83fee00a12c6aea21fe19bb9b7c9a345b14b5d8f87`). On an iPad Air 1 (iOS 10.3.3) the app gets past `dyld`
for the earlier fixes, `libmozglue.dylib`, the CoreUI theme/asset abort, and the
earlier `texImageIOSurface` WebRender crash. With local WebExtensions
(`extensions.webextensions.remote=false`) and the NSExtension completion-API
fallback installed, the earlier
`-[NSExtension beginExtensionRequestWithInputItems:error:]` crash no longer
appears in the live syslog. The 21:57 and 22:28 launches reached `EnsureBuiltIn`
and then aborted in `dyld` on the missing VideoToolbox symbol
`_VTIsHardwareDecodeSupported` in `AppleDecoderModule::CanCreateHWDecoder`.
Release packaging now also replaces that lazy import stub in XUL with a
return-false sequence, and the source patch resolves the symbol at run time.
The 23:34 and 23:37 launches got past VideoToolbox, loaded the UI, and dispatched
GeckoView events, then crashed in the main thread with `EXC_BAD_ACCESS (SIGSEGV)`
at address `0x0` in `SkTypeface_Mac::getVariationAxes` because the weak CoreText
symbol `kCTFontVariationAxesAttribute` is null on iOS 10. Release packaging now
also skips that lookup and uses the `CTFontCopyVariationAxes` fallback, and the
source patch guards the fast path for iOS. The rebuilt IPA and iPad app folder
contain these fixes. Device launch was confirmed on 2026-12-26: the app starts
and displays web pages. The system-font glyph defect was found in the engine source and fixed after that test; the WebRender glyph-mapping fix for system and downloaded web fonts is in the newest local IPA and is not yet checked on the device. JIT,
networking, media, and the Helper extension remain unverified. The tables below include the
original pre-build analysis; see the updates below for current state. This is the
gate list for the arm64 iOS 10 port (`IPHONEOS_DEPLOYMENT_TARGET = 10.0`,
jailbroken devices only). See `docs/IOS10_ENGINE_AUDIT.md` for the audit that
drove the engine patch changes.

## Post-release fixes (2026-12-26)

These changes are in the repository. The earlier fixes are in the updated `v0.1.0-ios10` release asset; the WebRender glyph-mapping fix is in the newest local IPA. They were not yet tested on the iPad.

- **System and web-font glyphs.** `CreateCTFontFromCGFontWithVariations` in `gfx/2d/ScaledFontMac.cpp` now keeps the supplied CoreText descriptor for installed faces that have no variation dictionary, and WebRender's glyph rasterizer builds its CoreText font from the same `CGFont` and descriptor as page shaping (`gfx/wr/wr_glyph_rasterizer/src/platform/macos/font.rs`). On iOS 10 this fixes wrong glyph IDs and wrong characters for system fonts and downloaded web fonts. Patches: `patches/gfx/2d/ScaledFontMac.cpp.patch` and `patches/gfx/wr/wr_glyph_rasterizer/src/platform/macos/font.rs.patch`.
- **iOS 10 User-Agent.** `nsHttpHandler` now falls back to `kern.osrelease` minus 6 (Darwin 16 = iOS 10) when `kern.osproductversion` is missing, instead of a fixed `18_0`. Patch: `patches/netwerk/protocol/http/nsHttpHandler.cpp.patch`.
- **Proxy detection.** `ProxyDetected()` now also checks HTTPS and SOCKS proxy settings. Patch: `patches/netwerk/system/ios/nsIOSNetworkLinkService.mm.patch`.
- **Helper extension.** `browser/Helper/main.m` checks the `NSXPCDecoder` class/method and the `NSExtensionMain` symbol before use, so a missing selector or symbol returns an error instead of crashing.
- **JIT helper.** `browser/Reynard/Shared/Utils.m` resolves the three `posix_spawnattr_set_persona_*` symbols at run time. `ptrace_jit.c` checks for a PID argument.
- **iOS 10 UI callbacks.** The document pickers (web file input, add-on package import, JIT pairing file) implement `documentPicker(_:didPickDocumentAt:)`, and the date/time picker and add-on popup implement `popoverPresentationControllerDidDismissPopover(_:)`.
- **Reproducible WSL build.** `tools/development/wsl/` has the clang wrapper and native-XUL converter; `tools/release/package-ios10-wsl.sh` automates signing, binary/resources steps, and IPA creation. `tools/device/capture-ios10-logs.sh` saves syslog and crash reports. `.github/workflows/main.yml` checks helper-script syntax.
- **New local build (2026-12-27).** `dist/Reynard-Jailbroken.ipa` (156,065,429 bytes, SHA-256 `c8caf92b60da07fac0b70a80f96fb33732c1ce4f5fe15f315d90b1c99de607ac`) was built with the WebRender glyph-mapping fix, the earlier post-release fixes, and the upstream 9593607 toolbar offset backport. It contains XUL (322,832,400 bytes after binary patching, SHA-256 `ee0f7ba2019718a9025261696d9640098d9d0722dca00499450b05c8ad5350eb`). `check-ios10-gates.py` passes 160 checks with 2 toolchain warnings. `patch-ios10-binaries.py` recognizes the new `libmozglue.dylib` CBZ/B error layout and converts the CBZ into a branch to the success block.
- **Fixed/sticky elements and toolbar offset (upstream 9593607).** Backported the upstream Reynard fix for fixed/sticky elements, menus, pickers, viewport sizing, anchor jumps, snapping, and scroll restoration being offset by the toolbar. It adds `patches/layout/painting/nsCSSRendering.cpp.patch`, removes the obsolete `patches/gfx/layers/apz/src/ExpectedGeckoMetrics.cpp.patch`, and updates the APZ, layers IPC, layout, DOM event, and UIKit window patches plus `GeckoSession.swift`, `ContentView.swift`, and `ToolbarController.swift`. This may fix the cookie-popup buttons that do not respond; it is not checked on the iPad yet.
- **Still open.** iPad tests for these fixes, JIT behavior, video/WebGL, Helper acceptance, and networking/TLS details. Swipe actions for bookmarks/downloads/history/settings lists are still absent on iOS 10 because only the iOS 11 trailing-swipe API is implemented.

## Build result update (2026-12-25)

- Gecko `./mach build -j1` completed with exit code 0. `dist/bin/XUL` is 306 MB.
- `xtool dev build --scheme Reynard --configuration release --triple arm64-apple-ios10.0` completed with exit code 0.
- The IPA has 3,316 entries and CRC passes. It embeds 40 `libswift*.dylib` libraries, has the default-theme `manifest.json` at the correct path, includes `jb_ptrace_jit`, has no `Assets.car` (259 loose PNGs at the app root plus a compiled `LaunchScreen.storyboardc`), and has `gfx.webrender.software=true` and `extensions.webextensions.remote=false` in bundled `mobile.js`.
- Main app, Helper, OpenIn, GeckoView framework, `XUL`, Gecko dylibs, and Swift dylibs were signed with `ldid`. No strong `@rpath` dependency is unresolved.
- `check-ios10-gates.py` passes 132 static checks and reports 2 toolchain warnings; `--strict` still fails on those warnings.
- The WSL build used a local no-LTO/native-object XUL link wrapper because ThinLTO exceeded 7.7 GB RAM. The reusable wrapper and converter are now in `tools/development/wsl/` (see the post-release section); full reproduction still needs the xtool/WSL toolchain.
- **Device test update (2026-12-25):** the IPA was installed on iPad Air 1 (iOS 10.3.3). The original launch crashed in `dyld`. With the three release-packaging binary fixes on the device, the app gets past `dyld` and `libmozglue.dylib`, reaches UIKit, and aborts in CoreUI during theme/asset loading; removing `Assets.car` and using loose PNGs plus a compiled `LaunchScreen.storyboardc` fixed that stage. A later launch loaded the browser home screen and then closed on the first WebRender frame due to `-[EAGLContext texImageIOSurface:...]` on the Renderer thread. With the software WebRender default and MacIOSurface guard installed, the 20:32 launch got past that crash and reached WebExtension startup, then aborted on `-[NSExtension beginExtensionRequestWithInputItems:error:]`. With local WebExtensions and the NSExtension completion-API fallback installed, that crash no longer appears in the live syslog; the 21:57 and 22:28 launches reached `EnsureBuiltIn` and then aborted in `dyld` on `_VTIsHardwareDecodeSupported` in `AppleDecoderModule::CanCreateHWDecoder`. Release packaging patches that import stub in XUL and the source patch resolves the symbol at run time. The 23:34 and 23:37 launches got past VideoToolbox and dispatched GeckoView events, then crashed in the main thread with `EXC_BAD_ACCESS (SIGSEGV)` at `0x0` in `SkTypeface_Mac::getVariationAxes` because `kCTFontVariationAxesAttribute` is null on iOS 10. Release packaging now also skips that lookup and uses the `CTFontCopyVariationAxes` fallback, and the source patch guards the fast path for iOS; the IPA and current iPad app container contain these fixes, but the next launch is not yet tested. See the device launch update, WebRender crash update, WebExtension NSExtension crash update, VideoToolbox crash update, and Skia variation axes crash update below.
- **Still open:** launch past Skia variation-axis setup with the `getVariationAxes` fix, then Helper extension acceptance, JIT behavior, networking/TLS, media/WebGL, memory stability, and all `[DEVICE]` items below.

## Device launch test update (2026-12-25)

Test device: iPad Air 1 (`iPad4,1`), iOS 10.3.3 (`14G60`), bundle `reynard.bemly.moe`.

- The first launch of the original IPA failed in `dyld`: `XUL` referenced
  `/System/Library/Frameworks/IOSurface.framework/IOSurface`, which on iOS 10.3
  lives in `PrivateFrameworks`. After that path was rewritten, `XUL` failed on
  `_kCMSampleAttachmentKey_DisplayImmediately` because `libswiftCoreMedia.dylib`
  loaded `CoreMedia` without re-exporting it.
- `tools/release/patch-ios10-binaries.py` now patches the copied app bundle
  before packaging, and `tools/release/create-ipa.sh` calls it automatically:
  - `XUL`: rewrite the `IOSurface` load command to
    `/System/Library/PrivateFrameworks/IOSurface.framework/IOSurface`.
  - `libswiftCoreMedia.dylib`: change the `CoreMedia` dependency from
    `LC_LOAD_DYLIB` to `LC_REEXPORT_DYLIB` (`0x8000001f`, including
    `LC_REQ_DYLD`). A missing `LC_REQ_DYLD` bit makes dyld skip the command and
    shifts later library ordinals.
  - `libmozglue.dylib`: replace the conditional branch after
    `pthread_mutexattr_setpolicy_np` in `mozilla::detail::MutexImpl` with a NOP.
    iOS 10 rejects the first-fit policy with `EINVAL` because that policy starts
    in iOS 12, so the mutex now uses the default fair-share policy. Without this
    fix the app aborts with
    `MOZ_CRASH(mozilla::detail::MutexImpl::MutexImpl: pthread_mutexattr_setpolicy_np failed)`.
  - `XUL`: guard `MacIOSurfaceBindTexImageIOSurface` with a
    `respondsToSelector:` wrapper; see the WebRender crash update below.
  - The patcher updates all SHA-1 and SHA-256 CodeDirectory page hashes in place
    and verifies every page. It needs the existing ad-hoc signatures and fails
    if a required binary is missing.
- Device result with patched `XUL` and `libswiftCoreMedia.dylib` only: `dyld`
  passed, and crash reports `Reynard-2026-12-25-175636.ips` through
  `Reynard-2026-12-25-175702.ips` show `EXC_BAD_ACCESS` at address 0 in
  `libmozglue.dylib` from the mutex abort.
- Device result with the patched `libmozglue.dylib` also installed: the mutex
  abort is gone. Crash reports `Reynard-2026-12-25-181710.ips` through
  `Reynard-2026-12-25-182443.ips` show `EXC_CRASH (SIGABRT)` with `abort()`
  called on thread 0 (`MainThread`, queue `com.apple.CoreUI.ThemeRef-cache`).
  The app runs for 3–7 seconds, reaches `UIApplicationMain` from
  `nsAppShell::Run`, and aborts inside CoreUI.
- Syslog shows CoreUI opening UIKit's `Artwork.bundle/Assets.car` and
  reporting `CoreUI(DEBUG): Current version = 432.4, Linked UIKit version =
  9127`. No CoreUI assertion text was captured. The bundle's own `Assets.car`
  header contains `@(#)PROGRAM:CoreUI PROJECT:CoreUI-970.1` and
  `xcasset-compiler clean-room CAR writer (Assets.car v1)`; xtool's AssetKit
  targets CoreUI 970 (Xcode 26 / iOS 16+). This is the leading suspect, not a
  confirmed cause. The catalog also contained one JPEG (`amazon.com.jpg`),
  which newer asset catalogs can make incompatible with iOS 10 CoreUI.
- Syslog also shows `splashboardd` failing to generate the launch image
  (`UILaunchStoryboardErrorDomain Code=1`, "No such interface found") because
  `Info.plist` names `LaunchScreen` but the bundle has no compiled
  `LaunchScreen.storyboardc`.
- Resource fix prepared (not yet tested on device):
  `tools/release/prepare-ios10-resources.py` removes `Assets.car`, copies every
  universal imageset to loose `<name>.png`, `<name>@2x.png`, and `<name>@3x.png`
  files, and installs `tools/release/ios10/LaunchScreen.storyboardc`. The
  favicon `amazon.com.jpg` was converted to PNG. The launch storyboard now uses
  a literal white background without named colors or safe-area guides and was
  compiled to two `NIBArchive` nibs plus a binary `Info.plist`. The resource-fixed
  IPA at that stage (157,323,443 bytes, 3,316 entries; superseded by the
  WebRender build below) and the iPad app folder contain these resources
  (259 root PNGs and 3 storyboard files) and no `Assets.car`.
- The resource fix passed this stage on the device: a later launch loaded the
  browser home screen, then closed on the first WebRender frame (see the
  WebRender crash update below).
- Still open: the next device launch test with the software WebRender pref and
  MacIOSurface helper guard, then page rendering. The GitHub `v0.1.0-ios10`
  release asset was later updated with the binary patches and resource changes.

## WebRender crash update (2026-12-25)

- After the resource fix, the app loaded the browser home screen. Live syslog
  from 19:35–19:37 captures several crashes with
  `*** Terminating app due to uncaught exception 'NSInvalidArgumentException'`
  and `-[EAGLContext texImageIOSurface:target:internalFormat:width:height:format:type:plane:]:
  unrecognized selector sent to instance`.
- The crash stack's XUL frame `0x1027bf704` is base `0x1008cc000` plus
  `0x1ef3704` (`SurfacePoolCA::LockedPool::GetFramebufferForSurface` return
  address after `bl _objc_msgSend`), called from
  `webrender::renderer::Renderer::draw_frame` on the Renderer thread. The
  surrounding code is hardware WebRender's CoreAnimation surface pool
  (`gfx/layers/SurfacePoolCA.mm`), which calls the missing selector directly.
  The app's Developer "Hardware WebRender" option was off, but
  `gfx.webrender.software` defaulted to false and the bundled `mobile.js` did not
  set it, so Gecko chose hardware WebRender by default.
- Release fixes:
  - `tools/release/prepare-ios10-resources.py` appends
    `pref("gfx.webrender.software", true);` to
    `Frameworks/GeckoView.framework/Frameworks/defaults/pref/mobile.js`
    idempotently. `patches/mobile/ios/app/mobile.js.patch` adds the same default
    for future Gecko builds. With the static pref true, `gfxConfigManager`
    disables hardware WebRender and selects `RenderCompositorNativeSWGL` instead
    of the OpenGL/CoreAnimation path.
  - `patches/gfx/2d/MacIOSurfaceIOS.mm.patch` guards
    `MacIOSurfaceBindTexImageIOSurface` with `respondsToSelector:` and returns
    false on iOS 10. The already-built XUL cannot be rebuilt here, so
    `tools/release/patch-ios10-binaries.py` adds an entry trampoline at the
    helper and a 144-byte wrapper in a zero-filled `__TEXT` cave (`0xb980a20`);
    the wrapper calls `_object_getClass` and `_class_respondsToSelector` and
    either returns false or resumes the original helper body at `0x1b5c190`. The
    existing CodeDirectory page hashes are updated and verified.
- The WebRender rebuild (157,323,216 bytes, 3,316 entries, SHA-256
  `b7fae8394a4bdf25df2f312904013cfc30e234829e15f99269d80bee9ab747fb`; superseded
  by the WebExtension build below) contained the patched XUL (324,856,848 bytes)
  and mobile.js (4,626 bytes). The 20:32 device launch confirmed that the
  `texImageIOSurface` crash is gone; see the WebExtension crash update below.
- Hardware WebRender remains an explicit Developer opt-in on this build and is
  not supported on iOS 10 because `SurfacePoolCA` still calls the missing
  selector directly.

## WebExtension NSExtension crash update (2026-12-25)

- After the software WebRender and MacIOSurface fixes were installed, the
  launch at 20:32 got past the previous `texImageIOSurface` crash and reached
  WebExtension startup (`GeckoView:WebExtension:EnsureBuiltIn`). It then died at
  20:32:48 with `NSInvalidArgumentException`:
  `-[NSExtension beginExtensionRequestWithInputItems:error:]: unrecognized
  selector sent to instance`, `EXC_CRASH (SIGABRT)` on thread 3, queue
  `com.minh-ton.Reynard.ExtensionLaunchQueue`. PlugInKit reported one matching
  plugin before the abort.
- Cause: the engine patch `patches/modules/libpref/init/StaticPrefList.yaml.patch`
  sets the default of `extensions.webextensions.remote` to true, and
  `BrowserTabsRemoteAutostart()` is true on this port. The built-in extension
  therefore launched a remote extension child process, whose NSExtension launch
  calls `-[NSExtension beginExtensionRequestWithInputItems:error:]`. iOS 10
  provides the older completion-block API
  `beginExtensionRequestWithInputItems:completion:`, not that selector.
- Release fixes:
  - `tools/release/prepare-ios10-resources.py` appends
    `pref("extensions.webextensions.remote", false);` to bundled `mobile.js`
    idempotently, and `patches/mobile/ios/app/mobile.js.patch` adds the same
    default for future Gecko builds. WebExtensions now stay in the parent
    process.
  - `patches/ipc/glue/NSExtensionUtils.mm.patch` declares the iOS 10 completion
    selector and checks `respondsToSelector:` for it before starting a request,
    then calls the completion-block API with an 8-second semaphore timeout. The
    semaphore has an extra retain for the block, so a late completion after a
    timeout stays valid.
  - `tools/release/patch-ios10-binaries.py` redirects the already-built XUL
    call site at `0x15a405c` (in `-[ExtensionProcess
    startWithCompletion:]_block_invoke`) to a new PC-relative wrapper at
    `0xb980ab0` in the zero-filled `__TEXT` cave after the MacIOSurface wrapper.
    The call site uses `adrp x16; add x16; blr x16`; the wrapper checks the old
    selector, builds a stack block, calls the completion API, waits up to 8
    seconds, and returns a retained `NSUUID*` or nil. The wrapper uses only
    PC-relative addresses, so it remains valid after ASLR slide. Its heap
    descriptor also holds the semaphore/result context, so a late completion
    after the timeout writes valid memory.
- The NSExtension fix was packaged as a 157,322,411-byte IPA (3,316 entries,
  SHA-256 `4a7bd3316ec75a0bdc1f04bec273dd74f83078f1d14a9e2ced1c10d3b58df534`,
  XUL SHA-256
  `fc9b5fd59c90903b9793eee6354f9f5ad7d3744e60c2983c487df4d7789fc76a`,
  mobile.js SHA-256
  `884f30f2ff12a9c42a61c88315e596aa8e09c7c9141d138378b337d2f4436dd9`)
  and installed on the iPad over AFC. The next launch confirmed that the
  NSExtension crash is gone; see the VideoToolbox crash update below.

## VideoToolbox missing symbol crash update (2026-12-25)

- Live syslog after the NSExtension fix (launches at 21:57 and 22:28, including
  pid 984) shows no `NSExtension` or `unrecognized selector` messages during
  startup. The launches reached `GeckoView:WebExtension:EnsureBuiltIn` and then
  died with `EXC_CRASH (SIGABRT)` and:
  `DYLD, Symbol not found: _VTIsHardwareDecodeSupported | Referenced from:
  .../Reynard.app/Frameworks/XUL | Expected in:
  /System/Library/Frameworks/VideoToolbox.framework/VideoToolbox`.
  The crash frame is XUL `+0x5114bec`, the return address after the lazy import
  call in `mozilla::AppleDecoderModule::CanCreateHWDecoder(MediaCodec const&)`
  (symbol `0x5114aec`). iOS 10 VideoToolbox does not export that function, and
  the lazy bind aborts the process on the first media codec check.
- Release fixes:
  - `tools/release/patch-ios10-binaries.py` finds the
    `_VTIsHardwareDecodeSupported` import stub in the already-built XUL
    (`0xb978f84`, called only from `0x5114be8`) and replaces the 12-byte stub
    with `mov w0, #0; ret; nop`. `CanCreateHWDecoder` then reports no hardware
    decode support instead of binding the missing symbol. The stub must be the
    ordinary `adrp/ldr/br` lazy stub; if a future rebuild no longer imports the
    symbol, no binary patch is applied. CodeDirectory page hashes are updated
    and verified as for the other binary fixes.
  - `patches/dom/media/platforms/apple/AppleDecoderModule.cpp.patch` keeps the
    macOS direct call under `#ifdef XP_MACOSX` and, on iOS, loads
    `VTIsHardwareDecodeSupported` with `dlopen` + `dlsym` at run time. A missing
    symbol or a false result returns false, so future Gecko builds do not import
    the missing symbol on iOS 10.
- The new IPA is 157,322,457 bytes with 3,316 entries and SHA-256
  `8f916a53467cab1ce5ef06c6320e5b3ab503144f024da05e00ea28cafbb0baf0`. It contains
  XUL (324,856,848 bytes, SHA-256
  `77f1e4e58576f6ca9404a9698dfbcf13d32247ac3c2b1c54719e00a366d55c34`) and the
  same mobile.js. The iPad app folder was updated over AFC with a temporary
  file name and `mv`; the read-back SHA-256 matched the new XUL. The static
  checker now passes 126 checks with 2 toolchain warnings. That next launch is
  covered in the Skia variation axes crash update below.

## Skia variation axes crash update (2026-12-25)

- Live syslog launch facts after the VideoToolbox fix: pid 1009 at 23:34:34 (old
  container `AA36E186-FCD4-4959-9F60-3AB92EC267DB`) and pid 1014 at 23:37:02
  (new container `7D4F68D7-5876-4670-AB46-DA86A9EABB10` after the updated IPA was installed) both
  got past the `_VTIsHardwareDecodeSupported` stage. They loaded the UI and
  dispatched `GeckoView` events. Then both died on the main thread with
  `EXC_BAD_ACCESS (SIGSEGV)`, `KERN_INVALID_ADDRESS at 0x0000000000000000`.
- Crash location: XUL `+0x2415480` / `+0x2415474` inside
  `SkTypeface_Mac::getVariationAxes()` (symbol `0x2415404`). The function loads
  the weak CoreText data symbol `kCTFontVariationAxesAttribute` through GOT slot
  `0xe658388` and dereferences it at `0x2415480` (`ldr x1, [x8]`). iOS 10 does not
  export that symbol, so the GOT slot is null and the load faults at `0x0`.
- Release fix:
  - `tools/release/patch-ios10-binaries.py` finds the weak-symbol GOT load in
    `SkTypeface_Mac::getVariationAxes`, checks the following
    `CTFontDescriptorCopyAttribute` call and the existing
    `CTFontCopyVariationAxes` fallback at `0x24154d8`, then replaces the
    16-byte block at `0x2415470` (the `CTFontCopyFontDescriptor` call,
    descriptor store, and start of the weak-symbol load) with
    `str xzr, [sp, #0x20]; str xzr, [sp, #0x28]; b 0x24154d8; nop`. The two
    zero stores make the later `CFRelease` cleanup skip the old descriptor and
    attribute stack slots; skipping the descriptor copy also avoids a per-typeface
    leak of that `CTFontDescriptorRef`. The patcher parses the dyld bind table to confirm the
    GOT slot belongs to `kCTFontVariationAxesAttribute`, skips a rebuild that no
    longer imports the weak symbol, is idempotent, and updates and verifies all
    CodeDirectory page hashes.
  - `patches/gfx/skia/skia/src/ports/SkTypeface_mac_ct.cpp.patch` puts the fast
    `kCTFontVariationAxesAttribute` path under `#if !defined(SK_BUILD_FOR_IOS)`
    and keeps the `CTFontCopyVariationAxes` fallback for iOS, so future Gecko
    builds do not import the missing weak symbol there.
- The new IPA is 157,322,469 bytes with 3,316 entries and SHA-256
  `2c753e1ca75cfe6caa5d52d2db18982b780859cc7bd360ad521c99f0a163f2b4`. It contains XUL (324,856,848 bytes, SHA-256
  `5cf1648e3ca763e2722b53d976f9ca9ee47d08acb450a0c75705e0dc1902a657`) and the same mobile.js (4,964 bytes, SHA-256
  `884f30f2ff12a9c42a61c88315e596aa8e09c7c9141d138378b337d2f4436dd9`).
  The current iPad app container `7D4F68D7-5876-4670-AB46-DA86A9EABB10/Reynard.app` was updated
  over AFC with a temporary `XUL.skiafix` name and `mv`; the read-back SHA-256
  matched the new XUL. `/var/mobile/Media/Downloads/Reynard-Jailbroken.ipa` was
  also replaced and its read-back SHA-256 matched. The static checker now passes
  132 checks with 2 toolchain warnings. The next launch is not yet tested; if it
  fails, capture a new syslog before changing the package.

Run the static checks with:

```sh
python3 tools/development/check-ios10-gates.py
python3 tools/development/check-ios10-gates.py --strict
```

`--strict` treats the toolchain warnings as failures. It is the Phase 0 exit
gate and is expected to fail until the toolchain route is proven.

Legend:

- `[FIXED]`: source-level compatibility work is in the workspace.
- `[SHIM]`: fallback implementation for an API that is missing on iOS 10.
- `[GATE]`: feature is hidden or replaced on older iOS versions.
- `[DEVICE]`: needs an install, launch, or device test; no code fix is claimed.
- `[BLOCKER]`: known blocker for a stock build; needs a Phase 0 decision.

## Build, toolchain, and packaging gates

| Gate | State | Detail |
| --- | --- | --- |
| Deployment target | `[FIXED]` | `Reynard.xcconfig` is `10.0`; all 10 `project.pbxproj` target entries are `10.0`; `build-gecko.sh`, `build-idevice.sh`, and `create-ipa.sh` use `10.0`. |
| Xcode 26 static runtime workaround | `[FIXED]` | Removed the `clang/21/libclang_rt.ios.a` link workaround from `Reynard.xcconfig`; `OTHER_LDFLAGS` is back to `$(inherited)`. |
| Background modes | `[FIXED]` | Removed `processing` from `UIBackgroundModes` in `browser/Reynard/Resources/Info.plist`; `audio` and `fetch` remain. |
| CI workflow | `[FIXED]` | `.github/workflows/main.yml` runs the static iOS 10 gate checker, helper-script syntax checks, and JSON resource validation. Full Gecko/app builds are local because they need the xtool/WSL toolchain. |
| Installed xtool toolchain | `[BLOCKER]` | WSL Ubuntu 24.04 has `xtool` 1.24.0 (SwiftPM only) and `xtool2` 2.0.0-beta.2 (Xcode projects), with Swift 6.4.3. The installed Darwin SDK is built from Xcode 27.3: `SDKSettings.plist` lists `MinimumDeploymentTarget = 15.0` and `ValidDeploymentTargets` 15.0-27.3, so it cannot emit a 10.0 target. A direct `swiftc -target arm64-apple-ios10.0` probe with Swift 6.4.3 failed to import the Swift module because the SDK reports Apple Swift 6.4.4; the probe never reached deployment-target validation. |
| Older SDK for xtool | `[BLOCKER]` | Xcode 13.4's iOS 15.5 SDK supports deployment targets 9.0-15.5, so it can supply the needed iOS 10 target. It is not installed. In beta.2, `xtool2 sdk install <path>` accepts Xcode.xip, Xcode.app, or a darwin.xtoolsdk; newer 2.0.0 betas rename it to `xtool xcode install <path>`. Whether xtool2 2.0.0-beta.2 accepts Xcode 13.4 and whether Swift 6.4.3 can compile its modules is untested. |
| xtool project build | `[FIXED]` | `browser/Reynard.xcodeproj` built with xtool 2.0.0-beta.5 for `arm64-apple-ios10.0` on WSL. Storyboards are still compiled separately: `tools/release/prepare-ios10-resources.py` installs the prebuilt `LaunchScreen.storyboardc`, and the packaging step handles resources and signing. |
| Toolchain floor | `[BLOCKER]` | Without an older SDK, xtool2 with the Xcode 27.3 SDK cannot target 10.0. Xcode 13.4 is the newest Xcode with an iOS 10-capable SDK, but the current app sources still have 80 post-iOS-15 SDK branches that cannot compile against its iOS 15.5 SDK, and Xcode 13.4's Swift 5.6 compiler cannot parse 436 shorthand bindings plus 4 `any Protocol` existentials (details below). The Phase 0 toolchain spike must prove an xtool2 + Xcode 13.4 SDK route (Swift 6.4.3 importing the old SDK is untested) or another route before a compile gate is possible. |
| Loader format | `[DEVICE]` | The final arm64 Mach-O must have an iOS 10 minimum-version load command and no chained fixups. Check with `otool -l` or `llvm-objdump`, and `nm -m` or `llvm-nm`. |
| Entitlements and JIT | `[DEVICE]` | Private entitlements and the pre-iOS 26 RWX JIT patch are only proven on iOS 12. Test installation, `spawnRoot`, and the JIT benchmark on iOS 10. |
| Helper extension | `[DEVICE]` | `browser/Helper/Info.plist` uses `com.apple.app.non-ui-extension.multiple-instances`. If installd rejects the bundle on iOS 10, ship the first milestone without the Helper extension and disable its launch path. |

### Toolchain gap: Xcode 13.4 compiler and iOS 15.5 SDK

Two independent source-level blockers remain for the Xcode 13.4
compiler/SDK path:

1. **Swift 5.7 syntax.** `check-ios10-gates.py` counts at least 436 shorthand
   optional bindings (105 `guard let self else`, 199 other shorthand
   `guard let`, and 132 shorthand `if let`) and 4 `any Protocol` existentials
   in `browser/GeckoView/Events/EventDispatcher.swift` and
   `browser/GeckoView/Runtime/GeckoRuntime.swift`. Xcode 13.4 ships Swift 5.6,
   which cannot parse this syntax. A stock Xcode 13.4 build needs a Swift 5.6
   source downgrade pass; xtool2's Swift 6.4.3 compiler parses it, but its
   ability to import Xcode 13.4's Swift 5.6 modules is untested.
2. **Post-iOS-15 SDK symbols.** There are 80 `#available(iOS 16/17/18/26, *)`
   branches and 12 inverse `#unavailable(iOS 16/17/18/26...)` checks in app
   Swift files. They use symbols that do not exist in Xcode 13.4's iOS 15.5
   SDK (for example `UIGlassEffect`, `layoutGuide(for:)`, iOS 17.5 Pencil
   APIs, and newer sheet-detent APIs). Runtime availability checks do not make
   those symbols compile. Xcode 13.4, or xtool2 with the Xcode 13.4 SDK, needs
   compile-time `#if __IPHONE_OS_VERSION_MAX_ALLOWED` guards around the newer
   branches and fallbacks for the iOS 10 paths. xtool2's installed Xcode 27.3
   SDK has those symbols but cannot target 10.0.

Phase 0 must choose and prove one route:

- **Route A:** xtool2 app build using an Xcode 13.4 SDK, after adding the
  compile-time guards above; build Gecko with the same SDK if xtool's C++/Rust
  toolchain supports it, otherwise use Xcode 13.4 on a Mac. This keeps the
  loader and deployment target path clean. Use Xcode 13.4 on a Mac for the app
  only if xtool2 rejects the older SDK. If Swift 6.4.3 cannot import the SDK's
  Swift 5.6 modules, the Swift 5.6 source downgrade is also required.
- **Route B:** build Gecko with the newer Xcode 27.3 SDK/toolchain (on WSL if
  xtool's C++/Rust toolchain is proven, otherwise on macOS), and link it with
  an app built through xtool2 using an Xcode 13.4 SDK (or a newer Swift
  compiler with the old SDK, if it works). Disable LTO. This is an experiment
  until the stub boots on iOS 10.

The current workspace changes do not claim that either route builds.

## Engine gates

The iOS 10 engine audit is in `docs/IOS10_ENGINE_AUDIT.md`. The critical and
high startup blockers plus the medium protocol-conformance issue are fixed at
source level in the patches below. All 13 iOS 10-critical patch files were
applied cleanly in a temporary git tree against upstream Firefox
`FIREFOX_156_0_RELEASE` sources (existing-file patches) or checked as new-file
patches, and their hunk line counts were validated locally. No Gecko configure
or compile was run.

| ID | Patch area | State | Implementation and remaining check |
| --- | --- | --- | --- |
| E1 | `patches/netwerk/system/ios/*` | `[FIXED]` | `nsIOSNetworkLinkService` now uses a weak `Network.framework` link, keeps the iOS 12+ `nw_*` path under `@available`/`__builtin_available`, and falls back to `SCNetworkReachability` plus `CFNetwork` proxy settings on iOS 10. VPN, private DNS, expensive-link, and constrained-link state are reported as unknown when unavailable. Test DNS, proxy, Wi-Fi/cellular transitions, and DoH on a device. |
| E2 | `nsWindow.mm.patch`, `nsLookAndFeel.mm.patch` | `[FIXED]` | `userInterfaceStyle` reads and `UIUserInterfaceStyleDark` comparisons are inside `if (@available(iOS 13.0, *))`; iOS 10 always reports light theme. |
| E3 | `nsAppShell.mm.patch` | `[FIXED]` | Thermal APIs and notifications are guarded for iOS 11+; the thermal ivar is `NSInteger`; iOS 10 reports `nominal`. `-buildMenuWithBuilder:` is annotated `API_AVAILABLE(ios(14.0))`. |
| E4 | `GeckoPencilSupport.*.patch` | `[FIXED]` | Removed always-loaded `UIPencilInteractionDelegate` conformance; `UIPencilInteraction` creation, delegate assignment, and `addInteraction:` are inside an iOS 12.1+ guard with a nil check. |
| E5 | `nsWindow.mm.patch` | `[FIXED]` | `safeAreaInsets` and `safeAreaLayoutGuide` reads are guarded for iOS 11+; iOS 10 uses zero insets and a zero toolbar top margin. `-safeAreaInsetsDidChange` is annotated `API_AVAILABLE(ios(11.0))`. |
| E6 | `RTCCameraVideoCapturer.m.patch` | `[FIXED]` | Scene orientation lookup is behind `@available(iOS 13.0, *)` with a `statusBarOrientation` fallback. Camera device types are built in a mutable array with guards for iOS 10.2, 11.1, and 13.0 constants. |
| E7 | `gfxUIKitVsyncSource.mm.patch` | `[FIXED]` | `maximumFramesPerSecond` is behind `@available(iOS 10.3, *)` and falls back to 60 FPS. |
| E8 | `GeckoPointerSupport.h.patch`, `GeckoEditableSupport.mm.patch` | `[FIXED]` | Removed always-loaded `UIPointerInteractionDelegate`, `UITextInteractionDelegate`, and `UITextSelectionDisplayInteractionDelegate` conformances; delegates are assigned through `(id)self` inside existing runtime guards. |
| E9 | Helper extension | `[DEVICE]` | Test bundle installation on iOS 10 before relying on the Helper extension; keep a no-helper package path as fallback. |
| E10 | JIT and entitlements | `[DEVICE]` | Verify unsandboxed launch, `spawnRoot`, JIT benchmark, and memory-status entitlement behavior on iOS 10. |
| E11 | Memory pressure, keyboard, VideoToolbox | `[DEVICE]` | Lower-severity audit items L1-L3 still need device validation: footprint sampling revision, hardware keyboard path, and newer VideoToolbox keys. |
| E12 | `patches/gfx/skia/skia/src/ports/SkTypeface_mac_ct.cpp.patch` | `[FIXED]` | `SkTypeface_Mac::getVariationAxes` uses `CTFontCopyVariationAxes` on iOS instead of the weak `kCTFontVariationAxesAttribute` symbol that iOS 10 does not export. Release packaging applies the equivalent binary patch to XUL; verify on the next device launch. |

## App UI gates

`browser/Reynard/Client/Extensions/UICompat.swift` contains the iOS 10 and
iOS 11/12 fallback layer. 66 Swift files are modified in the workspace (the UI
compatibility pass plus the follow-up trait/color guard fixes and whitespace
cleanup). All 66 modified Swift files were syntax-parsed with
`swiftc -frontend -parse`; this is not a typecheck or a build.

| Area | State | Detail |
| --- | --- | --- |
| Dynamic Type | `[SHIM]` | `AppFontMetrics` replaces direct `UIFontMetrics` calls (iOS 11+) and scales from the body Dynamic Type setting on iOS 10. |
| Layout guides | `[SHIM]` | Scroll-view `contentLayoutGuide`/`frameLayoutGuide` uses are inside `#available(iOS 11.0, *)` branches with pinned container/label fallbacks on iOS 10. |
| Safe areas | `[SHIM]` | `appSafeTopAnchor`, `appSafeBottomAnchor`, `appSafeLeadingAnchor`, `appSafeTrailingAnchor`, `appSafeCenterXAnchor`, and `appSafeAreaInsets` use safe-area APIs on iOS 11+ and edge/top/bottom layout guides on iOS 10. |
| Table batch updates | `[SHIM]` | `appPerformBatchUpdates` uses `beginUpdates`/`endUpdates` on iOS 10. |
| Stack spacing, large titles, rounded corners | `[SHIM]` | `appSetCustomSpacing`, `appDisableLargeTitle`, and `appApplyTopCornerRadius` gate iOS 11+ APIs. |
| Scroll inset adjustment | `[SHIM]` | `appDisableAutomaticContentInsetAdjustment` walks the responder chain and sets `automaticallyAdjustsScrollViewInsets = false` on iOS 10. Call it after the view enters the view hierarchy (existing call sites do). |
| Colors, blur, status bar, fonts, menus | `[SHIM]`/`[GATE]` | Semantic colors, monospaced font, inset-grouped tables, continuous corners, search-field alignment, blur styles, dark-content status bar, and a `UIAlertController` context-menu fallback are gated for iOS 10. `appDynamic(light:dark:)` returns the light color on iOS 10/12 without calling a dark-mode closure. Trait appearance reads use `UITraitCollection.appIsDark` and `appHasDifferentUserInterfaceStyle(from:)`, which return light/false below iOS 13. Scene-based lifecycle paths stay behind iOS 13 guards; `main.swift` keeps the legacy launch path. |
| Toolbar/UI residue | `[FIXED]` | Direct iOS 11 APIs were removed outside availability guards; remaining references in `TopToolbar`, `HomepageRootViewController`, `ReaderSettingsViewController`, `SidebarMenuViewController`, and `JITFailure` are inside iOS 11/16/26 guards or have explicit fallbacks. All unguarded `traitCollectionDidChange` style reads and the `TabBarCell` dynamic-color closure were replaced with guarded helpers; the checker now rejects raw `userInterfaceStyle` access and iOS 13-only system color literals outside `UICompat.swift`. |
| App-layer compile and runtime | `[DEVICE]` | Needs an Xcode build (after the toolchain decision) and on-device checks of launch, window setup, rotation, navigation, homepage, tabs, settings, text input, file pickers, downloads, share sheet, Reader mode, and JIT failure UI. |

## Device validation checklist

These items cannot be verified by static checks on this machine and remain
open:

1. Build Gecko with the chosen toolchain and confirm configure accepts the
   10.0 target; compile and link the app.
2. Inspect the final binary with `otool -l` or `llvm-objdump`, and `nm -m` or
   `llvm-nm`.
3. Install with the chosen iOS 10 jailbreak and AppSync setup; record whether
   the Helper extension is accepted.
4. Cold launch, verify no missing-selector crash in window attach, dark-theme,
   thermal, Pencil, safe-area, camera, or vsync paths.
5. Test networking: link changes, DNS, HTTP/2, TLS, proxy detection, DoH.
6. Test the main browser flows and the 1 GB memory / JIT benchmark checks.
