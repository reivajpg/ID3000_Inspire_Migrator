"""Cruce inteligente ID3000 <-> CLSS, reglas editables, sincronización de zonas, limpieza de etiquetas y CSV."""

from __future__ import annotations

import csv
import re
from typing import Any, Dict, List, Optional, Tuple

from .clss_engine import CLSSPackage
from .models import (
    ALL_TARGET_TYPES,
    OPAL_SENSOR_TYPES,
    CrossDeviceRow,
    CrossZoneRow,
    ID3000Project,
)
from .settings import load_mapping_config


def _compile_keywords_regex(keywords: List[str]) -> Optional[re.Pattern]:
    cleaned = [re.escape(k.strip()) for k in keywords if k and k.strip()]
    if not cleaned:
        return None
    return re.compile("(" + "|".join(cleaned) + ")", re.IGNORECASE)


def build_cross_rows(
    id3k: Optional[ID3000Project],
    clss: Optional[CLSSPackage],
    auto_propose: bool = False,
    mapping_cfg: Optional[Dict[str, Any]] = None,
) -> List[CrossDeviceRow]:
    """Construye la lista unificada de dispositivos cruzando ID3000 y CLSS por (lazo, S/M, dirección)."""
    cfg = mapping_cfg or load_mapping_config()
    id3k_map = id3k.device_map() if id3k else {}
    clss_devs = clss.get_devices() if clss else []
    clss_map = {d.key: d for d in clss_devs}

    all_keys = sorted(
        set(id3k_map.keys()) | set(clss_map.keys()),
        key=lambda k: (k[0], 0 if k[1] == "S" else 1, k[2]),
    )

    rows: List[CrossDeviceRow] = []
    for key in all_keys:
        lp, kind, addr = key
        d_id = id3k_map.get(key)
        d_cl = clss_map.get(key)

        id3k_zone_txt = ""
        if d_id and id3k:
            zobj = id3k.zones.get(d_id.internal_zone)
            if zobj and zobj.description:
                id3k_zone_txt = f"Z{d_id.internal_zone}: {zobj.description}"
            elif d_id.internal_zone:
                id3k_zone_txt = f"Z{d_id.internal_zone}"

        cur_clss_type = d_cl.type_code if d_cl else ""
        cur_clss_label = d_cl.label if d_cl else ""
        target_type = cur_clss_type
        note = ""

        if auto_propose and d_cl is not None:
            target_type, note = propose_opal_type(
                is_module=(kind == "M"),
                id3k_default_code=d_id.default_dev_type if d_id else None,
                id3k_phys_type=d_id.physical_dev_type if d_id else "",
                id3k_label=d_id.description if d_id else "",
                cur_clss_type=cur_clss_type,
                cur_clss_label=cur_clss_label,
                mapping_cfg=cfg,
            )

        rows.append(
            CrossDeviceRow(
                key=key,
                loop=lp,
                kind=kind,
                address=addr,
                address_code=f"01.{lp:02d}.{kind}{addr:03d}",
                id3k_type=d_id.physical_dev_type if d_id else "",
                id3k_default_code=d_id.default_dev_type if d_id else None,
                id3k_label=d_id.description if d_id else "",
                id3k_zone=id3k_zone_txt,
                clss_type=cur_clss_type,
                clss_label=cur_clss_label,
                clss_zone=d_cl.primary_zone_text if d_cl else "",
                clss_points_count=len(d_cl.points) if d_cl else 0,
                target_type=target_type,
                target_label=cur_clss_label,
                note=note,
            )
        )

    return rows


