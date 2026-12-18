"""Generadores de fixtures sintéticos y 100% anonimizados (sin datos de clientes) para pruebas."""

from __future__ import annotations

import json
import os
import zipfile

from migrator.models import ID3000CBERule, ID3000Device, ID3000Project, ID3000Zone

SITE_UID = "11111111111141118111111111111111"
PANEL_UID = "22222222222242228222222222222222"
LOOP1_UID = "33333333333343338333333333333333"

DET_ZONE1_UID = "44444444444444448444444444444441"
ALM_ZONE1_UID = "55555555555545558555555555555551"

SENS1_MOD_UID = "aaaa0000000040008000000000000001"
SENS1_PT_UID = "aaaa0000000040008000000000000011"

MCP1_MOD_UID = "bbbb0000000040008000000000000001"
MCP1_PT_UID = "bbbb0000000040008000000000000011"

SIR1_MOD_UID = "cccc0000000040008000000000000001"
SIR1_PT_UID = "cccc0000000040008000000000000011"

IND1_MOD_UID = "dddd0000000040008000000000000001"
IND1_PT_UID = "dddd0000000040008000000000000011"

PROF_UID = "eeeeeeeeeeee4eee8eeeeeeeeeeeeeee"


def _dash(uid32: str) -> str:
    return f"{uid32[:8]}-{uid32[8:12]}-{uid32[12:16]}-{uid32[16:20]}-{uid32[20:]}"


