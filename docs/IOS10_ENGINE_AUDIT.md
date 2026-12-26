# iOS 10 Engine Compatibility Audit

Status: original read-only source audit. **Build update (2026-12-25):** Gecko 156 built and linked, the app built with xtool for `arm64-apple-ios10.0`, and the signed IPA was packaged with release-packaging binary fixes. **Device launch update (2026-12-25):** on iPad Air 1 (iOS 10.3.3) the patched app gets past `dyld` for the earlier fixes and the `libmozglue.dylib` `MutexImpl` first-fit policy abort, reaches UIKit, and passes the earlier CoreUI asset stage after the loose-PNG and launch-storyboard resource fix. A later launch loaded the browser home screen and then closed on the first WebRender frame: live syslog shows `-[EAGLContext texImageIOSurface:...]` `unrecognized selector` in `SurfacePoolCA::LockedPool::GetFramebufferForSurface`. A later 20:32 launch got past that crash and reached WebExtension startup, then aborted on `-[NSExtension beginExtensionRequestWithInputItems:error:]: unrecognized selector` in the `com.minh-ton.Reynard.ExtensionLaunchQueue` thread. With `extensions.webextensions.remote=false` and the iOS 10 completion-API fallback for `NSExtension` installed, that crash no longer appears in the live syslog; the 21:57 and 22:28 launches reached `EnsureBuiltIn` and then aborted in `dyld` on the missing VideoToolbox symbol `_VTIsHardwareDecodeSupported` in `AppleDecoderModule::CanCreateHWDecoder`. Release packaging replaces that lazy import stub in XUL with a return-false sequence, and the source patch resolves the symbol with `dlopen` + `dlsym` at run time. The 23:34 and 23:37 launches then got past VideoToolbox and dispatched GeckoView events, but crashed in the main thread with `EXC_BAD_ACCESS (SIGSEGV)` at `0x0` in `SkTypeface_Mac::getVariationAxes` because the weak `kCTFontVariationAxesAttribute` symbol is null on iOS 10. Release packaging now skips that lookup and uses the `CTFontCopyVariationAxes` fallback, and the source patch guards the fast path for iOS; the next device launch is not yet tested. Page rendering, JIT, networking, media, and Helper extension behavior remain untested.

> **Resolution update (2026-12-25):** Source-level fixes for C1-C5, H1, H2, M1, the Network.framework fallback, and the `JITFailure` app UI are included. The Gecko patch for M1 was also corrected to cast the delegate as `(id)self` inside the runtime guard. Gecko compiled and linked with these patches. H3/H4 and L1-L3 still need install and device validation. The line numbers below are audit-time references; see `docs/IOS10_GATES.md` and `README.md` for the current gate list and build status.

## Update (2026-12-26): toolbar offset backport (upstream 9593607)

The repository now backports upstream Reynard commit `9593607` ("More fixes for fixed/sticky elements, menus, pickers, viewport sizing, anchor jumps, snapping and scroll restoration being offset by the toolbar"). This changes 23 patch files in the engine tree, adds `patches/layout/painting/nsCSSRendering.cpp.patch`, removes the obsolete `patches/gfx/layers/apz/src/ExpectedGeckoMetrics.cpp.patch`, and updates the Swift files `GeckoSession.swift`, `ContentView.swift`, and `ToolbarController.swift` to the new engine interface. The new engine build and local IPA contain this change. Device testing is still pending.

## Post-build device finding: hardware WebRender on iOS 10 (2026-12-25)

The live syslog after the resource fix shows the browser home screen loading,
followed by repeated Renderer-thread crashes:

- Exception: `*** Terminating app due to uncaught exception 'NSInvalidArgumentException'`,
  `-[EAGLContext texImageIOSurface:target:internalFormat:width:height:format:type:plane:]: unrecognized selector sent to instance`.
- Stack: XUL base `0x1008cc000`; frame `0x1027bf704` is offset `0x1ef3704`,
  inside `SurfacePoolCA::LockedPool::GetFramebufferForSurface` just after the
  `objc_msgSend` call; the caller is Rust
  `webrender::renderer::Renderer::draw_frame` on the Renderer thread.
- Cause: `gfx/layers/SurfacePoolCA.mm` calls `texImageIOSurface:...` directly on
  the `EAGLContext` for the hardware WebRender CoreAnimation FBO path. iOS 10's
  EAGLContext does not implement that selector. Hardware WebRender was active by
  default because `gfx.webrender.software` defaults to false and the bundled
  `mobile.js` did not enable it; the app's Developer "Hardware WebRender" switch
  only forces hardware on and does not control the default.
- Source and packaging fixes:
  - `patches/mobile/ios/app/mobile.js.patch` adds
    `pref("gfx.webrender.software", true);`; packaging enforces the same pref in
    the built `Frameworks/GeckoView.framework/Frameworks/defaults/pref/mobile.js`.
  - `patches/gfx/2d/MacIOSurfaceIOS.mm.patch` guards
    `MacIOSurfaceBindTexImageIOSurface` with `respondsToSelector:` (the helper
    also calls the missing selector for MacIOSurface texture binding).
    `tools/release/patch-ios10-binaries.py` applies an equivalent binary guard to
    the existing XUL build with an entry trampoline and relocated wrapper in
    zero-filled `__TEXT`.
  - The software pref makes `gfxConfigManager` mark hardware WebRender disabled
    and selects `RenderCompositorNativeSWGL`; hardware WebRender's CoreAnimation
    path remains unsupported on iOS 10 and should not be enabled.

## Post-build device finding: NSExtension launch on iOS 10 (2026-12-25)

The launch after the software WebRender and MacIOSurface fixes got past the
`texImageIOSurface` crash and reached WebExtension startup. It then died with:

