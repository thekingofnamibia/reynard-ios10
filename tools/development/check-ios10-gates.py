#!/usr/bin/env python3
"""Static checks for the arm64 iOS 10 Reynard port.

This script does not compile anything. It validates build metadata, the iOS 10
engine patches, UI compatibility shim coverage, and reports source-level
toolchain gaps that still need a Phase 0 decision.

Usage:
    python3 tools/development/check-ios10-gates.py
    python3 tools/development/check-ios10-gates.py --strict
"""

from __future__ import annotations

import argparse
import plistlib
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

errors: list[str] = []
warnings: list[str] = []
passed = 0
_cache: dict[str, str] = {}

HUNK_RE = re.compile(
    r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@(.*)$"
)
SWIFT_GUARD_SELF_RE = re.compile(r"\bguard\s+let\s+self\s+else\b")
SWIFT_GUARD_OTHER_RE = re.compile(
    r"\bguard\s+let\s+(?!self\b)[A-Za-z_][A-Za-z0-9_]*\s*(?=,|\belse\b)"
)
SWIFT_IF_LET_RE = re.compile(
    r"\bif\s+let\s+[A-Za-z_][A-Za-z0-9_]*\s*(?=\{|,|\belse\b|\))"
)
SWIFT_ANY_RE = re.compile(r"\bany\s+[A-Z][A-Za-z0-9_]*")
SWIFT_POST15_AVAILABLE_RE = re.compile(
    r"#available\(iOS\s+(?:16|17|18|26)(?:\.\d+)*\s*,"
)
SWIFT_POST15_UNAVAILABLE_RE = re.compile(
    r"#unavailable\(iOS\s+(?:16|17|18|26)(?:\.\d+)*"
)
SWIFT_RAW_TRAIT_STYLE_RE = re.compile(
    r"(?:traitCollection|previousTraitCollection|traits|\$0)\??\.userInterfaceStyle\b"
)
SWIFT_IOS13_COLOR_RE = re.compile(
    r"(?<![A-Za-z0-9_])\.(?:label|secondaryLabel|tertiaryLabel|quaternaryLabel|"
    r"systemBackground|secondarySystemBackground|tertiarySystemBackground|"
    r"systemGroupedBackground|secondarySystemGroupedBackground|"
    r"tertiarySystemGroupedBackground|systemFill|secondarySystemFill|"
    r"tertiarySystemFill|quaternarySystemFill|placeholderText|separator|"
    r"opaqueSeparator|systemGray[2-6]|systemIndigo|systemMint|systemCyan|"
    r"systemBrown)\b"
)

CRITICAL_PATCHES = [
    "patches/netwerk/system/ios/nsIOSNetworkLinkService.h.patch",
    "patches/netwerk/system/ios/nsIOSNetworkLinkService.mm.patch",
    "patches/netwerk/system/ios/moz.build.patch",
    "patches/widget/uikit/nsWindow.mm.patch",
    "patches/widget/uikit/nsLookAndFeel.mm.patch",
    "patches/widget/uikit/nsAppShell.mm.patch",
    "patches/widget/uikit/GeckoPencilSupport.h.patch",
    "patches/widget/uikit/GeckoPencilSupport.mm.patch",
    "patches/widget/uikit/GeckoPointerSupport.h.patch",
    "patches/widget/uikit/GeckoPointerSupport.mm.patch",
    "patches/widget/uikit/GeckoEditableSupport.mm.patch",
    "patches/gfx/thebes/gfxUIKitVsyncSource.mm.patch",
    "patches/third_party/libwebrtc/sdk/objc/components/capturer/RTCCameraVideoCapturer.m.patch",
]


def fail(message: str) -> None:
    errors.append(message)


def warn(message: str) -> None:
    warnings.append(message)


def text(rel: str) -> str:
    if rel in _cache:
        return _cache[rel]
    path = ROOT / rel
    if not path.exists():
        fail(f"missing file: {rel}")
        _cache[rel] = ""
        return ""
    value = path.read_text(encoding="utf-8", errors="replace")
    _cache[rel] = value
    return value


def require(rel: str, needle: str, description: str) -> None:
    global passed
    if needle in text(rel):
        passed += 1
    else:
        fail(f"{rel}: missing {description} (expected substring: {needle!r})")


def require_count(rel: str, needle: str, minimum: int, description: str) -> None:
    global passed
    count = text(rel).count(needle)
    if count >= minimum:
        passed += 1
    else:
        fail(
            f"{rel}: {description}; found {count} occurrence(s) of "
            f"{needle!r}, need at least {minimum}"
        )


