#!/usr/bin/env python3
"""Replace iOS 10-incompatible resources in a built Reynard.app bundle.

xtool's clean-room actool writes Assets.car for CoreUI 970 (Xcode 26 / iOS 16+),
but iOS 10 uses CoreUI 432.4. This script removes Assets.car and writes the
catalog's imagesets as loose PNG files (name.png, name@2x.png, name@3x.png),
which UIKit's UIImage(named:) finds on iOS 10. It also installs the precompiled
LaunchScreen.storyboardc built from Resources/LaunchScreen.storyboard without
named colors or safe-area guides, and ensures the bundled Gecko pref file
selects software WebRender by default (the hardware WebRender CoreAnimation
surface path calls -[EAGLContext texImageIOSurface:...], which iOS 10 lacks),
and keeps WebExtensions in the parent process instead of launching an iOS 10-
incompatible NSExtension helper.

Run this after patch-ios10-binaries.py and before packaging the IPA.
"""

from __future__ import annotations

import argparse
import json
import plistlib
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CATALOG = ROOT / "browser/Reynard/Resources/Assets.xcassets"
DEFAULT_STORYBOARDC = ROOT / "tools/release/ios10/LaunchScreen.storyboardc"
STORYBOARD_NAME = "LaunchScreen"
SCALE_SUFFIX = {"1x": "", "2x": "@2x", "3x": "@3x"}
MOBILE_JS_REL = Path(
    "Frameworks/GeckoView.framework/Frameworks/defaults/pref/mobile.js"
)
SOFTWARE_WEBRENDER_PREF = 'pref("gfx.webrender.software", true);'
SOFTWARE_WEBRENDER_COMMENT = (
    "// REYNARD (iOS 10): Use software WebRender by default. The hardware WebRender\n"
    "// CoreAnimation surface path calls -[EAGLContext texImageIOSurface:...],\n"
    "// which iOS 10 does not implement; its first frame raises an exception.\n"
    "// The Developer hardware WebRender opt-in is not supported on iOS 10.\n"
)
LOCAL_EXTENSIONS_PREF = 'pref("extensions.webextensions.remote", false);'
LOCAL_EXTENSIONS_COMMENT = (
    "// REYNARD (iOS 10): Keep WebExtensions in the parent process. The build's\n"
    "// StaticPrefList sets extensions.webextensions.remote to true, so the built-in\n"
    "// extension started a Helper child process during startup. That child launch\n"
    "// calls NSExtension APIs that iOS 10 does not provide.\n"
)


class ResourceError(Exception):
    pass


def load_json(path: Path) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise ResourceError(f"cannot read {path}: {error}") from error


def find_imagesets(catalog: Path) -> dict[str, Path]:
    if not catalog.is_dir():
        raise ResourceError(f"asset catalog not found: {catalog}")
    imagesets: dict[str, Path] = {}
    for path in sorted(catalog.rglob("*.imageset")):
        if not path.is_dir():
            continue
        name = path.name[: -len(".imageset")]
        if name in imagesets:
            other = imagesets[name]
            if not same_tree(other, path):
                raise ResourceError(
                    f"asset name {name!r} appears in two different imagesets: "
                    f"{other} and {path}"
                )
            continue
        imagesets[name] = path
    if not imagesets:
        raise ResourceError(f"no imagesets found in {catalog}")
    return imagesets


def same_tree(first: Path, second: Path) -> bool:
    first_files = sorted(p.relative_to(first) for p in first.rglob("*") if p.is_file())
    second_files = sorted(p.relative_to(second) for p in second.rglob("*") if p.is_file())
    if first_files != second_files:
        return False
    return all((first / rel).read_bytes() == (second / rel).read_bytes() for rel in first_files)