def propose_opal_type(
    is_module: bool,
    id3k_default_code: Optional[int],
    id3k_phys_type: str,
    id3k_label: str,
    cur_clss_type: str,
    cur_clss_label: str,
    mapping_cfg: Optional[Dict[str, Any]] = None,
) -> Tuple[str, str]:
    """Propone automáticamente el tipo OPAL objetivo usando las reglas editables de mapping_cfg."""
    cfg = mapping_cfg or load_mapping_config()
    clip_map: Dict[str, str] = cfg.get("clip_to_opal_sensors") or {}
    if cur_clss_type in clip_map:
        return clip_map[cur_clss_type], "CLIP→OPAL"

    if id3k_default_code is None:
        return cur_clss_type, ""

    id3k_map: Dict[str, str] = cfg.get("id3000_default_type_to_opal") or {}
    map_key = f"{'M' if is_module else 'S'}:{id3k_default_code}"
    suggested = id3k_map.get(map_key, "")
    if not suggested:
        return cur_clss_type, ""

    non_snd_re = _compile_keywords_regex(cfg.get("non_sounder_keywords") or [])
    review_markers: List[str] = cfg.get("review_label_markers") or ["???"]

    # Caso especial SIRENA (DefaultDevType=9) con etiqueta de indicador/relé/control
    if is_module and id3k_default_code == 9 and non_snd_re is not None:
        combined_lbl = f"{id3k_label} {cur_clss_label}"
        if non_snd_re.search(combined_lbl):
            return cur_clss_type, "Revisar: SIRENA en ID3000 pero parece indicador/control (mantenido)"

    # Caso especial etiquetas marcadas para revisión (p. ej. "???")
    upper_lbl = cur_clss_label.upper()
    for mk in review_markers:
        if mk and mk.upper() in upper_lbl:
            return cur_clss_type, f"Revisar: etiqueta marcada con '{mk}' en CLSS"

    if suggested != cur_clss_type:
        return suggested, f"Sugerido desde ID3000 ({id3k_phys_type})"

    return cur_clss_type, ""


def apply_auto_proposals(
    rows: List[CrossDeviceRow],
    mapping_cfg: Optional[Dict[str, Any]] = None,
) -> int:
    """Aplica las propuestas automáticas OPAL sobre una lista existente de filas."""
    cfg = mapping_cfg or load_mapping_config()
    changed = 0
    for r in rows:
        if not r.clss_type:
            continue
        new_t, note = propose_opal_type(
            is_module=(r.kind == "M"),
            id3k_default_code=r.id3k_default_code,
            id3k_phys_type=r.id3k_type,
            id3k_label=r.id3k_label,
            cur_clss_type=r.clss_type,
            cur_clss_label=r.clss_label,
            mapping_cfg=cfg,
        )
        if new_t != r.target_type or note != r.note:
            if new_t != r.target_type:
                changed += 1
            r.target_type = new_t
            r.note = note
    return changed


# ----------------------------------------------------------------------
# Zonas editables y sincronización desde ID3000
# ----------------------------------------------------------------------

def build_zone_rows(
    id3k: Optional[ID3000Project],
    clss: Optional[CLSSPackage],
) -> List[CrossZoneRow]:
    if not clss:
        return []
    id3k_zones = id3k.zones if id3k else {}
    rows: List[CrossZoneRow] = []
    for z in clss.get_zones():
        id3k_lbl = ""
        try:
            znum = int(z.zone_id)
            if znum in id3k_zones:
                id3k_lbl = id3k_zones[znum].description
        except ValueError:
            pass
        rows.append(
            CrossZoneRow(
                zone_uid=z.zone_uid,
                zone_kind=z.zone_kind,
                zone_id=z.zone_id,
                clss_label=z.label,
                target_label=z.label,
                id3k_label=id3k_lbl,
                point_count=len(z.point_uids),
            )
        )
    return rows


def sync_zone_labels_from_id3k(zone_rows: List[CrossZoneRow], only_empty: bool = False) -> int:
    """Propone actualizar los nombres de zonas CLSS con los textos de tblZoneReference de ID3000."""
    changed = 0
    for zr in zone_rows:
        if not zr.id3k_label:
            continue
        if only_empty and zr.target_label.strip():
            continue
        if zr.target_label != zr.id3k_label:
            zr.target_label = zr.id3k_label
            changed += 1
    return changed


# ----------------------------------------------------------------------
# Limpieza / saneamiento masivo de etiquetas
# ----------------------------------------------------------------------

_MULTI_SPACE_RE = re.compile(r"\s{2,}")
_QMARKS_RE = re.compile(r"\?{2,}\s*")


