"""Lectura de metadatos de laminado de OrcaSlicer (G-code y 3MF laminado).

Formatos tomados del código fuente de OrcaSlicer (src/libslic3r/GCode.cpp y
GCode/GCodeProcessor.cpp). Los valores son estimaciones del laminador; nunca se inventan:
si el archivo no trae un dato, queda en None. Un STL o un 3MF sin laminar no trae
tiempo ni consumo.
"""

from __future__ import annotations

import re
import zipfile
from dataclasses import asdict, dataclass, field
from pathlib import Path
from defusedxml import ElementTree as ET

MAX_SCAN_BYTES = 512 * 1024  # cabecera y bloque de configuración final


@dataclass
class FilamentUse:
    channel: int               # 1-based, orden del laminador
    grams: float | None
    millimeters: float | None = None
    material: str | None = None
    color_hex: str | None = None


@dataclass
class SliceMetadata:
    source_format: str                       # gcode | 3mf | stl
    sliced: bool
    estimated_time_s: int | None = None
    total_grams: float | None = None
    filaments: list[FilamentUse] = field(default_factory=list)
    printer_model: str | None = None
    origin: str = "estimado_laminador"
    warnings: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return asdict(self)


_DUR = re.compile(r"(?:(\d+)d)?\s*(?:(\d+)h)?\s*(?:(\d+)m)?\s*(?:(\d+)s)?")


def parse_duration(text: str) -> int | None:
    text = text.strip()
    m = _DUR.fullmatch(text)
    if not m or not any(m.groups()):
        return None
    d, h, mi, s = (int(x) if x else 0 for x in m.groups())
    return d * 86400 + h * 3600 + mi * 60 + s


def _floats(value: str) -> list[float | None]:
    out: list[float | None] = []
    for part in re.split(r"[,;]", value):
        part = part.strip()
        try:
            out.append(float(part))
        except ValueError:
            out.append(None)
    return out


def _strings(value: str) -> list[str]:
    return [p.strip() for p in value.split(";")]


def parse_gcode_text(head: str, tail: str = "") -> SliceMetadata:
    meta = SliceMetadata(source_format="gcode", sliced=False)
    kv: dict[str, str] = {}
    for line in (head + "\n" + tail).splitlines():
        if not line.startswith(";"):
            continue
        body = line[1:].strip()
        if body.startswith("model printing time:") and "total estimated time:" in body:
            kv.setdefault("__bbl_total_time", body.split("total estimated time:", 1)[1].strip())
            continue
        if " = " in body:
            k, v = body.split(" = ", 1)
            kv.setdefault(k.strip(), v.strip())

    t = kv.get("estimated printing time (normal mode)") or kv.get("__bbl_total_time")
    if t:
        meta.estimated_time_s = parse_duration(t)

    grams = _floats(kv["filament used [g]"]) if "filament used [g]" in kv else []
    mm = _floats(kv["filament used [mm]"]) if "filament used [mm]" in kv else []
    types = _strings(kv["filament_type"]) if "filament_type" in kv else []
    colors = _strings(kv["filament_colour"]) if "filament_colour" in kv else []
    n = max(len(grams), len(mm))
    for i in range(n):
        g = grams[i] if i < len(grams) else None
        meta.filaments.append(FilamentUse(
            channel=i + 1,
            grams=g,
            millimeters=mm[i] if i < len(mm) else None,
            material=types[i] if i < len(types) and types[i] else None,
            color_hex=colors[i].upper() if i < len(colors) and re.fullmatch(r"#[0-9A-Fa-f]{6}", colors[i]) else None,
        ))
    # Canales con 0 g no se usaron en este trabajo.
    used = [f for f in meta.filaments if f.grams]
    if "total filament used [g]" in kv:
        try:
            meta.total_grams = float(kv["total filament used [g]"])
        except ValueError:
            meta.total_grams = None
    elif used:
        meta.total_grams = round(sum(f.grams for f in used), 2)
    if used and meta.total_grams is not None and abs(sum(f.grams for f in used) - meta.total_grams) > 0.05:
        meta.warnings.append("La suma por canal no coincide con el total declarado")
    meta.filaments = used
    meta.printer_model = kv.get("printer_model") or None
    meta.sliced = meta.estimated_time_s is not None or meta.total_grams is not None
    if not meta.sliced:
        meta.warnings.append("El archivo no contiene tiempo ni consumo de laminado")
    return meta