def require_regex(rel: str, pattern: str, description: str) -> None:
    global passed
    if re.search(pattern, text(rel), re.MULTILINE):
        passed += 1
    else:
        fail(f"{rel}: missing {description} (regex: {pattern!r})")


def forbid(rel: str, needle: str, description: str) -> None:
    global passed
    if needle not in text(rel):
        passed += 1
    else:
        fail(f"{rel}: forbidden {description} (found: {needle!r})")


def forbid_regex(rel: str, pattern: str, description: str) -> None:
    global passed
    if not re.search(pattern, text(rel), re.MULTILINE):
        passed += 1
    else:
        fail(f"{rel}: forbidden {description} (regex: {pattern!r})")


def check_patch_structure(rel: str) -> None:
    """Check unified diff hunk counts and new-file offsets locally."""
    global passed
    path = ROOT / rel
    if not path.exists():
        fail(f"missing file: {rel}")
        return
    lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    if not lines or not lines[0].startswith("diff --git "):
        fail(f"{rel}: missing 'diff --git' header")
        return
    issues: list[str] = []
    i = 0
    delta = 0
    hunks = 0
    while i < len(lines):
        line = lines[i]
        match = HUNK_RE.match(line)
        if line.startswith("diff --git "):
            delta = 0
            i += 1
            continue
        if not match:
            i += 1
            continue
        hunks += 1
        old_start = int(match.group(1))
        old_count = int(match.group(2) or "1")
        new_start = int(match.group(3))
        new_count = int(match.group(4) or "1")
        i += 1
        body: list[str] = []
        while (
            i < len(lines)
            and not HUNK_RE.match(lines[i])
            and not lines[i].startswith("diff --git ")
        ):
            body.append(lines[i])
            i += 1
        actual_old = sum(1 for b in body if b.startswith(" ") or b.startswith("-"))
        actual_new = sum(1 for b in body if b.startswith(" ") or b.startswith("+"))
        if (actual_old, actual_new) != (old_count, new_count):
            issues.append(
                f"line {i}: hunk counts say -{old_count}/+{new_count}, "
                f"body has -{actual_old}/+{actual_new}"
            )
        expected_new = 1 if old_start == 0 else old_start + delta
        if new_start != expected_new:
            issues.append(
                f"line {i}: new start +{new_start}, expected +{expected_new}"
            )
        bad = [b for b in body if b and b[0] not in " +-\\"]
        if bad:
            issues.append(f"line {i}: malformed hunk line {bad[0]!r}")
        delta += actual_new - actual_old
    if hunks == 0:
        issues.append("no hunks found")
    if issues:
        for issue in issues:
            fail(f"{rel}: {issue}")
    else:
        passed += 1


def check_build_settings() -> None:
    xcconfig = "browser/Configuration/Reynard.xcconfig"
    require_regex(
        xcconfig,
        r"^IPHONEOS_DEPLOYMENT_TARGET\s*=\s*10\.0\s*$",
        "10.0 deployment target",
    )
    forbid_regex(
        xcconfig,
        r"^IPHONEOS_DEPLOYMENT_TARGET\s*=\s*12",
        "12.x deployment target",
    )
    require_regex(
        xcconfig,
        r"^OTHER_LDFLAGS\s*=\s*\$\(inherited\)\s*$",
        "clean inherited linker flags",
    )
    forbid_regex(
        xcconfig,
        r"^\s*OTHER_LDFLAGS\b.*libclang_rt",
        "active Xcode 26 static runtime path",
    )

    pbxproj = "browser/Reynard.xcodeproj/project.pbxproj"
    target_count = len(
        re.findall(r"IPHONEOS_DEPLOYMENT_TARGET = 10\.0;", text(pbxproj))
    )
    if target_count == 10:
        global passed
        passed += 1
    else:
        fail(
            f"{pbxproj}: expected 10 build settings at 10.0, found {target_count}"
        )
    forbid_regex(
        pbxproj,
        r"IPHONEOS_DEPLOYMENT_TARGET = 12",
        "12.x deployment target entry",
    )

    require(
        "tools/development/build-gecko.sh",
        "--enable-ios-target=10.0",
        "Gecko configure target 10.0",
    )
    require(
        "tools/development/build-idevice.sh",
        'DEPLOYMENT_TARGET="10.0"',
        "Rust dependency target 10.0",
    )
    require(
        "tools/release/create-ipa.sh",
        "-miphoneos-version-min=10.0",
        "JIT helper minimum OS 10.0",
    )

    plist_rel = "browser/Reynard/Resources/Info.plist"
    plist_path = ROOT / plist_rel
    if not plist_path.exists():
        fail(f"missing file: {plist_rel}")
    else:
        try:
            with plist_path.open("rb") as handle:
                plist = plistlib.load(handle)
        except Exception as exc:  # pragma: no cover - defensive
            fail(f"{plist_rel}: cannot parse plist: {exc}")
        else:
            modes = plist.get("UIBackgroundModes", [])
            if "processing" not in modes:
                passed += 1
            else:
                fail(f"{plist_rel}: UIBackgroundModes still has 'processing'")
            if "audio" in modes and "fetch" in modes:
                passed += 1
            else:
                warn(
                    f"{plist_rel}: unexpected UIBackgroundModes {modes!r}; "
                    "review on iOS 10"
                )