- Exception: `*** Terminating app due to uncaught exception
  'NSInvalidArgumentException'`, `-[NSExtension
  beginExtensionRequestWithInputItems:error:]: unrecognized selector sent to
  instance`, `EXC_CRASH (SIGABRT)` on thread 3, queue
  `com.minh-ton.Reynard.ExtensionLaunchQueue`.
- Cause: `patches/modules/libpref/init/StaticPrefList.yaml.patch` defaults
  `extensions.webextensions.remote` to true and remote autostart is true on this
  port, so the built-in extension started a remote extension child process. The
  child launch used the synchronous
  `beginExtensionRequestWithInputItems:error:` selector. iOS 10 provides the
  completion-block API `beginExtensionRequestWithInputItems:completion:` instead.
- Source and packaging fixes:
  - Bundled `mobile.js` and `patches/mobile/ios/app/mobile.js.patch` set
    `pref("extensions.webextensions.remote", false);`, keeping WebExtensions in
    the parent process; the resource preparer enforces the pref in the built app.
  - `patches/ipc/glue/NSExtensionUtils.mm.patch` declares the completion API and
    checks `respondsToSelector:` for it before starting a request. It uses the
    completion block with an 8-second semaphore timeout and keeps a retain for
    the block so a late completion after a timeout stays safe.
  - `tools/release/patch-ios10-binaries.py` redirects the existing XUL call site
    at `0x15a405c` to a PC-relative wrapper at `0xb980ab0` that checks the old
    selector, invokes the completion API through a stack block, waits up to 8
    seconds, and returns a retained `NSUUID*` or nil. The wrapper builds its
    block descriptor, semaphore/result context, and function pointers from
    PC-relative runtime addresses; the heap context keeps a late completion safe
    after the timeout.

The NSExtension fix was packaged as a 157,322,411-byte IPA (3,316 entries,
SHA-256 `4a7bd3316ec75a0bdc1f04bec273dd74f83078f1d14a9e2ced1c10d3b58df534`). It
contained XUL SHA-256
`fc9b5fd59c90903b9793eee6354f9f5ad7d3744e60c2983c487df4d7789fc76a` and
mobile.js SHA-256
`884f30f2ff12a9c42a61c88315e596aa8e09c7c9141d138378b337d2f4436dd9`. The iPad app
folder was updated over AFC and read-back hashes matched. The next launch
confirmed that the NSExtension crash is gone; see the VideoToolbox finding
below.

## Post-build device finding: missing VideoToolbox symbol on iOS 10 (2026-12-25)

The live syslog after the NSExtension fix (launches at 21:57 and 22:28, including
pid 984) shows no `NSExtension` or `unrecognized selector` messages during
startup. The launches reached `GeckoView:WebExtension:EnsureBuiltIn` and then
died with `EXC_CRASH (SIGABRT)` and `DYLD, Symbol not found:
_VTIsHardwareDecodeSupported | Referenced from:
.../Reynard.app/Frameworks/XUL | Expected in:
/System/Library/Frameworks/VideoToolbox.framework/VideoToolbox`. The crash
frame is XUL `+0x5114bec`, the return address after the lazy import call in
`mozilla::AppleDecoderModule::CanCreateHWDecoder(MediaCodec const&)` (symbol
`0x5114aec`). iOS 10 VideoToolbox does not export that function, and the lazy
bind aborts the process on the first media codec check.

- Source and packaging fixes:
  - `patches/dom/media/platforms/apple/AppleDecoderModule.cpp.patch` keeps the
    macOS direct call under `#ifdef XP_MACOSX` and, on iOS, loads
    `VTIsHardwareDecodeSupported` with `dlopen` + `dlsym` at run time. A missing
    symbol or a false result returns false, so future Gecko builds do not import
    the missing symbol on iOS 10.
  - `tools/release/patch-ios10-binaries.py` replaces the 12-byte
    `_VTIsHardwareDecodeSupported` import stub in the already-built XUL
    (`0xb978f84`, called only from `0x5114be8`) with `mov w0, #0; ret; nop`.
    `CanCreateHWDecoder` then reports no hardware decode support. The patch is
    idempotent, skips a rebuild that no longer imports the symbol, and updates
    and verifies all CodeDirectory page hashes.

The new IPA is 157,322,457 bytes (3,316 entries, SHA-256
`8f916a53467cab1ce5ef06c6320e5b3ab503144f024da05e00ea28cafbb0baf0`). It contains
XUL SHA-256 `77f1e4e58576f6ca9404a9698dfbcf13d32247ac3c2b1c54719e00a366d55c34`
and the same mobile.js. The iPad app folder was updated over AFC and the
read-back hash matched the new XUL. The next device launch is not yet tested.

## Post-build device finding: null kCTFontVariationAxesAttribute on iOS 10 (2026-12-25)

The live syslog after the VideoToolbox fix (pid 1009 at 23:34:34 and pid 1014 at
23:37:02 in the new app container `7D4F68D7-5876-4670-AB46-DA86A9EABB10`) shows that startup gets
past the `_VTIsHardwareDecodeSupported` stage: the UI loads and GeckoView events
are dispatched. Both launches then die on the main thread with
`EXC_BAD_ACCESS (SIGSEGV)`, `KERN_INVALID_ADDRESS at 0x0000000000000000`, at XUL
`+0x2415480` / `+0x2415474` in `SkTypeface_Mac::getVariationAxes()` (symbol
`0x2415404`). The function loads the weak CoreText data symbol
`kCTFontVariationAxesAttribute` from GOT slot `0xe658388` and dereferences it at
`0x2415480` (`ldr x1, [x8]`). iOS 10 does not export that symbol, so the weak
pointer is null. The existing `CTFontCopyVariationAxes` fallback starts at
`0x24154d8` (thunk `0x9b3b288`).

