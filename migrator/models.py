"""Modelos de datos compartidos entre el lector ID3000, el motor CLSS, el informe y la interfaz GUI."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple


# Catálogo ampliado de tipos OPAL soportados en Inspire E10
OPAL_SENSOR_TYPES = ("NFXI-OPT", "NFXI-TDIFF", "NFXI-SMT2", "NFXI-TFIX58", "NFXI-TFIX78")
OPAL_MODULE_TYPES = ("M700KAC", "NFXI-WSF", "NFXI-BSF", "NFXI-WCF-WC", "M710", "M701", "M710-CZR")
ALL_TARGET_TYPES = OPAL_SENSOR_TYPES + OPAL_MODULE_TYPES

# Tipos de módulos duales (sounder + strobe)
DUAL_ALARM_MODULE_TYPES = ("NFXI-WSF", "NFXI-BSF")

# Etiquetas descriptivas para UI e informes
TYPE_DESCRIPTIONS: Dict[str, str] = {
    "NFXI-OPT": "Detector óptico OPAL",
    "NFXI-TDIFF": "Detector termovelocimétrico OPAL",
    "NFXI-SMT2": "Detector multisensor óptico-térmico OPAL",
    "NFXI-TFIX58": "Detector térmico temperatura fija 58 °C OPAL",
    "NFXI-TFIX78": "Detector térmico temperatura fija 78 °C OPAL",
    "M700KAC": "Pulsador manual OPAL (NFXI-DKM)",
    "NFXI-WSF": "Sirena + Flash de pared OPAL (WxA-yC-I02)",
    "NFXI-BSF": "Base sirena + Flash de lazo OPAL",
    "NFXI-WCF-WC": "Indicador óptico Flash de pared OPAL (solo strobe)",
    "M710": "Módulo monitor / entrada OPAL",
    "M701": "Módulo de control / salida OPAL",
    "M710-CZR": "Módulo de zona convencional OPAL",
}

# Mapeo por defecto desde DefaultDevType de ID3000 -> tipo OPAL Inspire E10
ID3000_DEFAULT_TYPE_TO_OPAL: Dict[Tuple[bool, int], str] = {
    (False, 0): "NFXI-TDIFF",
    (False, 1): "NFXI-OPT",
    (False, 2): "NFXI-OPT",
    (False, 12): "NFXI-SMT2",
    (True, 3): "M700KAC",
    (True, 4): "M701",
    (True, 5): "M710",
    (True, 9): "NFXI-WSF",
    (True, 10): "M710",
    (True, 11): "M710-CZR",
}

# Mapeo de tipos CLIP heredados en CLSS -> OPAL equivalente
CLIP_TO_OPAL_SENSORS: Dict[str, str] = {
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
}


@dataclass
class ConversionOptions:
    """Opciones de perfiles y protocolo aplicadas al generar el paquete OPAL."""

    force_opal_loops: bool = True
    sounder_profile_id: int = 2
    strobe_profile_id: int = 3
    opal_blink_mode: str = "BLINK_GREEN"
    module_blink_mode: str = "BLINK_RED"
    max_label_length: int = 32


@dataclass
class ID3000PanelInfo:
    panel_id: int
    panel_name: str
    signature: str
    num_loops: int
    device_count: int = 0


@dataclass
class ID3000Device:
    db_id: int
    panel_id: int
    loop: int
    address: int
    raw_device_id: int
    is_module: bool  # DeviceCategory: False=Sensor, True=Module
    default_dev_type: int
    physical_dev_type: str
    description: str
    internal_zone: int
    zone_ref_num: int
    network_zone: int
    isolated: bool = False
    device_item_code: str = ""

    @property
    def key(self) -> Tuple[int, str, int]:
        return (self.loop, "M" if self.is_module else "S", self.address)

    @property
    def address_code(self) -> str:
        prefix = "M" if self.is_module else "S"
        return f"01.{self.loop:02d}.{prefix}{self.address:03d}"

    @property
    def suggested_opal_type(self) -> str:
        return ID3000_DEFAULT_TYPE_TO_OPAL.get((self.is_module, self.default_dev_type), "")


@dataclass
class ID3000Zone:
    local_zone_id: int
    network_zone_id: int
    description: str
    module_category: int


@dataclass
class ID3000CBERule:
    rule_id: int
    input_summary: str
    delay_text: str
    output_summary: str
    pulse_mode: str
    raw_input: Dict[str, object] = field(default_factory=dict)
    raw_output: Dict[str, object] = field(default_factory=dict)


@dataclass
class ID3000Project:
    source_path: str
    panel_name: str
    signature: str
    num_loops: int
    opal_switch: bool
    panel_id: int = 1
    available_panels: List[ID3000PanelInfo] = field(default_factory=list)
    devices: List[ID3000Device] = field(default_factory=list)
    zones: Dict[int, ID3000Zone] = field(default_factory=dict)
    cbe_rules: List[ID3000CBERule] = field(default_factory=list)

    def device_map(self) -> Dict[Tuple[int, str, int], ID3000Device]:
        return {d.key: d for d in self.devices}


@dataclass
class CLSSPoint:
    tag: str
    p4_id: str
    p4_uid: str
    p4_type: str
    label: str = ""
    zone_uid: str = ""
    zone_label: str = ""
    zone_number: str = ""
    zone_kind: str = ""


@dataclass
class CLSSDevice:
    loop: int
    address: int
    is_module: bool
    p4_id: str
    p4_uid: str
    type_code: str
    blink_mode: str
    label: str
    points: List[CLSSPoint] = field(default_factory=list)

    @property
    def key(self) -> Tuple[int, str, int]:
        return (self.loop, "M" if self.is_module else "S", self.address)

    @property
    def address_code(self) -> str:
        prefix = "M" if self.is_module else "S"
        return f"01.{self.loop:02d}.{prefix}{self.address:03d}"

    @property
    def primary_zone_text(self) -> str:
        if not self.points:
            return ""
        p = self.points[0]
        if p.zone_number and p.zone_label:
            return f"Z{p.zone_number} ({p.zone_kind}): {p.zone_label}"
        return p.zone_label or p.zone_uid


@dataclass
class CLSSZone:
    zone_uid: str
    zone_id: str
    zone_kind: str  # DETECCIÓN, ALARMA, CONTROL
    label: str
    point_uids: List[str] = field(default_factory=list)


@dataclass
class CrossZoneRow:
    """Fila editable de zona CLSS cruzada con su zona equivalente en ID3000."""

    zone_uid: str
    zone_kind: str
    zone_id: str
    clss_label: str
    target_label: str
    id3k_label: str
    point_count: int

    @property
    def needs_label_change(self) -> bool:
        return self.target_label != self.clss_label


@dataclass
class CLSSCERule:
    rule_number: int
    rule_name: str
    inputs_text: str
    outputs_text: str
    id3k_refs: List[int] = field(default_factory=list)


@dataclass
class CrossDeviceRow:
    """Fila unificada de trabajo en la pestaña Equipos (ID3000 <-> CLSS)."""

    key: Tuple[int, str, int]
    loop: int
    kind: str  # "S" o "M"
    address: int
    address_code: str
    # Datos ID3000
    id3k_type: str
    id3k_default_code: Optional[int]
    id3k_label: str
    id3k_zone: str
    # Datos CLSS actuales
    clss_type: str
    clss_label: str
    clss_zone: str
    clss_points_count: int
    # Propuesta / destino editable
    target_type: str
    target_label: str
    sync_label_from_id3k: bool = False
    note: str = ""

    @property
    def needs_type_change(self) -> bool:
        return bool(self.clss_type and self.target_type and self.target_type != self.clss_type)

    @property
    def needs_label_change(self) -> bool:
        return bool(self.clss_type and self.target_label != self.clss_label)

    @property
    def status(self) -> str:
        if not self.clss_type:
            return "Solo en ID3000"
        if not self.id3k_type:
            if self.needs_type_change or self.needs_label_change:
                return "Cambio pendiente"
            return "Solo en CLSS"
        changes = []
        if self.needs_type_change:
            changes.append(f"Tipo: {self.clss_type}→{self.target_type}")
        if self.needs_label_change:
            changes.append("Etiqueta")
        if changes:
            return "Cambio: " + ", ".join(changes)
        return "OK"


@dataclass
class ValidationCheck:
    ok: bool
    category: str
    message: str
    severity: str = "error"  # "error" o "warning"


@dataclass
class ValidationReport:
    checks: List[ValidationCheck] = field(default_factory=list)
    device_counts: Dict[str, int] = field(default_factory=dict)
    summary_counts: Dict[str, int] = field(default_factory=dict)

    @property
    def passed(self) -> bool:
        return all(c.ok or c.severity == "warning" for c in self.checks)

    @property
    def error_count(self) -> int:
        return sum(1 for c in self.checks if (not c.ok and c.severity != "warning"))

    @property
    def warning_count(self) -> int:
        return sum(1 for c in self.checks if (not c.ok and c.severity == "warning"))
