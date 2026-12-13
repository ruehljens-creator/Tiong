"""WAV lesen und schreiben in reinem Python/numpy (PCM 16/24/32 Bit und 32-Bit-Float).

Bewusst ohne libsndfile (LGPL), damit keine LGPL-Bibliothek ausgeliefert wird.
"""
from __future__ import annotations
import struct
from pathlib import Path
import numpy as np

_PCM, _FLOAT, _EXT = 1, 3, 0xFFFE


def read(path: str | Path) -> tuple[np.ndarray, int, str]:
    """Liest eine WAV-Datei. Rückgabe: (float32-Array [frames, channels], Abtastrate, Subtyp)."""
    data = Path(path).read_bytes()
    if data[:4] not in (b"RIFF", b"RF64") or data[8:12] != b"WAVE":
        raise ValueError(f"Keine WAV-Datei: {path}")
    pos, fmt, raw, ds64_size = 12, None, None, None
    while pos + 8 <= len(data):
        cid, size = data[pos:pos + 4], struct.unpack("<I", data[pos + 4:pos + 8])[0]
        body = pos + 8
        if cid == b"ds64":
            ds64_size = struct.unpack("<Q", data[body + 8:body + 16])[0]
        elif cid == b"fmt ":
            tag, ch, sr, _, _, bits = struct.unpack("<HHIIHH", data[body:body + 16])
            if tag == _EXT:
                tag = struct.unpack("<H", data[body + 24:body + 26])[0]
            fmt = (tag, ch, sr, bits)
        elif cid == b"data":
            if size == 0xFFFFFFFF and ds64_size is not None:
                size = ds64_size
            raw = data[body:body + size]
            break
        pos = body + size + (size & 1)
    if fmt is None or raw is None:
        raise ValueError(f"WAV unvollständig: {path}")
    tag, ch, sr, bits = fmt
    if ch < 1 or bits % 8:
        raise ValueError(f"WAV-Kopf ungültig: {path}")
    raw = raw[:len(raw) // (ch * bits // 8) * (ch * bits // 8)]            # abgeschnittene Dateien: nur ganze Frames
    if tag == _FLOAT and bits == 32:
        x, sub = np.frombuffer(raw, "<f4").astype(np.float32), "FLOAT"
    elif tag == _PCM and bits == 16:
        x, sub = np.frombuffer(raw, "<i2").astype(np.float32) / 32768.0, "PCM_16"
    elif tag == _PCM and bits == 24:
        v = np.zeros((len(raw) // 3, 4), np.uint8)                          # 3 Bytes in die oberen 3 eines int32 legen:
        v[:, 1:] = np.frombuffer(raw, np.uint8).reshape(-1, 3)              # Vorzeichen stimmt dann von selbst
        x, sub = v.view("<i4").reshape(-1).astype(np.float32) / 2147483648.0, "PCM_24"
    elif tag == _PCM and bits == 32:
        x, sub = (np.frombuffer(raw, "<i4").astype(np.float64) / 2147483648.0).astype(np.float32), "PCM_32"
    else:
        raise ValueError(f"WAV-Format nicht unterstützt (Tag {tag}, {bits} Bit): {path}")
    frames = len(x) // ch
    return x[:frames * ch].reshape(frames, ch), sr, sub


def _to_int(a: np.ndarray, bits: int) -> np.ndarray:
    full = float(2 ** (bits - 1))
    return np.clip(np.rint(np.asarray(a, dtype=np.float64) * full), -full, full - 1).astype(np.int32)


def quantize(audio: np.ndarray, subtype: str) -> np.ndarray:
    """Was nach write() und read() aus dem Signal wird – für den Vergleich mit einer zurückgelesenen Datei."""
    if subtype == "FLOAT":
        return np.asarray(audio, dtype=np.float32)
    bits = {"PCM_16": 16, "PCM_24": 24, "PCM_32": 32}[subtype]
    return (_to_int(audio, bits) / float(2 ** (bits - 1))).astype(np.float32)


def encode(audio: np.ndarray, sr: int, subtype: str = "PCM_24") -> bytes:
    """float-Audio [frames] oder [frames, channels] als WAV-Bytes. Werte außerhalb ±1 werden begrenzt."""
    a = np.asarray(audio)
    if a.ndim == 1:
        a = a[:, None]
    ch = a.shape[1]
    if subtype == "FLOAT":
        tag, bits, raw = _FLOAT, 32, a.astype("<f4").tobytes()
    else:
        bits = {"PCM_16": 16, "PCM_24": 24, "PCM_32": 32}[subtype]
        v = _to_int(a, bits).reshape(-1)
        if bits == 16:
            raw = v.astype("<i2").tobytes()
        elif bits == 32:
            raw = v.astype("<i4").tobytes()
        else:
            raw = np.ascontiguousarray(v.astype("<i4").view(np.uint8).reshape(-1, 4)[:, :3]).tobytes()
        tag = _PCM
    block = ch * bits // 8
    fmt = struct.pack("<HHIIHH", tag, ch, sr, sr * block, block, bits)
    pad = b"\x00" if len(raw) & 1 else b""
    return (b"RIFF" + struct.pack("<I", 4 + 8 + len(fmt) + 8 + len(raw) + len(pad)) + b"WAVE"
            + b"fmt " + struct.pack("<I", len(fmt)) + fmt + b"data" + struct.pack("<I", len(raw)) + raw + pad)


def write(path: str | Path, audio: np.ndarray, sr: int, subtype: str = "PCM_24") -> None:
    """Schreibt float-Audio als WAV-Datei."""
    Path(path).write_bytes(encode(audio, sr, subtype))
