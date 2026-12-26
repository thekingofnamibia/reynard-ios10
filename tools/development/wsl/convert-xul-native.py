#!/usr/bin/env python3
"""Convert the LTO XUL link inputs to native objects for a low-memory WSL build.

ThinLTO linking of XUL needs more RAM than some WSL hosts have. This script
reads the captured XUL link command (xul-raw.args), compiles every LLVM bitcode
object in XUL.list and in the static archives to native arm64 objects, repacks
the archives, and writes xul-native.args for the clang wrapper.

Usage:
    python3 tools/development/wsl/convert-xul-native.py \
        --obj-dir engine/firefox/obj-aarch64-apple-ios

Then run ./mach build again. The clang wrapper in tools/development/wsl/
replaces the XUL link arguments with xul-native.args on the next link.

Environment overrides: WSL_CLANG (clang), WSL_LLVM_AR (llvm-ar), WSL_SDK
(iPhoneOS SDK), WSL_XUL_WORK (output directory, default
$HOME/.cache/reynard-wsl-xul, the same default as the clang wrapper).
"""

from __future__ import annotations

import argparse
import concurrent.futures
import hashlib
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
DEFAULT_OBJ = ROOT / "engine/firefox/obj-aarch64-apple-ios"
DEFAULT_WORK = Path.home() / ".cache" / "reynard-wsl-xul"
ARCHIVES = [
    "../../../third_party/angle/translator_gn/libtranslator_gn.a",
    "../../../third_party/angle/angle_common_gn/libangle_common_gn.a",
    "../../../third_party/angle/angle_common_shader_state_gn/libangle_common_shader_state_gn.a",
    "../../../third_party/angle/preprocessor_gn/libpreprocessor_gn.a",
    "../../../js/src/build/libjs_static.a",
    "../../../build/pure_virtual/libpure_virtual.a",
    "../../../aarch64-apple-ios/release/libgkrust.a",
]


class ConvertError(Exception):
    pass


def is_bitcode(path: Path) -> bool:
    try:
        with path.open("rb") as handle:
            magic = handle.read(4)
    except OSError:
        return False
    return (
        magic in (b"\xde\xc0\x17\x0b", b"\x0b\x17\xc0\xde", b"BC\xc0\xde")
        or magic[:2] == b"BC"
    )


def up_to_date(src: Path, out: Path) -> bool:
    try:
        return out.stat().st_size > 0 and out.stat().st_mtime >= src.stat().st_mtime
    except OSError:
        return False


class Converter:
    def __init__(self, clang: str, llvm_ar: str, sdk: str, work: Path):
        self.clang = clang
        self.llvm_ar = llvm_ar
        self.sdk = sdk
        self.work = work
        self.links = work / "_links"
        self.failures: list[tuple[str, int, str]] = []

    def convert(self, src: Path, out: Path) -> None:
        if up_to_date(src, out):
            return
        out.parent.mkdir(parents=True, exist_ok=True)
        self.links.mkdir(parents=True, exist_ok=True)
        link = self.links / (hashlib.sha1(str(src).encode()).hexdigest() + ".bc")
        if not link.is_symlink():
            if link.exists():
                link.unlink()
            link.symlink_to(src)
        tmp = out.with_name(out.name + ".tmp")
        # Compile at -O0 first for speed and memory. Objective-C ARC bitcode
        # keeps llvm.objc.clang.arc.noop.use calls that the arm64 backend
        # cannot select at -O0, so retry those objects at -O1.
        result = None
        for opt in ("-O0", "-O1"):
            cmd = [
                self.clang,
                "-target",
                "arm64-apple-ios10.0",
                "-isysroot",
                self.sdk,
                "-fno-lto",
                opt,
                "-g0",
                "-c",
                str(link),
                "-o",
                str(tmp),
            ]
            result = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
            if result.returncode == 0:
                break
        if result is None or result.returncode != 0:
            self.failures.append((str(src), result.returncode, result.stderr[-2000:]))
            try:
                tmp.unlink()
            except OSError:
                pass
            return
        tmp.replace(out)

    def convert_many(self, items: list[tuple[Path, Path]], label: str, workers: int) -> None:
        todo = [(src, out) for src, out in items if not up_to_date(src, out)]
        print(f"{label}: total={len(items)} todo={len(todo)}", flush=True)
        if not todo:
            return
        done = 0
        started = time.time()
        with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as pool:
            futures = [pool.submit(self.convert, src, out) for src, out in todo]
            for future in concurrent.futures.as_completed(futures):
                future.result()
                done += 1
                if done % 50 == 0 or done == len(todo):
                    print(
                        f"{label}: done {done}/{len(todo)} elapsed={int(time.time() - started)}s "
                        f"fails={len(self.failures)}",
                        flush=True,
                    )