def sanitize_label_text(
    text: str,
    trim_spaces: bool = True,
    uppercase: bool = False,
    remove_question_marks: bool = False,
    max_length: int = 0,
) -> str:
    out = text
    if remove_question_marks:
        out = _QMARKS_RE.sub("", out)
    if trim_spaces:
        out = _MULTI_SPACE_RE.sub(" ", out.strip())
    if uppercase:
        out = out.upper()
    if max_length > 0 and len(out) > max_length:
        out = out[:max_length].rstrip()
    return out


def clean_device_labels(
    rows: List[CrossDeviceRow],
    trim_spaces: bool = True,
    uppercase: bool = False,
    remove_question_marks: bool = False,
    max_length: int = 0,
    fill_empty_from_id3k: bool = False,
) -> int:
    """Limpia masivamente las etiquetas destino de los dispositivos y devuelve cuántas cambiaron."""
    changed = 0
    for r in rows:
        if not r.clss_type:
            continue
        base = r.target_label
        if fill_empty_from_id3k and not base.strip() and r.id3k_label.strip():
            base = r.id3k_label
        cleaned = sanitize_label_text(
            base,
            trim_spaces=trim_spaces,
            uppercase=uppercase,
            remove_question_marks=remove_question_marks,
            max_length=max_length,
        )
        if cleaned != r.target_label:
            r.target_label = cleaned
            changed += 1
    return changed


# ----------------------------------------------------------------------
# Exportación / Importación CSV (Excel)
# ----------------------------------------------------------------------

def export_rows_csv(rows: List[CrossDeviceRow], csv_path: str) -> None:
    headers = [
        "Direccion",
        "Lazo",
        "Categoria",
        "Numero",
        "ID3000_Tipo",
        "ID3000_Etiqueta",
        "ID3000_Zona",
        "CLSS_Tipo_Actual",
        "CLSS_Etiqueta_Actual",
        "CLSS_Zona",
        "Destino_Tipo_OPAL",
        "Destino_Etiqueta",
        "Estado",
        "Observaciones",
    ]
    with open(csv_path, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(headers)
        for r in rows:
            w.writerow([
                r.address_code,
                r.loop,
                "Módulo" if r.kind == "M" else "Detector",
                r.address,
                r.id3k_type,
                r.id3k_label,
                r.id3k_zone,
                r.clss_type,
                r.clss_label,
                r.clss_zone,
                r.target_type,
                r.target_label,
                r.status,
                r.note,
            ])


def import_rows_csv(rows: List[CrossDeviceRow], csv_path: str) -> Tuple[int, List[str]]:
    by_code: Dict[str, CrossDeviceRow] = {r.address_code: r for r in rows}
    updated = 0
    warnings: List[str] = []

    with open(csv_path, "r", encoding="utf-8-sig", newline="") as f:
        sample = f.read(2048)
        f.seek(0)
        delim = ";" if sample.count(";") >= sample.count(",") else ","
        reader = csv.DictReader(f, delimiter=delim)
        for line_no, rec in enumerate(reader, start=2):
            code = (rec.get("Direccion") or "").strip()
            if not code or code not in by_code:
                continue
            row = by_code[code]
            new_type = (rec.get("Destino_Tipo_OPAL") or "").strip()
            new_label = rec.get("Destino_Etiqueta")
            row_changed = False

            if new_type and new_type != row.target_type:
                if new_type not in ALL_TARGET_TYPES:
                    warnings.append(f"Línea {line_no} ({code}): tipo '{new_type}' no reconocido, ignorado.")
                elif row.kind == "S" and new_type not in OPAL_SENSOR_TYPES:
                    warnings.append(f"Línea {line_no} ({code}): '{new_type}' no es un tipo de detector válido.")
                elif row.kind == "M" and new_type in OPAL_SENSOR_TYPES:
                    warnings.append(f"Línea {line_no} ({code}): '{new_type}' no es un tipo de módulo válido.")
                else:
                    row.target_type = new_type
                    row_changed = True

            if new_label is not None and new_label != row.target_label:
                row.target_label = new_label
                row_changed = True

            if row_changed:
                updated += 1

    return updated, warnings
