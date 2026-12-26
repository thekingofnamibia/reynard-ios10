#!/usr/bin/env python3
"""Apply the iOS 10 launch fixes to a built Reynard.app bundle.

The xtool build has seven incompatibilities with iOS 10:

1. XUL loads IOSurface from the public framework path. On iOS 10.3 and older,
   IOSurface is at /System/Library/PrivateFrameworks/IOSurface.framework.
2. XUL and Reynard import CoreMedia C symbols through libswiftCoreMedia.dylib,
   but the bundled Swift overlay loads CoreMedia without re-exporting it. dyld
   then cannot find symbols such as kCMSampleAttachmentKey_DisplayImmediately.
   Marking CoreMedia as a re-export of libswiftCoreMedia fixes that lookup.
3. mozilla::detail::MutexImpl asks for the first-fit mutex policy. iOS 10
   rejects that policy with EINVAL because first-fit mutexes start in iOS 12.
   The constructor turns the error into MOZ_CRASH. Ignore the error so the
   mutex uses the default fair-share policy on iOS 10.
4. XUL's MacIOSurfaceBindTexImageIOSurface helper calls
   -[EAGLContext texImageIOSurface:target:internalFormat:width:height:format:type:plane:],
   which iOS 10 does not implement. The helper is called by MacIOSurface
   texture binding (for example video frames); without a guard it raises
   NSInvalidArgumentException. The patcher adds a trampoline to a wrapper in a
   zero-filled __TEXT code cave.    The wrapper checks respondsToSelector: on the
   context's class and returns false when the selector is unavailable; otherwise
   it restores the arguments and runs the original helper body. If a future
   rebuild already includes the source-level respondsToSelector: guard, the
   helper is recognized and left unchanged.
5. XUL's NSExtension wrapper calls
   -[NSExtension beginExtensionRequestWithInputItems:error:], which iOS 10 does
   not implement (the older API is
   -[NSExtension beginExtensionRequestWithInputItems:completion:]). The patcher
   redirects the one call site in -[ExtensionProcess startWithCompletion:] to
   an ARM64 wrapper in the __TEXT code cave. The wrapper checks the old
   selector, builds a stack block with a heap descriptor, calls the completion
   API, waits for the request identifier, and returns it. It uses only
   PC-relative addresses so ASLR works. If a future rebuild already calls the
   completion API or checks availability at source level, no binary patch is
   applied.
6. XUL imports VTIsHardwareDecodeSupported from VideoToolbox. iOS 10 does not
   provide that function, so dyld aborts with a missing-symbol error the first
   time the lazy stub is called from AppleDecoderModule::CanCreateHWDecoder.
   The patcher replaces the lazy import stub with a return-false sequence, so
   iOS 10 reports no hardware decode support. If a future rebuild no longer
   imports the symbol, no binary patch is applied.
7. Skia's SkTypeface_Mac::getVariationAxes first reads the weak CoreText data
   symbol kCTFontVariationAxesAttribute and dereferences its address. iOS 10
   does not export that symbol, so the address is null and the main thread
   crashes with SIGSEGV at address 0 on first font setup.    The patcher skips the descriptor copy and attribute lookup, clears the two
   temporary stack slots, and branches to the existing CTFontCopyVariationAxes
   fallback. If a future rebuild does not import the weak symbol, no binary
   patch is applied.

All edits stay in place, so the existing ad-hoc signatures are updated by
replacing the affected page hashes in every CodeDirectory. No ldid or macOS
tool is needed. Run this on the app bundle after xtool produces it and before
packaging the IPA.
"""

from __future__ import annotations

import argparse
import hashlib
import mmap
import struct
import sys
from pathlib import Path

MH_MAGIC_64 = b"\xcf\xfa\xed\xfe"
LC_REQ_DYLD = 0x80000000
LC_REEXPORT_DYLIB = 0x1F | LC_REQ_DYLD
LC_LOAD_DYLIB = 0x0C
LC_LOAD_WEAK_DYLIB = 0x18 | LC_REQ_DYLD
LC_LAZY_LOAD_DYLIB = 0x20
LC_ID_DYLIB = 0x0D
LC_CODE_SIGNATURE = 0x1D
LC_SEGMENT_64 = 0x19
LC_SYMTAB = 0x02
LC_DYSYMTAB = 0x0B
LC_DYLD_INFO_ONLY = 0x80000022

IOSURFACE_PUBLIC = b"/System/Library/Frameworks/IOSurface.framework/IOSurface"
IOSURFACE_PRIVATE = b"/System/Library/PrivateFrameworks/IOSurface.framework/IOSurface"
COREMEDIA_PUBLIC = b"/System/Library/Frameworks/CoreMedia.framework/CoreMedia"
SWIFTCOREMEDIA = "libswiftCoreMedia.dylib"
MOZGLUE = "libmozglue.dylib"
MOZGLUE_MUTEX_CTOR = "__ZN7mozilla6detail9MutexImplC2Ev"
MOZGLUE_SETPOLICY = "_pthread_mutexattr_setpolicy_np"
MOZGLUE_MUTEX_CRASH = (
    b"MOZ_CRASH(mozilla::detail::MutexImpl::MutexImpl: "
    b"pthread_mutexattr_setpolicy_np failed)"
)
ARM64_NOP = 0xD503201F
IOS10_HELPER_SYMBOL = "MacIOSurfaceBindTexImageIOSurface"
IOS10_HELPER_PROLOGUE = struct.pack(
    "<IIII", 0xD10183FF, 0xA9057BFD, 0xB90023E7, 0xB90027E6
)
ARM64_LDR_LITERAL_X16 = 0x58000050
ARM64_BR_X16 = 0xD61F0200
# Compiled from the wrapper in the iOS 10 engine helper patch work file. The
# six external references below (offsets 0x2c, 0x34/0x38, 0x40, 0x84/0x88) are
# resolved to the XUL code cave and stubs at run time.
IOS10_HELPER_WRAPPER = bytes.fromhex(
    "ff8301d1fd7b05a9e00700a9e20f01a9"
    "e41702a9e61f03a9600200b409c445f9"
    "290200b4e92700f9e00309aa00000094"
    "e02300f909000090210140f9e02340f9"
    "0000009400010034e00740a9e20f41a9"
    "e41742a9e61f43a9fd7b45a9ff830191"
    "0500001400008052fd7b45a9ff830191"
    "c0035fd6ff8301d1fd7b05a9e72300b9"
    "e62700b9100000901002009100021fd6"
)
XUL_NSEXT_CAVE_OFFSET = 0x90
XUL_NSEXT_CAVE_RESERVE = 0x1000
NSEXTENSION_ERROR_SELECTOR = b"beginExtensionRequestWithInputItems:error:"
NSEXTENSION_OLD_SELECTOR = b"beginExtensionRequestWithInputItems:completion:"
NSEXTENSION_OLD_SELECTOR_C = NSEXTENSION_OLD_SELECTOR + b"\0"
NSEXTENSION_SYMBOL = "-[ExtensionProcess startWithCompletion:]"
NSEXTENSION_BLOCK_SYMBOL = "___40-[ExtensionProcess startWithCompletion:]_block_invoke"
NSEXTENSION_STUBS = (
    "_sel_registerName",
    "_object_getClass",
    "_class_respondsToSelector",
    "_dispatch_semaphore_create",
    "_dispatch_semaphore_wait",
    "_dispatch_semaphore_signal",
    "_dispatch_release",
    "_dispatch_time",
    "_objc_retain",
    "_objc_msgSend",
    "_malloc",
)
VT_HARDWARE_DECODE_SYMBOL = "_VTIsHardwareDecodeSupported"
# mov w0, #0; ret; nop -> false means no hardware decoder support.
VT_HARDWARE_DECODE_STUB_PATCH = struct.pack(
    "<III", 0x52800000, 0xD65F03C0, ARM64_NOP
)
SKIA_VARIATION_AXES_SYMBOL = "_kCTFontVariationAxesAttribute"
SKIA_GET_VARIATION_AXES_SYMBOL = "__ZNK14SkTypeface_Mac16getVariationAxesEv"
SKIA_COPY_VARIATION_AXES_THUNK = "_CTFontCopyVariationAxes.thunk.0"
SKIA_COPY_FONT_DESCRIPTOR_THUNK = "_CTFontCopyFontDescriptor.thunk.0"
SKIA_ATTRIBUTE_COPY_THUNK = "_CTFontDescriptorCopyAttribute.thunk.0"

HASH_TYPES = {
    1: ("sha1", 20),
    2: ("sha256", 32),
    3: ("sha256-truncated", 20),
    4: ("sha384", 48),
}


class PatchError(RuntimeError):
    pass


def read_macho(path: Path) -> tuple[bytearray, list[tuple[int, int, int, bytes]]] | None:
    with path.open("rb") as fh:
        head = fh.read(32)
        if len(head) < 32 or head[:4] != MH_MAGIC_64:
            return None
        _, _, _, filetype, ncmds, sizeofcmds, _, _ = struct.unpack("<IIIIIIII", head)
        if filetype not in (2, 6, 8):  # executable, dylib, bundle
            return None
        if sizeofcmds > 16 * 1024 * 1024:
            raise PatchError(f"{path}: Mach-O load commands are too large")
        data = bytearray(head + fh.read(sizeofcmds))
        if len(data) != 32 + sizeofcmds:
            raise PatchError(f"{path}: truncated Mach-O load commands")
    commands: list[tuple[int, int, int, bytes]] = []
    offset = 32
    for _ in range(ncmds):
        if offset + 8 > len(data):
            raise PatchError(f"{path}: truncated load command")
        cmd, cmdsize = struct.unpack_from("<II", data, offset)
        if cmdsize < 8 or offset + cmdsize > len(data):
            raise PatchError(f"{path}: invalid load command size")
        name = b""
        if cmd in (
            LC_ID_DYLIB,
            LC_LOAD_DYLIB,
            LC_LOAD_WEAK_DYLIB,
            LC_LAZY_LOAD_DYLIB,
            LC_REEXPORT_DYLIB,
        ):
            name_offset = struct.unpack_from("<I", data, offset + 8)[0]
            if name_offset < 12 or name_offset >= cmdsize:
                raise PatchError(f"{path}: invalid dylib name offset")
            name = bytes(data[offset + name_offset : offset + cmdsize]).split(b"\0", 1)[0]
        commands.append((offset, cmd, cmdsize, name))
        offset += cmdsize
    return data, commands