def parse_gcode_file(path: Path) -> SliceMetadata:
    size = path.stat().st_size
    with path.open("rb") as fh:
        head = fh.read(MAX_SCAN_BYTES).decode("utf-8", "replace")
        tail = ""
        if size > MAX_SCAN_BYTES:
            fh.seek(max(size - MAX_SCAN_BYTES, MAX_SCAN_BYTES))
            tail = fh.read().decode("utf-8", "replace")
    return parse_gcode_text(head, tail)


def parse_3mf_file(path: Path) -> SliceMetadata:
    meta = SliceMetadata(source_format="3mf", sliced=False)
    with zipfile.ZipFile(path) as zf:
        names = set(zf.namelist())
        if "Metadata/slice_info.config" in names:
            info = zf.getinfo("Metadata/slice_info.config")
            if info.file_size > 2 * 1024 * 1024:
                raise ValueError("slice_info.config demasiado grande")
            root = ET.fromstring(zf.read(info))
            plates = root.findall("plate")
            total_time = 0
            total_g = 0.0
            by_id: dict[int, FilamentUse] = {}
            any_pred = False
            for plate in plates:
                md = {m.get("key"): m.get("value") for m in plate.findall("metadata")}
                if md.get("prediction"):
                    total_time += int(float(md["prediction"]))
                    any_pred = True
                if md.get("weight"):
                    total_g += float(md["weight"])
                for f in plate.findall("filament"):
                    fid = int(f.get("id", "0"))
                    g = float(f.get("used_g", "0") or 0)
                    m = float(f.get("used_m", "0") or 0) * 1000
                    cur = by_id.get(fid)
                    if cur:
                        cur.grams = (cur.grams or 0) + g
                        cur.millimeters = (cur.millimeters or 0) + m
                    else:
                        color = f.get("color")
                        by_id[fid] = FilamentUse(channel=fid, grams=g, millimeters=m, material=f.get("type"),
                                                 color_hex=color.upper()[:7] if color else None)
            if any_pred:
                meta.estimated_time_s = total_time
            meta.filaments = [v for _, v in sorted(by_id.items()) if v.grams]
            meta.total_grams = round(total_g, 2) if total_g else (
                round(sum(f.grams for f in meta.filaments), 2) if meta.filaments else None)
            meta.sliced = any_pred or bool(meta.filaments)
        gcode_names = sorted(n for n in names if n.startswith("Metadata/plate_") and n.endswith(".gcode"))
        if not meta.sliced and gcode_names:
            with zf.open(gcode_names[0]) as fh:
                head = fh.read(MAX_SCAN_BYTES).decode("utf-8", "replace")
            g = parse_gcode_text(head)
            g.source_format = "3mf"
            return g
    if not meta.sliced:
        meta.warnings.append("3MF sin resultados de laminado: exportar como 3MF laminado o G-code")
    return meta


def parse_file(path: Path) -> SliceMetadata:
    suffix = path.suffix.lower()
    if suffix in (".gcode", ".gco", ".g"):
        return parse_gcode_file(path)
    if suffix == ".3mf":
        return parse_3mf_file(path)
    if suffix in (".stl", ".obj", ".step", ".stp"):
        return SliceMetadata(source_format=suffix.lstrip("."), sliced=False,
                             warnings=["Un modelo sin laminar no contiene tiempo ni consumo"])
    raise ValueError(f"Formato no soportado: {suffix}")
