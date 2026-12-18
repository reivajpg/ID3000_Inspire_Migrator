"""Gestión de configuración, reglas de mapeo editables, preferencias %APPDATA%, logs y sesiones .id3kmap.json."""

from __future__ import annotations

import copy
import datetime as dt
import json
import logging
import os
import sys
from logging.handlers import RotatingFileHandler
from typing import Any, Dict, List, Optional, Tuple

APP_DIR_NAME = "ID3000_Inspire_Migrator"
SESSION_SCHEMA_VERSION = "1.0"


def get_bundle_base_dir() -> str:
    """Devuelve la raíz de recursos compatible tanto con ejecución Python normal como con PyInstaller --onefile."""
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        return str(getattr(sys, "_MEIPASS"))
    return os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))


def get_appdata_dir() -> str:
    """Carpeta persistente del usuario para preferencias, reglas personalizadas y logs."""
    base = os.environ.get("APPDATA") or os.path.expanduser("~")
    path = os.path.join(base, APP_DIR_NAME)
    os.makedirs(path, exist_ok=True)
    return path


def get_logs_dir() -> str:
    path = os.path.join(get_appdata_dir(), "logs")
    os.makedirs(path, exist_ok=True)
    return path


def setup_logging() -> logging.Logger:
    """Configura un logger rotativo en %APPDATA%\\ID3000_Inspire_Migrator\\logs\\migrator.log."""
    logger = logging.getLogger("id3000_migrator")
    if logger.handlers:
        return logger
    logger.setLevel(logging.INFO)
    log_path = os.path.join(get_logs_dir(), "migrator.log")
    try:
        handler = RotatingFileHandler(log_path, maxBytes=1_500_000, backupCount=3, encoding="utf-8")
        fmt = logging.Formatter("%(asctime)s [%(levelname)s] %(name)s: %(message)s")
        handler.setFormatter(fmt)
        logger.addHandler(handler)
    except Exception:
        # Si no hay permisos de escritura en %APPDATA%, continuar silenciosamente
        logger.addHandler(logging.NullHandler())
    return logger


# ----------------------------------------------------------------------
# Reglas de mapeo editables
# ----------------------------------------------------------------------

DEFAULT_MAPPING_FALLBACK: Dict[str, Any] = {
    "version": "1.1",
    "max_label_length": 32,
    "default_profiles": {
        "sounder_profile_id": 2,
        "strobe_profile_id": 3,
        "opal_blink_mode": "BLINK_GREEN",
        "module_blink_mode": "BLINK_RED",
    },
    "non_sounder_keywords": [
        "INDICADOR", "ANULACI", "IND.", "RELE", "RETENED", "EXUTOR", "BARRER", "PARO", "PILOTO",
    ],
    "review_label_markers": ["???", "REVISAR", "PENDIENTE"],
    "id3000_default_type_to_opal": {
        "S:0": "NFXI-TDIFF",
        "S:1": "NFXI-OPT",
        "S:2": "NFXI-OPT",
        "S:12": "NFXI-SMT2",
        "M:3": "M700KAC",
        "M:4": "M701",
        "M:5": "M710",
        "M:9": "NFXI-WSF",
        "M:10": "M710",
        "M:11": "M710-CZR",
    },
    "clip_to_opal_sensors": {
        "SDX-551": "NFXI-OPT",
        "SDX-751": "NFXI-OPT",
        "SDX-751EM": "NFXI-OPT",
        "LPX-751": "NFXI-OPT",
        "NFX-OPT": "NFXI-OPT",
        "FDX-551": "NFXI-TDIFF",
        "FDX-551R": "NFXI-TDIFF",
        "FDX-551HT": "NFXI-TFIX78",
        "NFX-TDIFF": "NFXI-TDIFF",
        "NFX-TFIX58": "NFXI-TFIX58",
        "NFX-TFIX78": "NFXI-TFIX78",
        "HPX-751": "NFXI-SMT2",
        "HPX-751EM": "NFXI-SMT2",
        "NFX-SMT2": "NFXI-SMT2",
        "NFX-SMT3": "NFXI-SMT2",
    },
}


def get_default_mapping_path() -> str:
    return os.path.join(get_bundle_base_dir(), "config", "default_mapping.json")


def get_user_mapping_path() -> str:
    return os.path.join(get_appdata_dir(), "custom_mapping.json")


def load_mapping_config() -> Dict[str, Any]:
    """Carga las reglas de mapeo (prioriza custom_mapping.json del usuario sobre default_mapping.json)."""
    cfg = copy.deepcopy(DEFAULT_MAPPING_FALLBACK)
    for path in (get_default_mapping_path(), get_user_mapping_path()):
        if os.path.isfile(path):
            try:
                with open(path, "r", encoding="utf-8") as f:
                    data = json.load(f)
                if isinstance(data, dict):
                    for k, v in data.items():
                        if isinstance(v, dict) and isinstance(cfg.get(k), dict):
                            cfg[k].update(v)
                        else:
                            cfg[k] = v
            except Exception as exc:
                setup_logging().warning("No se pudo cargar reglas desde %s: %s", path, exc)
    return cfg


def save_user_mapping_config(cfg: Dict[str, Any]) -> str:
    path = get_user_mapping_path()
    with open(path, "w", encoding="utf-8") as f:
        json.dump(cfg, f, indent=2, ensure_ascii=False)
    return path


def reset_user_mapping_config() -> Dict[str, Any]:
    path = get_user_mapping_path()
    if os.path.isfile(path):
        os.remove(path)
    return load_mapping_config()


# ----------------------------------------------------------------------
# Preferencias de usuario (%APPDATA%)
# ----------------------------------------------------------------------

def _prefs_path() -> str:
    return os.path.join(get_appdata_dir(), "user_prefs.json")


def load_user_prefs() -> Dict[str, Any]:
    p = _prefs_path()
    if not os.path.isfile(p):
        return {}
    try:
        with open(p, "r", encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def save_user_prefs(prefs: Dict[str, Any]) -> None:
    p = _prefs_path()
    try:
        with open(p, "w", encoding="utf-8") as f:
            json.dump(prefs, f, indent=2, ensure_ascii=False)
    except Exception as exc:
        setup_logging().warning("No se pudieron guardar preferencias: %s", exc)


# ----------------------------------------------------------------------
# Sesiones de proyecto (.id3kmap.json)
# ----------------------------------------------------------------------

def save_project_session(
    session_path: str,
    mdb_path: str,
    xls_path: str,
    zip_path: str,
    panel_id: Optional[int],
    options: Dict[str, Any],
    device_overrides: Dict[str, Dict[str, str]],
    zone_overrides: Dict[str, str],
) -> None:
    """Guarda el estado completo de una sesión de migración en formato JSON legible."""
    payload = {
        "schema_version": SESSION_SCHEMA_VERSION,
        "saved_at": dt.datetime.now().isoformat(timespec="seconds"),
        "mdb_path": mdb_path,
        "xls_path": xls_path,
        "zip_path": zip_path,
        "panel_id": panel_id,
        "options": options,
        "device_overrides": device_overrides,
        "zone_overrides": zone_overrides,
    }
    with open(session_path, "w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2, ensure_ascii=False)


def load_project_session(session_path: str) -> Dict[str, Any]:
    with open(session_path, "r", encoding="utf-8") as f:
        data = json.load(f)
    if not isinstance(data, dict) or "device_overrides" not in data:
        raise ValueError("El archivo seleccionado no tiene un formato válido de sesión (.id3kmap.json).")
    return data