def signature_blobs(sig: bytes, path: Path) -> list[tuple[int, int, int, int]]:
    if len(sig) < 12:
        raise PatchError(f"{path}: code signature is too small")
    magic, length, count = struct.unpack_from(">III", sig, 0)
    if magic != 0xFADE0CC0 or length > len(sig):
        raise PatchError(f"{path}: invalid code signature superblob")
    blobs: list[tuple[int, int, int, int]] = []
    for index in range(count):
        entry = 12 + index * 8
        if entry + 8 > len(sig):
            raise PatchError(f"{path}: truncated code signature index")
        blob_type, blob_offset = struct.unpack_from(">II", sig, entry)
        if blob_offset + 8 > len(sig):
            raise PatchError(f"{path}: invalid code signature blob offset")
        blob_magic, blob_length = struct.unpack_from(">II", sig, blob_offset)
        if blob_offset + blob_length > len(sig):
            raise PatchError(f"{path}: invalid code signature blob length")
        if blob_type == 0x10000 or blob_magic == 0xFADE0B01:
            raise PatchError(
                f"{path}: has a CMS code signature; re-sign with ldid after patching"
            )
        blobs.append((blob_type, blob_offset, blob_magic, blob_length))
    return blobs


def code_directories(sig: bytes, path: Path) -> list[tuple[int, int, int, int, int, int, int, int]]:
    result = []
    for blob_type, blob_offset, blob_magic, blob_length in signature_blobs(sig, path):
        if blob_magic != 0xFADE0C02:
            continue
        if blob_length < 44:
            raise PatchError(f"{path}: CodeDirectory is too small")
        (
            _magic,
            _length,
            _version,
            _flags,
            hash_offset,
            _ident_offset,
            _special_slots,
            code_slots,
            code_limit,
            hash_size,
            hash_type,
            _platform,
            page_shift,
            _spare2,
        ) = struct.unpack_from(">IIIIIIIIIBBBBI", sig, blob_offset)
        if hash_type not in HASH_TYPES:
            raise PatchError(f"{path}: unsupported CodeDirectory hash type {hash_type}")
        digest_name, expected_size = HASH_TYPES[hash_type]
        if hash_size != expected_size:
            raise PatchError(f"{path}: unexpected hash size {hash_size} for {digest_name}")
        if hash_offset + code_slots * hash_size > blob_length:
            raise PatchError(f"{path}: CodeDirectory hash table is out of bounds")
        if page_shift == 0:
            page_size = 0
        else:
            page_size = 1 << page_shift
        result.append(
            (
                blob_offset,
                blob_length,
                hash_offset,
                code_slots,
                code_limit,
                hash_size,
                page_size,
                hash_type,
            )
        )
    return result


def digest_for(hash_type: int, data: bytes) -> bytes:
    name, _size = HASH_TYPES[hash_type]
    if name == "sha1":
        return hashlib.sha1(data).digest()
    if name == "sha256":
        return hashlib.sha256(data).digest()
    if name == "sha256-truncated":
        return hashlib.sha256(data).digest()[:20]
    return hashlib.sha384(data).digest()


def arm64_bl_target(insn: int, pc: int) -> int | None:
    if (insn & 0xFC000000) != 0x94000000:
        return None
    immediate = insn & 0x03FFFFFF
    if immediate & 0x02000000:
        immediate -= 0x04000000
    return pc + immediate * 4


def encode_arm64_bl(pc: int, target: int) -> int:
    delta = target - pc
    if delta & 3 or not -(1 << 27) <= delta < (1 << 27):
        raise PatchError(f"branch from {pc:#x} to {target:#x} is out of range")
    return 0x94000000 | ((delta >> 2) & 0x03FFFFFF)


def encode_arm64_b(pc: int, target: int) -> int:
    delta = target - pc
    if delta & 3 or not -(1 << 27) <= delta < (1 << 27):
        raise PatchError(f"branch from {pc:#x} to {target:#x} is out of range")
    return 0x14000000 | ((delta >> 2) & 0x03FFFFFF)


def arm64_b_target(insn: int, pc: int) -> int | None:
    if (insn & 0xFC000000) != 0x14000000:
        return None
    immediate = insn & 0x03FFFFFF
    if immediate & 0x02000000:
        immediate -= 0x04000000
    return pc + immediate * 4


def encode_arm64_adrp(pc: int, target: int, rd: int) -> int:
    page_delta = ((target & ~0xFFF) - (pc & ~0xFFF)) >> 12
    if not -(1 << 20) <= page_delta < (1 << 20):
        raise PatchError(f"ADRP from {pc:#x} to {target:#x} is out of range")
    immediate = page_delta & 0x1FFFFF
    immlo = immediate & 0x3
    immhi = (immediate >> 2) & 0x7FFFF
    return 0x90000000 | (immlo << 29) | (immhi << 5) | rd


def encode_arm64_ldr_x_unsigned(rt: int, rn: int, byte_offset: int) -> int:
    if byte_offset < 0 or byte_offset & 7 or byte_offset > 0x7FF8:
        raise PatchError(f"unaligned or out-of-range LDR offset {byte_offset:#x}")
    return 0xF9400000 | ((byte_offset >> 3) << 10) | (rn << 5) | rt


def encode_arm64_add_x_imm12(rd: int, rn: int, immediate: int) -> int:
    if not 0 <= immediate <= 0xFFF:
        raise PatchError(f"out-of-range ADD immediate {immediate:#x}")
    return 0x91000000 | (immediate << 10) | (rn << 5) | rd


def encode_arm64_sub_sp(immediate: int) -> int:
    if immediate < 0 or immediate & 0xF or immediate > 0xFF0:
        raise PatchError(f"invalid SP subtraction {immediate:#x}")
    return 0xD1000000 | ((immediate >> 0) << 10) | (31 << 5) | 31


def encode_arm64_stp_x(rt: int, rt2: int, rn: int, offset: int) -> int:
    if offset < 0 or offset & 7 or offset >= 0x200:
        raise PatchError(f"invalid STP offset {offset:#x}")
    return 0xA9000000 | ((offset >> 3) << 15) | (rt2 << 10) | (rn << 5) | rt


def encode_arm64_ldp_x(rt: int, rt2: int, rn: int, offset: int) -> int:
    if offset < 0 or offset & 7 or offset >= 0x200:
        raise PatchError(f"invalid LDP offset {offset:#x}")
    return 0xA9400000 | ((offset >> 3) << 15) | (rt2 << 10) | (rn << 5) | rt


def encode_arm64_str_x_uoff(rt: int, rn: int, offset: int) -> int:
    if offset < 0 or offset & 7 or offset > 0x7FF8:
        raise PatchError(f"invalid STR X offset {offset:#x}")
    return 0xF9000000 | ((offset >> 3) << 10) | (rn << 5) | rt


def encode_arm64_str_w_uoff(rt: int, rn: int, offset: int) -> int:
    if offset < 0 or offset & 3 or offset > 0x3FFC:
        raise PatchError(f"invalid STR W offset {offset:#x}")
    return 0xB9000000 | ((offset >> 2) << 10) | (rn << 5) | rt