def parse_ar(archive: Path, dest: Path) -> list[str]:
    dest.mkdir(parents=True, exist_ok=True)
    names: list[str] = []
    seen: dict[str, int] = {}
    with archive.open("rb") as handle:
        if handle.read(8) != b"!<arch>\n":
            raise ConvertError(f"not an ar archive: {archive}")
        while True:
            header = handle.read(60)
            if len(header) < 60:
                break
            raw_name = header[:16].decode("latin1").strip()
            size = int(header[48:58].decode("ascii").strip())
            payload = handle.read(size)
            if size % 2:
                handle.read(1)
            if raw_name.startswith("#1/"):
                name_len = int(raw_name[3:])
                real = payload[:name_len].rstrip(b"\x00").decode("utf-8", "replace")
                content = payload[name_len:]
            else:
                real = raw_name.rstrip("/")
                content = payload
            if real.startswith("__.SYMDEF") or real in ("/", "//"):
                continue
            base = os.path.basename(real)
            count = seen.get(base, 0)
            seen[base] = count + 1
            if count:
                stem, ext = os.path.splitext(base)
                base = f"{stem}_{count}{ext}"
            (dest / base).write_bytes(content)
            names.append(base)
    return names


def find_sdk(explicit: str | None) -> str:
    if explicit:
        return explicit
    env_sdk = os.environ.get("WSL_SDK")
    if env_sdk:
        return env_sdk
    candidates = sorted(
        Path.home().glob(
            ".config/xtool/darwin.xtoolsdk/Xcode.app/Contents/Developer/Platforms/"
            "iPhoneOS.platform/Developer/SDKs/iPhoneOS*.sdk"
        ),
        key=lambda path: [int(part) for part in re.findall(r"\d+", path.name)],
    )
    if not candidates:
        raise ConvertError("iPhoneOS SDK not found; pass --sdk or set WSL_SDK")
    return str(candidates[-1])