def create_synthetic_clss_zip(zip_path: str) -> str:
    """Crea un paquete configuration.zip CLSS sintético válido (protocolo CLIP, 4 equipos, 2 zonas, 1 regla C&E)."""
    cfg_xml = f"""<?xml version="1.0" encoding="utf-8"?>
<configuration xmlns:p4="Fusion/ConfigurationSchemas/Fire_Domain_Types" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance" xmlns:xsd="http://www.w3.org/2001/XMLSchema" xmlns="Fusion/ConfigurationSchemas/Fire_Panel">
  <site p4:uid="{SITE_UID}">
    <id>1</id>
    <name>Planta Demo Sintetica</name>
    <alarm_profile_settings>
      <channels>
        <output_channel_profile>
          <id xmlns="Fusion/ConfigurationSchemas/Notifier_Loop_Types">1</id>
          <description xmlns="Fusion/ConfigurationSchemas/Notifier_Loop_Types">Default</description>
        </output_channel_profile>
      </channels>
    </alarm_profile_settings>
    <zones>
      <detection_zone p4:id="1" p4:uid="{DET_ZONE1_UID}">
        <p4:type>DETECTION</p4:type>
        <p4:designation />
        <p4:label>Zona Demo 1</p4:label>
        <p4:function>UNSPECIFIED</p4:function>
      </detection_zone>
      <alarm_zone p4:id="1" p4:uid="{ALM_ZONE1_UID}">
        <p4:type>ALARM</p4:type>
        <p4:designation />
        <p4:label>Alarma Demo 1</p4:label>
      </alarm_zone>
    </zones>
    <logical_hierarchy>
      <p4:site>
        <p4:uid>{SITE_UID}</p4:uid>
        <p4:building>
          <p4:managed_area>
            <p4:zone>
              <p4:uid>{DET_ZONE1_UID}</p4:uid>
              <p4:point>
                <p4:uid>{SENS1_PT_UID}</p4:uid>
              </p4:point>
              <p4:point>
                <p4:uid>{MCP1_PT_UID}</p4:uid>
              </p4:point>
            </p4:zone>
            <p4:zone>
              <p4:uid>{ALM_ZONE1_UID}</p4:uid>
              <p4:point>
                <p4:uid>{SIR1_PT_UID}</p4:uid>
              </p4:point>
              <p4:point>
                <p4:uid>{IND1_PT_UID}</p4:uid>
              </p4:point>
            </p4:zone>
          </p4:managed_area>
        </p4:building>
      </p4:site>
    </logical_hierarchy>
    <panels>
      <panel p4:uid="{PANEL_UID}">
        <fire_loop_module>
          <user_settings>
            <loop p4:uid="{LOOP1_UID}" id="1" protocol="CLIP">
              <devices xmlns="Fusion/ConfigurationSchemas/Notifier_Loop_Types">
                <sensor p4:id="72058706451300608" p4:uid="{SENS1_MOD_UID}" p4:type="SENSOR">
                  <p4:address>1</p4:address>
                  <p4:brand />
                  <p4:model />
                  <p4:serial_number />
                  <p4:family />
                  <blink_mode>BLINK_RED</blink_mode>
                  <type_code>SDX-751</type_code>
                  <remote_LED>NOT_USED</remote_LED>
                  <SDX-751 p4:id="72058706451300608" p4:uid="{SENS1_PT_UID}" p4:type="FIRE SENSOR">
                    <p4:number_in_zone>0</p4:number_in_zone>
                    <sensitivity>
                      <default_profile p4:uid="{PROF_UID}" />
                    </sensitivity>
                  </SDX-751>
                </sensor>
                <module p4:id="72058706451366144" p4:uid="{SIR1_MOD_UID}" p4:type="MODULE">
                  <p4:address>1</p4:address>
                  <p4:brand />
                  <p4:model />
                  <p4:serial_number />
                  <p4:family />
                  <blink_mode>BLINK_RED</blink_mode>
                  <type_code>M701</type_code>
                  <M701 channel_id="1">
                    <alarm_output p4:id="72058706451366145" p4:uid="{SIR1_PT_UID}" p4:type="ALARM OUTPUT">
                      <p4:number_in_zone>0</p4:number_in_zone>
                      <p4:alarm_output_type>SOUNDER</p4:alarm_output_type>
                      <output_channel_profile_id>1</output_channel_profile_id>
                    </alarm_output>
                  </M701>
                </module>
                <module p4:id="72058706451366400" p4:uid="{IND1_MOD_UID}" p4:type="MODULE">
                  <p4:address>2</p4:address>
                  <p4:brand />
                  <p4:model />
                  <p4:serial_number />
                  <p4:family />
                  <blink_mode>BLINK_RED</blink_mode>
                  <type_code>M701</type_code>
                  <M701 channel_id="1">
                    <alarm_output p4:id="72058706451366401" p4:uid="{IND1_PT_UID}" p4:type="ALARM OUTPUT">
                      <p4:number_in_zone>0</p4:number_in_zone>
                      <p4:alarm_output_type>SOUNDER</p4:alarm_output_type>
                      <output_channel_profile_id>1</output_channel_profile_id>
                    </alarm_output>
                  </M701>
                </module>
                <module p4:id="72058706451369728" p4:uid="{MCP1_MOD_UID}" p4:type="MODULE">
                  <p4:address>15</p4:address>
                  <p4:brand />
                  <p4:model />
                  <p4:serial_number />
                  <p4:family />
                  <blink_mode>BLINK_RED</blink_mode>
                  <type_code>M710</type_code>
                  <M710 channel_id="1">
                    <p4:normally_closed>false</p4:normally_closed>
                    <p4:is_latched>true</p4:is_latched>
                    <p4:is_monitored_for_short_circuits>true</p4:is_monitored_for_short_circuits>
                    <p4:is_monitored_for_open_circuits>true</p4:is_monitored_for_open_circuits>
                    <p4:fire_input p4:id="72058706451369729" p4:uid="{MCP1_PT_UID}" p4:type="FIRE SENSOR INPUT">
                      <p4:number_in_zone>0</p4:number_in_zone>
                    </p4:fire_input>
                  </M710>
                </module>
              </devices>
            </loop>
          </user_settings>
        </fire_loop_module>
      </panel>
    </panels>
    <cause_effect>
      <inputs>
        <input p4:uid="{MCP1_PT_UID}" />
      </inputs>
      <action_sets>
        <action_set p4:uid="99999999999949998999999999999999">
          <command>
            <target p4:uid="{SIR1_PT_UID}" />
          </command>
        </action_set>
      </action_sets>
    </cause_effect>
  </site>
</configuration>
""".replace("\n", "\r\n")

    lbl_xml = f"""<?xml version="1.0" encoding="utf-8"?>
<labels xmlns:p4="Fusion/ConfigurationSchemas/Fire_Domain_Types" xmlns="Fusion/ConfigurationSchemas/CustomerTexts">
  <label uid="{SITE_UID}">Planta Demo Sintetica</label>
  <label uid="{DET_ZONE1_UID}">Zona Demo 1</label>
  <label uid="{ALM_ZONE1_UID}">Alarma Demo 1</label>
  <label uid="{SENS1_MOD_UID}">  det.  pasillo   principal  </label>
  <label uid="{MCP1_MOD_UID}">PULS. SALIDA NORTE</label>
  <label uid="{MCP1_PT_UID}">PULS. SALIDA NORTE</label>
  <label uid="{SIR1_MOD_UID}">SIRENA NAVE 1</label>
  <label uid="{SIR1_PT_UID}">SIRENA NAVE 1</label>
  <label uid="{IND1_MOD_UID}">INDICADOR ANULACION EXTINCION</label>
  <label uid="{IND1_PT_UID}">INDICADOR ANULACION EXTINCION</label>
</labels>
""".replace("\n", "\r\n")

    cae_json = [
        {
            "Id": "77777777-7777-4777-8777-777777777777",
            "SiteId": _dash(SITE_UID),
            "RuleNumber": 1,
            "RuleName": "Regla 1 - Pulsador Demo (ID3K 1)",
            "InputBlock": [
                {
                    "InputSource": 1,
                    "InputSourceDetails": [
                        {"InputEntityId": _dash(MCP1_PT_UID), "InputDetails": "01.01.M015:01"}
                    ],
                }
            ],
            "OutputBlock": [
                {
                    "OutputActionOn": 2,
                    "OutputActionDetails": [
                        {"OutputEntityId": _dash(SIR1_PT_UID), "OutputDetails": "01.01.M001:01"}
                    ],
                }
            ],
        }
    ]

    os.makedirs(os.path.dirname(os.path.abspath(zip_path)), exist_ok=True)
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("configuration.xml", cfg_xml.encode("utf-8-sig"))
        zf.writestr("labels.xml", lbl_xml.encode("utf-8-sig"))
        zf.writestr("CauseAndEffect.json", json.dumps(cae_json).encode("utf-8"))
        zf.writestr("SensitivityProfiles.json", b"{}")
        zf.writestr("licenses/", b"")
    return zip_path


