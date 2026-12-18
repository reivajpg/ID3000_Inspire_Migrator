"""Pruebas unitarias completas (sin datos de clientes) para motor CLSS, cruce, sesiones e informe HTML."""

from __future__ import annotations

import os
import sys
import tempfile
import unittest

# Asegurar que el paquete migrator es importable desde la raíz del proyecto
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from migrator.clss_engine import CLSSPackage
from migrator.cross_reference import (
    build_cross_rows,
    build_zone_rows,
    clean_device_labels,
    export_rows_csv,
    import_rows_csv,
    sanitize_label_text,
    sync_zone_labels_from_id3k,
)
from migrator.models import ConversionOptions
from migrator.report_exporter import generate_html_report
from migrator.settings import load_mapping_config, load_project_session, save_project_session
from tests.helpers import (
    DET_ZONE1_UID,
    MCP1_PT_UID,
    SIR1_PT_UID,
    create_synthetic_clss_zip,
    create_synthetic_id3000_project,
)


class TestCLSSEngineAndMigration(unittest.TestCase):
    def setUp(self) -> None:
        self.tmpdir = tempfile.TemporaryDirectory()
        self.zip_path = create_synthetic_clss_zip(os.path.join(self.tmpdir.name, "base_clip.zip"))
        self.id3k = create_synthetic_id3000_project()
        self.cfg = load_mapping_config()

    def tearDown(self) -> None:
        self.tmpdir.cleanup()

    def test_auto_propose_respects_non_sounder_exclusion(self) -> None:
        pkg = CLSSPackage(self.zip_path)
        rows = build_cross_rows(self.id3k, pkg, auto_propose=True, mapping_cfg=self.cfg)
        by_code = {r.address_code: r for r in rows}

        # Sensor CLIP -> OPAL NFXI-OPT
        self.assertEqual(by_code["01.01.S001"].target_type, "NFXI-OPT")
        # Pulsador M710 -> M700KAC
        self.assertEqual(by_code["01.01.M015"].target_type, "M700KAC")
        # Sirena real M701 -> NFXI-WSF
        self.assertEqual(by_code["01.01.M001"].target_type, "NFXI-WSF")
        # Indicador de anulación marcado SIRENA en ID3000 -> debe mantenerse M701 con nota "Revisar"
        self.assertEqual(by_code["01.01.M002"].target_type, "M701")
        self.assertIn("Revisar", by_code["01.01.M002"].note)

    def test_full_opal_conversion_and_referential_integrity(self) -> None:
        pkg = CLSSPackage(self.zip_path)
        rows = build_cross_rows(self.id3k, pkg, auto_propose=True, mapping_cfg=self.cfg)
        opts = ConversionOptions(force_opal_loops=True, sounder_profile_id=2, strobe_profile_id=3)

        self.assertEqual(pkg.set_all_loops_opal(), 1)
        for r in rows:
            if r.needs_type_change:
                pkg.convert_device(r.loop, r.kind == "M", r.address, r.target_type, options=opts)

        rep = pkg.validate(max_label_length=32)
        self.assertTrue(rep.passed, [c for c in rep.checks if not c.ok])
        self.assertEqual(rep.summary_counts["total"], 4)
        self.assertEqual(rep.summary_counts["detectores"], 1)
        self.assertEqual(rep.summary_counts["sirenas_wsf"], 1)
        self.assertEqual(rep.summary_counts["pulsadores_kac"], 1)
        self.assertEqual(rep.summary_counts["otros_modulos"], 1)

        # Verificar reutilización exacta de UIDs en MCP y sounder
        devs = {d.address_code: d for d in pkg.get_devices()}
        self.assertEqual(devs["01.01.M015"].points[0].p4_uid, MCP1_PT_UID)
        self.assertEqual(devs["01.01.M015"].points[0].p4_id, devs["01.01.M015"].p4_id)
        self.assertEqual(len(devs["01.01.M001"].points), 2)
        self.assertEqual(devs["01.01.M001"].points[0].p4_uid, SIR1_PT_UID)
        self.assertEqual(devs["01.01.M001"].points[0].zone_uid, devs["01.01.M001"].points[1].zone_uid)

        # Guardar y recargar .zip
        out_zip = os.path.join(self.tmpdir.name, "out_opal.zip")
        pkg.save_zip(out_zip)
        reloaded = CLSSPackage(out_zip)
        rep2 = reloaded.validate()
        self.assertTrue(rep2.passed, [c for c in rep2.checks if not c.ok])

    def test_extended_types_and_bidirectional_revert(self) -> None:
        pkg = CLSSPackage(self.zip_path)
        pkg.set_all_loops_opal()
        # Convertir M001 a NFXI-BSF (base sirena+flash) y luego revertir a M701
        pkg.convert_device(1, True, 1, "NFXI-BSF")
        self.assertTrue(pkg.validate().passed)
        pkg.convert_device(1, True, 1, "M701")
        rep = pkg.validate()
        self.assertTrue(rep.passed, [c for c in rep.checks if not c.ok])

        # Convertir M002 a NFXI-WCF-WC (flash puro) y S001 a NFXI-TFIX58
        pkg.convert_device(1, True, 2, "NFXI-WCF-WC")
        pkg.convert_device(1, False, 1, "NFXI-TFIX58")
        rep2 = pkg.validate()
        self.assertTrue(rep2.passed, [c for c in rep2.checks if not c.ok])

    def test_zone_sync_and_xml_update(self) -> None:
        pkg = CLSSPackage(self.zip_path)
        zrows = build_zone_rows(self.id3k, pkg)
        changed = sync_zone_labels_from_id3k(zrows, only_empty=False)
        self.assertGreaterEqual(changed, 1)

        for zr in zrows:
            if zr.needs_label_change:
                self.assertTrue(pkg.update_zone_label(zr.zone_uid, zr.target_label))

        zones_after = {z.zone_uid: z.label for z in pkg.get_zones()}
        self.assertEqual(zones_after[DET_ZONE1_UID], "Nave Produccion Norte")
        self.assertEqual(pkg.get_label_map()[DET_ZONE1_UID], "Nave Produccion Norte")

    def test_label_sanitization_csv_session_and_html_report(self) -> None:
        pkg = CLSSPackage(self.zip_path)
        rows = build_cross_rows(self.id3k, pkg, auto_propose=True, mapping_cfg=self.cfg)

        # Limpieza de etiquetas
        self.assertEqual(sanitize_label_text("  ??? det.   norte ", trim_spaces=True, uppercase=True, remove_question_marks=True), "DET. NORTE")
        n_clean = clean_device_labels(rows, trim_spaces=True, uppercase=True)
        self.assertGreaterEqual(n_clean, 1)
        by_code = {r.address_code: r for r in rows}
        self.assertEqual(by_code["01.01.S001"].target_label, "DET. PASILLO PRINCIPAL")

        # CSV round-trip
        csv_p = os.path.join(self.tmpdir.name, "cruce.csv")
        export_rows_csv(rows, csv_p)
        upd, warns = import_rows_csv(rows, csv_p)
        self.assertEqual(warns, [])
        self.assertEqual(upd, 0)

        # Sesión .id3kmap.json round-trip
        sess_p = os.path.join(self.tmpdir.name, "demo.id3kmap.json")
        save_project_session(
            sess_p,
            mdb_path="demo.mdb",
            xls_path="",
            zip_path=self.zip_path,
            panel_id=1,
            options={"force_opal_loops": True, "sounder_profile_id": 2, "strobe_profile_id": 3},
            device_overrides={"01.01.M015": {"target_type": "M700KAC", "target_label": "PULS. NORTE", "note": "Manual"}},
            zone_overrides={DET_ZONE1_UID: "Nave Norte"},
        )
        loaded = load_project_session(sess_p)
        self.assertEqual(loaded["device_overrides"]["01.01.M015"]["target_type"], "M700KAC")
        self.assertEqual(loaded["zone_overrides"][DET_ZONE1_UID], "Nave Norte")

        # Informe HTML autónomo
        pkg.set_all_loops_opal()
        rep = pkg.validate()
        html_p = os.path.join(self.tmpdir.name, "informe.html")
        generate_html_report(
            output_path=html_p,
            id3k=self.id3k,
            clss_source_path=self.zip_path,
            site_name="Planta Demo Sintetica",
            cross_rows=rows,
            zone_rows=build_zone_rows(self.id3k, pkg),
            clss_ce_rules=pkg.get_ce_rules(),
            before_type_counts={"SDX-751": 1, "M701": 2, "M710": 1},
            validation=rep,
            stats={"loops_opal": 1, "converted_mcp": 1, "converted_wsf": 1, "converted_other": 1, "labels_updated": 1, "zones_updated": 1},
        )
        self.assertTrue(os.path.isfile(html_p))
        with open(html_p, "r", encoding="utf-8") as f:
            content = f.read()
        self.assertIn("Informe Técnico de Migración", content)
        self.assertIn("Planta Demo Sintetica", content)


if __name__ == "__main__":
    unittest.main()
