"""Motor DOM XML/JSON para lectura, actualización OPAL, edición de zonas, validación y exportación de paquetes CLSS (.zip)."""

from __future__ import annotations

import json
import os
import re
import uuid
import xml.dom.minidom as minidom
import xml.etree.ElementTree as ET
import zipfile
from typing import Dict, List, Optional, Set, Tuple

from .models import (
    CLSSCERule,
    CLSSDevice,
    CLSSPoint,
    CLSSZone,
    ConversionOptions,
    DUAL_ALARM_MODULE_TYPES,
    ValidationCheck,
    ValidationReport,
)

P4_URI = "Fusion/ConfigurationSchemas/Fire_Domain_Types"
NL_URI = "Fusion/ConfigurationSchemas/Notifier_Loop_Types"
FP_URI = "Fusion/ConfigurationSchemas/Fire_Panel"
CT_URI = "Fusion/ConfigurationSchemas/CustomerTexts"

UUID32_RE = re.compile(r"^[0-9a-f]{32}$")
ID3K_REF_RE = re.compile(r"ID3K\s+([0-9,\s]+)", re.IGNORECASE)


def _local(node: minidom.Node) -> str:
    return node.localName or (node.nodeName.split(":")[-1] if node.nodeName else "")


def _child_elements(parent: minidom.Node, local_name: Optional[str] = None) -> List[minidom.Element]:
    res = []
    for ch in parent.childNodes:
        if ch.nodeType == minidom.Node.ELEMENT_NODE:
            if local_name is None or _local(ch) == local_name:
                res.append(ch)
    return res


def _first_child(parent: minidom.Node, local_name: str) -> Optional[minidom.Element]:
    for ch in parent.childNodes:
        if ch.nodeType == minidom.Node.ELEMENT_NODE and _local(ch) == local_name:
            return ch
    return None


def _get_text(elem: Optional[minidom.Element]) -> str:
    if elem is None:
        return ""
    parts = []
    for ch in elem.childNodes:
        if ch.nodeType in (minidom.Node.TEXT_NODE, minidom.Node.CDATA_SECTION_NODE):
            parts.append(ch.data)
    return "".join(parts)


def _set_text(doc: minidom.Document, elem: minidom.Element, text: str) -> None:
    while elem.firstChild:
        elem.removeChild(elem.firstChild)
    if text:
        elem.appendChild(doc.createTextNode(text))


def _get_p4_attr(elem: minidom.Element, attr_local: str) -> str:
    if elem.hasAttributeNS(P4_URI, attr_local):
        return elem.getAttributeNS(P4_URI, attr_local)
    if elem.hasAttribute(f"p4:{attr_local}"):
        return elem.getAttribute(f"p4:{attr_local}")
    return ""


def _serialize_clss_xml(doc: minidom.Document) -> bytes:
    """Serializa el DOM preservando BOM UTF-8, cabecera XML con CRLF y saltos CRLF puros."""
    raw = doc.toxml(encoding="utf-8").decode("utf-8")
    raw = re.sub(r'^(<\?xml[^>]+\?>)(<)', r'\1\n\2', raw, count=1)
    raw = raw.replace("\r\n", "\n").replace("\r", "\n").replace("\n", "\r\n")
    return raw.encode("utf-8-sig")


def _build_element_from_snippet(doc: minidom.Document, xml_fragment: str) -> minidom.Element:
    """Construye un nodo DOM importado al documento destino sin declarar xmlns redundantes."""
    wrapper = f'<_w xmlns="{NL_URI}" xmlns:p4="{P4_URI}">{xml_fragment}</_w>'
    tmp_doc = minidom.parseString(wrapper.encode("utf-8"))
    elem = _child_elements(tmp_doc.documentElement)[0]
    imported = doc.importNode(elem, True)
    for attr_name in ("xmlns", "xmlns:p4"):
        if imported.hasAttribute(attr_name):
            imported.removeAttribute(attr_name)
    return imported