def check_engine_patches() -> None:
    for rel in CRITICAL_PATCHES:
        check_patch_structure(rel)

    ns_window = "patches/widget/uikit/nsWindow.mm.patch"
    require_count(
        ns_window,
        "if (@available(iOS 13.0, *)) {",
        3,
        "dark-mode availability guards",
    )
    require_count(
        ns_window,
        "if (@available(iOS 11.0, *)) {",
        2,
        "safe-area availability guards",
    )
    require(
        ns_window,
        "nsLookAndFeel::SetSystemUsesDarkTheme(false);",
        "iOS 10 light-theme fallback",
    )
    require_count(
        ns_window,
        "- (void)safeAreaInsetsDidChange API_AVAILABLE(ios(11.0))",
        2,
        "safe-area callback availability annotations",
    )
    require(
        ns_window,
        "LayoutDeviceIntMargin safeAreaInsets(0, 0, 0, 0);",
        "iOS 10 zero-inset default",
    )

    ns_look = "patches/widget/uikit/nsLookAndFeel.mm.patch"
    require(ns_look, "sSystemUsesDarkTheme = false;", "iOS 10 dark-theme fallback")
    require(ns_look, "if (@available(iOS 13.0, *)) {", "dark-theme guard")

    ns_shell = "patches/widget/uikit/nsAppShell.mm.patch"
    require(
        ns_shell,
        "static const char16_t* ThermalStateData(NSProcessInfoThermalState aState)",
        "thermal-state helper declaration",
    )
    require(
        ns_shell,
        "API_AVAILABLE(ios(11.0)) {",
        "annotated thermal-state helper",
    )
    require(ns_shell, "NSInteger mThermalState;", "storage type safe below iOS 11")
    forbid(
        ns_shell,
        "NSProcessInfoThermalState mThermalState;",
        "iOS 11-typed thermal ivar",
    )
    require_count(
        ns_shell,
        "if (@available(iOS 11.0, *)) {",
        4,
        "thermal availability guards",
    )
    require(
        ns_shell,
        'NotifyObserverTopic("system-thermal-state-changed", u"nominal");',
        "nominal thermal notification fallback",
    )
    require(
        ns_shell,
        "API_AVAILABLE(ios(14.0))",
        "iOS 14 menu builder annotation",
    )

    pencil_header = "patches/widget/uikit/GeckoPencilSupport.h.patch"
    forbid_regex(
        pencil_header,
        r"@interface\s+GeckoPencilSupport\s*:\s*NSObject\s*<\s*UIPencilInteractionDelegate",
        "always-loaded UIPencilInteractionDelegate conformance",
    )
    pencil_impl = "patches/widget/uikit/GeckoPencilSupport.mm.patch"
    require(pencil_impl, "if (@available(iOS 12.1, *)) {", "Pencil guard")
    require(
        pencil_impl,
        "initWithDelegate:(id)self",
        "availability-guarded Pencil delegate cast",
    )
    require(pencil_impl, "if (mPencilInteraction) {", "nil-safe addInteraction")

    pointer_header = "patches/widget/uikit/GeckoPointerSupport.h.patch"
    forbid(
        pointer_header,
        "UIPointerInteractionDelegate",
        "always-loaded UIPointerInteractionDelegate conformance",
    )
    require(
        "patches/widget/uikit/GeckoPointerSupport.mm.patch",
        "initWithDelegate:(id)self",
        "availability-guarded pointer delegate cast",
    )

    editable = "patches/widget/uikit/GeckoEditableSupport.mm.patch"
    require(
        editable,
        "@interface ChildView (Shared) <UIKeyInput, UITextInput>",
        "legacy shared category without iOS 13 protocol conformance",
    )
    require(
        editable,
        "@interface ChildView (Modern) <UIGestureRecognizerDelegate>",
        "modern category without iOS 17 protocol conformance",
    )
    forbid(
        editable,
        "UITextInteractionDelegate>",
        "always-loaded iOS 13 text interaction protocol conformance",
    )
    forbid(
        editable,
        "UITextSelectionDisplayInteractionDelegate>",
        "always-loaded iOS 17 selection protocol conformance",
    )
    require_count(
        editable,
        "delegate = (id)self;",
        2,
        "guarded text interaction delegate casts",
    )

    vsync = "patches/gfx/thebes/gfxUIKitVsyncSource.mm.patch"
    require(vsync, "if (@available(iOS 10.3, *)) {", "maximumFramesPerSecond guard")
    require(vsync, "return kMinFPS;", "60 FPS fallback")

    camera = (
        "patches/third_party/libwebrtc/sdk/objc/components/capturer/"
        "RTCCameraVideoCapturer.m.patch"
    )
    require(camera, "if (@available(iOS 13.0, *)) {", "scene orientation guard")
    forbid(camera, "RTCActiveWindowScene", "unguarded scene helper")
    require(camera, "if (@available(iOS 10.2, *)) {", "DualCamera guard")
    require(camera, "if (@available(iOS 11.1, *)) {", "TrueDepth guard")
    require(camera, "[types addObjectsFromArray:@[", "iOS 13 camera types guard")

    network_moz = "patches/netwerk/system/ios/moz.build.patch"
    require(network_moz, '"-framework CFNetwork"', "CFNetwork link")
    require(
        network_moz,
        '"-framework SystemConfiguration"',
        "SystemConfiguration link",
    )
    require(network_moz, '"-weak_framework Network"', "weak Network framework link")
    forbid_regex(
        network_moz,
        r'^\+.*"-framework Network"',
        "strong Network framework link",
    )

    network_header = "patches/netwerk/system/ios/nsIOSNetworkLinkService.h.patch"
    forbid(network_header, "#import <Network", "Network.framework header import")
    require(network_header, "SCNetworkReachabilityRef", "SystemConfiguration handle")
    require(network_header, "ProcessReachabilityUpdate", "fallback update API")

    network_impl = "patches/netwerk/system/ios/nsIOSNetworkLinkService.mm.patch"
    require(
        network_impl,
        "CFNetworkCopySystemProxySettings",
        "CFNetwork proxy fallback",
    )
    require(
        network_impl,
        "SCNetworkReachabilityCreateWithAddress",
        "SCNetworkReachability monitor",
    )
    require(
        network_impl,
        "if (@available(iOS 12.0, *)) {",
        "Network.framework runtime guard",
    )
    require(
        network_impl,
        "if (__builtin_available(iOS 12.0, *)) {",
        "Network.framework C++ guard",
    )