- Source and packaging fixes:
  - `patches/gfx/skia/skia/src/ports/SkTypeface_mac_ct.cpp.patch` wraps the
    `kCTFontVariationAxesAttribute` fast path in `#if !defined(SK_BUILD_FOR_IOS)`
    and keeps the `CTFontCopyVariationAxes(fFontRef.get())` fallback for iOS.
  - `tools/release/patch-ios10-binaries.py` replaces the 16-byte block at
    `0x2415470` in XUL (the `CTFontCopyFontDescriptor` call, descriptor store,
    and start of the weak-symbol load) with `str xzr, [sp, #0x20];
    str xzr, [sp, #0x28]; b 0x24154d8; nop`. The zero stores make the later
    `CFRelease` cleanup skip the old descriptor and attribute stack slots;
    skipping the descriptor copy also avoids a per-typeface leak of that
    `CTFontDescriptorRef`. The patcher confirms the GOT
    slot with the dyld bind table, skips a rebuild that no longer imports the
    weak symbol, is idempotent, and updates and verifies all CodeDirectory page
    hashes.

The new IPA is 157,322,469 bytes (3,316 entries, SHA-256
`2c753e1ca75cfe6caa5d52d2db18982b780859cc7bd360ad521c99f0a163f2b4`). It contains XUL SHA-256
`5cf1648e3ca763e2722b53d976f9ca9ee47d08acb450a0c75705e0dc1902a657` and the same mobile.js. The current iPad app
container (`7D4F68D7-5876-4670-AB46-DA86A9EABB10/Reynard.app`) and
`/var/mobile/Media/Downloads/Reynard-Jailbroken.ipa` were updated over AFC, and
the read-back hashes matched. The next device launch is not yet tested.

Post-release follow-up (2026-12-26): additional iOS 10 fixes were added after the v0.1.0-ios10 release. `CreateCTFontFromCGFontWithVariations` now keeps the supplied CoreText descriptor for installed faces that have no variation dictionary, so iOS system-font text shapes and measures with the same face that WebRender draws. The HTTP User-Agent fallback derives the iOS major version from `kern.osrelease` instead of a hard-coded 18.0. Proxy detection also checks HTTPS and SOCKS proxies. The Helper extension guards missing Objective-C methods and `NSExtensionMain`, the JIT helper resolves persona symbols at run time, and `ptrace_jit` checks its PID argument. Device validation is still pending for these changes.

Scope reviewed: `patches/**`, engine-facing app/bridging code (`browser/Reynard/JIT`, `browser/Reynard/Bridging`, `browser/Reynard/Shared`), and related metadata. `patches/netwerk/system/ios/*` was handled by a separate workstream and is summarized in the Network section; it is no longer work in progress.

Fix status after the first workspace pass:

| Finding | Status |
| --- | --- |
| C1-C5 (startup-path engine blockers) | Fixed in the engine patches |
| H1 (RTCCamera scenes and camera types), H2 (vsync max FPS) | Fixed in the engine patches |
| H3 (Helper extension), H4 (entitlements/JIT) | Open: needs install/device test |
| M1 (newer protocol conformances) | Fixed: all four conformances removed and delegates cast under guards |
| L1-L3 (memory sampling, keyboard, VideoToolbox) | Open: needs device validation |
| Network.framework dependency | Fixed with the iOS 10 SystemConfiguration/CFNetwork fallback |
| Adjacent `JITFailure` app UI issue | Fixed via `UICompat.swift` shims and availability guards |

Ranking used here:

- **Critical**: runs on the startup path or blocks installation on iOS 10.
- **High**: breaks a major feature, or crashes when that feature is first used.
- **Medium**: compile or loader warning with likely runtime risk, or loss of an important fallback.
- **Low**: degradation or an untested assumption that needs device verification.

Line numbers are in the current workspace files at audit time. They can move as sibling workstreams edit.

## Summary

| ID | Severity | Area | Issue |
| --- | --- | --- | --- |
| C1 | Critical | `nsWindow.mm.patch` | Unguarded iOS 13 `userInterfaceStyle` in view attach and trait-change paths |
| C2 | Critical | `nsLookAndFeel.mm.patch` | Unguarded iOS 13 `userInterfaceStyle` in look-and-feel init |
| C3 | Critical | `nsAppShell.mm.patch` | Unguarded iOS 11 thermal-state APIs in `didFinishLaunching`; unannotated iOS 14 menu method |
| C4 | Critical | `GeckoPencilSupport.mm.patch` / `.h.patch` | Unconditional `UIPencilInteraction` creation; class and protocol are iOS 12.1+ |
| C5 | Critical | `nsWindow.mm.patch` | Unguarded iOS 11 safe-area APIs in layout and resize paths |
| H1 | High | `RTCCameraVideoCapturer.m.patch` | Unguarded iOS 13 scene lookup and iOS 10.2/11.1/13 camera type constants |
| H2 | High | `gfxUIKitVsyncSource.mm.patch` | `UIScreen.maximumFramesPerSecond` is iOS 10.3+, called unguarded |
| H3 | High | Helper `Info.plist`, `NSExtensionUtils.mm.patch` | Extension point and private XPC launch path are unverified, and may block installation on iOS 10 |
| H4 | High | Entitlements and JIT path | Private entitlements and main-process JIT assumptions are only proven on iOS 12 |
| M1 | Medium | `GeckoEditableSupport.mm.patch`, `GeckoPointerSupport.h.patch` | Protocol conformances to newer iOS protocols are compiled into always-loaded classes |
| L1 | Low | `MemoryPressureMonitorIOS.cpp.patch` | Footprint sampling requires a newer `TASK_VM_INFO` revision and can silently stay off on iOS 10 |
| L2 | Low | `GeckoKeyboardSupport.mm.patch` | Private hardware-keyboard path and newer `UIKey` selectors need iOS 10 testing |
| L3 | Low | `AppleVTEncoder.cpp.patch` / `AppleVTDecoder.cpp.patch` | Newer VideoToolbox keys are nil-checked, but not validated on iOS 10 |