class CLSSPackage:
    """Representa un paquete configuration.zip de Honeywell CLSS Configuration Tool."""

    def __init__(self, zip_path: str) -> None:
        self.source_path = os.path.abspath(zip_path)
        self.raw_entries: List[Tuple[zipfile.ZipInfo, bytes]] = []
        self.cfg_doc: minidom.Document
        self.lbl_doc: minidom.Document
        self.cae_raw_bytes: bytes = b"[]"
        self.cae_rules_json: List[dict] = []
        self.sp_raw_bytes: bytes = b"{}"
        self._load()

    def _load(self) -> None:
        if not os.path.isfile(self.source_path):
            raise FileNotFoundError(f"No se encuentra el archivo CLSS: {self.source_path}")

        cfg_bytes = None
        lbl_bytes = None

        with zipfile.ZipFile(self.source_path, "r") as zf:
            for info in zf.infolist():
                data = b"" if info.filename.endswith("/") else zf.read(info.filename)
                self.raw_entries.append((info, data))
                if info.filename == "configuration.xml":
                    cfg_bytes = data
                elif info.filename == "labels.xml":
                    lbl_bytes = data
                elif info.filename == "CauseAndEffect.json":
                    self.cae_raw_bytes = data
                elif info.filename == "SensitivityProfiles.json":
                    self.sp_raw_bytes = data

        if cfg_bytes is None or lbl_bytes is None:
            raise ValueError(
                "El archivo .zip no contiene 'configuration.xml' y 'labels.xml' en la raíz."
            )

        cfg_str = cfg_bytes.decode("utf-8-sig")
        lbl_str = lbl_bytes.decode("utf-8-sig")
        self.cfg_doc = minidom.parseString(cfg_str.encode("utf-8"))
        self.lbl_doc = minidom.parseString(lbl_str.encode("utf-8"))

        try:
            self.cae_rules_json = json.loads(self.cae_raw_bytes.decode("utf-8-sig"))
        except Exception:
            self.cae_rules_json = []

    # ------------------------------------------------------------------
    # Consultas de solo lectura
    # ------------------------------------------------------------------

    def get_site_and_panel_info(self) -> Dict[str, object]:
        site = self.cfg_doc.getElementsByTagName("site")
        site_name = ""
        if site:
            nm = _first_child(site[0], "name")
            site_name = _get_text(nm).strip()

        loops_info = []
        for lp in self._get_loop_elements():
            lid = lp.getAttribute("id")
            proto = lp.getAttribute("protocol")
            devs = _first_child(lp, "devices")
            n_s = len(_child_elements(devs, "sensor")) if devs else 0
            n_m = len(_child_elements(devs, "module")) if devs else 0
            loops_info.append({"id": int(lid), "protocol": proto, "sensors": n_s, "modules": n_m})

        return {
            "site_name": site_name,
            "loops": loops_info,
            "ce_rules_count": len(self.cae_rules_json),
        }

    def _get_loop_elements(self) -> List[minidom.Element]:
        return [
            el for el in self.cfg_doc.getElementsByTagName("loop")
            if el.hasAttribute("id")
        ]

    def get_label_map(self) -> Dict[str, str]:
        result: Dict[str, str] = {}
        for el in self.lbl_doc.getElementsByTagName("label"):
            uid = el.getAttribute("uid")
            if uid:
                result[uid] = _get_text(el)
        return result

    def _get_label_elem_map(self) -> Dict[str, minidom.Element]:
        result: Dict[str, minidom.Element] = {}
        for el in self.lbl_doc.getElementsByTagName("label"):
            uid = el.getAttribute("uid")
            if uid:
                result[uid] = el
        return result

    def get_zones(self) -> List[CLSSZone]:
        zone_meta: Dict[str, Tuple[str, str, str]] = {}
        kind_tags = (
            ("detection_zone", "DETECCIÓN"),
            ("alarm_zone", "ALARMA"),
            ("control_zone", "CONTROL"),
        )
        for tag, kind in kind_tags:
            for el in self.cfg_doc.getElementsByTagName(tag):
                zuid = _get_p4_attr(el, "uid")
                zid = _get_p4_attr(el, "id")
                lbl_el = _first_child(el, "label")
                zlabel = _get_text(lbl_el).strip()
                if zuid:
                    zone_meta[zuid] = (zid, kind, zlabel)

        label_map = self.get_label_map()
        zones_by_uid: Dict[str, CLSSZone] = {}
        for zuid, (zid, kind, zlabel) in zone_meta.items():
            zones_by_uid[zuid] = CLSSZone(
                zone_uid=zuid,
                zone_id=zid,
                zone_kind=kind,
                label=zlabel or label_map.get(zuid, ""),
                point_uids=[],
            )

        lh_nodes = self.cfg_doc.getElementsByTagName("logical_hierarchy")
        if lh_nodes:
            for znode in lh_nodes[0].getElementsByTagNameNS(P4_URI, "zone"):
                uid_el = _first_child(znode, "uid")
                zuid = _get_text(uid_el).strip()
                pts = []
                for pnode in _child_elements(znode, "point"):
                    puid_el = _first_child(pnode, "uid")
                    puid = _get_text(puid_el).strip()
                    if puid:
                        pts.append(puid)
                if zuid in zones_by_uid:
                    zones_by_uid[zuid].point_uids.extend(pts)
                elif zuid:
                    zones_by_uid[zuid] = CLSSZone(
                        zone_uid=zuid,
                        zone_id="",
                        zone_kind="OTRA",
                        label=label_map.get(zuid, ""),
                        point_uids=pts,
                    )

        def _sort_key(z: CLSSZone) -> Tuple[int, int]:
            order = {"DETECCIÓN": 0, "ALARMA": 1, "CONTROL": 2}.get(z.zone_kind, 3)
            try:
                num = int(z.zone_id)
            except ValueError:
                num = 9999
            return (order, num)

        return sorted(zones_by_uid.values(), key=_sort_key)

    def get_devices(self) -> List[CLSSDevice]:
        label_map = self.get_label_map()
        zones = self.get_zones()
        pt_to_zone: Dict[str, CLSSZone] = {}
        for z in zones:
            for puid in z.point_uids:
                pt_to_zone[puid] = z

        devices: List[CLSSDevice] = []
        for lp in self._get_loop_elements():
            loop_id = int(lp.getAttribute("id"))
            devs_node = _first_child(lp, "devices")
            if not devs_node:
                continue

            for el in _child_elements(devs_node):
                tag = _local(el)
                if tag not in ("sensor", "module"):
                    continue
                is_module = (tag == "module")
                addr_el = _first_child(el, "address")
                tc_el = _first_child(el, "type_code")
                bm_el = _first_child(el, "blink_mode")
                if addr_el is None or tc_el is None:
                    continue

                addr = int(_get_text(addr_el).strip())
                tc = _get_text(tc_el).strip()
                bm = _get_text(bm_el).strip()
                dev_id = _get_p4_attr(el, "id")
                dev_uid = _get_p4_attr(el, "uid")
                dev_label = label_map.get(dev_uid, "")

                points: List[CLSSPoint] = []
                for sub in el.getElementsByTagName("*"):
                    sub_local = _local(sub)
                    if sub_local in ("default_profile", "alt_profile"):
                        continue
                    sub_uid = _get_p4_attr(sub, "uid")
                    if sub_uid:
                        z = pt_to_zone.get(sub_uid)
                        points.append(
                            CLSSPoint(
                                tag=sub_local,
                                p4_id=_get_p4_attr(sub, "id"),
                                p4_uid=sub_uid,
                                p4_type=_get_p4_attr(sub, "type"),
                                label=label_map.get(sub_uid, ""),
                                zone_uid=z.zone_uid if z else "",
                                zone_label=z.label if z else "",
                                zone_number=z.zone_id if z else "",
                                zone_kind=z.zone_kind if z else "",
                            )
                        )

                devices.append(
                    CLSSDevice(
                        loop=loop_id,
                        address=addr,
                        is_module=is_module,
                        p4_id=dev_id,
                        p4_uid=dev_uid,
                        type_code=tc,
                        blink_mode=bm,
                        label=dev_label,
                        points=points,
                    )
                )

        devices.sort(key=lambda d: (d.loop, 1 if d.is_module else 0, d.address))
        return devices

    def get_ce_rules(self) -> List[CLSSCERule]:
        rules: List[CLSSCERule] = []
        for r in sorted(self.cae_rules_json, key=lambda x: int(x.get("RuleNumber") or 0)):
            rnum = int(r.get("RuleNumber") or 0)
            rname = str(r.get("RuleName") or "")
            ins = []
            for ib in r.get("InputBlock") or []:
                for det in ib.get("InputSourceDetails") or []:
                    dtxt = str(det.get("InputDetails") or "")
                    src = ib.get("InputSource")
                    ins.append(f"Z{dtxt}" if src == 0 and dtxt.isdigit() else dtxt)
            outs = []
            for ob in r.get("OutputBlock") or []:
                on_kind = ob.get("OutputActionOn")
                for det in ob.get("OutputActionDetails") or []:
                    dtxt = str(det.get("OutputDetails") or "")
                    if on_kind == 0 and dtxt.isdigit():
                        outs.append(f"ZA{dtxt}")
                    elif on_kind == 1 and dtxt.isdigit():
                        outs.append(f"ZC{dtxt}")
                    else:
                        outs.append(dtxt)

            id3k_refs: List[int] = []
            m = ID3K_REF_RE.search(rname)
            if m:
                for tok in m.group(1).split(","):
                    tok = tok.strip()
                    if tok.isdigit():
                        id3k_refs.append(int(tok))

            rules.append(
                CLSSCERule(
                    rule_number=rnum,
                    rule_name=rname,
                    inputs_text=", ".join(ins[:8]) + (" ..." if len(ins) > 8 else ""),
                    outputs_text=", ".join(outs[:8]) + (" ..." if len(outs) > 8 else ""),
                    id3k_refs=id3k_refs,
                )
            )
        return rules

    # ------------------------------------------------------------------
    # Utilidades internas de modificación DOM
    # ------------------------------------------------------------------

    def _collect_all_uids(self) -> Set[str]:
        uids: Set[str] = set()
        for el in self.cfg_doc.getElementsByTagName("*"):
            u = _get_p4_attr(el, "uid")
            if u:
                uids.add(u.lower())
            if _local(el) == "uid":
                t = _get_text(el).strip()
                if t:
                    uids.add(t.lower())
        return uids

    def _new_uid(self, existing: Set[str]) -> str:
        while True:
            u = uuid.uuid4().hex.lower()
            if u not in existing:
                existing.add(u)
                return u

    def _find_device_element(self, loop: int, is_module: bool, address: int) -> Optional[minidom.Element]:
        tag = "module" if is_module else "sensor"
        for lp in self._get_loop_elements():
            if int(lp.getAttribute("id")) != loop:
                continue
            devs = _first_child(lp, "devices")
            if not devs:
                return None
            for el in _child_elements(devs, tag):
                addr_el = _first_child(el, "address")
                if addr_el and _get_text(addr_el).strip() == str(address):
                    return el
        return None

    def _find_lh_point_by_uid(self, target_uid: str) -> Optional[minidom.Element]:
        lh_nodes = self.cfg_doc.getElementsByTagName("logical_hierarchy")
        if not lh_nodes:
            return None
        for pnode in lh_nodes[0].getElementsByTagNameNS(P4_URI, "point"):
            uid_el = _first_child(pnode, "uid")
            if uid_el and _get_text(uid_el).strip().lower() == target_uid.lower():
                return pnode
        return None

    def _insert_lh_point_after(self, ref_point: minidom.Element, new_uid: str) -> None:
        new_pt = ref_point.cloneNode(True)
        uid_el = _first_child(new_pt, "uid")
        _set_text(self.cfg_doc, uid_el, new_uid)

        indent = "\r\n              "
        if ref_point.previousSibling and ref_point.previousSibling.nodeType == minidom.Node.TEXT_NODE:
            if ref_point.previousSibling.data.strip() == "":
                indent = ref_point.previousSibling.data
        ws = self.cfg_doc.createTextNode(indent)
        parent = ref_point.parentNode
        nxt = ref_point.nextSibling
        parent.insertBefore(ws, nxt)
        parent.insertBefore(new_pt, nxt)

    def _remove_lh_point(self, target_uid: str) -> None:
        pt = self._find_lh_point_by_uid(target_uid)
        if not pt or not pt.parentNode:
            return
        prev = pt.previousSibling
        if prev and prev.nodeType == minidom.Node.TEXT_NODE and prev.data.strip() == "":
            pt.parentNode.removeChild(prev)
        pt.parentNode.removeChild(pt)

    def _upsert_label(self, uid: str, text: str, after_uid: Optional[str] = None) -> None:
        lmap = self._get_label_elem_map()
        if uid in lmap:
            _set_text(self.lbl_doc, lmap[uid], text)
            return

        new_lbl = self.lbl_doc.createElement("label")
        new_lbl.setAttribute("uid", uid)
        if text:
            new_lbl.appendChild(self.lbl_doc.createTextNode(text))

        root = self.lbl_doc.documentElement
        if after_uid and after_uid in lmap:
            ref = lmap[after_uid]
            indent = "\r\n  "
            if ref.previousSibling and ref.previousSibling.nodeType == minidom.Node.TEXT_NODE:
                if ref.previousSibling.data.strip() == "":
                    indent = ref.previousSibling.data
            ws = self.lbl_doc.createTextNode(indent)
            nxt = ref.nextSibling
            root.insertBefore(ws, nxt)
            root.insertBefore(new_lbl, nxt)
        else:
            last = root.lastChild
            ws = self.lbl_doc.createTextNode("  ")
            nl = self.lbl_doc.createTextNode("\r\n")
            if last and last.nodeType == minidom.Node.TEXT_NODE and last.data.strip() == "":
                root.insertBefore(ws, last)
                root.insertBefore(new_lbl, last)
                root.insertBefore(nl, last)
            else:
                root.appendChild(self.lbl_doc.createTextNode("\r\n  "))
                root.appendChild(new_lbl)
                root.appendChild(nl)

    def _remove_label(self, uid: str) -> None:
        lmap = self._get_label_elem_map()
        el = lmap.get(uid)
        if not el or not el.parentNode:
            return
        prev = el.previousSibling
        if prev and prev.nodeType == minidom.Node.TEXT_NODE and prev.data.strip() == "":
            el.parentNode.removeChild(prev)
        el.parentNode.removeChild(el)

    def _ensure_opal_alarm_profiles(self, sounder_profile_id: int = 2, strobe_profile_id: int = 3) -> None:
        """Asegura que existan los perfiles sounder_profile y strobe_profile requeridos."""
        aps_list = self.cfg_doc.getElementsByTagName("alarm_profile_settings")
        if not aps_list:
            return
        aps = aps_list[0]

        has_snd = any(
            _get_text(_first_child(sp, "id")).strip() == str(sounder_profile_id)
            for sp in aps.getElementsByTagName("sounder_profile")
        )
        if not has_snd:
            snd_parent = _first_child(aps, "sounders")
            if snd_parent is None:
                snd_parent = self.cfg_doc.createElement("sounders")
                aps.appendChild(snd_parent)
            frag = (
                '<sounder_profile xmlns="Fusion/ConfigurationSchemas/Fire_Panel">'
                f'<id xmlns="Fusion/ConfigurationSchemas/Notifier_Loop_Types">{sounder_profile_id}</id>'
                '<description xmlns="Fusion/ConfigurationSchemas/Notifier_Loop_Types">Perfil predeterminado</description>'
                '<silence_action xmlns="Fusion/ConfigurationSchemas/Notifier_Loop_Types">SIGNAL_OFF</silence_action>'
                '<alarm_signal_def xmlns="Fusion/ConfigurationSchemas/Notifier_Loop_Types">'
                '<signal_id>1</signal_id><sounder_action><turn_on><volume>HIGH</volume><tone>1</tone></turn_on></sounder_action>'
                '</alarm_signal_def>'
                '<alarm_signal_def xmlns="Fusion/ConfigurationSchemas/Notifier_Loop_Types">'
                '<signal_id>2</signal_id><sounder_action><turn_on><volume>HIGH</volume><tone>1</tone></turn_on></sounder_action>'
                '</alarm_signal_def>'
                '</sounder_profile>'
            )
            node = minidom.parseString(frag.encode("utf-8")).documentElement
            snd_parent.appendChild(self.cfg_doc.importNode(node, True))

        has_str = any(
            _get_text(_first_child(sp, "id")).strip() == str(strobe_profile_id)
            for sp in aps.getElementsByTagName("strobe_profile")
        )
        if not has_str:
            str_parent = _first_child(aps, "strobes")
            if str_parent is None:
                str_parent = self.cfg_doc.createElement("strobes")
                aps.appendChild(str_parent)
            frag = (
                '<strobe_profile xmlns="Fusion/ConfigurationSchemas/Fire_Panel">'
                f'<id xmlns="Fusion/ConfigurationSchemas/Notifier_Loop_Types">{strobe_profile_id}</id>'
                '<description xmlns="Fusion/ConfigurationSchemas/Notifier_Loop_Types">Perfil predeterminado</description>'
                '<silence_action xmlns="Fusion/ConfigurationSchemas/Notifier_Loop_Types">SIGNAL_OFF</silence_action>'
                '<alarm_signal_def xmlns="Fusion/ConfigurationSchemas/Notifier_Loop_Types">'
                '<signal_id>1</signal_id><strobe_action>ON</strobe_action>'
                '</alarm_signal_def>'
                '<alarm_signal_def xmlns="Fusion/ConfigurationSchemas/Notifier_Loop_Types">'
                '<signal_id>2</signal_id><strobe_action>ON</strobe_action>'
                '</alarm_signal_def>'
                '</strobe_profile>'
            )
            node = minidom.parseString(frag.encode("utf-8")).documentElement
            str_parent.appendChild(self.cfg_doc.importNode(node, True))

    # ------------------------------------------------------------------
    # Operaciones públicas de actualización OPAL y edición de zonas
    # ------------------------------------------------------------------

    def set_all_loops_opal(self) -> int:
        changed = 0
        for lp in self._get_loop_elements():
            if lp.getAttribute("protocol").upper() != "OPAL":
                lp.setAttribute("protocol", "OPAL")
                changed += 1
        return changed

    def update_zone_label(self, zone_uid: str, new_label: str) -> bool:
        """Actualiza el nombre de una zona tanto en configuration.xml (<p4:label>) como en labels.xml."""
        updated = False
        for tag in ("detection_zone", "alarm_zone", "control_zone"):
            for el in self.cfg_doc.getElementsByTagName(tag):
                if _get_p4_attr(el, "uid").lower() == zone_uid.lower():
                    lbl_el = _first_child(el, "label")
                    if lbl_el is not None:
                        _set_text(self.cfg_doc, lbl_el, new_label)
                        updated = True
                        break
            if updated:
                break
        if updated:
            self._upsert_label(zone_uid, new_label)
        return updated

    def convert_device(
        self,
        loop: int,
        is_module: bool,
        address: int,
        target_type: str,
        new_label: Optional[str] = None,
        options: Optional[ConversionOptions] = None,
    ) -> Dict[str, str]:
        """Convierte un dispositivo a `target_type` preservando integridad referencial completa."""
        opts = options or ConversionOptions()
        el = self._find_device_element(loop, is_module, address)
        if el is None:
            raise KeyError(f"Dispositivo no encontrado en CLSS: L{loop}.{'M' if is_module else 'S'}{address:03d}")

        tc_el = _first_child(el, "type_code")
        cur_type = _get_text(tc_el).strip()
        mod_id = _get_p4_attr(el, "id")
        mod_uid = _get_p4_attr(el, "uid")
        existing_uids = self._collect_all_uids()
        label_map = self.get_label_map()

        result_info: Dict[str, str] = {"action": "unchanged", "old_type": cur_type, "new_type": target_type}

        if not is_module:
            if cur_type != target_type:
                _set_text(self.cfg_doc, tc_el, target_type)
                old_body = _first_child(el, cur_type)
                if old_body is not None:
                    new_body = self.cfg_doc.createElementNS(NL_URI, target_type)
                    for i in range(old_body.attributes.length):
                        a = old_body.attributes.item(i)
                        if a.namespaceURI:
                            new_body.setAttributeNS(a.namespaceURI, a.name, a.value)
                        else:
                            new_body.setAttribute(a.name, a.value)
                    while old_body.firstChild:
                        new_body.appendChild(old_body.firstChild)
                    el.replaceChild(new_body, old_body)
                result_info["action"] = "converted_sensor"

            if new_label is not None:
                self._upsert_label(mod_uid, new_label)
                result_info["label_updated"] = "yes"
            return result_info

        # --- Módulos ---
        cur_points = [
            sub for sub in el.getElementsByTagName("*")
            if _get_p4_attr(sub, "uid") and _local(sub) not in ("default_profile", "alt_profile")
        ]
        primary_pt_uid = _get_p4_attr(cur_points[0], "uid") if cur_points else self._new_uid(existing_uids)
        strobe_pt_uid = None
        for sub in cur_points:
            if _local(sub) == "strobe":
                strobe_pt_uid = _get_p4_attr(sub, "uid")

        if cur_type != target_type:
            # Si venimos de módulo dual (sounder+strobe) hacia uno monocanal, limpiar strobe huérfano
            if cur_type in DUAL_ALARM_MODULE_TYPES and target_type not in DUAL_ALARM_MODULE_TYPES and strobe_pt_uid:
                self._remove_lh_point(strobe_pt_uid)
                self._remove_label(strobe_pt_uid)
                strobe_pt_uid = None

            mod_id_int = int(mod_id)
            if target_type == "M700KAC":
                snippet = (
                    f'<module p4:id="{mod_id}" p4:uid="{mod_uid}" p4:type="MODULE">\r\n'
                    f'                    <p4:address>{address}</p4:address>\r\n'
                    f'                    <p4:brand />\r\n'
                    f'                    <p4:model />\r\n'
                    f'                    <p4:serial_number />\r\n'
                    f'                    <p4:family />\r\n'
                    f'                    <blink_mode>{opts.opal_blink_mode}</blink_mode>\r\n'
                    f'                    <type_code>M700KAC</type_code>\r\n'
                    f'                    <MCP p4:id="{mod_id}" p4:uid="{primary_pt_uid}" p4:type="MANUAL CALL POINT">\r\n'
                    f'                      <p4:number_in_zone>1</p4:number_in_zone>\r\n'
                    f'                    </MCP>\r\n'
                    f'                  </module>'
                )
                new_mod = _build_element_from_snippet(self.cfg_doc, snippet)
                el.parentNode.replaceChild(new_mod, el)
                el = new_mod
                result_info["action"] = "converted_mcp"

            elif target_type in DUAL_ALARM_MODULE_TYPES:
                self._ensure_opal_alarm_profiles(opts.sounder_profile_id, opts.strobe_profile_id)
                reusing_strobe = bool(strobe_pt_uid)
                final_strobe_uid = strobe_pt_uid or self._new_uid(existing_uids)
                snd_id = str(mod_id_int + 1)
                str_id = str(mod_id_int + 2)
                snippet = (
                    f'<module p4:id="{mod_id}" p4:uid="{mod_uid}" p4:type="MODULE">\r\n'
                    f'                    <p4:address>{address}</p4:address>\r\n'
                    f'                    <p4:brand />\r\n'
                    f'                    <p4:model />\r\n'
                    f'                    <p4:serial_number />\r\n'
                    f'                    <p4:family />\r\n'
                    f'                    <blink_mode>{opts.opal_blink_mode}</blink_mode>\r\n'
                    f'                    <type_code>{target_type}</type_code>\r\n'
                    f'                    <{target_type}>\r\n'
                    f'                      <sounder p4:id="{snd_id}" p4:uid="{primary_pt_uid}" p4:type="ALARM DEVICE">\r\n'
                    f'                        <p4:number_in_zone>1</p4:number_in_zone>\r\n'
                    f'                        <sounder_profile_id>{opts.sounder_profile_id}</sounder_profile_id>\r\n'
                    f'                      </sounder>\r\n'
                    f'                      <strobe p4:id="{str_id}" p4:uid="{final_strobe_uid}" p4:type="ALARM DEVICE">\r\n'
                    f'                        <p4:number_in_zone>2</p4:number_in_zone>\r\n'
                    f'                        <strobe_profile_id>{opts.strobe_profile_id}</strobe_profile_id>\r\n'
                    f'                      </strobe>\r\n'
                    f'                    </{target_type}>\r\n'
                    f'                  </module>'
                )
                new_mod = _build_element_from_snippet(self.cfg_doc, snippet)
                el.parentNode.replaceChild(new_mod, el)
                el = new_mod

                if not reusing_strobe:
                    ref_pt = self._find_lh_point_by_uid(primary_pt_uid)
                    if ref_pt is not None:
                        self._insert_lh_point_after(ref_pt, final_strobe_uid)

                    eff_label = (
                        new_label
                        if new_label is not None
                        else (label_map.get(primary_pt_uid) or label_map.get(mod_uid) or "")
                    )
                    self._upsert_label(final_strobe_uid, eff_label, after_uid=primary_pt_uid)

                strobe_pt_uid = final_strobe_uid
                result_info["action"] = "converted_wsf"
                result_info["strobe_uid"] = final_strobe_uid

            elif target_type == "NFXI-WCF-WC":
                self._ensure_opal_alarm_profiles(opts.sounder_profile_id, opts.strobe_profile_id)
                str_id = str(mod_id_int + 1)
                snippet = (
                    f'<module p4:id="{mod_id}" p4:uid="{mod_uid}" p4:type="MODULE">\r\n'
                    f'                    <p4:address>{address}</p4:address>\r\n'
                    f'                    <p4:brand />\r\n'
                    f'                    <p4:model />\r\n'
                    f'                    <p4:serial_number />\r\n'
                    f'                    <p4:family />\r\n'
                    f'                    <blink_mode>{opts.opal_blink_mode}</blink_mode>\r\n'
                    f'                    <type_code>NFXI-WCF-WC</type_code>\r\n'
                    f'                    <NFXI-WCF-WC>\r\n'
                    f'                      <strobe p4:id="{str_id}" p4:uid="{primary_pt_uid}" p4:type="ALARM DEVICE">\r\n'
                    f'                        <p4:number_in_zone>1</p4:number_in_zone>\r\n'
                    f'                        <strobe_profile_id>{opts.strobe_profile_id}</strobe_profile_id>\r\n'
                    f'                      </strobe>\r\n'
                    f'                    </NFXI-WCF-WC>\r\n'
                    f'                  </module>'
                )
                new_mod = _build_element_from_snippet(self.cfg_doc, snippet)
                el.parentNode.replaceChild(new_mod, el)
                el = new_mod
                result_info["action"] = "converted_strobe"

            elif target_type == "M710":
                pt_id = str(mod_id_int + 1)
                snippet = (
                    f'<module p4:id="{mod_id}" p4:uid="{mod_uid}" p4:type="MODULE">\r\n'
                    f'                    <p4:address>{address}</p4:address>\r\n'
                    f'                    <p4:brand />\r\n'
                    f'                    <p4:model />\r\n'
                    f'                    <p4:serial_number />\r\n'
                    f'                    <p4:family />\r\n'
                    f'                    <blink_mode>{opts.module_blink_mode}</blink_mode>\r\n'
                    f'                    <type_code>M710</type_code>\r\n'
                    f'                    <M710 channel_id="1">\r\n'
                    f'                      <p4:normally_closed>false</p4:normally_closed>\r\n'
                    f'                      <p4:is_latched>true</p4:is_latched>\r\n'
                    f'                      <p4:is_monitored_for_short_circuits>true</p4:is_monitored_for_short_circuits>\r\n'
                    f'                      <p4:is_monitored_for_open_circuits>true</p4:is_monitored_for_open_circuits>\r\n'
                    f'                      <p4:fire_input p4:id="{pt_id}" p4:uid="{primary_pt_uid}" p4:type="FIRE SENSOR INPUT">\r\n'
                    f'                        <p4:number_in_zone>0</p4:number_in_zone>\r\n'
                    f'                      </p4:fire_input>\r\n'
                    f'                    </M710>\r\n'
                    f'                  </module>'
                )
                new_mod = _build_element_from_snippet(self.cfg_doc, snippet)
                el.parentNode.replaceChild(new_mod, el)
                el = new_mod
                result_info["action"] = "converted_m710"

            elif target_type == "M701":
                pt_id = str(mod_id_int + 1)
                snippet = (
                    f'<module p4:id="{mod_id}" p4:uid="{mod_uid}" p4:type="MODULE">\r\n'
                    f'                    <p4:address>{address}</p4:address>\r\n'
                    f'                    <p4:brand />\r\n'
                    f'                    <p4:model />\r\n'
                    f'                    <p4:serial_number />\r\n'
                    f'                    <p4:family />\r\n'
                    f'                    <blink_mode>{opts.module_blink_mode}</blink_mode>\r\n'
                    f'                    <type_code>M701</type_code>\r\n'
                    f'                    <M701 channel_id="1">\r\n'
                    f'                      <alarm_output p4:id="{pt_id}" p4:uid="{primary_pt_uid}" p4:type="ALARM OUTPUT">\r\n'
                    f'                        <p4:number_in_zone>0</p4:number_in_zone>\r\n'
                    f'                        <p4:alarm_output_type>SOUNDER</p4:alarm_output_type>\r\n'
                    f'                        <output_channel_profile_id>1</output_channel_profile_id>\r\n'
                    f'                      </alarm_output>\r\n'
                    f'                    </M701>\r\n'
                    f'                  </module>'
                )
                new_mod = _build_element_from_snippet(self.cfg_doc, snippet)
                el.parentNode.replaceChild(new_mod, el)
                el = new_mod
                result_info["action"] = "converted_m701"
            else:
                raise ValueError(f"Conversión de módulo no soportada hacia tipo '{target_type}'.")

        if new_label is not None:
            self._upsert_label(mod_uid, new_label)
            if primary_pt_uid in self._get_label_elem_map() or target_type in (*DUAL_ALARM_MODULE_TYPES, "NFXI-WCF-WC", "M701", "M710"):
                self._upsert_label(primary_pt_uid, new_label, after_uid=mod_uid)
            if target_type in DUAL_ALARM_MODULE_TYPES and strobe_pt_uid:
                self._upsert_label(strobe_pt_uid, new_label, after_uid=primary_pt_uid)
            result_info["label_updated"] = "yes"

        return result_info

    # ------------------------------------------------------------------
    # Validación integral
    # ------------------------------------------------------------------

    def validate(self, max_label_length: int = 32) -> ValidationReport:
        report = ValidationReport()

        try:
            cfg_bytes = _serialize_clss_xml(self.cfg_doc)
            lbl_bytes = _serialize_clss_xml(self.lbl_doc)
            ET.fromstring(cfg_bytes.decode("utf-8-sig").encode("utf-8"))
            ET.fromstring(lbl_bytes.decode("utf-8-sig").encode("utf-8"))
            report.checks.append(ValidationCheck(True, "Sintaxis XML", "configuration.xml y labels.xml válidos (UTF-8 BOM + CRLF)."))
        except Exception as exc:
            report.checks.append(ValidationCheck(False, "Sintaxis XML", f"Error de sintaxis XML: {exc}"))
            return report

        try:
            cae_obj = json.loads(self.cae_raw_bytes.decode("utf-8-sig"))
            json.loads(self.sp_raw_bytes.decode("utf-8-sig"))
            report.checks.append(
                ValidationCheck(True, "Sintaxis JSON", f"CauseAndEffect.json ({len(cae_obj)} reglas) y SensitivityProfiles.json válidos.")
            )
        except Exception as exc:
            report.checks.append(ValidationCheck(False, "Sintaxis JSON", f"Error JSON: {exc}"))
            cae_obj = []

        devices = self.get_devices()
        type_counts: Dict[str, int] = {}
        for d in devices:
            type_counts[d.type_code] = type_counts.get(d.type_code, 0) + 1
        n_sensors = sum(1 for d in devices if not d.is_module)
        n_sirenas = sum(type_counts.get(t, 0) for t in (*DUAL_ALARM_MODULE_TYPES, "NFXI-WCF-WC"))
        n_puls = type_counts.get("M700KAC", 0)
        n_otros = sum(1 for d in devices if d.is_module) - n_sirenas - n_puls

        report.device_counts = dict(sorted(type_counts.items()))
        report.summary_counts = {
            "total": len(devices),
            "detectores": n_sensors,
            "sirenas_wsf": n_sirenas,
            "pulsadores_kac": n_puls,
            "otros_modulos": n_otros,
        }

        non_opal_loops = [
            f"Lazo {lp.getAttribute('id')} ({lp.getAttribute('protocol')})"
            for lp in self._get_loop_elements()
            if lp.getAttribute("protocol").upper() != "OPAL"
        ]
        if non_opal_loops:
            report.checks.append(
                ValidationCheck(False, "Protocolo", f"Lazos aún no en OPAL: {', '.join(non_opal_loops)}")
            )
        else:
            report.checks.append(ValidationCheck(True, "Protocolo", "Todos los lazos configurados en protocolo OPAL."))

        defined_uids: Set[str] = set()
        dup_uids: List[str] = []
        for el in self.cfg_doc.getElementsByTagName("*"):
            p = el.parentNode
            in_ce = False
            while p and p.nodeType == minidom.Node.ELEMENT_NODE:
                if _local(p) == "cause_effect":
                    in_ce = True
                    break
                p = p.parentNode
            if in_ce:
                continue
            u = _get_p4_attr(el, "uid")
            if u:
                ul = u.lower()
                if ul in defined_uids and _local(el) not in ("default_profile", "alt_profile", "charger"):
                    dup_uids.append(f"<{_local(el)}>:{u}")
                defined_uids.add(ul)

        for tag_parent in ("zones", "alarm_signal_settings"):
            for blk in self.cfg_doc.getElementsByTagName(tag_parent):
                for uel in blk.getElementsByTagNameNS(P4_URI, "uid"):
                    t = _get_text(uel).strip().lower()
                    if t:
                        defined_uids.add(t)

        lh_nodes = self.cfg_doc.getElementsByTagName("logical_hierarchy")
        if lh_nodes:
            for znode in lh_nodes[0].getElementsByTagNameNS(P4_URI, "zone"):
                uel = _first_child(znode, "uid")
                if uel:
                    t = _get_text(uel).strip().lower()
                    if t:
                        defined_uids.add(t)

        report.checks.append(
            ValidationCheck(
                len(dup_uids) == 0,
                "UIDs únicos",
                "0 UIDs duplicados en configuration.xml." if not dup_uids else f"UIDs duplicados: {', '.join(dup_uids[:10])}",
            )
        )

        seen_pt_ids: Set[str] = set()
        dup_pt_ids: List[str] = []
        for d in devices:
            for pt in d.points:
                if pt.p4_id:
                    if pt.p4_id in seen_pt_ids:
                        dup_pt_ids.append(f"{d.address_code}:{pt.p4_id}")
                    seen_pt_ids.add(pt.p4_id)
        report.checks.append(
            ValidationCheck(
                len(dup_pt_ids) == 0,
                "IDs de punto",
                f"0 p4:id duplicados entre {len(seen_pt_ids)} puntos de dispositivo."
                if not dup_pt_ids
                else f"p4:id duplicados: {', '.join(dup_pt_ids[:10])}",
            )
        )

        lh_orphans: List[str] = []
        lh_dups: List[str] = []
        lh_seen: Set[str] = set()
        lh_total = 0
        if lh_nodes:
            for pnode in lh_nodes[0].getElementsByTagNameNS(P4_URI, "point"):
                uel = _first_child(pnode, "uid")
                u = _get_text(uel).strip().lower()
                lh_total += 1
                if u not in defined_uids:
                    lh_orphans.append(u)
                if u in lh_seen:
                    lh_dups.append(u)
                lh_seen.add(u)
        report.checks.append(
            ValidationCheck(
                len(lh_orphans) == 0 and len(lh_dups) == 0,
                "Jerarquía lógica",
                f"{lh_total} puntos verificados en <logical_hierarchy> sin huérfanos ni duplicados."
                if (not lh_orphans and not lh_dups)
                else f"Huérfanos: {len(lh_orphans)}, Duplicados: {len(lh_dups)}",
            )
        )

        label_map = self.get_label_map()
        wsf_errors: List[str] = []
        dual_count = 0
        for d in devices:
            if d.type_code not in DUAL_ALARM_MODULE_TYPES:
                continue
            dual_count += 1
            snd = next((p for p in d.points if p.tag == "sounder"), None)
            strb = next((p for p in d.points if p.tag == "strobe"), None)
            if not snd or not strb:
                wsf_errors.append(f"{d.address_code}: faltan canales sounder/strobe")
                continue
            if not UUID32_RE.match(strb.p4_uid.lower()):
                wsf_errors.append(f"{d.address_code}: strobe UID inválido ({strb.p4_uid})")
            if snd.zone_uid != strb.zone_uid or not snd.zone_uid:
                wsf_errors.append(f"{d.address_code}: sounder y strobe no comparten zona de alarma")
            if strb.p4_uid not in label_map:
                wsf_errors.append(f"{d.address_code}: falta etiqueta del canal strobe en labels.xml")
        report.checks.append(
            ValidationCheck(
                len(wsf_errors) == 0,
                "Sirenas OPAL duales",
                f"Todas las {dual_count} sirenas/flash OPAL tienen canales sounder+strobe, misma zona y etiquetas válidas."
                if not wsf_errors
                else "; ".join(wsf_errors[:6]),
            )
        )

        ce_xml_orphans: List[str] = []
        ce_xml_count = 0
        for ce_blk in self.cfg_doc.getElementsByTagName("cause_effect"):
            for el in ce_blk.getElementsByTagName("*"):
                if _local(el) in ("action_set", "cause_effect_rule"):
                    continue
                u = _get_p4_attr(el, "uid")
                if u:
                    ce_xml_count += 1
                    if u.lower() not in defined_uids:
                        ce_xml_orphans.append(f"<{_local(el)}>:{u}")
        report.checks.append(
            ValidationCheck(
                len(ce_xml_orphans) == 0,
                "Causa-Efecto XML",
                f"{ce_xml_count} referencias verificadas en <cause_effect> sin UIDs huérfanos."
                if not ce_xml_orphans
                else f"Huérfanos en <cause_effect>: {', '.join(ce_xml_orphans[:8])}",
            )
        )

        ce_json_orphans: List[str] = []
        ce_json_refs = 0
        for rule in cae_obj:
            for ib in rule.get("InputBlock") or []:
                for det in ib.get("InputSourceDetails") or []:
                    ce_json_refs += 1
                    u = str(det.get("InputEntityId") or "").replace("-", "").lower()
                    if u and u not in defined_uids:
                        ce_json_orphans.append(f"R{rule.get('RuleNumber')}:{det.get('InputDetails')}")
            for ob in rule.get("OutputBlock") or []:
                for det in ob.get("OutputActionDetails") or []:
                    ce_json_refs += 1
                    u = str(det.get("OutputEntityId") or "").replace("-", "").lower()
                    if u and u not in defined_uids:
                        ce_json_orphans.append(f"R{rule.get('RuleNumber')}:{det.get('OutputDetails')}")
        report.checks.append(
            ValidationCheck(
                len(ce_json_orphans) == 0,
                "CauseAndEffect.json",
                f"{ce_json_refs} referencias verificadas en {len(cae_obj)} reglas sin huérfanos."
                if not ce_json_orphans
                else f"Huérfanos JSON: {', '.join(ce_json_orphans[:8])}",
            )
        )

        lbl_seen: Set[str] = set()
        lbl_dups: List[str] = []
        lbl_orphans: List[str] = []
        for el in self.lbl_doc.getElementsByTagName("label"):
            u = el.getAttribute("uid").lower()
            if u in lbl_seen:
                lbl_dups.append(u)
            lbl_seen.add(u)
            if u not in defined_uids:
                lbl_orphans.append(u)
        report.checks.append(
            ValidationCheck(
                len(lbl_dups) == 0 and len(lbl_orphans) == 0,
                "Etiquetas (labels.xml)",
                f"{len(lbl_seen)} etiquetas verificadas sin huérfanos ni duplicados."
                if (not lbl_dups and not lbl_orphans)
                else f"Duplicadas: {len(lbl_dups)}, Huérfanas: {len(lbl_orphans)}",
            )
        )

        # Comprobación informativa (warning) de longitud de etiquetas de dispositivos
        long_labels = [d.address_code for d in devices if len(d.label.strip()) > max_label_length]
        if long_labels:
            report.checks.append(
                ValidationCheck(
                    False,
                    "Longitud etiquetas",
                    f"{len(long_labels)} equipo(s) superan {max_label_length} caracteres (ej.: {', '.join(long_labels[:5])}).",
                    severity="warning",
                )
            )
        else:
            report.checks.append(
                ValidationCheck(True, "Longitud etiquetas", f"Todas las etiquetas de equipos cumplen <= {max_label_length} caracteres.", severity="warning")
            )

        return report

    def save_zip(self, output_path: str) -> None:
        out_abs = os.path.abspath(output_path)
        os.makedirs(os.path.dirname(out_abs), exist_ok=True)

        new_cfg_bytes = _serialize_clss_xml(self.cfg_doc)
        new_lbl_bytes = _serialize_clss_xml(self.lbl_doc)

        with zipfile.ZipFile(out_abs, "w", compression=zipfile.ZIP_DEFLATED) as zout:
            for orig_info, orig_data in self.raw_entries:
                new_info = zipfile.ZipInfo(orig_info.filename, date_time=orig_info.date_time)
                new_info.external_attr = orig_info.external_attr
                if orig_info.filename.endswith("/"):
                    new_info.compress_type = zipfile.ZIP_STORED
                    zout.writestr(new_info, b"")
                elif orig_info.filename == "configuration.xml":
                    new_info.compress_type = zipfile.ZIP_DEFLATED
                    zout.writestr(new_info, new_cfg_bytes)
                elif orig_info.filename == "labels.xml":
                    new_info.compress_type = zipfile.ZIP_DEFLATED
                    zout.writestr(new_info, new_lbl_bytes)
                else:
                    new_info.compress_type = zipfile.ZIP_DEFLATED
                    zout.writestr(new_info, orig_data)