def encode_arm64_movz_x(rd: int, immediate: int, shift: int = 0) -> int:
    if not 0 <= immediate <= 0xFFFF or shift not in (0, 16, 32, 48):
        raise PatchError(f"invalid MOVZ X immediate {immediate:#x} shift {shift}")
    return 0xD2800000 | ((shift // 16) << 21) | (immediate << 5) | rd


def encode_arm64_movz_w(rd: int, immediate: int, shift: int = 0) -> int:
    if not 0 <= immediate <= 0xFFFF or shift not in (0, 16):
        raise PatchError(f"invalid MOVZ W immediate {immediate:#x} shift {shift}")
    return 0x52800000 | ((shift // 16) << 21) | (immediate << 5) | rd


def encode_arm64_movk_x(rd: int, immediate: int, shift: int = 0) -> int:
    if not 0 <= immediate <= 0xFFFF or shift not in (0, 16, 32, 48):
        raise PatchError(f"invalid MOVK X immediate {immediate:#x} shift {shift}")
    return 0xF2800000 | ((shift // 16) << 21) | (immediate << 5) | rd


def encode_arm64_mov_x(rd: int, rm: int) -> int:
    return 0xAA0003E0 | (rm << 16) | rd


class Arm64Code:
    def __init__(self, base: int):
        self.base = base
        self.code = bytearray()
        self.labels: dict[str, int] = {}
        self.fixups: list[tuple] = []

    @property
    def pc(self) -> int:
        return self.base + len(self.code)

    def emit_u32(self, value: int) -> None:
        self.code += struct.pack("<I", value & 0xFFFFFFFF)

    def emit_bytes(self, value: bytes) -> None:
        self.code += value

    def label(self, name: str) -> None:
        if name in self.labels:
            raise PatchError(f"duplicate label {name}")
        self.labels[name] = len(self.code)

    def align(self, alignment: int) -> None:
        while len(self.code) % alignment:
            self.code.append(0)

    def bl(self, target: int) -> None:
        self.emit_u32(encode_arm64_bl(self.pc, target))

    def b_label(self, label: str) -> None:
        offset = len(self.code)
        self.emit_u32(0)
        self.fixups.append((offset, "b", label))

    def cbz_w_label(self, rt: int, label: str) -> None:
        offset = len(self.code)
        self.emit_u32(0)
        self.fixups.append((offset, "cbz_w", rt, label))

    def adrp_label(self, rd: int, label: str) -> None:
        offset = len(self.code)
        self.emit_u32(0)
        self.fixups.append((offset, "adrp", rd, label))

    def adrp_abs(self, rd: int, target: int) -> None:
        self.emit_u32(encode_arm64_adrp(self.pc, target, rd))

    def add_label_low(self, rd: int, rn: int, label: str) -> None:
        offset = len(self.code)
        self.emit_u32(0)
        self.fixups.append((offset, "addlo", rd, rn, label))

    def ldr_x(self, rt: int, rn: int, offset: int) -> None:
        self.emit_u32(encode_arm64_ldr_x_unsigned(rt, rn, offset))

    def str_x(self, rt: int, rn: int, offset: int) -> None:
        self.emit_u32(encode_arm64_str_x_uoff(rt, rn, offset))

    def str_w(self, rt: int, rn: int, offset: int) -> None:
        self.emit_u32(encode_arm64_str_w_uoff(rt, rn, offset))

    def resolve(self) -> None:
        for fixup in self.fixups:
            offset, kind = fixup[0], fixup[1]
            pc = self.base + offset
            if kind == "b":
                label = fixup[2]
                delta = (self.base + self.labels[label] - pc) // 4
                if not -(1 << 25) <= delta < (1 << 25):
                    raise PatchError(f"branch to {label} is out of range")
                struct.pack_into("<I", self.code, offset, 0x14000000 | (delta & 0x03FFFFFF))
            elif kind == "cbz_w":
                rt, label = fixup[2], fixup[3]
                delta = (self.base + self.labels[label] - pc) // 4
                if not -(1 << 18) <= delta < (1 << 18):
                    raise PatchError(f"CBZ to {label} is out of range")
                struct.pack_into(
                    "<I", self.code, offset, 0x34000000 | ((delta & 0x7FFFF) << 5) | rt
                )
            elif kind == "adrp":
                rd, label = fixup[2], fixup[3]
                struct.pack_into(
                    "<I",
                    self.code,
                    offset,
                    encode_arm64_adrp(pc, self.base + self.labels[label], rd),
                )
            elif kind == "addlo":
                rd, rn, label = fixup[2], fixup[3], fixup[4]
                target = self.base + self.labels[label]
                struct.pack_into(
                    "<I",
                    self.code,
                    offset,
                    encode_arm64_add_x_imm12(rd, rn, target & 0xFFF),
                )
            else:  # pragma: no cover - defensive
                raise PatchError(f"unknown fixup {kind}")


def parse_segments_and_sections(
    path: Path, data: bytearray, commands: list[tuple[int, int, int, bytes]]
) -> tuple[
    list[tuple[str, int, int, int, int]],
    dict[tuple[str, str], tuple[int, int, int, int]],
]:
    segments: list[tuple[str, int, int, int, int]] = []
    sections: dict[tuple[str, str], tuple[int, int, int, int]] = {}
    for offset, cmd, cmdsize, _name in commands:
        if cmd != LC_SEGMENT_64:
            continue
        if offset + 72 > len(data):
            raise PatchError(f"{path}: truncated segment command")
        segname = data[offset + 8 : offset + 24].split(b"\0", 1)[0].decode("utf-8", "replace")
        vmaddr, vmsize, fileoff, filesize = struct.unpack_from("<QQQQ", data, offset + 24)
        nsects = struct.unpack_from("<I", data, offset + 64)[0]
        if offset + 72 + nsects * 80 > len(data):
            raise PatchError(f"{path}: truncated section headers")
        segments.append((segname, vmaddr, vmsize, fileoff, filesize))
        sect_offset = offset + 72
        for _ in range(nsects):
            sectname = data[sect_offset : sect_offset + 16].split(b"\0", 1)[0].decode("utf-8", "replace")
            sect_seg = data[sect_offset + 16 : sect_offset + 32].split(b"\0", 1)[0].decode("utf-8", "replace")
            addr, size = struct.unpack_from("<QQ", data, sect_offset + 32)
            reserved1, reserved2 = struct.unpack_from("<II", data, sect_offset + 68)
            sections[(sect_seg, sectname)] = (addr, size, reserved1, reserved2)
            sect_offset += 80
    return segments, sections


def parse_symbols(
    path: Path, blob: bytes, data: bytearray, commands: list[tuple[int, int, int, bytes]]
) -> tuple[list[str], dict[str, int], int, int]:
    symtab = None
    indirect = None
    for offset, cmd, _cmdsize, _name in commands:
        if cmd == LC_SYMTAB:
            symtab = struct.unpack_from("<IIII", data, offset + 8)
        elif cmd == LC_DYSYMTAB:
            indirect = struct.unpack_from("<II", data, offset + 56)
    if symtab is None or indirect is None:
        raise PatchError(f"{path}: missing symbol table")
    symoff, nsyms, stroff, strsize = symtab
    if symoff + nsyms * 16 > len(blob) or stroff + strsize > len(blob):
        raise PatchError(f"{path}: symbol table is out of bounds")
    names: list[str] = []
    values: dict[str, int] = {}
    for index in range(nsyms):
        strx, n_type, _n_sect, _n_desc, n_value = struct.unpack_from(
            "<IBBHQ", blob, symoff + index * 16
        )
        if strx >= strsize:
            raise PatchError(f"{path}: symbol name is out of bounds")
        end = blob.find(b"\0", stroff + strx, stroff + strsize)
        if end < 0:
            end = stroff + strsize
        name = blob[stroff + strx : end].decode("utf-8", "replace")
        names.append(name)
        if (n_type & 0x0E) == 0x0E:
            values[name] = n_value
    return names, values, indirect[0], indirect[1]


def vaddr_to_offset(
    path: Path, segments: list[tuple[str, int, int, int, int]], vaddr: int
) -> int:
    for _name, vmaddr, vmsize, fileoff, filesize in segments:
        if vmaddr <= vaddr < vmaddr + vmsize:
            offset = fileoff + (vaddr - vmaddr)
            if offset + 4 <= fileoff + filesize:
                return offset
            break
    raise PatchError(f"{path}: address {vaddr:#x} is not backed by a file segment")


def find_mozglue_mutex_branch(path: Path) -> tuple[int, int, int]:
    """Return the file offset, instruction and address of the setpolicy_np check."""
    blob = path.read_bytes()
    parsed = read_macho(path)
    if parsed is None:
        raise PatchError(f"{path}: not a supported 64-bit Mach-O")
    data, commands = parsed
    if MOZGLUE_MUTEX_CRASH not in blob:
        raise PatchError(f"{path}: MutexImpl setpolicy crash reason is missing")
    segments, sections = parse_segments_and_sections(path, data, commands)
    names, values, indirectsymoff, nindirectsyms = parse_symbols(path, blob, data, commands)
    if MOZGLUE_SETPOLICY not in names:
        raise PatchError(f"{path}: missing import {MOZGLUE_SETPOLICY}")
    if MOZGLUE_MUTEX_CTOR not in values:
        raise PatchError(f"{path}: missing symbol {MOZGLUE_MUTEX_CTOR}")
    stub_info = sections.get(("__TEXT", "__stubs"))
    if stub_info is None:
        raise PatchError(f"{path}: missing __TEXT,__stubs section")
    stub_addr, stub_bytes, reserved1, stub_size = stub_info
    if stub_size <= 0 or stub_bytes % stub_size:
        raise PatchError(f"{path}: invalid __stubs layout")
    stub_count = stub_bytes // stub_size
    if reserved1 + stub_count > nindirectsyms or indirectsymoff + nindirectsyms * 4 > len(blob):
        raise PatchError(f"{path}: invalid indirect symbol table")
    target_index = names.index(MOZGLUE_SETPOLICY)
    setpolicy_stub = None
    for index in range(stub_count):
        entry = struct.unpack_from(
            "<I", blob, indirectsymoff + 4 * (reserved1 + index)
        )[0]
        if entry == target_index:
            setpolicy_stub = stub_addr + index * stub_size
            break
    if setpolicy_stub is None:
        raise PatchError(f"{path}: no stub for {MOZGLUE_SETPOLICY}")
    ctor = values[MOZGLUE_MUTEX_CTOR]
    for delta in range(0, 0x80, 4):
        addr = ctor + delta
        insn = struct.unpack_from("<I", blob, vaddr_to_offset(path, segments, addr))[0]
        if arm64_bl_target(insn, addr) != setpolicy_stub:
            continue
        # Clang may schedule a move or store between the call and the branch.
        for step in range(1, 8):
            branch_addr = addr + step * 4
            branch_offset = vaddr_to_offset(path, segments, branch_addr)
            branch_insn = struct.unpack_from("<I", blob, branch_offset)[0]
            if branch_insn == ARM64_NOP:
                return branch_offset, branch_insn, branch_addr
            if (branch_insn & 0xFC000000) == 0x14000000:
                return branch_offset, branch_insn, branch_addr
            if (branch_insn & 0x7F00001F) in (0x34000000, 0x35000000):
                return branch_offset, branch_insn, branch_addr
        raise PatchError(f"{path}: unexpected code after the setpolicy_np call in MutexImpl")
    raise PatchError(f"{path}: could not find the setpolicy_np call in MutexImpl")


def find_import_stub(
    path: Path,
    blob: bytes,
    sections: dict[tuple[str, str], tuple[int, int, int, int]],
    names: list[str],
    indirectsymoff: int,
    nindirectsyms: int,
    symbol: str,
) -> int:
    stub_info = sections.get(("__TEXT", "__stubs"))
    if stub_info is None:
        raise PatchError(f"{path}: missing __TEXT,__stubs section")
    stub_addr, stub_bytes, reserved1, stub_size = stub_info
    if stub_size <= 0 or stub_bytes <= 0 or stub_bytes % stub_size:
        raise PatchError(f"{path}: invalid __stubs layout")
    stub_count = stub_bytes // stub_size
    if reserved1 + stub_count > nindirectsyms or indirectsymoff + nindirectsyms * 4 > len(blob):
        raise PatchError(f"{path}: invalid indirect symbol table")
    if symbol not in names:
        raise PatchError(f"{path}: missing import {symbol}")
    for index in range(stub_count):
        entry = struct.unpack_from(
            "<I", blob, indirectsymoff + 4 * (reserved1 + index)
        )[0]
        if entry < len(names) and names[entry] == symbol:
            return stub_addr + index * stub_size
    raise PatchError(f"{path}: no stub for {symbol}")


def find_teximage_selector_slot(
    path: Path,
    blob: bytes,
    segments: list[tuple[str, int, int, int, int]],
    helper_addr: int,
) -> int:
    """Find the __objc_selrefs slot loaded by the MacIOSurface helper."""
    for delta in range(0x10, 0x100, 4):
        addr = helper_addr + delta
        insn = struct.unpack_from("<I", blob, vaddr_to_offset(path, segments, addr))[0]
        if (insn & 0x9F000000) != 0x90000000:
            continue
        rd = insn & 0x1F
        immediate = (((insn >> 5) & 0x7FFFF) << 2) | ((insn >> 29) & 0x3)
        if immediate & (1 << 20):
            immediate -= 1 << 21
        target_page = (addr & ~0xFFF) + (immediate << 12)
        next_insn = struct.unpack_from(
            "<I", blob, vaddr_to_offset(path, segments, addr + 4)
        )[0]
        if (next_insn & 0xFFC00000) != 0xF9400000:
            continue
        rt = next_insn & 0x1F
        rn = (next_insn >> 5) & 0x1F
        if rt != 1 or rn != rd:
            continue
        slot = target_page + (((next_insn >> 10) & 0xFFF) << 3)
        slot_offset = vaddr_to_offset(path, segments, slot)
        if slot_offset + 8 > len(blob):
            continue
        selector_pointer = struct.unpack_from("<Q", blob, slot_offset)[0]
        try:
            selector_offset = vaddr_to_offset(path, segments, selector_pointer)
        except PatchError:
            continue
        selector = blob[selector_offset : selector_offset + 64].split(b"\0", 1)[0]
        if selector.startswith(b"texImageIOSurface:"):
            return slot
    raise PatchError(
        f"{path}: could not find the texImageIOSurface selector slot in "
        f"{IOS10_HELPER_SYMBOL}"
    )


def helper_has_source_selector_guard(
    path: Path,
    blob: bytes,
    segments: list[tuple[str, int, int, int, int]],
    helper_addr: int,
    helper_end: int,
) -> bool:
    """Return True when a rebuilt helper already compares respondsToSelector:."""
    for addr in range(helper_addr, helper_end, 4):
        if addr + 4 > helper_end:
            break
        insn = struct.unpack_from("<I", blob, vaddr_to_offset(path, segments, addr))[0]
        if (insn & 0x9F000000) != 0x90000000:
            continue
        rd = insn & 0x1F
        immediate = (((insn >> 5) & 0x7FFFF) << 2) | ((insn >> 29) & 0x3)
        if immediate & (1 << 20):
            immediate -= 1 << 21
        target_page = (addr & ~0xFFF) + (immediate << 12)
        for lookahead in range(1, 5):
            next_addr = addr + lookahead * 4
            if next_addr + 4 > helper_end:
                break
            next_insn = struct.unpack_from(
                "<I", blob, vaddr_to_offset(path, segments, next_addr)
            )[0]
            if (next_insn & 0xFFC00000) != 0xF9400000:
                continue
            rt = next_insn & 0x1F
            rn = (next_insn >> 5) & 0x1F
            if rt != 1 or rn != rd:
                continue
            slot = target_page + (((next_insn >> 10) & 0xFFF) << 3)
            slot_offset = vaddr_to_offset(path, segments, slot)
            if slot_offset + 8 > len(blob):
                break
            selector_pointer = struct.unpack_from("<Q", blob, slot_offset)[0]
            try:
                selector_offset = vaddr_to_offset(path, segments, selector_pointer)
            except PatchError:
                break
            selector = blob[selector_offset : selector_offset + 64].split(b"\0", 1)[0]
            if selector == b"respondsToSelector:":
                return True
            break
    return False


def find_text_gap_cave(
    path: Path,
    blob: bytes,
    segments: list[tuple[str, int, int, int, int]],
    sections: dict[tuple[str, str], tuple[int, int, int, int]],
    reserve_size: int | None = None,
) -> tuple[int, int]:
    stub_helper = sections.get(("__TEXT", "__stub_helper"))
    if stub_helper is None:
        raise PatchError(f"{path}: missing __TEXT,__stub_helper section")
    stub_end = stub_helper[0] + stub_helper[1]
    following = sorted(
        addr
        for (segname, _sectname), (addr, _size, _r1, _r2) in sections.items()
        if segname == "__TEXT" and addr > stub_end
    )
    if not following:
        raise PatchError(f"{path}: no section follows __stub_helper")
    cave = (stub_end + 15) & ~15
    gap_end = following[0]
    required = len(IOS10_HELPER_WRAPPER) if reserve_size is None else reserve_size
    if cave + required > gap_end:
        raise PatchError(f"{path}: no zero-filled code cave after __stub_helper")
    cave_offset = vaddr_to_offset(path, segments, cave)
    if cave_offset + required > len(blob):
        raise PatchError(f"{path}: code cave is outside the file")
    return cave, cave_offset


def build_maciosurface_guard_wrapper(
    cave: int,
    helper_addr: int,
    selector_slot: int,
    object_get_class_stub: int,
    class_responds_stub: int,
) -> bytes:
    helper_resume = helper_addr + 0x10
    code = bytearray(IOS10_HELPER_WRAPPER)
    if len(code) != 0x90:
        raise PatchError("invalid MacIOSurface guard wrapper template")
    struct.pack_into(
        "<I", code, 0x2C, encode_arm64_bl(cave + 0x2C, object_get_class_stub)
    )
    struct.pack_into(
        "<I",
        code,
        0x34,
        encode_arm64_adrp(cave + 0x34, selector_slot, 9),
    )
    struct.pack_into(
        "<I",
        code,
        0x38,
        encode_arm64_ldr_x_unsigned(1, 9, selector_slot & 0xFFF),
    )
    struct.pack_into(
        "<I", code, 0x40, encode_arm64_bl(cave + 0x40, class_responds_stub)
    )
    struct.pack_into(
        "<I", code, 0x84, encode_arm64_adrp(cave + 0x84, helper_resume, 16)
    )
    struct.pack_into(
        "<I",
        code,
        0x88,
        encode_arm64_add_x_imm12(16, 16, helper_resume & 0xFFF),
    )
    return bytes(code)


def analyze_xul_maciosurface_guard(path: Path) -> dict[str, object]:
    blob = path.read_bytes()
    parsed = read_macho(path)
    if parsed is None:
        raise PatchError(f"{path}: not a supported 64-bit Mach-O")
    data, commands = parsed
    segments, sections = parse_segments_and_sections(path, data, commands)
    names, values, indirectsymoff, nindirectsyms = parse_symbols(
        path, blob, data, commands
    )
    matches = [
        (name, value)
        for name, value in values.items()
        if IOS10_HELPER_SYMBOL in name
    ]
    if len(matches) != 1:
        raise PatchError(
            f"{path}: expected one {IOS10_HELPER_SYMBOL} symbol, found {len(matches)}"
        )
    helper_addr = matches[0][1]
    helper_offset = vaddr_to_offset(path, segments, helper_addr)
    if helper_offset + 16 > len(blob):
        raise PatchError(f"{path}: truncated {IOS10_HELPER_SYMBOL} entry")
    entry = blob[helper_offset : helper_offset + 16]
    trampoline_prefix = struct.pack("<II", ARM64_LDR_LITERAL_X16, ARM64_BR_X16)
    if entry[:8] != trampoline_prefix and entry != IOS10_HELPER_PROLOGUE:
        next_addresses = [value for value in values.values() if value > helper_addr]
        helper_end = min(next_addresses) if next_addresses else helper_addr + 0x800
        helper_end = min(helper_end, helper_addr + 0x800)
        if helper_has_source_selector_guard(
            path, blob, segments, helper_addr, helper_end
        ):
            return {
                "blob": blob,
                "helper_addr": helper_addr,
                "helper_offset": helper_offset,
                "source_guarded": True,
            }
    object_stub = find_import_stub(
        path, blob, sections, names, indirectsymoff, nindirectsyms, "_object_getClass"
    )
    responds_stub = find_import_stub(
        path,
        blob,
        sections,
        names,
        indirectsymoff,
        nindirectsyms,
        "_class_respondsToSelector",
    )
    selector_slot = find_teximage_selector_slot(
        path, blob, segments, helper_addr
    )
    cave, cave_offset = find_text_gap_cave(path, blob, segments, sections)
    wrapper = build_maciosurface_guard_wrapper(
        cave, helper_addr, selector_slot, object_stub, responds_stub
    )
    existing = blob[cave_offset : cave_offset + len(wrapper)]
    if existing != bytes(len(wrapper)) and existing != wrapper:
        raise PatchError(f"{path}: code cave at {cave:#x} is not empty")
    return {
        "blob": blob,
        "helper_addr": helper_addr,
        "helper_offset": helper_offset,
        "cave": cave,
        "cave_offset": cave_offset,
        "wrapper": wrapper,
        "source_guarded": False,
    }


def patch_xul_maciosurface_guard(
    path: Path, changed_offsets: set[int]
) -> list[str]:
    layout = analyze_xul_maciosurface_guard(path)
    if layout.get("source_guarded"):
        return []
    blob = layout["blob"]
    helper_addr = int(layout["helper_addr"])
    helper_offset = int(layout["helper_offset"])
    cave = int(layout["cave"])
    cave_offset = int(layout["cave_offset"])
    wrapper = bytes(layout["wrapper"])
    entry = blob[helper_offset : helper_offset + 16]
    trampoline = struct.pack(
        "<IIQ", ARM64_LDR_LITERAL_X16, ARM64_BR_X16, cave
    )
    if entry == trampoline:
        return []
    if entry != IOS10_HELPER_PROLOGUE:
        raise PatchError(
            f"{path}: unexpected {IOS10_HELPER_SYMBOL} entry at {helper_addr:#x}; "
            "the XUL build layout changed or it already has a source-level guard"
        )
    with path.open("r+b") as fh:
        fh.seek(helper_offset)
        fh.write(trampoline)
        fh.seek(cave_offset)
        fh.write(wrapper)
    for index in range(helper_offset, helper_offset + len(trampoline)):
        changed_offsets.add(index)
    for index in range(cave_offset, cave_offset + len(wrapper)):
        changed_offsets.add(index)
    return [
        "guarded MacIOSurfaceBindTexImageIOSurface with respondsToSelector: for iOS 10"
    ]


def verify_xul_maciosurface_guard(path: Path) -> None:
    layout = analyze_xul_maciosurface_guard(path)
    if layout.get("source_guarded"):
        return
    blob = layout["blob"]
    helper_offset = int(layout["helper_offset"])
    cave = int(layout["cave"])
    entry = blob[helper_offset : helper_offset + 16]
    if entry == IOS10_HELPER_PROLOGUE:
        raise PatchError(
            f"{path}: {IOS10_HELPER_SYMBOL} still lacks the iOS 10 selector guard"
        )
    expected = struct.pack(
        "<IIQ", ARM64_LDR_LITERAL_X16, ARM64_BR_X16, cave
    )
    if entry != expected:
        raise PatchError(f"{path}: unexpected {IOS10_HELPER_SYMBOL} trampoline")


def arm64_adrp_target(insn: int, pc: int) -> int | None:
    if (insn & 0x9F000000) != 0x90000000:
        return None
    immediate = (((insn >> 5) & 0x7FFFF) << 2) | ((insn >> 29) & 0x3)
    if immediate & (1 << 20):
        immediate -= 1 << 21
    return (pc & ~0xFFF) + (immediate << 12)


def read_insn(path: Path, blob: bytes, segments: list, addr: int) -> int:
    return struct.unpack_from("<I", blob, vaddr_to_offset(path, segments, addr))[0]


def find_concrete_stack_block_got_slot(
    path: Path,
    blob: bytes,
    segments: list[tuple[str, int, int, int, int]],
    sections: dict[tuple[str, str], tuple[int, int, int, int]],
    values: dict[str, int],
) -> int:
    """Find the __NSConcreteStackBlock GOT slot used by the extension code."""
    if NSEXTENSION_SYMBOL not in values:
        raise PatchError(f"{path}: missing symbol {NSEXTENSION_SYMBOL}")
    method = values[NSEXTENSION_SYMBOL]
    next_values = [value for value in values.values() if value > method]
    method_end = min(next_values) if next_values else method + 0x1000
    method_end = min(method_end, method + 0x200)
    got = sections.get(("__DATA", "__got"))
    if got is None:
        raise PatchError(f"{path}: missing __DATA,__got section")
    got_start, got_size = got[0], got[1]
    for addr in range(method, method_end - 12, 4):
        ins0 = read_insn(path, blob, segments, addr)
        target_page = arm64_adrp_target(ins0, addr)
        if target_page is None:
            continue
        rd = ins0 & 0x1F
        ins1 = read_insn(path, blob, segments, addr + 4)
        if (ins1 & 0xFFC00000) != 0xF9400000:
            continue
        if (ins1 & 0x1F) != rd or ((ins1 >> 5) & 0x1F) != rd:
            continue
        slot = target_page + (((ins1 >> 10) & 0xFFF) << 3)
        if not (got_start <= slot < got_start + got_size):
            continue
        ins2 = read_insn(path, blob, segments, addr + 8)
        if (ins2 & 0xFFC00000) != 0xF9000000:
            continue
        if (ins2 & 0x1F) != rd or ((ins2 >> 5) & 0x1F) != 31:
            continue
        return slot
    raise PatchError(f"{path}: could not find the stack block GOT slot")


def find_objc_selector_slot(
    path: Path,
    blob: bytes,
    segments: list[tuple[str, int, int, int, int]],
    sections: dict[tuple[str, str], tuple[int, int, int, int]],
    selector: bytes,
) -> int | None:
    methname = sections.get(("__TEXT", "__objc_methname"))
    if methname is None:
        return None
    meth_start, meth_size = methname[0], methname[1]
    meth_offset = vaddr_to_offset(path, segments, meth_start)
    meth_data = blob[meth_offset : meth_offset + meth_size]
    index = meth_data.find(selector + b"\0")
    if index < 0:
        return None
    selector_addr = meth_start + index
    selrefs = sections.get(("__DATA", "__objc_selrefs"))
    if selrefs is None:
        return None
    ref_start, ref_size = selrefs[0], selrefs[1]
    for slot in range(ref_start, ref_start + ref_size, 8):
        slot_offset = vaddr_to_offset(path, segments, slot)
        if struct.unpack_from("<Q", blob, slot_offset)[0] == selector_addr:
            return slot
    return None


def find_nsextension_call_site(
    path: Path,
    blob: bytes,
    segments: list[tuple[str, int, int, int, int]],
    values: dict[str, int],
    selector_slot: int,
    wrapper_addr: int,
) -> tuple[int | None, str]:
    """Return (call address, state) for the NSExtension launch call."""
    if NSEXTENSION_BLOCK_SYMBOL not in values:
        raise PatchError(f"{path}: missing symbol {NSEXTENSION_BLOCK_SYMBOL}")
    start = values[NSEXTENSION_BLOCK_SYMBOL]
    next_values = [value for value in values.values() if value > start]
    end = min(next_values) if next_values else start + 0x1000
    end = min(end, start + 0x1200)
    candidates: list[int] = []
    referenced = False
    for addr in range(start, end - 20, 4):
        ins0 = read_insn(path, blob, segments, addr)
        target_page = arm64_adrp_target(ins0, addr)
        if target_page is None:
            continue
        rd0 = ins0 & 0x1F
        ins1 = read_insn(path, blob, segments, addr + 4)
        if (ins1 & 0xFFC00000) != 0xF9400000:
            continue
        if (ins1 & 0x1F) != 1 or ((ins1 >> 5) & 0x1F) != rd0:
            continue
        if target_page + (((ins1 >> 10) & 0xFFF) << 3) != selector_slot:
            continue
        referenced = True
        ins2 = read_insn(path, blob, segments, addr + 8)
        target2 = arm64_adrp_target(ins2, addr + 8)
        if target2 is None:
            continue
        rd2 = ins2 & 0x1F
        ins3 = read_insn(path, blob, segments, addr + 12)
        if (ins3 & 0xFFC00000) != 0xF9400000:
            continue
        rt3 = ins3 & 0x1F
        if rt3 != rd2 or ((ins3 >> 5) & 0x1F) != rd2:
            continue
        ins4 = read_insn(path, blob, segments, addr + 16)
        if (ins4 & 0xFFC00000) != 0x91000000:
            continue
        if (ins4 & 0x1F) != 3 or ((ins4 >> 5) & 0x1F) != 31:
            continue
        ins5 = read_insn(path, blob, segments, addr + 20)
        if (ins5 & 0xFFFFFC1F) != 0xD63F0000:
            continue
        if ((ins5 >> 5) & 0x1F) != rt3:
            continue
        candidates.append(addr)
    if len(candidates) > 1:
        raise PatchError(f"{path}: multiple NSExtension launch call sites found")
    if candidates:
        return candidates[0], "unpatched"
    for addr in range(start, end - 24, 4):
        ins0 = read_insn(path, blob, segments, addr)
        target_page = arm64_adrp_target(ins0, addr)
        if target_page is None or (ins0 & 0x1F) != 16:
            continue
        ins1 = read_insn(path, blob, segments, addr + 4)
        if (ins1 & 0xFFC00000) != 0x91000000:
            continue
        if (ins1 & 0x1F) != 16 or ((ins1 >> 5) & 0x1F) != 16:
            continue
        if target_page + ((ins1 >> 10) & 0xFFF) != wrapper_addr:
            continue
        if read_insn(path, blob, segments, addr + 8) != 0xD63F0200:
            continue
        if all(
            read_insn(path, blob, segments, addr + 4 * i) == ARM64_NOP
            for i in range(3, 6)
        ):
            return addr, "patched"
    if referenced:
        raise PatchError(
            f"{path}: unexpected NSExtension launch call site layout"
        )
    return None, "source_guarded"


def build_nsextension_ios10_code(
    path: Path,
    blob: bytes,
    sections: dict[tuple[str, str], tuple[int, int, int, int]],
    names: list[str],
    indirectsymoff: int,
    nindirectsyms: int,
    cave: int,
    block_got_slot: int,
) -> bytes:
    stubs: dict[str, int] = {}
    for symbol in NSEXTENSION_STUBS:
        stubs[symbol] = find_import_stub(
            path, blob, sections, names, indirectsymoff, nindirectsyms, symbol
        )
    base = cave + XUL_NSEXT_CAVE_OFFSET
    asm = Arm64Code(base)
    asm.emit_u32(encode_arm64_sub_sp(0x80))
    asm.emit_u32(encode_arm64_stp_x(29, 30, 31, 0x70))
    asm.str_x(0, 31, 0x40)
    asm.str_x(2, 31, 0x48)
    asm.adrp_label(0, "old_selector")
    asm.add_label_low(0, 0, "old_selector")
    asm.bl(stubs["_sel_registerName"])
    asm.str_x(0, 31, 0x50)
    asm.ldr_x(0, 31, 0x40)
    asm.bl(stubs["_object_getClass"])
    asm.ldr_x(1, 31, 0x50)
    asm.bl(stubs["_class_respondsToSelector"])
    asm.cbz_w_label(0, "fail")
    asm.emit_u32(encode_arm64_movz_x(0, 0))
    asm.bl(stubs["_dispatch_semaphore_create"])
    asm.str_x(0, 31, 0x30)
    asm.emit_u32(encode_arm64_movz_x(0, 0x40))
    asm.bl(stubs["_malloc"])
    asm.str_x(0, 31, 0x58)
    asm.str_x(31, 0, 0x00)
    asm.emit_u32(encode_arm64_movz_x(8, 0x28))
    asm.str_x(8, 0, 0x08)
    asm.adrp_label(8, "copy")
    asm.add_label_low(8, 8, "copy")
    asm.str_x(8, 0, 0x10)
    asm.adrp_label(8, "dispose")
    asm.add_label_low(8, 8, "dispose")
    asm.str_x(8, 0, 0x18)
    asm.ldr_x(8, 31, 0x30)
    asm.str_x(8, 0, 0x20)
    asm.str_x(31, 0, 0x28)
    asm.adrp_abs(8, block_got_slot)
    asm.ldr_x(8, 8, block_got_slot & 0xFFF)
    asm.str_x(8, 31, 0x00)
    asm.emit_u32(encode_arm64_movz_w(8, 0x0200, 16))
    asm.str_w(8, 31, 0x08)
    asm.str_w(31, 31, 0x0C)
    asm.adrp_label(8, "invoke")
    asm.add_label_low(8, 8, "invoke")
    asm.str_x(8, 31, 0x10)
    asm.ldr_x(8, 31, 0x58)
    asm.str_x(8, 31, 0x18)
    asm.emit_u32(encode_arm64_add_x_imm12(8, 8, 0x20))
    asm.str_x(8, 31, 0x20)
    asm.ldr_x(0, 31, 0x40)
    asm.ldr_x(1, 31, 0x50)
    asm.ldr_x(2, 31, 0x48)
    asm.emit_u32(encode_arm64_add_x_imm12(3, 31, 0x00))
    asm.bl(stubs["_objc_msgSend"])
    asm.emit_u32(encode_arm64_movz_x(0, 0))
    asm.emit_u32(encode_arm64_movz_x(1, 0x5000))
    asm.emit_u32(encode_arm64_movk_x(1, 0xDCD6, 16))
    asm.emit_u32(encode_arm64_movk_x(1, 0x0001, 32))
    asm.bl(stubs["_dispatch_time"])
    asm.emit_u32(encode_arm64_mov_x(1, 0))
    asm.ldr_x(0, 31, 0x30)
    asm.bl(stubs["_dispatch_semaphore_wait"])
    asm.cbz_w_label(0, "wait_ok")
    asm.b_label("after_wait")
    asm.label("wait_ok")
    asm.ldr_x(8, 31, 0x58)
    asm.ldr_x(0, 8, 0x20)
    asm.bl(stubs["_dispatch_release"])
    asm.label("after_wait")
    asm.ldr_x(8, 31, 0x58)
    asm.ldr_x(0, 8, 0x28)
    asm.b_label("done")
    asm.label("fail")
    asm.emit_u32(encode_arm64_movz_x(0, 0))
    asm.label("done")
    asm.emit_u32(encode_arm64_ldp_x(29, 30, 31, 0x70))
    asm.emit_u32(encode_arm64_add_x_imm12(31, 31, 0x80))
    asm.emit_u32(0xD65F03C0)
    asm.label("invoke")
    asm.emit_u32(encode_arm64_sub_sp(0x20))
    asm.emit_u32(encode_arm64_stp_x(29, 30, 31, 0x10))
    asm.ldr_x(2, 0, 0x20)
    asm.str_x(2, 31, 0x08)
    asm.emit_u32(encode_arm64_mov_x(0, 1))
    asm.bl(stubs["_objc_retain"])
    asm.ldr_x(2, 31, 0x08)
    asm.str_x(0, 2, 0x08)
    asm.ldr_x(0, 2, 0x00)
    asm.bl(stubs["_dispatch_semaphore_signal"])
    asm.emit_u32(encode_arm64_ldp_x(29, 30, 31, 0x10))
    asm.emit_u32(encode_arm64_add_x_imm12(31, 31, 0x20))
    asm.emit_u32(0xD65F03C0)
    asm.label("copy")
    asm.ldr_x(8, 1, 0x20)
    asm.str_x(8, 0, 0x20)
    asm.emit_u32(0xD65F03C0)
    asm.label("dispose")
    asm.emit_u32(0xD65F03C0)
    asm.align(4)
    asm.label("old_selector")
    asm.emit_bytes(NSEXTENSION_OLD_SELECTOR_C)
    asm.resolve()
    if len(asm.code) > XUL_NSEXT_CAVE_RESERVE:
        raise PatchError(f"{path}: NSExtension wrapper is too large")
    return bytes(asm.code)


def analyze_xul_nsextension_ios10(path: Path) -> dict[str, object]:
    blob = path.read_bytes()
    parsed = read_macho(path)
    if parsed is None:
        raise PatchError(f"{path}: not a supported 64-bit Mach-O")
    data, commands = parsed
    segments, sections = parse_segments_and_sections(path, data, commands)
    names, values, indirectsymoff, nindirectsyms = parse_symbols(
        path, blob, data, commands
    )
    cave, cave_offset = find_text_gap_cave(
        path,
        blob,
        segments,
        sections,
        reserve_size=XUL_NSEXT_CAVE_OFFSET + XUL_NSEXT_CAVE_RESERVE,
    )
    wrapper_addr = cave + XUL_NSEXT_CAVE_OFFSET
    selector_slot = find_objc_selector_slot(
        path, blob, segments, sections, NSEXTENSION_ERROR_SELECTOR
    )
    if selector_slot is None:
        return {"blob": blob, "state": "source_guarded", "source_guarded": True}
    call_addr, state = find_nsextension_call_site(
        path, blob, segments, values, selector_slot, wrapper_addr
    )
    if state == "source_guarded":
        return {"blob": blob, "state": state, "source_guarded": True}
    block_got_slot = find_concrete_stack_block_got_slot(
        path, blob, segments, sections, values
    )
    code = build_nsextension_ios10_code(
        path,
        blob,
        sections,
        names,
        indirectsymoff,
        nindirectsyms,
        cave,
        block_got_slot,
    )
    wrapper_offset = vaddr_to_offset(path, segments, wrapper_addr)
    existing = blob[wrapper_offset : wrapper_offset + len(code)]
    if state == "patched":
        if existing != code:
            raise PatchError(
                f"{path}: NSExtension wrapper at {wrapper_addr:#x} does not match the expected code"
            )
    elif existing != bytes(len(code)) and existing != code:
        raise PatchError(f"{path}: NSExtension code cave at {wrapper_addr:#x} is not empty")
    return {
        "blob": blob,
        "state": state,
        "source_guarded": False,
        "call_addr": call_addr,
        "call_offset": vaddr_to_offset(path, segments, int(call_addr)),
        "wrapper_addr": wrapper_addr,
        "wrapper_offset": wrapper_offset,
        "code": code,
    }


def build_nsextension_call_patch(call_addr: int, wrapper_addr: int) -> bytes:
    adrp = encode_arm64_adrp(call_addr, wrapper_addr, 16)
    add = encode_arm64_add_x_imm12(16, 16, wrapper_addr & 0xFFF)
    return struct.pack(
        "<IIIIII",
        adrp,
        add,
        0xD63F0200,
        ARM64_NOP,
        ARM64_NOP,
        ARM64_NOP,
    )


def patch_xul_nsextension_ios10(
    path: Path, changed_offsets: set[int]
) -> list[str]:
    layout = analyze_xul_nsextension_ios10(path)
    if layout["state"] in ("source_guarded", "patched"):
        return []
    call_addr = int(layout["call_addr"])
    call_offset = int(layout["call_offset"])
    wrapper_addr = int(layout["wrapper_addr"])
    wrapper_offset = int(layout["wrapper_offset"])
    code = bytes(layout["code"])
    patch = build_nsextension_call_patch(call_addr, wrapper_addr)
    with path.open("r+b") as fh:
        fh.seek(wrapper_offset)
        fh.write(code)
        fh.seek(call_offset)
        fh.write(patch)
    for index in range(wrapper_offset, wrapper_offset + len(code)):
        changed_offsets.add(index)
    for index in range(call_offset, call_offset + len(patch)):
        changed_offsets.add(index)
    return ["redirected NSExtension launch to the iOS 10 completion API"]


def verify_xul_nsextension_ios10(path: Path) -> None:
    layout = analyze_xul_nsextension_ios10(path)
    if layout["state"] == "source_guarded":
        return
    if layout["state"] != "patched":
        raise PatchError(
            f"{path}: NSExtension launch still uses beginExtensionRequestWithInputItems:error:"
        )
    wrapper_addr = int(layout["wrapper_addr"])
    call_addr = int(layout["call_addr"])
    blob = bytes(layout["blob"])
    call_offset = int(layout["call_offset"])
    expected = build_nsextension_call_patch(call_addr, wrapper_addr)
    if blob[call_offset : call_offset + len(expected)] != expected:
        raise PatchError(f"{path}: unexpected NSExtension launch trampoline")


def find_optional_import_stub(
    blob: bytes,
    sections: dict[tuple[str, str], tuple[int, int, int, int]],
    names: list[str],
    indirectsymoff: int,
    nindirectsyms: int,
    symbol: str,
) -> int | None:
    """Return the import stub address for symbol, or None when not imported."""
    stub_info = sections.get(("__TEXT", "__stubs"))
    if stub_info is None:
        return None
    stub_addr, stub_bytes, reserved1, stub_size = stub_info
    if stub_size <= 0 or stub_bytes <= 0 or stub_bytes % stub_size:
        raise PatchError("invalid __stubs layout")
    stub_count = stub_bytes // stub_size
    if reserved1 + stub_count > nindirectsyms or indirectsymoff + nindirectsyms * 4 > len(blob):
        raise PatchError("invalid indirect symbol table")
    for index in range(stub_count):
        entry = struct.unpack_from(
            "<I", blob, indirectsymoff + 4 * (reserved1 + index)
        )[0]
        if entry < len(names) and names[entry] == symbol:
            return stub_addr + index * stub_size
    return None


def analyze_xul_vt_hardware_decode(path: Path) -> dict[str, object]:
    blob = path.read_bytes()
    parsed = read_macho(path)
    if parsed is None:
        raise PatchError(f"{path}: not a supported 64-bit Mach-O")
    data, commands = parsed
    segments, sections = parse_segments_and_sections(path, data, commands)
    names, _values, indirectsymoff, nindirectsyms = parse_symbols(
        path, blob, data, commands
    )
    stub = find_optional_import_stub(
        blob,
        sections,
        names,
        indirectsymoff,
        nindirectsyms,
        VT_HARDWARE_DECODE_SYMBOL,
    )
    if stub is None:
        return {"blob": blob, "source_guarded": True}
    stub_offset = vaddr_to_offset(path, segments, stub)
    if stub_offset + 12 > len(blob):
        raise PatchError(f"{path}: truncated {VT_HARDWARE_DECODE_SYMBOL} stub")
    current = blob[stub_offset : stub_offset + 12]
    if current == VT_HARDWARE_DECODE_STUB_PATCH:
        patched = True
    else:
        ins0, ins1, ins2 = struct.unpack("<III", current)
        if (
            (ins0 & 0x9F00001F) != 0x90000010
            or (ins1 & 0xFFC00000) != 0xF9400000
            or (ins1 & 0x1F) != 16
            or ((ins1 >> 5) & 0x1F) != 16
            or ins2 != ARM64_BR_X16
        ):
            raise PatchError(
                f"{path}: unexpected {VT_HARDWARE_DECODE_SYMBOL} stub layout "
                f"at {stub:#x}"
            )
        patched = False
    return {
        "blob": blob,
        "source_guarded": False,
        "patched": patched,
        "stub": stub,
        "stub_offset": stub_offset,
    }


def patch_xul_vt_hardware_decode(
    path: Path, changed_offsets: set[int]
) -> list[str]:
    layout = analyze_xul_vt_hardware_decode(path)
    if layout.get("source_guarded") or layout.get("patched"):
        return []
    stub_offset = int(layout["stub_offset"])
    with path.open("r+b") as fh:
        fh.seek(stub_offset)
        fh.write(VT_HARDWARE_DECODE_STUB_PATCH)
    for index in range(stub_offset, stub_offset + len(VT_HARDWARE_DECODE_STUB_PATCH)):
        changed_offsets.add(index)
    return [
        "replaced the missing VTIsHardwareDecodeSupported stub with return false for iOS 10"
    ]


def verify_xul_vt_hardware_decode(path: Path) -> None:
    layout = analyze_xul_vt_hardware_decode(path)
    if layout.get("source_guarded"):
        return
    if not layout.get("patched"):
        raise PatchError(
            f"{path}: VTIsHardwareDecodeSupported stub is not neutralized for iOS 10"
        )


def read_uleb128(blob: bytes, offset: int, limit: int) -> tuple[int, int]:
    result = 0
    shift = 0
    while True:
        if offset >= limit:
            raise PatchError("truncated ULEB128 in dyld bind information")
        byte = blob[offset]
        offset += 1
        result |= (byte & 0x7F) << shift
        if not byte & 0x80:
            return offset, result
        shift += 7
        if shift > 63:
            raise PatchError("oversized ULEB128 in dyld bind information")


def read_sleb128(blob: bytes, offset: int, limit: int) -> tuple[int, int]:
    result = 0
    shift = 0
    while True:
        if offset >= limit:
            raise PatchError("truncated SLEB128 in dyld bind information")
        byte = blob[offset]
        offset += 1
        result |= (byte & 0x7F) << shift
        shift += 7
        if not byte & 0x80:
            if byte & 0x40:
                result -= 1 << shift
            return offset, result
        if shift > 63:
            raise PatchError("oversized SLEB128 in dyld bind information")


def parse_dyld_bind_entries(
    path: Path,
    blob: bytes,
    data: bytearray,
    commands: list[tuple[int, int, int, bytes]],
    segments: list[tuple[str, int, int, int, int]],
) -> list[tuple[int, str]]:
    info = None
    for offset, cmd, _cmdsize, _name in commands:
        if cmd == LC_DYLD_INFO_ONLY:
            info = struct.unpack_from("<10I", data, offset + 8)
            break
    if info is None:
        raise PatchError(f"{path}: missing LC_DYLD_INFO_ONLY load command")

    def bind_address(seg_index: int, seg_off: int) -> int:
        if not 0 <= seg_index < len(segments):
            raise PatchError(f"{path}: dyld bind segment index {seg_index} is out of range")
        return (segments[seg_index][1] + seg_off) & 0xFFFFFFFFFFFFFFFF

    entries: list[tuple[int, str]] = []
    streams = (
        (info[2], info[3], "bind"),
        (info[6], info[7], "lazy"),
    )
    for stream_off, stream_size, label in streams:
        if not stream_size:
            continue
        if stream_off + stream_size > len(blob):
            raise PatchError(f"{path}: {label} information is out of bounds")
        p = stream_off
        end = stream_off + stream_size
        seg_index = 0
        seg_off = 0
        sym = ""
        while p < end:
            byte = blob[p]
            p += 1
            op = byte & 0xF0
            imm = byte & 0x0F
            if byte == 0:
                sym = ""
            elif op in (0x10, 0x30, 0x50):
                pass
            elif op == 0x20:
                p, _ = read_uleb128(blob, p, end)
            elif op == 0x40:
                zero = blob.find(b"\0", p, end)
                if zero < 0:
                    raise PatchError(f"{path}: unterminated symbol in {label} information")
                sym = blob[p:zero].decode("utf-8", "replace")
                p = zero + 1
            elif op == 0x60:
                p, _ = read_sleb128(blob, p, end)
            elif op == 0x70:
                seg_index = imm
                p, seg_off = read_uleb128(blob, p, end)
            elif op == 0x80:
                p, value = read_uleb128(blob, p, end)
                seg_off = (seg_off + value) & 0xFFFFFFFFFFFFFFFF
            elif op == 0x90:
                entries.append((bind_address(seg_index, seg_off), sym))
                seg_off = (seg_off + 8) & 0xFFFFFFFFFFFFFFFF
            elif op == 0xA0:
                entries.append((bind_address(seg_index, seg_off), sym))
                p, value = read_uleb128(blob, p, end)
                seg_off = (seg_off + 8 + value) & 0xFFFFFFFFFFFFFFFF
            elif op == 0xB0:
                entries.append((bind_address(seg_index, seg_off), sym))
                seg_off = (seg_off + imm * 8 + 8) & 0xFFFFFFFFFFFFFFFF
            elif op == 0xC0:
                p, count = read_uleb128(blob, p, end)
                p, skip = read_uleb128(blob, p, end)
                for _ in range(count):
                    entries.append((bind_address(seg_index, seg_off), sym))
                    seg_off = (seg_off + 8 + skip) & 0xFFFFFFFFFFFFFFFF
            else:
                raise PatchError(f"{path}: unknown dyld bind opcode {byte:#x}")
    return entries


def read_xul_insns(
    path: Path,
    blob: bytes,
    segments: list[tuple[str, int, int, int, int]],
    addr: int,
    count: int,
) -> list[int]:
    offset = vaddr_to_offset(path, segments, addr)
    if offset + 4 * count > len(blob):
        raise PatchError(f"{path}: instruction at {addr:#x} is out of bounds")
    return list(struct.unpack_from(f"<{count}I", blob, offset))


def is_arm64_str_sp(insn: int, rt: int) -> bool:
    return (
        (insn & 0xFFC00000) == 0xF9000000
        and ((insn >> 5) & 0x1F) == 31
        and (insn & 0x1F) == rt
    )


def find_skia_variation_fallback(
    path: Path,
    blob: bytes,
    segments: list[tuple[str, int, int, int, int]],
    func: int,
    func_end: int,
    thunk: int,
) -> int:
    for pc in range(func, func_end - 3, 4):
        insn = read_xul_insns(path, blob, segments, pc, 1)[0]
        if arm64_bl_target(insn, pc) != thunk:
            continue
        if pc - 8 < func:
            raise PatchError(f"{path}: unexpected CTFontCopyVariationAxes call location")
        first, second = read_xul_insns(path, blob, segments, pc - 8, 2)
        if (
            (first & 0xFFC00000) == 0xF9400000
            and ((first >> 5) & 0x1F) == 31
            and (first & 0x1F) == 8
            and (second & 0xFFC00000) == 0xF9400000
            and ((second >> 5) & 0x1F) == 8
            and (second & 0x1F) == 0
        ):
            return pc - 8
    raise PatchError(
        f"{path}: missing CTFontCopyVariationAxes fallback in "
        f"{SKIA_GET_VARIATION_AXES_SYMBOL}"
    )


def find_skia_variation_site(
    path: Path,
    blob: bytes,
    segments: list[tuple[str, int, int, int, int]],
    func: int,
    func_end: int,
    weak_gots: set[int],
    descriptor_thunk: int,
    attribute_thunk: int | None,
) -> tuple[int, int, int] | None:
    for pc in range(func, func_end, 4):
        if pc + 28 > func_end:
            break
        ins0, ins1, ins2, ins3, ins4, ins5, ins6 = read_xul_insns(
            path, blob, segments, pc, 7
        )
        if arm64_bl_target(ins0, pc) != descriptor_thunk:
            continue
        if not is_arm64_str_sp(ins1, 0):
            continue
        if (ins2 & 0x9F00001F) != 0x90000008:
            continue
        if (
            (ins3 & 0xFFC00000) != 0xF9400000
            or ((ins3 >> 5) & 0x1F) != 8
            or (ins3 & 0x1F) != 8
        ):
            continue
        page = arm64_adrp_target(ins2, pc + 8)
        if page is None:
            continue
        got_addr = page + ((ins3 >> 10) & 0xFFF) * 8
        if got_addr not in weak_gots:
            continue
        if ins4 != 0xF9400101:
            continue
        if (ins5 & 0xFC000000) != 0x94000000:
            continue
        if attribute_thunk is not None and arm64_bl_target(ins5, pc + 20) != attribute_thunk:
            continue
        if not is_arm64_str_sp(ins6, 0):
            raise PatchError(
                f"{path}: unexpected stack slots around the Skia variation axes lookup"
            )
        descriptor_slot = ((ins1 >> 10) & 0xFFF) * 8
        attribute_slot = ((ins6 >> 10) & 0xFFF) * 8
        if descriptor_slot == attribute_slot:
            raise PatchError(f"{path}: duplicate stack slots in Skia variation axes lookup")
        return pc, descriptor_slot, attribute_slot
    return None


def find_skia_variation_patched_site(
    path: Path,
    blob: bytes,
    segments: list[tuple[str, int, int, int, int]],
    func: int,
    func_end: int,
    fallback: int,
) -> int | None:
    for pc in range(func, func_end - 12, 4):
        ins0, ins1, ins2, ins3 = read_xul_insns(path, blob, segments, pc, 4)
        if not is_arm64_str_sp(ins0, 31) or not is_arm64_str_sp(ins1, 31):
            continue
        if ins3 != ARM64_NOP:
            continue
        if arm64_b_target(ins2, pc + 8) != fallback:
            continue
        return pc
    return None


def analyze_xul_skia_variation_axes(path: Path) -> dict[str, object]:
    blob = path.read_bytes()
    parsed = read_macho(path)
    if parsed is None:
        raise PatchError(f"{path}: not a supported 64-bit Mach-O")
    data, commands = parsed
    segments, _sections = parse_segments_and_sections(path, data, commands)
    _names, values, _indirectsymoff, _nindirectsyms = parse_symbols(
        path, blob, data, commands
    )
    func = values.get(SKIA_GET_VARIATION_AXES_SYMBOL)
    if func is None:
        raise PatchError(f"{path}: missing {SKIA_GET_VARIATION_AXES_SYMBOL}")
    bind_entries = parse_dyld_bind_entries(path, blob, data, commands, segments)
    weak_gots = {
        address for address, symbol in bind_entries if symbol == SKIA_VARIATION_AXES_SYMBOL
    }
    if not weak_gots:
        return {"blob": blob, "source_guarded": True}
    thunk = values.get(SKIA_COPY_VARIATION_AXES_THUNK)
    if thunk is None:
        raise PatchError(f"{path}: missing {SKIA_COPY_VARIATION_AXES_THUNK}")
    descriptor_thunk = values.get(SKIA_COPY_FONT_DESCRIPTOR_THUNK)
    if descriptor_thunk is None:
        raise PatchError(f"{path}: missing {SKIA_COPY_FONT_DESCRIPTOR_THUNK}")
    following_symbols = [
        value for value in values.values() if func < value < func + 0x1000
    ]
    func_end = min(following_symbols) if following_symbols else func + 0x400
    if func_end - func < 0x20:
        raise PatchError(f"{path}: unexpected {SKIA_GET_VARIATION_AXES_SYMBOL} size")
    fallback = find_skia_variation_fallback(
        path, blob, segments, func, func_end, thunk
    )
    site_info = find_skia_variation_site(
        path,
        blob,
        segments,
        func,
        func_end,
        weak_gots,
        descriptor_thunk,
        values.get(SKIA_ATTRIBUTE_COPY_THUNK),
    )
    if site_info is not None:
        site, descriptor_slot, attribute_slot = site_info
        if site >= fallback:
            raise PatchError(f"{path}: unexpected Skia variation axes layout")
        return {
            "blob": blob,
            "source_guarded": False,
            "patched": False,
            "site": site,
            "site_offset": vaddr_to_offset(path, segments, site),
            "fallback": fallback,
            "descriptor_slot": descriptor_slot,
            "attribute_slot": attribute_slot,
        }
    patched_site = find_skia_variation_patched_site(
        path, blob, segments, func, func_end, fallback
    )
    if patched_site is not None:
        return {
            "blob": blob,
            "source_guarded": False,
            "patched": True,
            "site": patched_site,
            "site_offset": vaddr_to_offset(path, segments, patched_site),
            "fallback": fallback,
        }
    raise PatchError(f"{path}: unexpected {SKIA_GET_VARIATION_AXES_SYMBOL} layout")


def patch_xul_skia_variation_axes(
    path: Path, changed_offsets: set[int]
) -> list[str]:
    layout = analyze_xul_skia_variation_axes(path)
    if layout.get("source_guarded") or layout.get("patched"):
        return []
    site = int(layout["site"])
    fallback = int(layout["fallback"])
    site_offset = int(layout["site_offset"])
    descriptor_slot = int(layout["descriptor_slot"])
    attribute_slot = int(layout["attribute_slot"])
    insns = (
        encode_arm64_str_x_uoff(31, 31, descriptor_slot),
        encode_arm64_str_x_uoff(31, 31, attribute_slot),
        encode_arm64_b(site + 8, fallback),
        ARM64_NOP,
    )
    with path.open("r+b") as fh:
        fh.seek(site_offset)
        fh.write(struct.pack("<IIII", *insns))
    for index in range(site_offset, site_offset + 16):
        changed_offsets.add(index)
    return [
        "skipped the missing kCTFontVariationAxesAttribute lookup in SkTypeface_Mac::getVariationAxes for iOS 10"
    ]


def verify_xul_skia_variation_axes(path: Path) -> None:
    layout = analyze_xul_skia_variation_axes(path)
    if layout.get("source_guarded"):
        return
    if not layout.get("patched"):
        raise PatchError(
            f"{path}: Skia getVariationAxes still uses the missing "
            "kCTFontVariationAxesAttribute on iOS 10"
        )


def patch_mozglue_mutex(
    path: Path, changed_offsets: set[int]
) -> list[str]:
    branch_offset, branch_insn, branch_addr = find_mozglue_mutex_branch(path)
    if branch_insn == ARM64_NOP or (branch_insn & 0xFC000000) == 0x14000000:
        return []
    if (branch_insn & 0x7F00001F) not in (0x34000000, 0x35000000):
        raise PatchError(
            f"{path}: unexpected instruction after setpolicy_np call: {branch_insn:#010x}"
        )
    if (branch_insn & 0x01000000) == 0:
        # Newer code uses CBZ to skip the error block and a fall-through B to
        # enter it. Turn the CBZ into a direct branch to the success block.
        immediate = (branch_insn >> 5) & 0x7FFFF
        if immediate & 0x40000:
            immediate -= 0x80000
        target = branch_addr + immediate * 4
        patched = encode_arm64_b(branch_addr, target)
    else:
        # Older code uses CBNZ to jump to the error block. A NOP ignores the
        # failure and falls through to the success path.
        patched = ARM64_NOP
    with path.open("r+b") as fh:
        fh.seek(branch_offset)
        fh.write(struct.pack("<I", patched))
    for index in range(branch_offset, branch_offset + 4):
        changed_offsets.add(index)
    return [
        "ignored setpolicy_np failure in MutexImpl (uses the default fair-share mutex policy)"
    ]


def verify_signature(path: Path) -> int:
    parsed = read_macho(path)
    if parsed is None:
        raise PatchError(f"{path}: not a supported 64-bit Mach-O")
    data, commands = parsed
    sig_cmd = next((c for c in commands if c[1] == LC_CODE_SIGNATURE), None)
    if sig_cmd is None:
        raise PatchError(f"{path}: missing LC_CODE_SIGNATURE")
    sig_offset, sig_size = struct.unpack_from("<II", data, sig_cmd[0] + 8)
    with path.open("rb") as fh:
        fh.seek(sig_offset)
        sig = fh.read(sig_size)
    checked_pages = 0
    for (
        blob_offset,
        blob_length,
        hash_offset,
        code_slots,
        code_limit,
        hash_size,
        page_size,
        hash_type,
    ) in code_directories(sig, path):
        if page_size == 0:
            raise PatchError(f"{path}: code page size is zero")
        with path.open("rb") as fh:
            with mmap.mmap(fh.fileno(), 0, access=mmap.ACCESS_READ) as mapped:
                for page in range(code_slots):
                    start = page * page_size
                    if start >= code_limit:
                        break
                    end = min(start + page_size, code_limit)
                    expected = sig[
                        blob_offset + hash_offset + page * hash_size :
                        blob_offset + hash_offset + (page + 1) * hash_size
                    ]
                    actual = digest_for(hash_type, mapped[start:end])
                    if actual != expected:
                        raise PatchError(
                            f"{path}: CodeDirectory hash mismatch on page {page}"
                        )
                    checked_pages += 1
    return checked_pages


def patch_macho(path: Path) -> list[str]:
    parsed = read_macho(path)
    if parsed is None:
        return []
    data, commands = parsed
    header = bytearray(data)
    changed_offsets: set[int] = set()
    actions: list[str] = []
    install_name = next(
        (name for _off, cmd, _size, name in commands if cmd == LC_ID_DYLIB), b""
    )
    is_swift_coremedia = Path(install_name.decode("utf-8", "replace")).name == SWIFTCOREMEDIA

    for offset, cmd, cmdsize, name in commands:
        if cmd in (LC_LOAD_DYLIB, LC_LOAD_WEAK_DYLIB, LC_LAZY_LOAD_DYLIB) and name == IOSURFACE_PUBLIC:
            name_offset = struct.unpack_from("<I", header, offset + 8)[0]
            needed = name_offset + len(IOSURFACE_PRIVATE) + 1
            if needed > cmdsize:
                raise PatchError(f"{path}: not enough space to extend IOSurface path")
            start = offset + name_offset
            replacement = (
                IOSURFACE_PRIVATE
                + b"\0"
                + b"\0" * (cmdsize - name_offset - len(IOSURFACE_PRIVATE) - 1)
            )
            header[start : offset + cmdsize] = replacement
            for index in range(start, offset + cmdsize):
                if header[index] != data[index]:
                    changed_offsets.add(index)
            actions.append(
                "rewrote IOSurface framework path to the iOS 10 PrivateFrameworks path"
            )
        if is_swift_coremedia and cmd == LC_LOAD_DYLIB and name == COREMEDIA_PUBLIC:
            struct.pack_into("<I", header, offset, LC_REEXPORT_DYLIB)
            for index in range(offset, offset + 4):
                if header[index] != data[index]:
                    changed_offsets.add(index)
            actions.append("changed CoreMedia dependency to LC_REEXPORT_DYLIB")

    if path.name == MOZGLUE:
        actions.extend(patch_mozglue_mutex(path, changed_offsets))
    if path.name == "XUL":
        actions.extend(patch_xul_maciosurface_guard(path, changed_offsets))
        actions.extend(patch_xul_nsextension_ios10(path, changed_offsets))
        actions.extend(patch_xul_vt_hardware_decode(path, changed_offsets))
        actions.extend(patch_xul_skia_variation_axes(path, changed_offsets))

    if not changed_offsets:
        return []

    sig_cmd = next((c for c in commands if c[1] == LC_CODE_SIGNATURE), None)
    if sig_cmd is None:
        raise PatchError(f"{path}: modified binary has no LC_CODE_SIGNATURE")
    sig_offset, sig_size = struct.unpack_from("<II", data, sig_cmd[0] + 8)
    with path.open("r+b") as fh:
        fh.seek(sig_offset)
        sig = bytearray(fh.read(sig_size))
        if len(sig) != sig_size:
            raise PatchError(f"{path}: truncated code signature")
        cds = code_directories(bytes(sig), path)
        if not cds:
            raise PatchError(f"{path}: no CodeDirectory found")
        fh.seek(0)
        fh.write(header)
        for (
            blob_offset,
            _blob_length,
            hash_offset,
            code_slots,
            code_limit,
            hash_size,
            page_size,
            hash_type,
        ) in cds:
            if page_size == 0:
                raise PatchError(f"{path}: code page size is zero")
            pages = {offset // page_size for offset in changed_offsets if offset < code_limit}
            for page in sorted(pages):
                if page >= code_slots:
                    raise PatchError(f"{path}: changed page {page} is outside CodeDirectory")
                start = page * page_size
                if start >= code_limit:
                    raise PatchError(f"{path}: changed page {page} is beyond code limit")
                fh.seek(start)
                chunk = fh.read(min(page_size, code_limit - start))
                slot = blob_offset + hash_offset + page * hash_size
                sig[slot : slot + hash_size] = digest_for(hash_type, chunk)
        fh.seek(sig_offset)
        fh.write(sig)
    verify_signature(path)
    return actions


def verify_app_bundle(app_dir: Path) -> None:
    required = {
        "XUL": app_dir / "Frameworks" / "XUL",
        "libswiftCoreMedia.dylib": app_dir / "Frameworks" / SWIFTCOREMEDIA,
        MOZGLUE: app_dir / "Frameworks" / MOZGLUE,
    }
    for label, path in required.items():
        if not path.is_file():
            raise PatchError(f"{app_dir}: missing {label}")

    for path in sorted(app_dir.rglob("*")):
        if not path.is_file() or path.is_symlink():
            continue
        parsed = read_macho(path)
        if parsed is None:
            continue
        data, commands = parsed
        for offset, cmd, cmdsize, name in commands:
            if cmd in (LC_LOAD_DYLIB, LC_LOAD_WEAK_DYLIB, LC_LAZY_LOAD_DYLIB):
                if name == IOSURFACE_PUBLIC:
                    raise PatchError(f"{path}: still has the public IOSurface path")
        if path.name == SWIFTCOREMEDIA:
            cmds = [(cmd, name) for _off, cmd, _size, name in commands]
            if (LC_REEXPORT_DYLIB, COREMEDIA_PUBLIC) not in cmds:
                raise PatchError(
                    f"{path}: CoreMedia is not a re-export of libswiftCoreMedia"
                )
        if path.name == MOZGLUE:
            _branch_offset, branch_insn, _branch_addr = find_mozglue_mutex_branch(path)
            if branch_insn != ARM64_NOP and (branch_insn & 0xFC000000) != 0x14000000:
                raise PatchError(
                    f"{path}: MutexImpl still aborts when setpolicy_np fails"
                )
    verify_xul_maciosurface_guard(required["XUL"])
    verify_xul_nsextension_ios10(required["XUL"])
    verify_xul_vt_hardware_decode(required["XUL"])
    verify_xul_skia_variation_axes(required["XUL"])


def patch_app_bundle(app_dir: Path) -> int:
    app_dir = app_dir.resolve()
    if not app_dir.is_dir() or app_dir.suffix != ".app":
        raise PatchError(f"{app_dir}: expected a .app bundle directory")
    changed_binaries = 0
    for path in sorted(app_dir.rglob("*")):
        if not path.is_file() or path.is_symlink():
            continue
        try:
            with path.open("rb") as fh:
                if fh.read(4) != MH_MAGIC_64:
                    continue
        except OSError:
            continue
        actions = patch_macho(path)
        if actions:
            changed_binaries += 1
            print(f"patched {path.relative_to(app_dir)}: {'; '.join(actions)}")
    verify_app_bundle(app_dir)
    return changed_binaries


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("app", type=Path, help="path to Reynard.app")
    args = parser.parse_args()
    try:
        changed = patch_app_bundle(args.app)
    except (OSError, PatchError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    if changed == 0:
        print(f"{args.app}: iOS 10 binary fixes already present; signatures verified")
    else:
        print(f"{args.app}: patched {changed} binary file(s); signatures verified")
    return 0


if __name__ == "__main__":
    sys.exit(main())
