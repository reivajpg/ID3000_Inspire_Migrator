"""Lector directo de bases de datos Access (.mdb) y matrices de control (.XLS) de centrales Notifier ID3000 / ID2000.

Soporta múltiples centrales en red (PanelID > 1) y usa PowerShell + System.Data.OleDb
(Microsoft.ACE.OLEDB.16.0 / 12.0 con respaldo 32-bit Microsoft.Jet.OLEDB.4.0) sin dependencias pip.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import tempfile
from typing import Any, Dict, List, Optional, Tuple

from .models import ID3000CBERule, ID3000Device, ID3000PanelInfo, ID3000Project, ID3000Zone
from .settings import setup_logging

LOGGER = setup_logging()

_PS_EXPORT_SCRIPT = r"""
param(
    [Parameter(Mandatory=$true)][string]$MdbPath,
    [Parameter(Mandatory=$true)][string]$OutJson
)
$ErrorActionPreference = "Stop"

$providers = @(
    "Microsoft.ACE.OLEDB.16.0",
    "Microsoft.ACE.OLEDB.12.0",
    "Microsoft.Jet.OLEDB.4.0"
)

$conn = $null
$usedProv = ""
$lastErr = ""
foreach ($p in $providers) {
    try {
        $c = New-Object System.Data.OleDb.OleDbConnection("Provider=$p;Data Source=$MdbPath;Mode=Read;")
        $c.Open()
        $conn = $c
        $usedProv = $p
        break
    } catch {
        $lastErr = "$p -> $($_.Exception.Message)"
    }
}
if (-not $conn) {
    throw "No se pudo abrir la base de datos .mdb con ningun proveedor OLEDB. Ultimo error: $lastErr"
}

function Read-Table($connection, $tableName) {
    $rows = New-Object System.Collections.ArrayList
    try {
        $cmd = $connection.CreateCommand()
        $cmd.CommandText = "SELECT * FROM [$tableName]"
        $da = New-Object System.Data.OleDb.OleDbDataAdapter($cmd)
        $dt = New-Object System.Data.DataTable
        [void]$da.Fill($dt)
        foreach ($r in $dt.Rows) {
            $obj = @{}
            foreach ($col in $dt.Columns) {
                $val = $r[$col.ColumnName]
                if ($val -is [DBNull]) {
                    $obj[$col.ColumnName] = $null
                } elseif ($val -is [Guid]) {
                    $obj[$col.ColumnName] = $val.ToString()
                } elseif ($val -is [DateTime]) {
                    $obj[$col.ColumnName] = $val.ToString("o")
                } elseif ($val -is [byte[]]) {
                    $obj[$col.ColumnName] = [Convert]::ToBase64String($val)
                } else {
                    $obj[$col.ColumnName] = $val
                }
            }
            [void]$rows.Add($obj)
        }
    } catch {
        # Tabla opcional ausente en algunas versiones de ID2000/ID3000
    }
    return ,$rows
}

try {
    $payload = @{
        provider = $usedProv
        tblPanelHeader    = (Read-Table $conn "tblPanelHeader")
        tblPanels         = (Read-Table $conn "tblPanels")
        tblLoopSettings   = (Read-Table $conn "tblLoopSettings")
        tblDevices        = (Read-Table $conn "tblDevices")
        tblDeviceTypes    = (Read-Table $conn "tblDeviceTypes")
        tblIODevTypes     = (Read-Table $conn "tblIODevTypes")
        tblZoneReference  = (Read-Table $conn "tblZoneReference")
        tblInputEvents    = (Read-Table $conn "tblInputEvents")
        tblOutputEvents   = (Read-Table $conn "tblOutputEvents")
        tblInputCBERules  = (Read-Table $conn "tblInputCBERules")
        tblOutputCBERules = (Read-Table $conn "tblOutputCBERules")
    }
} finally {
    $conn.Close()
}