def flatten_imagesets(catalog: Path, app: Path) -> list[str]:
    written: list[str] = []
    for name, imageset in find_imagesets(catalog).items():
        contents = load_json(imageset / "Contents.json")
        images = contents.get("images")
        if not isinstance(images, list) or not images:
            raise ResourceError(f"{name}: Imageset Contents.json has no images")
        scales: set[str] = set()
        for image in images:
            filename = image.get("filename")
            if not filename:
                continue
            if image.get("idiom", "universal") != "universal":
                raise ResourceError(
                    f"{name}: unsupported idiom {image.get('idiom')!r}; only universal is supported"
                )
            if image.get("appearances") or image.get("subtype"):
                raise ResourceError(f"{name}: appearance or subtype variants are not supported")
            scale = image.get("scale", "1x")
            if scale not in SCALE_SUFFIX:
                raise ResourceError(f"{name}: unsupported scale {scale!r}")
            source = imageset / filename
            if not source.is_file():
                raise ResourceError(f"{name}: missing image file {source}")
            if source.suffix.lower() != ".png":
                raise ResourceError(
                    f"{name}: {source.name} is not a PNG; convert it so iOS 10 does not need a JPEG asset"
                )
            destination = app / f"{name}{SCALE_SUFFIX[scale]}.png"
            shutil.copyfile(source, destination)
            written.append(destination.name)
            scales.add(scale)
        if "1x" not in scales:
            raise ResourceError(f"{name}: Imageset has no 1x image")

    app_icon = catalog / "AppIcon.appiconset/icon.png"
    if not app_icon.is_file():
        raise ResourceError(f"app icon image not found: {app_icon}")
    shutil.copyfile(app_icon, app / "AppIcon.png")
    written.append("AppIcon.png")

    check_loose_app_icons(app)
    return written


def check_loose_app_icons(app: Path) -> None:
    info_path = app / "Info.plist"
    if not info_path.is_file():
        raise ResourceError(f"Info.plist not found in {app}")
    info = plistlib.loads(info_path.read_bytes())
    icon_files = info.get("CFBundleIconFiles")
    if not isinstance(icon_files, list) or not icon_files:
        raise ResourceError("Info.plist has no CFBundleIconFiles for iOS 10 app icons")
    missing: list[str] = []
    for base in icon_files:
        candidates = [f"{base}.png", f"{base}@2x.png", f"{base}@3x.png"]
        if not any((app / name).is_file() for name in candidates):
            missing.append(base)
    if missing:
        raise ResourceError(
            "missing loose app icon files for CFBundleIconFiles: " + ", ".join(missing)
        )


def install_storyboard(storyboardc: Path, app: Path) -> list[str]:
    info_path = app / "Info.plist"
    if not info_path.is_file():
        raise ResourceError(f"Info.plist not found in {app}")
    info = plistlib.loads(info_path.read_bytes())
    if info.get("UILaunchStoryboardName") != STORYBOARD_NAME:
        raise ResourceError(
            f"Info.plist must set UILaunchStoryboardName={STORYBOARD_NAME!r}"
        )

    storyboard_plist = storyboardc / "Info.plist"
    if not storyboard_plist.is_file():
        raise ResourceError(f"compiled storyboard not found: {storyboardc}")
    try:
        sb_info = plistlib.loads(storyboard_plist.read_bytes())
    except Exception as error:
        raise ResourceError(f"invalid storyboard Info.plist: {error}") from error
    entry = sb_info.get("UIStoryboardDesignatedEntryPointIdentifier")
    nib_names = sb_info.get("UIViewControllerIdentifiersToNibNames")
    if not entry or not isinstance(nib_names, dict) or entry not in nib_names:
        raise ResourceError("storyboard Info.plist has no designated entry point nib")
    nibs = sorted(storyboardc.glob("*.nib"))
    if len(nibs) < 2:
        raise ResourceError(f"expected controller and view nibs in {storyboardc}")
    for nib in nibs:
        if not nib.read_bytes().startswith(b"NIBArchive"):
            raise ResourceError(f"{nib} is not a NIBArchive nib")

    destination = app / f"{STORYBOARD_NAME}.storyboardc"
    if destination.exists():
        shutil.rmtree(destination)
    shutil.copytree(storyboardc, destination)
    files = sorted(p.name for p in destination.iterdir() if p.is_file())
    if "Info.plist" not in files or len(files) != len(nibs) + 1:
        raise ResourceError(f"unexpected files in compiled storyboard: {files}")
    return files