def check_release_packaging() -> None:
    """Check that release packaging applies and verifies the iOS 10 fixes."""
    global passed
    patcher = "tools/release/patch-ios10-binaries.py"
    require(
        patcher,
        "IOSURFACE_PRIVATE",
        "private IOSurface framework path",
    )
    require(
        patcher,
        "LC_REQ_DYLD = 0x80000000",
        "LC_REQ_DYLD flag for re-export load commands",
    )
    require(
        patcher,
        "LC_REEXPORT_DYLIB = 0x1F | LC_REQ_DYLD",
        "LC_REEXPORT_DYLIB value with LC_REQ_DYLD",
    )
    require(
        patcher,
        "verify_signature(path)",
        "post-patch CodeDirectory verification",
    )
    require(
        patcher,
        "IOS10_HELPER_WRAPPER = bytes.fromhex(",
        "MacIOSurface helper selector-guard wrapper template",
    )
    require(
        patcher,
        'verify_xul_maciosurface_guard(required["XUL"])',
        "MacIOSurface helper guard post-patch check",
    )
    require(
        patcher,
        "NSEXTENSION_OLD_SELECTOR = b\"beginExtensionRequestWithInputItems:completion:\"",
        "NSExtension iOS 10 completion selector template",
    )
    require(
        patcher,
        'verify_xul_nsextension_ios10(required["XUL"])',
        "NSExtension completion trampoline post-patch check",
    )
    require(
        patcher,
        "redirected NSExtension launch to the iOS 10 completion API",
        "NSExtension binary patch action",
    )
    require(
        patcher,
        'VT_HARDWARE_DECODE_SYMBOL = "_VTIsHardwareDecodeSupported"',
        "VideoToolbox hardware decode symbol fallback",
    )
    require(
        patcher,
        'verify_xul_vt_hardware_decode(required["XUL"])',
        "VideoToolbox hardware decode stub post-patch check",
    )
    require(
        patcher,
        "replaced the missing VTIsHardwareDecodeSupported stub with return false for iOS 10",
        "VideoToolbox hardware decode binary patch action",
    )
    require(
        "patches/dom/media/platforms/apple/AppleDecoderModule.cpp.patch",
        'dlsym(handle, "VTIsHardwareDecodeSupported")',
        "source runtime lookup for the missing iOS 10 VideoToolbox symbol",
    )
    require(
        patcher,
        'SKIA_VARIATION_AXES_SYMBOL = "_kCTFontVariationAxesAttribute"',
        "Skia variation axes weak symbol fallback",
    )
    require(
        patcher,
        'verify_xul_skia_variation_axes(required["XUL"])',
        "Skia variation axes post-patch check",
    )
    require(
        patcher,
        "skipped the missing kCTFontVariationAxesAttribute lookup in "
        "SkTypeface_Mac::getVariationAxes for iOS 10",
        "Skia variation axes binary patch action",
    )
    skia_patch = "patches/gfx/skia/skia/src/ports/SkTypeface_mac_ct.cpp.patch"
    require(
        skia_patch,
        "!defined(SK_BUILD_FOR_IOS)",
        "source iOS guard around the missing Skia variation axes attribute",
    )
    require(
        skia_patch,
        "+        // iOS 10 does not provide kCTFontVariationAxesAttribute.",
        "source CTFontCopyVariationAxes fallback comment for iOS 10",
    )
    check_patch_structure(skia_patch)
    require(
        patcher,
        "CoreMedia is not a re-export of libswiftCoreMedia",
        "CoreMedia re-export check",
    )
    require(
        patcher,
        "MOZGLUE_MUTEX_CRASH = (",
        "libmozglue MutexImpl setpolicy failure detection",
    )
    require(
        patcher,
        "ARM64_NOP = 0xD503201F",
        "libmozglue setpolicy failure branch patch",
    )
    require(
        patcher,
        "find_mozglue_mutex_branch(path)",
        "libmozglue MutexImpl branch lookup",
    )
    require(
        patcher,
        "MutexImpl still aborts when setpolicy_np fails",
        "libmozglue MutexImpl post-patch check",
    )
    require(
        "tools/release/create-ipa.sh",
        'tools/release/patch-ios10-binaries.py',
        "iOS 10 binary patch step before packaging",
    )

    resource_preparer = "tools/release/prepare-ios10-resources.py"
    require(
        resource_preparer,
        "removes Assets.car",
        "removal of the CoreUI-970 Assets.car before packaging",
    )
    require(
        resource_preparer,
        "LaunchScreen.storyboardc",
        "compiled launch storyboard install step",
    )
    require(
        resource_preparer,
        'SCALE_SUFFIX = {"1x": "", "2x": "@2x", "3x": "@3x"}',
        "loose @2x/@3x PNG naming for iOS 10",
    )
    require(
        resource_preparer,
        'pref("gfx.webrender.software", true);',
        "software WebRender default for iOS 10",
    )
    require(
        resource_preparer,
        "ensure_software_webrender(app)",
        "bundled mobile.js software WebRender enforcement",
    )
    require(
        "patches/mobile/ios/app/mobile.js.patch",
        'pref("gfx.webrender.software", true);',
        "source mobile.js software WebRender default",
    )
    require(
        resource_preparer,
        'pref("extensions.webextensions.remote", false);',
        "local WebExtensions pref for iOS 10",
    )
    require(
        resource_preparer,
        "ensure_local_extensions(app)",
        "bundled mobile.js local WebExtensions enforcement",
    )
    require(
        "patches/mobile/ios/app/mobile.js.patch",
        'pref("extensions.webextensions.remote", false);',
        "source mobile.js local WebExtensions default",
    )
    require(
        "patches/gfx/2d/MacIOSurfaceIOS.mm.patch",
        "respondsToSelector:selector",
        "source MacIOSurface helper selector guard",
    )
    require(
        "patches/ipc/glue/NSExtensionUtils.mm.patch",
        "beginExtensionRequestWithInputItems:completion:",
        "source iOS 10 NSExtension completion API fallback",
    )
    require(
        "patches/ipc/glue/NSExtensionUtils.mm.patch",
        "respondsToSelector:@selector(",
        "source NSExtension completion selector availability check",
    )
    require(
        "tools/release/create-ipa.sh",
        "tools/release/prepare-ios10-resources.py",
        "iOS 10 resource step before packaging",
    )
    require(
        "browser/Reynard/Resources/LaunchScreen.storyboard",
        'customColorSpace="sRGB"',
        "literal launch background color instead of a named color",
    )
    forbid(
        "browser/Reynard/Resources/LaunchScreen.storyboard",
        "LaunchBackground",
        "named color in the iOS 10 launch storyboard",
    )
    forbid(
        "browser/Reynard/Resources/LaunchScreen.storyboard",
        "safeArea",
        "safe-area guide in the iOS 10 launch storyboard",
    )
    amazon_contents = (
        "browser/Reynard/Resources/Assets.xcassets/favicons/"
        "amazon.com.imageset/Contents.json"
    )
    require(
        amazon_contents,
        "amazon.com.png",
        "PNG favicon for the former JPEG asset",
    )
    forbid(
        amazon_contents,
        "amazon.com.jpg",
        "JPEG asset in the iOS 10 catalog",
    )
    storyboardc_dir = ROOT / "tools/release/ios10/LaunchScreen.storyboardc"
    entry_ok = False
    try:
        sb_info = plistlib.loads((storyboardc_dir / "Info.plist").read_bytes())
        entry = sb_info.get("UIStoryboardDesignatedEntryPointIdentifier")
        nib_names = sb_info.get("UIViewControllerIdentifiersToNibNames", {})
        entry_ok = bool(entry) and entry in nib_names
    except (OSError, ValueError, plistlib.InvalidFileException):
        entry_ok = False
    if entry_ok:
        passed += 1
    else:
        fail("compiled LaunchScreen.storyboardc Info.plist has no valid entry nib")
    nibs = sorted(storyboardc_dir.glob("*.nib"))
    if len(nibs) >= 2 and all(p.read_bytes().startswith(b"NIBArchive") for p in nibs):
        passed += 1
    else:
        fail("compiled LaunchScreen.storyboardc is missing NIBArchive nibs")
    amazon_png = (
        ROOT
        / "browser/Reynard/Resources/Assets.xcassets/favicons/amazon.com.imageset/amazon.com.png"
    )
    if amazon_png.is_file() and amazon_png.read_bytes().startswith(b"\x89PNG\r\n\x1a\n"):
        passed += 1
    else:
        fail("amazon.com.PNG favicon is missing or not a PNG")