def create_synthetic_id3000_project() -> ID3000Project:
    return ID3000Project(
        source_path="demo_id3000.mdb",
        panel_name="CENTRAL DEMO",
        signature="ID2000VM7.11",
        num_loops=1,
        opal_switch=False,
        panel_id=1,
        devices=[
            ID3000Device(1, 1, 1, 1, 1, False, 2, "S. Óptico", "DET. PASILLO PRINCIPAL", 1, 1, 1),
            ID3000Device(2, 1, 1, 1, 1, True, 9, "SIRENA", "SIRENA NAVE 1", 1, 1, 1),
            ID3000Device(3, 1, 1, 2, 2, True, 9, "SIRENA", "INDICADOR ANULACION EXTINCION", 1, 1, 1),
            ID3000Device(4, 1, 1, 15, 15, True, 3, "PUL de Ala", "PULS. SALIDA NORTE", 1, 1, 1),
        ],
        zones={
            1: ID3000Zone(1, 1, "Nave Produccion Norte", 0),
        },
        cbe_rules=[
            ID3000CBERule(1, "ALARMA Módulo L1/015", "—", "Activar Módulo L1/001", "Fijo"),
            ID3000CBERule(2, "ALARMA Zona 1", "20 s", "Activar Sirenas en Todas las zonas", "Pulso"),
        ],
    )