def ensure_software_webrender(app: Path) -> bool:
    path = app / MOBILE_JS_REL
    if not path.is_file():
        raise ResourceError(f"bundled prefs not found: {path}")
    raw = path.read_bytes()
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as error:
        raise ResourceError(f"invalid UTF-8 in {path}: {error}") from error
    matches = [
        line.strip()
        for line in text.splitlines()
        if "gfx.webrender.software" in line and not line.lstrip().startswith("//")
    ]
    if matches:
        if matches[-1] == SOFTWARE_WEBRENDER_PREF:
            return False
        raise ResourceError(
            f"{path}: gfx.webrender.software is not set to true: {matches[-1]!r}"
        )
    newline = b"\r\n" if b"\r\n" in raw else b"\n"
    eol = newline.decode("ascii")
    body = (
        SOFTWARE_WEBRENDER_COMMENT.replace("\n", eol).encode("utf-8")
        + SOFTWARE_WEBRENDER_PREF.encode("utf-8")
        + newline
    )
    path.write_bytes(raw + newline + body)
    return True


def ensure_local_extensions(app: Path) -> bool:
    path = app / MOBILE_JS_REL
    if not path.is_file():
        raise ResourceError(f"bundled prefs not found: {path}")
    raw = path.read_bytes()
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as error:
        raise ResourceError(f"invalid UTF-8 in {path}: {error}") from error
    matches = [
        line.strip()
        for line in text.splitlines()
        if "extensions.webextensions.remote" in line
        and not line.lstrip().startswith("//")
    ]
    if matches:
        if matches[-1] == LOCAL_EXTENSIONS_PREF:
            return False
        raise ResourceError(
            f"{path}: extensions.webextensions.remote is not false: {matches[-1]!r}"
        )
    newline = b"\r\n" if b"\r\n" in raw else b"\n"
    eol = newline.decode("ascii")
    body = (
        LOCAL_EXTENSIONS_COMMENT.replace("\n", eol).encode("utf-8")
        + LOCAL_EXTENSIONS_PREF.encode("utf-8")
        + newline
    )
    path.write_bytes(raw + newline + body)
    return True


def prepare(app: Path, catalog: Path, storyboardc: Path) -> None:
    if not app.is_dir():
        raise ResourceError(f"app bundle not found: {app}")
    car = app / "Assets.car"
    had_car = car.exists()
    if had_car:
        car.unlink()
    pngs = flatten_imagesets(catalog, app)
    storyboard_files = install_storyboard(storyboardc, app)
    webrender_changed = ensure_software_webrender(app)
    local_extensions_changed = ensure_local_extensions(app)
    leftovers = sorted(p.name for p in app.glob("*.car"))
    if leftovers:
        raise ResourceError("asset catalogs still present: " + ", ".join(leftovers))
    for name in pngs:
        if not (app / name).is_file():
            raise ResourceError(f"missing flattened image after copy: {name}")
    action = "removed Assets.car," if had_car else "no Assets.car present;"
    webrender_action = (
        "added software WebRender pref"
        if webrender_changed
        else "kept software WebRender pref"
    )
    local_extensions_action = (
        "added local WebExtensions pref"
        if local_extensions_changed
        else "kept local WebExtensions pref"
    )
    print(
        f"Prepared iOS 10 resources: {action} wrote {len(pngs)} loose PNG(s), "
        f"installed {STORYBOARD_NAME}.storyboardc ({len(storyboard_files)} files), "
        f"{webrender_action}, {local_extensions_action}"
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("app", type=Path, help="built Reynard.app bundle")
    parser.add_argument("--catalog", type=Path, default=DEFAULT_CATALOG)
    parser.add_argument("--storyboardc", type=Path, default=DEFAULT_STORYBOARDC)
    args = parser.parse_args()
    try:
        prepare(args.app, args.catalog, args.storyboardc)
    except ResourceError as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