def swift_files() -> list[Path]:
    return sorted((ROOT / "browser").rglob("*.swift"))



def check_followup_fixes() -> None:
    """Check the post-release font, Helper, networking, JIT and toolbar fixes."""
    global passed
    font_patch = "patches/gfx/2d/ScaledFontMac.cpp.patch"
    check_patch_structure(font_patch)
    require(
        font_patch,
        "ctFont = CTFontCreateWithGraphicsFont(aCGFont, aSize, nullptr, aFontDesc);",
        "iOS system-font descriptor preserved when no variation dictionary exists",
    )
    http_patch = "patches/netwerk/protocol/http/nsHttpHandler.cpp.patch"
    require(http_patch, "kern.osrelease", "iOS 10 User-Agent version fallback")
    forbid(http_patch, 'iosVersion.AssignLiteral("18_0");', "hard-coded iOS 18 User-Agent")
    network_patch = "patches/netwerk/system/ios/nsIOSNetworkLinkService.mm.patch"
    require(network_patch, 'CFSTR("HTTPSEnable")', "HTTPS proxy detection")
    require(network_patch, 'CFSTR("SOCKSEnable")', "SOCKS proxy detection")
    require("browser/Helper/main.m", "if (!origNSExtensionMain)", "Helper NSExtensionMain guard")
    require("browser/Helper/main.m", "if (decoderClass && validateSelector)", "Helper method guard")
    require(
        "browser/Reynard/Shared/Utils.m",
        'dlsym(RTLD_DEFAULT, "posix_spawnattr_set_persona_np")',
        "persona symbol run-time lookup",
    )
    require("browser/Reynard/JIT/Unsandboxed/ptrace_jit.c", "if (argc < 2)", "ptrace helper argument guard")
    require(
        "browser/Reynard/Client/Interface/ContentView/WebContent/FilePicker/FilePickerDelegateCallbacks.swift",
        "didPickDocumentAt url: URL",
        "iOS 10 document picker callback",
    )
    require(
        "browser/Reynard/Client/Interface/ContentView/WebContent/DateTimePicker/DateTimePicker.swift",
        "popoverPresentationControllerDidDismissPopover",
        "iOS 10 popover dismissal callback",
    )
    require("tools/release/package-ios10-wsl.sh", "patch-ios10-binaries.py", "WSL packaging script")
    require("tools/development/wsl/convert-xul-native.py", "xul-native.args", "WSL native XUL link converter")
    require("tools/device/capture-ios10-logs.sh", "idevicesyslog", "device log capture helper")
    # Dynamic-toolbar backport from upstream Reynard 9593607: keeps the
    # layout viewport below the fixed toolbar so cookie prompts and controls
    # stay tappable in the visible page area.
    ns_window_toolbar = "patches/widget/uikit/nsWindow.mm.patch"
    require(
        ns_window_toolbar,
        "UpdateDynamicToolbarHeights(ScreenIntCoord aMaxHeight,",
        "dynamic toolbar minimum-height update method",
    )
    require(
        ns_window_toolbar,
        "minHeight:(CGFloat)minHeight",
        "dynamic toolbar minimum-height Objective-C setter",
    )
    require(
        ns_window_toolbar,
        "std::max(aTopInset + aTopOffset, minimumTopMargin), offset, aTopInset,",
        "fixed-layer bottom margin uses the toolbar offset",
    )
    ns_pres_context = "patches/layout/base/nsPresContext.cpp.patch"
    require(
        ns_pres_context,
        "mDynamicToolbarMinHeight",
        "dynamic toolbar minimum-height state",
    )
    require(
        ns_pres_context,
        "presShell->UsesMobileViewportSizing()",
        "iPad layout-viewport update branch in toolbar height changes",
    )
    require(
        "patches/layout/base/nsPresContext.h.patch",
        "GetHiddenDynamicToolbarHeightForFixedPosInAppUnits",
        "hidden dynamic toolbar height API for fixed positions",
    )
    require(
        "patches/layout/base/PresShell.cpp.patch",
        "GetHiddenDynamicToolbarHeightForFixedPosInAppUnits",
        "fixed-position layout uses the hidden dynamic toolbar height",
    )
    css_rendering = "patches/layout/painting/nsCSSRendering.cpp.patch"
    check_patch_structure(css_rendering)
    require(
        css_rendering,
        "ExpandHeightForDynamicToolbar",
        "background image area expansion for the dynamic toolbar",
    )
    require(
        "browser/GeckoView/Session/GeckoSession.swift",
        "setDynamicToolbarMaxHeight(_ height: CGFloat, minHeight: CGFloat)",
        "GeckoSession dynamic toolbar minimum-height API",
    )
    require(
        "browser/Reynard/Client/Interface/ContentView/ContentView.swift",
        "viewportFrame.minY + viewportFrame.height * metrics.bottomRatio",
        "focused input bottom uses the viewport-relative position",
    )
    require(
        "browser/Reynard/Client/Interface/Chrome/Toolbar/ToolbarController.swift",
        "minHeight:",
        "toolbar controller passes the minimum toolbar height",
    )
    if not (ROOT / "patches/gfx/layers/apz/src/ExpectedGeckoMetrics.cpp.patch").exists():
        passed += 1
    else:
        fail("obsolete ExpectedGeckoMetrics.cpp.patch is still present")