def find_tool(env_name: str, default: str | None, names: list[str]) -> str:
    value = os.environ.get(env_name) or default
    if value and Path(value).exists():
        return value
    for name in names:
        found = shutil.which(name)
        if found:
            return found
    raise ConvertError(f"{names[0]} not found; set {env_name}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--obj-dir", default=str(DEFAULT_OBJ))
    parser.add_argument("--work-dir", default=os.environ.get("WSL_XUL_WORK", str(DEFAULT_WORK)))
    parser.add_argument("--raw-args", default=None)
    parser.add_argument("--sdk", default=None)
    parser.add_argument("--clang", default=None)
    parser.add_argument("--llvm-ar", default=None)
    parser.add_argument("--workers", type=int, default=4)
    args = parser.parse_args()

    obj_dir = Path(args.obj_dir).resolve()
    work = Path(args.work_dir).resolve()
    build_dir = obj_dir / "toolkit/library/build"
    raw_args_path = Path(args.raw_args) if args.raw_args else work / "xul-raw.args"
    if not raw_args_path.is_file():
        raise ConvertError(f"missing raw link arguments: {raw_args_path}")
    sdk = find_sdk(args.sdk)
    clang = find_tool("WSL_CLANG", args.clang, ["clang"])
    llvm_ar = find_tool("WSL_LLVM_AR", args.llvm_ar, ["llvm-ar"])

    work.mkdir(parents=True, exist_ok=True)
    converter = Converter(clang, llvm_ar, sdk, work)

    xul_list = build_dir / "XUL.list"
    if not xul_list.is_file():
        raise ConvertError(f"missing object list: {xul_list}")
    entries = [line.strip() for line in xul_list.read_text().splitlines() if line.strip()]
    items: list[tuple[Path, Path]] = []
    new_list: list[str] = []
    bitcode = 0
    native = 0
    for index, rel in enumerate(entries):
        full = Path(os.path.normpath(os.path.join(build_dir, rel)))
        if not full.exists():
            raise ConvertError(f"missing object from XUL.list: {full}")
        if is_bitcode(full):
            out = work / "objects" / f"{index:05d}_{full.name}.o"
            items.append((full, out))
            new_list.append(str(out))
            bitcode += 1
        else:
            new_list.append(str(full))
            native += 1
    print(f"objects: entries={len(entries)} bitcode={bitcode} native={native}", flush=True)
    converter.convert_many(items, "objects", args.workers)

    native_list = work / "XUL.native.list"
    native_list.write_text("\n".join(new_list) + "\n")

    archive_map: dict[str, str] = {}
    for rel in ARCHIVES:
        full = Path(os.path.normpath(os.path.join(build_dir, rel)))
        if not full.exists():
            print(f"archive missing: {full}", flush=True)
            continue
        archive_work = work / "archives" / full.name
        native_archive = archive_work / "native.a"
        done_marker = archive_work / "done"
        if done_marker.exists() and up_to_date(full, native_archive):
            archive_map[rel] = str(native_archive)
            continue
        source_dir = archive_work / "src"
        if source_dir.exists():
            shutil.rmtree(source_dir)
        names = parse_ar(full, source_dir)
        archive_items: list[tuple[Path, Path]] = []
        members: list[str] = []
        for name in names:
            source_member = source_dir / name
            if is_bitcode(source_member):
                out_member = archive_work / "native" / name
                archive_items.append((source_member, out_member))
                members.append(str(out_member))
            else:
                members.append(str(source_member))
        print(f"archive {full.name}: members={len(names)} bitcode={len(archive_items)}", flush=True)
        converter.convert_many(archive_items, f"archive {full.name}", args.workers)
        if converter.failures:
            continue
        native_archive.parent.mkdir(parents=True, exist_ok=True)
        if native_archive.exists():
            native_archive.unlink()
        result = subprocess.run(
            [llvm_ar, "--format=darwin", "rcs", str(native_archive)] + members,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        if result.returncode != 0:
            converter.failures.append((str(native_archive), result.returncode, result.stderr[-1000:]))
            continue
        done_marker.write_text("ok\n")
        archive_map[rel] = str(native_archive)
        print(f"archive {full.name}: wrote {native_archive}", flush=True)

    if converter.failures:
        for path, code, message in converter.failures[:5]:
            print(f"FAILED {path} rc={code}: {message}", file=sys.stderr)
        return 1

    raw_args = [line.strip() for line in raw_args_path.read_text().splitlines() if line.strip()]
    out_args: list[str] = []
    seen_list = False
    for arg in raw_args:
        if arg.startswith("-flto") or arg == "-flto=thin":
            continue
        if (
            arg.startswith("-Wl,--threads=")
            or arg.startswith("-Wl,--thinlto-jobs=")
            or arg.startswith("-Wl,--lto-")
            or arg.startswith("-Wl,--lto-CGO")
        ):
            continue
        if arg in ("-Wl,-S", "-Wl,-no_deduplicate"):
            continue
        if arg.startswith("-Wl,-mllvm,") or arg.startswith("-Wl,-object_path_lto,"):
            continue
        if arg.startswith("-Wl,@"):
            out_args.append(f"-Wl,@{native_list}")
            seen_list = True
            continue
        if arg in archive_map:
            out_args.append(archive_map[arg])
            continue
        out_args.append(arg)
    if not seen_list:
        out_args.append(f"-Wl,@{native_list}")
    native_args_path = work / "xul-native.args"
    native_args_path.write_text("\n".join(out_args) + "\n")
    print(f"wrote {native_args_path} ({len(out_args)} args)", flush=True)
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except ConvertError as error:
        print(f"error: {error}", file=sys.stderr)
        raise SystemExit(1)