## Critical findings

### C1. `nsWindow.mm.patch`: unguarded iOS 13 `userInterfaceStyle`

Files and lines:

- `patches/widget/uikit/nsWindow.mm.patch:374-377` in `-didMoveToWindow`
- `patches/widget/uikit/nsWindow.mm.patch:392-409` in `-traitCollectionDidChange:`
- Uses `self.traitCollection.userInterfaceStyle` and `UIUserInterfaceStyleDark` at lines 376, 398-399, and 407.

Problem: both `UITraitCollection.userInterfaceStyle` and `UIUserInterfaceStyleDark` are iOS 13.0+. `-didMoveToWindow` runs when the browser's `ChildView` attaches to its window, so iOS 10 will send an unknown selector (`userInterfaceStyle`) during startup. `-traitCollectionDidChange:` has the same problem whenever traits change. This was safe at a 12.4 baseline and becomes a compile availability warning plus a runtime crash at 10.0.

Suggested fix: add a helper that returns `NO` on iOS below 13, or wrap both call sites in `if (@available(iOS 13.0, *))`. Call `nsLookAndFeel::SetSystemUsesDarkTheme(false)` on older systems if the setter must still run. Do not mention `UIUserInterfaceStyleDark` outside an availability guard.

Validation: cold launch on iOS 10; attach/detach the view; rotate and change appearance-related traits.

### C2. `nsLookAndFeel.mm.patch`: unguarded dark-theme lookup during initialization

Files and lines:

- `patches/widget/uikit/nsLookAndFeel.mm.patch:26-34` defines `GetSystemUsesDarkTheme()`
- `patches/widget/uikit/nsLookAndFeel.mm.patch:219-222` calls it from `GetIntImpl` for `IntID::SystemUsesDarkTheme`
- `patches/widget/uikit/nsLookAndFeel.mm.patch:250-256` calls it unconditionally from `EnsureInit()`

Problem: line 30 reads `[UIScreen mainScreen].traitCollection.userInterfaceStyle` (iOS 13.0+) and line 31 compares against `UIUserInterfaceStyleDark`. `EnsureInit()` is called from `NativeInit`, so this is on the startup path and will crash on iOS 10 even if C1 is fixed.

Suggested fix: make `GetSystemUsesDarkTheme()` return `false` below iOS 13, using `if (@available(iOS 13.0, *))` around the trait query. The compat color helpers at lines 44-70 are already guarded correctly.

Validation: cold launch on iOS 10; query theme/look-and-feel values before first page load.

### C3. `nsAppShell.mm.patch`: unguarded iOS 11 thermal state and unannotated iOS 14 menu method

Files and lines:

- `patches/widget/uikit/nsAppShell.mm.patch:45-57`: `ThermalStateData(NSProcessInfoThermalState)` and thermal-state constants (iOS 11.0+)
- `patches/widget/uikit/nsAppShell.mm.patch:97`: `NSProcessInfoThermalState mThermalState` instance variable
- `patches/widget/uikit/nsAppShell.mm.patch:121-123`: reads `processInfo.thermalState` and `processInfo.lowPowerModeEnabled`
- `patches/widget/uikit/nsAppShell.mm.patch:146-149`: registers for `NSProcessInfoThermalStateDidChangeNotification`
- `patches/widget/uikit/nsAppShell.mm.patch:170-173`: sends the initial thermal and power notifications
- `patches/widget/uikit/nsAppShell.mm.patch:250-267`: `-thermalStateDidChange:` reads `[NSProcessInfo processInfo].thermalState`
- `patches/widget/uikit/nsAppShell.mm.patch:9,107-112`: imports `UIMenuBuilder.h` and implements `-buildMenuWithBuilder:`

Problem: `NSProcessInfoThermalState`, `NSProcessInfo.thermalState`, and `NSProcessInfoThermalStateDidChangeNotification` are iOS 11.0+. `lowPowerModeEnabled` and `NSProcessInfoPowerStateDidChangeNotification` are older (iOS 9) and can stay. The thermal read and observer registration run directly inside `application:didFinishLaunchingWithOptions:` before Gecko starts. On iOS 10 this means an unrecognized `thermalState` selector and/or a nil notification name. The iOS 12 baseline already documents that nil UIKit notification constants caused launch crashes on iOS 12.

`-buildMenuWithBuilder:` and `UIMenuBuilder` are iOS 14.0+. UIKit will not call this method on iOS 10, so it is not a runtime crash by itself, but it needs `API_AVAILABLE(ios(14.0))` on the method (or a guarded definition) to compile cleanly against target 10.0.

Suggested fix:

- Default `mThermalState` to nominal on iOS below 11.
- Wrap the `thermalState` read, the thermal notification registration, and the `-thermalStateDidChange:` body in `if (@available(iOS 11.0, *))`.
- Always send `u"nominal"` for `system-thermal-state-changed` below iOS 11, and skip the thermal observer entirely.
- Annotate or gate `-buildMenuWithBuilder:` with `API_AVAILABLE(ios(14.0))`.

Validation: cold launch on iOS 10; foreground/background transitions; verify no notification is registered with a nil name.

### C4. `GeckoPencilSupport`: `UIPencilInteraction` is iOS 12.1+ and is created unconditionally