def check_ui_and_toolchain() -> None:
    compat = "browser/Reynard/Client/Extensions/UICompat.swift"
    for symbol in [
        "struct AppFontMetrics",
        "func appPerformBatchUpdates",
        "var appAdjustedContentInset",
        "func appDisableAutomaticContentInsetAdjustment",
        "func appSetCustomSpacing",
        "func appDisableLargeTitle",
        "func appApplyTopCornerRadius",
        "var appSafeTopAnchor",
        "var appSafeBottomAnchor",
        "var appSafeAreaInsets",
        "func compatPresentMenu",
        "func appDynamic(light:",
        "var appIsDark",
        "func appHasDifferentUserInterfaceStyle",
    ]:
        require(compat, symbol, "iOS 10 UI compatibility shim")
    forbid(
        compat,
        "UITraitCollection(traitsFrom: [])",
        "iOS 10 fallback that evaluates dark-mode closures with an empty trait collection",
    )

    files = swift_files()
    if not files:
        fail("no Swift sources found under browser/")
        return

    residue_checks = [
        (re.compile(r"\bUIFontMetrics\s*\("), "direct UIFontMetrics call"),
        (re.compile(r"\bNSDirectionalEdgeInsets\b"), "NSDirectionalEdgeInsets use"),
        (re.compile(r"\.directionalLayoutMargins\b"), "directionalLayoutMargins use"),
        (re.compile(r"\.maskedCorners\b"), "maskedCorners use"),
        (re.compile(r"\.largeTitleDisplayMode\b"), "largeTitleDisplayMode use"),
    ]
    residue: dict[str, list[str]] = {}
    raw_trait_hits: list[str] = []
    raw_color_hits: list[str] = []
    guard_self = 0
    guard_other = 0
    if_let = 0
    any_existential = 0
    post15_available = 0
    post15_unavailable = 0
    for path in files:
        rel = path.relative_to(ROOT).as_posix()
        content = path.read_text(encoding="utf-8", errors="replace")
        if rel != compat:
            for pattern, label in residue_checks:
                if pattern.search(content):
                    residue.setdefault(label, []).append(rel)
            if SWIFT_RAW_TRAIT_STYLE_RE.search(content):
                raw_trait_hits.append(rel)
            if SWIFT_IOS13_COLOR_RE.search(content):
                raw_color_hits.append(rel)
        guard_self += len(SWIFT_GUARD_SELF_RE.findall(content))
        guard_other += len(SWIFT_GUARD_OTHER_RE.findall(content))
        if_let += len(SWIFT_IF_LET_RE.findall(content))
        any_existential += len(SWIFT_ANY_RE.findall(content))
        post15_available += len(SWIFT_POST15_AVAILABLE_RE.findall(content))
        post15_unavailable += len(SWIFT_POST15_UNAVAILABLE_RE.findall(content))

    global passed
    if not residue:
        passed += 1
    else:
        for label, paths in sorted(residue.items()):
            fail(f"{label} outside UICompat.swift: {', '.join(paths[:6])}")
    if not raw_trait_hits:
        passed += 1
    else:
        fail(
            "raw userInterfaceStyle access outside UICompat.swift: "
            + ", ".join(raw_trait_hits[:8])
        )
    if not raw_color_hits:
        passed += 1
    else:
        fail(
            "iOS 13-only system color literal outside UICompat.swift: "
            + ", ".join(raw_color_hits[:8])
        )

    shorthand = guard_self + guard_other + if_let
    if shorthand or any_existential:
        warn(
            "toolchain gate: app Swift uses Swift 5.7 syntax "
            f"({guard_self} `guard let self`, {guard_other} other shorthand "
            f"`guard let`, {if_let} shorthand `if let`, "
            f"{any_existential} `any Protocol`) - Xcode 13.4 (Swift 5.6) "
            "needs a source downgrade; xtool2 (Swift 6.4) also needs a "
            "compatible iOS 10-capable SDK such as Xcode 13.4"
        )
    if post15_available or post15_unavailable:
        warn(
            "toolchain gate: app Swift has "
            f"{post15_available} #available/post-iOS-15 SDK branches and "
            f"{post15_unavailable} #unavailable post-iOS-15 branches - "
            "Xcode 13.4's iOS 15.5 SDK lacks those symbols; xtool2's "
            "installed Xcode 27.3 SDK has them but cannot target 10.0; "
            "needs compile-time guards or another toolchain route"
        )

    # Keep working tree whitespace clean (only checks tracked diffs).
    try:
        proc = subprocess.run(
            ["git", "diff", "--check"],
            cwd=ROOT,
            capture_output=True,
            text=True,
        )
    except OSError as exc:
        warn(f"could not run git diff --check: {exc}")
    else:
        if proc.returncode == 0 and not proc.stdout.strip():
            passed += 1
        else:
            fail(
                "git diff --check reported issues:\n"
                + (proc.stdout.strip() or proc.stderr.strip() or "unknown error")
            )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--strict",
        action="store_true",
        help="treat toolchain warnings as failures (Phase 0 exit gate)",
    )
    args = parser.parse_args()

    check_build_settings()
    check_engine_patches()
    check_release_packaging()
    check_followup_fixes()
    check_ui_and_toolchain()

    if args.strict and warnings:
        errors.extend(f"strict: {item}" for item in warnings)
        warnings.clear()

    if warnings:
        print("Warnings:")
        for item in warnings:
            print(f"  WARN: {item}")
    if errors:
        print("Failures:")
        for item in errors:
            print(f"  FAIL: {item}")
        print(f"FAIL: {len(errors)} failure(s), {len(warnings)} warning(s), {passed} check(s) passed")
        return 1
    print(f"PASS: {passed} static iOS 10 check(s), {len(warnings)} toolchain warning(s)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