$json = $payload | ConvertTo-Json -Depth 6 -Compress
[System.IO.File]::WriteAllText($OutJson, $json, (New-Object System.Text.UTF8Encoding($false)))
"""


def _run_ps_export(mdb_path: str) -> Dict[str, Any]:
    """Ejecuta la extracción OLEDB de tablas ID3000 a JSON temporal."""
    mdb_abs = os.path.abspath(mdb_path)
    if not os.path.isfile(mdb_abs):
        raise FileNotFoundError(f"No se encuentra el archivo .mdb: {mdb_abs}")

    with tempfile.TemporaryDirectory(prefix="id3000_mdb_") as tmp:
        ps_file = os.path.join(tmp, "dump_mdb.ps1")
        json_file = os.path.join(tmp, "dump_mdb.json")
        with open(ps_file, "w", encoding="utf-8-sig") as f:
            f.write(_PS_EXPORT_SCRIPT)

        candidates = ["powershell.exe"]
        wow64_ps = os.path.join(
            os.environ.get("WINDIR", r"C:\Windows"),
            "SysWOW64",
            "WindowsPowerShell",
            "v1.0",
            "powershell.exe",
        )
        if os.path.isfile(wow64_ps):
            candidates.append(wow64_ps)

        errors: List[str] = []
        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        for ps_exe in candidates:
            proc = subprocess.run(
                [ps_exe, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", ps_file, "-MdbPath", mdb_abs, "-OutJson", json_file],
                capture_output=True,
                creationflags=creationflags,
            )
            if proc.returncode == 0 and os.path.isfile(json_file):
                with open(json_file, "r", encoding="utf-8") as jf:
                    data = json.load(jf)
                    LOGGER.info("Leído .mdb '%s' con proveedor %s", os.path.basename(mdb_abs), data.get("provider"))
                    return data
            raw_err = proc.stderr or proc.stdout or b""
            err = raw_err.decode("cp850", errors="replace").strip() or f"exit={proc.returncode}"
            errors.append(f"{ps_exe}: {err}")

        LOGGER.error("Fallo leyendo .mdb '%s': %s", mdb_abs, " | ".join(errors))
        raise RuntimeError(
            "No se pudo leer la base de datos ID3000 (.mdb).\n\n"
            "Solución recomendada en Windows:\n"
            "  1. Instala 'Microsoft Access Database Engine 2016 Redistributable (64-bit)'\n"
            "     o ejecuta en un equipo con Microsoft Access / Jet 4.0.\n"
            "  2. Alternativamente, puedes cargar el archivo de Matriz de Control (.XLS) exportado por ID3000.\n\n"
            "Detalle técnico:\n" + "\n".join(errors)
        )


def _decode_loop_and_addr(loop_num: Optional[int], raw_device_id: int) -> Tuple[int, int]:
    """Decodifica (lazo, dirección) tanto para formato ID2000/CLIP como ID3000 OPAL."""
    if loop_num is not None and int(loop_num) > 0:
        loop = int(loop_num)
        addr = int(raw_device_id)
        if addr > 159:
            addr = addr % 100
        return loop, addr
    raw = int(raw_device_id)
    loop = (raw // 100) + 1
    addr = raw % 100
    if addr == 0:
        loop = max(1, raw // 100)
        addr = 100
    return loop, addr


def _as_list(val: Any) -> List[Dict[str, Any]]:
    if val is None:
        return []
    if isinstance(val, list):
        return val
    if isinstance(val, dict):
        return [val]
    return []


def _fmt_io_device(is_module: bool, loop_num: Optional[int], dev_id: int) -> str:
    lp, addr = _decode_loop_and_addr(loop_num, dev_id)
    kind = "Módulo" if is_module else "Sensor"
    return f"{kind} L{lp}/{addr:03d}"


def _decode_cbe_rules(
    in_rows: List[Dict[str, Any]],
    out_rows: List[Dict[str, Any]],
    in_events: Dict[int, str],
    out_events: Dict[int, str],
    io_in_types: Dict[int, str],
    io_out_types: Dict[int, str],
) -> List[ID3000CBERule]:
    in_type_es = {
        "ANY": "Cualq. equipo entrada",
        "HEAT": "Térmicos",
        "ION": "Iónicos",
        "OPT": "Ópticos",
        "ANY_SENSORS": "Cualq. detector",
        "MCPS": "Pulsadores",
        "VIEW": "VIEW",
        "MULTI": "Multisensores",
    }
    out_type_es = {
        "ALL": "Todas las salidas",
        "CTRLS": "Salidas de control",
        "ALL IN CELL": "Todas en celda",
        "BELLS": "Sirenas",
    }
    event_cat_es = {
        0: "ALARMA",
        1: "PREALARMA",
        2: "AVERÍA",
        3: "ANULACIÓN",
        4: "ENTRADA AUX",
    }

    out_by_rule = {int(r["RuleID"]): r for r in out_rows if r.get("RuleID") is not None}
    rules: List[ID3000CBERule] = []

    for ir in sorted(in_rows, key=lambda x: int(x.get("RuleID") or 0)):
        rid = int(ir.get("RuleID") or 0)
        orr = out_by_rule.get(rid, {})

        in_sf = int(ir.get("SpecialFunctionID") or 0)
        in_dev = int(ir.get("DeviceID") or 0)
        in_cat = bool(ir.get("DeviceCategory"))
        in_sub = int(ir.get("DeviceSubType") or 0)
        in_z = int(ir.get("ZoneID") or 0)
        in_rng = int(ir.get("RangeOfZones") or 0)
        in_ev = int(ir.get("ControlEventID") or 0)
        ev_prefix = event_cat_es.get(in_ev, f"EVENTO({in_ev})")

        if in_sf > 0:
            in_desc = in_events.get(in_sf, f"Función especial {in_sf}")
        elif in_dev > 0:
            in_desc = f"{ev_prefix} {_fmt_io_device(in_cat, ir.get('LoopNumber'), in_dev)}"
        else:
            sub_raw = io_in_types.get(in_sub, str(in_sub))
            sub_txt = in_type_es.get(sub_raw, sub_raw)
            if in_z > 0:
                z1 = in_z + 1
                z_txt = f"Zonas {z1}-{z1 + in_rng}" if in_rng > 0 else f"Zona {z1}"
            else:
                z_txt = "Cualquier zona"
            in_desc = f"{ev_prefix} {z_txt} ({sub_txt})"

        coinc = int(ir.get("Coincidence") or 0)
        if coinc > 0:
            in_desc += f" [Coincidencia={coinc}]"

        out_sf = int(orr.get("SpecialFunctionID") or 0)
        out_dev = int(orr.get("DeviceID") or 0)
        out_cat = bool(orr.get("DeviceCategory"))
        out_sub = int(orr.get("DeviceSubType") or 0)
        out_z = int(orr.get("ZoneID") or 0)
        out_rng = int(orr.get("RangeOfZone") or 0)
        is_spec_z = bool(orr.get("IsSpecificZone"))
        pulse = bool(orr.get("DevicePulse"))
        delay_type = int(orr.get("DelayType") or 0)
        delay_period = int(orr.get("DelayPeriod") or 0)

        if out_sf > 0:
            out_desc = out_events.get(out_sf, f"Salida especial {out_sf}")
        elif out_dev > 0:
            out_desc = f"Activar {_fmt_io_device(out_cat, orr.get('LoopNumber'), out_dev)}"
        else:
            sub_raw = io_out_types.get(out_sub, str(out_sub))
            sub_txt = out_type_es.get(sub_raw, sub_raw)
            if out_z > 0 or is_spec_z:
                z1 = out_z + 1
                z_txt = f"Zonas {z1}-{z1 + out_rng}" if out_rng > 0 else f"Zona {z1}"
            else:
                z_txt = "Todas las zonas"
            out_desc = f"Activar {sub_txt} en {z_txt}"

        delay_txt = f"{delay_period} s" if (delay_type > 0 and delay_period > 0) else "—"
        pulse_txt = "Pulso" if pulse else "Fijo"

        rules.append(
            ID3000CBERule(
                rule_id=rid,
                input_summary=in_desc,
                delay_text=delay_txt,
                output_summary=out_desc,
                pulse_mode=pulse_txt,
                raw_input=ir,
                raw_output=orr,
            )
        )

    return rules


def read_id3000_mdb(mdb_path: str, panel_id: Optional[int] = None) -> ID3000Project:
    """Lee un archivo .mdb de ID3000 (con soporte multi-panel) y devuelve ID3000Project."""
    data = _run_ps_export(mdb_path)

    headers = _as_list(data.get("tblPanelHeader"))
    loop_rows = _as_list(data.get("tblLoopSettings"))
    all_devs_raw = _as_list(data.get("tblDevices"))
    all_zones_raw = _as_list(data.get("tblZoneReference"))
    all_in_cbe = _as_list(data.get("tblInputCBERules"))
    all_out_cbe = _as_list(data.get("tblOutputCBERules"))

    # Descubrir todos los PanelID presentes en la base de datos
    dev_counts_by_panel: Dict[int, int] = {}
    for dr in all_devs_raw:
        pid = int(dr.get("PanelID") or 1)
        dev_counts_by_panel[pid] = dev_counts_by_panel.get(pid, 0) + 1

    loops_by_panel: Dict[int, Dict[str, Any]] = {
        int(r.get("PanelID") or 1): r for r in loop_rows
    }
    headers_by_panel: Dict[int, Dict[str, Any]] = {
        int(r.get("PanelID") or 1): r for r in headers
    }

    panel_ids = sorted(set(headers_by_panel.keys()) | set(dev_counts_by_panel.keys()) | {1})
    available_panels: List[ID3000PanelInfo] = []
    for pid in panel_ids:
        h = headers_by_panel.get(pid, {})
        ls = loops_by_panel.get(pid, {})
        available_panels.append(
            ID3000PanelInfo(
                panel_id=pid,
                panel_name=str(h.get("Description") or h.get("Title") or f"Central {pid}").strip(),
                signature=str(h.get("Signature") or "").strip(),
                num_loops=int(ls.get("NumberOfLoops") or 2),
                device_count=dev_counts_by_panel.get(pid, 0),
            )
        )

    selected_pid = panel_id if (panel_id is not None and panel_id in panel_ids) else panel_ids[0]
    hdr = headers_by_panel.get(selected_pid, headers[0] if headers else {})
    ls = loops_by_panel.get(selected_pid, loop_rows[0] if loop_rows else {})

    panel_name = str(hdr.get("Description") or hdr.get("Title") or f"ID3000 #{selected_pid}").strip()
    signature = str(hdr.get("Signature") or "").strip()
    num_loops = int(ls.get("NumberOfLoops") or 2)
    opal_switch = bool(ls.get("OpalSwitch"))

    # Zonas del panel seleccionado
    zones: Dict[int, ID3000Zone] = {}
    for zr in all_zones_raw:
        if int(zr.get("PanelID") or selected_pid) != selected_pid:
            continue
        lz = zr.get("LocalZoneID")
        if lz is None:
            continue
        lz_int = int(lz)
        zones[lz_int] = ID3000Zone(
            local_zone_id=lz_int,
            network_zone_id=int(zr.get("NetworkZoneID") or 1),
            description=str(zr.get("Description") or "").strip(),
            module_category=int(zr.get("ModuleCategory") or 0),
        )

    # Dispositivos del panel seleccionado
    devices: List[ID3000Device] = []
    for dr in all_devs_raw:
        if int(dr.get("PanelID") or selected_pid) != selected_pid:
            continue
        raw_id = dr.get("DeviceID")
        if raw_id is None:
            continue
        lp, addr = _decode_loop_and_addr(dr.get("LoopNumber"), int(raw_id))
        devices.append(
            ID3000Device(
                db_id=int(dr.get("ID") or 0),
                panel_id=selected_pid,
                loop=lp,
                address=addr,
                raw_device_id=int(raw_id),
                is_module=bool(dr.get("DeviceCategory")),
                default_dev_type=int(dr.get("DefaultDevType") or 0),
                physical_dev_type=str(dr.get("PhysicalDevType") or "").strip(),
                description=str(dr.get("Description") or "").strip(),
                internal_zone=int(dr.get("InternalZoneNum") or 0),
                zone_ref_num=int(dr.get("ZoneRefNum") or 0),
                network_zone=int(dr.get("NetworkZoneNum") or 0),
                isolated=bool(dr.get("Isolated")),
                device_item_code=str(dr.get("DeviceItemCode") or "").strip(),
            )
        )
    devices.sort(key=lambda d: (d.loop, 1 if d.is_module else 0, d.address))

    in_events = {
        int(r["StoredValue"]): str(r.get("EventDescription") or r.get("CategoryName") or "").strip()
        for r in _as_list(data.get("tblInputEvents"))
        if r.get("StoredValue") is not None
    }
    out_events = {
        int(r["StoredValue"]): str(r.get("EventDescription") or "").strip()
        for r in _as_list(data.get("tblOutputEvents"))
        if r.get("StoredValue") is not None
    }
    io_in_types = {
        int(r["StoredValue"]): str(r.get("DeviceType") or "").strip()
        for r in _as_list(data.get("tblIODevTypes"))
        if r.get("StoredValue") is not None and bool(r.get("IsInput"))
    }
    io_out_types = {
        int(r["StoredValue"]): str(r.get("DeviceType") or "").strip()
        for r in _as_list(data.get("tblIODevTypes"))
        if r.get("StoredValue") is not None and not bool(r.get("IsInput"))
    }

    panel_in_cbe = [r for r in all_in_cbe if int(r.get("PanelID") or selected_pid) == selected_pid]
    panel_out_cbe = [r for r in all_out_cbe if int(r.get("PanelID") or selected_pid) == selected_pid]

    cbe_rules = _decode_cbe_rules(
        panel_in_cbe,
        panel_out_cbe,
        in_events,
        out_events,
        io_in_types,
        io_out_types,
    )

    return ID3000Project(
        source_path=os.path.abspath(mdb_path),
        panel_name=panel_name,
        signature=signature,
        num_loops=num_loops,
        opal_switch=opal_switch,
        panel_id=selected_pid,
        available_panels=available_panels,
        devices=devices,
        zones=zones,
        cbe_rules=cbe_rules,
    )


_XLS_RULE_RE = re.compile(r"^\s*(\d+)\.\s*(.*)$")


def read_id3000_matrix_xls(xls_path: str) -> ID3000Project:
    """Lector alternativo para el archivo .XLS (TSV cp1252) de Matriz de Control exportado por ID3000."""
    xls_abs = os.path.abspath(xls_path)
    if not os.path.isfile(xls_abs):
        raise FileNotFoundError(f"No se encuentra el archivo .XLS: {xls_abs}")

    with open(xls_abs, "r", encoding="cp1252", errors="replace") as f:
        lines = [ln.rstrip("\r\n") for ln in f]

    panel_name = os.path.splitext(os.path.basename(xls_abs))[0]
    if lines:
        first = lines[0].strip().strip('"')
        if ":" in first:
            panel_name = first.split(":", 1)[0].strip()

    rules: List[ID3000CBERule] = []
    for ln in lines:
        m = _XLS_RULE_RE.match(ln)
        if not m:
            continue
        rid = int(m.group(1))
        parts = [p.strip().strip('"') for p in ln.split("\t") if p.strip().strip('"')]
        # Formato típico: ['1.', 'ALARMA ...', 'N/A', 'N/A', 'Activar ...']
        if len(parts) >= 5:
            in_txt, delay_txt, _sched, out_txt = parts[1], parts[2], parts[3], parts[4]
        elif len(parts) >= 3:
            in_txt, delay_txt, out_txt = parts[1], "—", parts[-1]
        else:
            continue
        mode = "Pulso" if "pulso" in out_txt.lower() else "Fijo"
        rules.append(
            ID3000CBERule(
                rule_id=rid,
                input_summary=in_txt,
                delay_text="—" if delay_txt.upper() == "N/A" else delay_txt,
                output_summary=out_txt,
                pulse_mode=mode,
            )
        )

    LOGGER.info("Leída matriz XLS '%s': %d reglas", os.path.basename(xls_abs), len(rules))
    return ID3000Project(
        source_path=xls_abs,
        panel_name=panel_name,
        signature="ID3000 Matrix XLS",
        num_loops=0,
        opal_switch=False,
        panel_id=1,
        cbe_rules=rules,
    )