Files and lines:

- `patches/widget/uikit/GeckoPencilSupport.h.patch:25`: `@interface GeckoPencilSupport : NSObject <UIPencilInteractionDelegate>`
- `patches/widget/uikit/GeckoPencilSupport.mm.patch:138-162`: `-initWithView:geckoChild:`
- `patches/widget/uikit/GeckoPencilSupport.mm.patch:147-153`: correctly guards hover recognizer behind `SupportsIOSVersion(16, 1)`
- `patches/widget/uikit/GeckoPencilSupport.mm.patch:155-161`: creates `UIPencilInteraction` and calls `[mView addInteraction:]` with no availability guard
- `patches/widget/uikit/nsWindow.mm.patch:201-209`: constructs `GeckoPencilSupport` for every `ChildView`, during startup

Problem: Apple documents `UIPencilInteraction` and `UIPencilInteractionDelegate` as iOS 12.1+. The hover creation at lines 147-153 is guarded, but the base pencil interaction at lines 155-161 is not. On iOS 10 the class is weak-linked and absent. Creation returns nil, the delegate assignment is a no-op, and `[mView addInteraction:nil]` is then called on every child-view initialization. At best this logs and drops the feature; at worst `addInteraction:nil` raises during startup. The unguarded protocol conformance in the header is a second availability violation. This is a startup-path port blocker because the object is created in `nsWindow.mm.patch`.

Suggested fix:

- Wrap lines 155-161 in `if (@available(iOS 12.1, *))` or `SupportsIOSVersion(12, 1)` and only call `addInteraction:` inside that guard.
- Do not declare `UIPencilInteractionDelegate` conformance in the always-loaded public interface on a target below 12.1. Either drop compile-time conformance and cast under the availability guard, or split the delegate into an available-only helper class.
- Keep `pencilTouchesFromTouches:` working for ordinary Pencil touches if those APIs exist on iOS 10, but do not construct `UIPencilInteraction`.

Validation: cold launch on iOS 10; no `UIPencilInteraction` class lookup; verify `ChildView` initialization completes.

### C5. `nsWindow.mm.patch`: unguarded iOS 11 safe-area APIs

Files and lines:

- `patches/widget/uikit/nsWindow.mm.patch:138-139`: declares `-updateSafeAreaInsets` and `-safeAreaInsetsDidChange`
- `patches/widget/uikit/nsWindow.mm.patch:377,419`: calls `updateSafeAreaInsets` from `-didMoveToWindow` and `-layoutSubviews`
- `patches/widget/uikit/nsWindow.mm.patch:422-457`: reads `window.safeAreaInsets` at line 432
- `patches/widget/uikit/nsWindow.mm.patch:459-462`: calls `[super safeAreaInsetsDidChange]`
- `patches/widget/uikit/nsWindow.mm.patch:1133`: calls `[mNativeView updateSafeAreaInsets]`
- `patches/widget/uikit/nsWindow.mm.patch:1149-1156`: reads `window.safeAreaLayoutGuide.layoutFrame.origin` and `window.safeAreaInsets.top`

Problem: `UIView.safeAreaInsets`, `UIView.safeAreaLayoutGuide`, and `-safeAreaInsetsDidChange` are iOS 11.0+. `-didMoveToWindow` and `-layoutSubviews` run during startup and every resize. On iOS 10 this is an unrecognized selector on `UIWindow` and a compile availability error/warning. The earlier iOS 12 baseline work never had to guard these because 12.4 includes them.

Suggested fix:

- Guard `safeAreaInsets` and `safeAreaLayoutGuide` reads with `if (@available(iOS 11.0, *))`.
- On iOS 10, compute the top margin from `UIApplication.sharedApplication.statusBarFrame` overlap with the window (or use zero insets for the first milestone) and still call `UpdateSafeAreaInsets` so Gecko's state is initialized.
- Define a compat inset setter/helper; do not call `[super safeAreaInsetsDidChange]` below iOS 11. If the method is kept for iOS 11+, guard its body and its selector use.
- Guard the `safeAreaLayoutGuide` calculation at lines 1149-1156 and fall back to zero `minimumTopMargin`.

Validation: cold launch; rotate; show/hide the status bar; attach/detach the window on iOS 10.

## High findings

### H1. `RTCCameraVideoCapturer.m.patch`: unguarded scene lookup and newer camera type constants

Files and lines:

- `patches/third_party/libwebrtc/sdk/objc/components/capturer/RTCCameraVideoCapturer.m.patch:10-34`: `RTCActiveWindowScene()` uses `UIApplication.sharedApplication.connectedScenes`, `UIScene`, `UIWindowScene`, and `UISceneActivationStateForegroundActive` with no availability guard
- `patches/third_party/libwebrtc/sdk/objc/components/capturer/RTCCameraVideoCapturer.m.patch:78`: `-initWithDelegate:` calls `RTCCurrentAppOrientation()`
- `patches/third_party/libwebrtc/sdk/objc/components/capturer/RTCCameraVideoCapturer.m.patch:128-137,154-171`: other unguarded `RTCCurrentAppOrientation()` calls on capture start, device orientation, and app orientation changes
- `patches/third_party/libwebrtc/sdk/objc/components/capturer/RTCCameraVideoCapturer.m.patch:99-109`: `+defaultCaptureDeviceTypes` returns an array literal containing:
  - `AVCaptureDeviceTypeBuiltInDualCamera` (iOS 10.2+) at line 106
  - `AVCaptureDeviceTypeBuiltInTrueDepthCamera` (iOS 11.1+) at line 105
  - `AVCaptureDeviceTypeBuiltInUltraWideCamera` (iOS 13.0+) at line 104
  - `AVCaptureDeviceTypeBuiltInDualWideCamera` (iOS 13.0+) at line 107
  - `AVCaptureDeviceTypeBuiltInTripleCamera` (iOS 13.0+) at line 108

Problem: the orientation helper is iOS 13+ only, but it is called unconditionally from camera initialization and orientation handlers. On iOS 10, `connectedScenes` is an unknown selector, so camera/WebRTC capture setup crashes. Separately, five camera type constants in the array literal are weak-linked and unavailable on parts of the iOS 10 range. A nil entry in an Objective-C array literal raises, and even a non-crashing lookup loses the camera list.

Suggested fix:

- Inside `RTCActiveWindowScene()`, return `nil` when `@available(iOS 13.0, *)` is false. `RTCCurrentAppOrientation()` already has a legacy `statusBarOrientation` fallback.
- Build `defaultCaptureDeviceTypes` from a mutable array:
  - Always add `AVCaptureDeviceTypeBuiltInWideAngleCamera` and `AVCaptureDeviceTypeBuiltInTelephotoCamera`.
  - Add `AVCaptureDeviceTypeBuiltInDualCamera` only at iOS 10.2+.
  - Add `AVCaptureDeviceTypeBuiltInTrueDepthCamera` only at iOS 11.1+.
  - Add `AVCaptureDeviceTypeBuiltInUltraWideCamera`, `AVCaptureDeviceTypeBuiltInDualWideCamera`, and `AVCaptureDeviceTypeBuiltInTripleCamera` only at iOS 13.0+.
- Recheck the rest of the camera patch for any new constants behind the same weak-link rule.

Validation: camera permission prompt, capture session start, front/back switch, and orientation rotation on iOS 10.

### H2. `gfxUIKitVsyncSource.mm.patch`: `maximumFramesPerSecond` is iOS 10.3+, not iOS 10.0

Files and lines:

- `patches/gfx/thebes/gfxUIKitVsyncSource.mm.patch:57-60`: `MaxFPS()` calls `[aScreen maximumFramesPerSecond]`
- `patches/gfx/thebes/gfxUIKitVsyncSource.mm.patch:174-180`: `Initialize()` calls `SetVsyncRateForScreen([UIScreen mainScreen])`
- `patches/gfx/thebes/gfxUIKitVsyncSource.mm.patch:235-264`: `ConfigureFrameRate()` and `SetVsyncRateForScreen()` call `MaxFPS()`

Problem: Apple documents `UIScreen.maximumFramesPerSecond` as iOS 10.3+. A deployment target of 10.0 includes 10.0 through 10.2, where the selector is absent. This is called during vsync source initialization, so it can crash early on those versions. `CADisplayLink.preferredFramesPerSecond` and `targetTimestamp` are iOS 10.0+, so those are safe at the 10.0 floor.

Suggested fix: wrap the `maximumFramesPerSecond` read with `if (@available(iOS 10.3, *))` and return 60 on older versions, or use `respondsToSelector:`. Raising the project minimum to 10.3 is a product decision, not a code fix, and would exclude 10.0 to 10.2 devices.

Validation: launch on 10.0/10.1/10.2 if those images are available; otherwise at least inspect the availability-guarded object file and test 10.3.x.

### H3. Helper extension point and private launch path are unverified on iOS 10

Files and lines:

- `browser/Helper/Info.plist:16-17`: `NSExtensionPointIdentifier` is `com.apple.app.non-ui-extension.multiple-instances`
- `browser/Helper/Info.plist:21-28`: `XPCService` with `_MultipleInstances` and `_ProcessType = App`
- `patches/ipc/glue/NSExtensionUtils.mm.patch:102-110`: resolves `Reynard Helper.appex` from `PlugIns`
- `patches/ipc/glue/NSExtensionUtils.mm.patch:203-224`: starts private `NSExtension` request and obtains an XPC connection
- `patches/ipc/glue/NSExtensionUtils.mm.patch:299-330`: `NSExtensionProcess::StartProcess` and `MakeLibXPCConnection`

Problem: the iOS 12 baseline notes say it replaced a newer extension point with `com.apple.app.non-ui-extension.multiple-instances` to make iOS 12 install. That identifier and `_MultipleInstances` are not known-good on iOS 10. An unknown `NSExtensionPointIdentifier` can make installation reject the whole app bundle, not just the helper. If installation succeeds, the private `NSExtension` + `_xpcConnection` launch path is still unverified on iOS 10. Because the engine is intended to run single-process on iOS 12, the helper may be removable for the first iOS 10 milestone, but that must be tested.

Suggested fix or validation:

1. First install attempt on iOS 10 should use the current bundle and record whether AppSync/installd accepts `Reynard Helper.appex`.
2. If installation fails, build a first milestone package without the Helper extension and disable the code paths that request it.
3. If the helper is required, find and test a legacy non-UI extension point that installd accepts on iOS 10. Do not guess a replacement identifier.

This is an unverified install-time hypothesis, but it is high impact and cheap to test first.

### H4. Entitlements and main-process JIT assumptions are only proven on iOS 12

Files and lines:

- `browser/Reynard/Entitlements/Reynard.private.entitlements:7-10`: `com.apple.developer.kernel.extended-virtual-addressing`, `com.apple.developer.kernel.increased-memory-limit`
- `browser/Reynard/Entitlements/Reynard.private.entitlements:13-24`: `com.apple.private.memorystatus`, `platform-application`, `com.apple.private.security.no-sandbox`, container and persona entitlements
- `browser/Reynard/Entitlements/Reynard.private.entitlements:25-38`: IOKit AGX user-client classes and mach lookup names
- `browser/Reynard/Entitlements/Reynard.private.entitlements:41-51`: `com.apple.developer.web-browser` and `com.apple.CommCenter.fine-grained`
- `browser/Reynard/JIT/JITController.swift:28-30`: `usePtraceJIT()` keys off the no-sandbox entitlement
- `browser/Reynard/JIT/JITController.swift:43-48`: DDI guard is skipped when `usePtraceJIT()` is true
- `browser/Reynard/JIT/JITController.swift:76-90`: on iOS below 13, tries the ptrace helper against `getpid()` before Gecko starts
- `browser/Reynard/JIT/JITEnabler.m:83-120`: runs `spawnRoot` with the ptrace helper
- `browser/Reynard/Shared/Utils.m:56-90`: `spawnRoot` uses private persona spawn attributes
- `browser/Reynard/JIT/Unsandboxed/ptrace_jit.c:30-58`: helper exits unless running as uid 0 and uses `PT_ATTACHEXC` / `PT_DETACH`
- `patches/js/src/jit/ProcessExecutableMemory.cpp.patch:133-149`: pre-iOS 26 path uses plain RX mapping and RWX/RX `mprotect` transitions without `MAP_JIT`
- `patches/js/src/jit/ProcessExecutableMemory.cpp.patch:399-419`: `ReprotectRegion` uses the same pre-iOS 26 `mprotect` path

Problem: these are runtime and signing assumptions, not confirmed compile errors. The first iOS 10 package will use the unsandboxed entitlement path. Unknown or unsupported entitlement keys may be ignored, or may change how AppSync/jailbreak installers sign and launch the app. The helper requires uid 0, which depends on `spawnRoot` persona overrides working with the iOS 10 kernel and on the jailbreak's AppSync setup. The JIT memory patch was verified on iOS 12 checkra1n, not iOS 10. The persona spawn symbols are documented by XNU as iOS 9.0+, so they should link, but root spawning still needs device proof.

Possible outcomes: launch rejection, JIT helper failure with silent interpreter fallback, or JIT enabled but `mprotect` rejected. The app should not crash if the helper fails; verify that fallback is silent and functional.

Suggested validation:

- Install and cold launch with the exact iOS 10 jailbreak and AppSync version.
- Log whether `getEntitlementValue("com.apple.private.security.no-sandbox")` is true and whether `spawnRoot` returns 0.
- Run the JIT benchmark page in `browser/Reynard/Resources/Diagnostics` and read the warmup shape.
- Run `about:memory` or the memory diagnostics page after launch; check whether `memorystatus_control` changes the limit on iOS 10.
- Remove or gate entitlement keys only after device logs show they cause problems.

## Medium and low findings

### M1. Protocol conformances to newer iOS protocols are compiled into always-loaded classes

Files and lines:

- `patches/widget/uikit/GeckoEditableSupport.mm.patch:423-425`: `ChildView (Shared)` conforms to `UITextInteractionDelegate` (iOS 13.0+)
- `patches/widget/uikit/GeckoEditableSupport.mm.patch:533-535`: `ChildView (Modern)` conforms to `UITextSelectionDisplayInteractionDelegate` (iOS 17.0+)
- `patches/widget/uikit/GeckoPointerSupport.h.patch:29-30`: conforms to `UIPointerInteractionDelegate` (iOS 13.4+)
- `patches/widget/uikit/GeckoPencilSupport.h.patch:25`: conforms to `UIPencilInteractionDelegate` (iOS 12.1+)

Problem: the actual object use is guarded in several places, for example `GeckoEditableSupport.mm.patch:639-651` and `3131-3150`, and `GeckoPointerSupport.mm.patch:146-162` returns early below iOS 13.4. However, the class declarations themselves reference protocol symbols that do not exist on iOS 10. This is at least a compile availability warning and possibly an Objective-C runtime warning or load problem. It is not proven to crash.

Suggested fix: remove compile-time protocol conformance from headers/categories that exist on iOS 10. Set delegates through `(id<...>)self` inside the availability-guarded code, or move each delegate into a separate class that is only instantiated on systems that have the protocol.

Resolution: fixed in the workspace. The `UIPencilInteractionDelegate`, `UIPointerInteractionDelegate`, `UITextInteractionDelegate`, and `UITextSelectionDisplayInteractionDelegate` conformances were removed; each delegate assignment now uses `(id)self` inside the existing availability guard.

Validation: launch and inspect console for protocol warnings; exercise touch, text editing, and (on 12.1+) Pencil paths.

### L1. Memory footprint sampling may stay disabled on iOS 10

Files and lines:

- `patches/xpcom/base/MemoryPressureMonitorIOS.cpp.patch:157-165`

Problem: `UpdateFootprintLevel()` calls `task_info` with `TASK_VM_INFO` and returns early unless the kernel fills at least `TASK_VM_INFO_REV4_COUNT`. Older XNU kernels may only return REV1 or a lower count, so footprint-based pressure detection is skipped. The dispatch memory-pressure source and `UIApplication` memory warning still call into the watcher, so this is reduced sensitivity, not a crash.

Suggested fix: on older revisions, use available fields or fall back to dispatch memory-pressure events only. Validate on a 1 GB device by triggering memory warnings and checking the watcher fires.

### L2. Hardware keyboard path uses private selectors and needs iOS 10 validation

Files and lines:

- `patches/widget/uikit/GeckoKeyboardSupport.mm.patch:800-806`: private `_handleKeyUIEvent:` and `_hidEvent`
- `patches/widget/uikit/GeckoKeyboardSupport.mm.patch:898-929`: `pressesEnded:` uses `respondsToSelector:` before reading `press.key` and `key.keyCode`

Problem: `UIPress.key` and `UIKey` are newer APIs (iOS 13.4+). The code avoids direct property access with `respondsToSelector:`, so this should not crash, but hardware keyboard handling may not work on iOS 10's older UIKit event path. This is a functionality gap to test, not a confirmed availability crash. `UIKeyModifierFlags` itself is old enough for the target.

Validation: connect a Bluetooth or camera-adapter keyboard on iOS 10; type into a page and check modifier handling.

### L3. Newer VideoToolbox keys are nil-checked but untested on iOS 10

Files and lines:

- `patches/dom/media/platforms/apple/AppleVTEncoder.cpp.patch`: weak-linked keys loaded into local variables and checked for null before use
- `patches/dom/media/platforms/apple/AppleVTDecoder.cpp.patch:33-36`: iOS 14+/macOS 11+ guard for decoder keys

The encoder patch no longer inserts unguarded keys into CFDictionary creation. Missing keys become nil and are skipped. That looks safe by inspection, but the comment itself notes iOS 12 behavior was untested; smoke-test camera capture and H.264 encode/decode on iOS 10 before treating it as verified.

## Checked with no blocking finding

- `patches/media/libcubeb/src/cubeb_audiounit_ios.mm.patch:157-166`: `AVAudioSessionCategoryOptionAllowBluetoothHFP` is iOS 1.0+, and `AVAudioSessionCategoryOptionAllowBluetoothA2DP` plus `AllowAirPlay` are iOS 10.0+.
- `patches/widget/uikit/nsClipboard.mm.patch:276-287`: `UIPasteboardOptionLocalOnly` and `setItems:options:` are iOS 10.0+.
- `patches/widget/uikit/ScreenHelperUIKit.mm.patch:69-74`: `potentialEDRHeadroom` is guarded with `@available(iOS 16.0, *)`.
- `patches/dom/media/systemservices/objc_video_capture/device_info_objc.mm.patch:14-16,30-32,43-45`: `isSuspended` is guarded with `@available(iOS 14.0, *)`.
- `patches/widget/uikit/GeckoTouchSupport.mm.patch:50-62,293-299`: indirect-pointer touch checks are gated on `SupportsPointerInput()`, and `UIEvent.buttonMask` is checked with `respondsToSelector:`.
- `patches/widget/uikit/GeckoEditableSupport.mm.patch:56-76,639-651`: `UIMenuController` hide/show helpers and `UITextInteraction` creation are guarded for iOS 13+.
- `patches/dom/geolocation/GeolocationSystemUIKit.mm.patch:230-237`: implements both the iOS 14 authorization callback and the older callback, so older systems still get the legacy method.
- `patches/gfx/layers/NativeLayerCA.mm.patch:174-180`: `CVBufferCopyAttachments` is guarded with `@available(iOS 15.0, macOS 12.0, *)`.
- `browser/Reynard/JIT/JITController.swift:378-385`: `connectedScenes` access in the JIT UI helper is guarded by `#available(iOS 13.0, *)`.

## Resolved in workspace: Network.framework fallback

At audit time `patches/netwerk/system/ios/*` still had a strong `-framework Network` link, an unconditional `Network/Network.h` import and `nw_path_monitor_t` / `nw_path_t` members, and unguarded `nw_path_*` calls.

The workspace now contains the `SystemConfiguration` / `SCNetworkReachability` and `CFNetwork` fallback:

- `patches/netwerk/system/ios/moz.build.patch`: `-framework SystemConfiguration` and `-weak_framework Network` (plus `-framework CFNetwork`).
- `patches/netwerk/system/ios/nsIOSNetworkLinkService.h.patch`: no `Network/Network.h` import; opaque `void*` handles plus `SCNetworkReachabilityRef`.
- `patches/netwerk/system/ios/nsIOSNetworkLinkService.mm.patch`: keeps the iOS 12+ Network.framework path under `@available` / `__builtin_available` and uses `SCNetworkReachability` plus `CFNetworkCopySystemProxySettings` on iOS 10; VPN, private DNS, expensive-link, and constrained-link state are reported as unknown where no fallback is reliable.

This still needs a Gecko compile and iOS 10 network testing; see `docs/IOS10_GATES.md`.

## Adjacent app-layer issue (outside patch ownership)

Resolution: the `JITFailure` screen was updated in the workspace UI compatibility pass.

`browser/Reynard/JIT/Interface/JITFailure.swift` is not an engine patch, and an app UI workstream may already cover it. It is noted here because `JITController` can present this screen when JIT setup fails, and it contained the same iOS 11/13 API pattern:

- line 86: `UIFontMetrics(forTextStyle: .title1)` (iOS 11+)
- lines 175-177 and 196: `safeAreaLayoutGuide` (iOS 11+)
- lines 208-213: `contentLayoutGuide` and `frameLayoutGuide` (iOS 11+)

The workspace fix replaces `UIFontMetrics` with `AppFontMetrics`, guards `safeAreaLayoutGuide` with the `appSafe*Anchor` helpers, and falls back to scroll-view edges on iOS 10 where `contentLayoutGuide`/`frameLayoutGuide` are unavailable. Typecheck and runtime verification remain pending.

## Suggested fix order

1. C1 through C5: remove startup crashes and the unconditional `UIPencilInteraction` creation.
2. H2: guard `maximumFramesPerSecond`, or explicitly raise the floor to 10.3.
3. H1: guard scene orientation and camera type constants before any camera testing.
4. H3: test installation with and without the Helper extension on iOS 10.
5. H4: verify entitlements, `spawnRoot`, and JIT with the benchmark page.
6. M1 and L1 through L3: validate or fix during the first successful on-device boot.
7. Rebuild with the 10.0 deployment target and treat `-Wunguarded-availability-new` as an error; then check the final binary with `otool -l` and `nm -m`.

No compile or runtime result is claimed for any fix above.
