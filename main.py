"""Punto de entrada principal de la herramienta de migración ID3000 -> Notifier Inspire E10.

Uso:
  - Interfaz gráfica (por defecto):
      python main.py
      python main.py --mdb ruta/central.mdb --zip ruta/configuration.zip
  - Modo verificación/automatización CLI (sin abrir ventana):
      python main.py --cli --mdb ruta/central.mdb --zip ruta/configuration.zip --out salida.zip [--auto-propose] [--report informe.html]
"""

from __future__ import annotations

import argparse
import sys

from migrator.clss_engine import CLSSPackage
from migrator.cross_reference import (
    build_cross_rows,
    build_zone_rows,
    export_rows_csv,
    sync_zone_labels_from_id3k,
)
from migrator.id3000_reader import read_id3000_matrix_xls, read_id3000_mdb
from migrator.models import ConversionOptions
from migrator.report_exporter import generate_html_report
from migrator.settings import load_mapping_config


def run_cli(args: argparse.Namespace) -> int:
    cfg = load_mapping_config()
    id3k = None
    if args.mdb:
        id3k = read_id3000_mdb(args.mdb, panel_id=args.panel_id)
    elif args.xls:
        id3k = read_id3000_matrix_xls(args.xls)

    clss = CLSSPackage(args.zip) if args.zip else None
    rows = build_cross_rows(id3k, clss, auto_propose=args.auto_propose, mapping_cfg=cfg)
    zrows = build_zone_rows(id3k, clss)

    if args.sync_zones:
        sync_zone_labels_from_id3k(zrows, only_empty=False)

    if id3k:
        print(
            f"[ID3000] Panel #{id3k.panel_id} '{id3k.panel_name}' ({id3k.signature}) | "
            f"Equipos: {len(id3k.devices)} | Zonas: {len(id3k.zones)} | Reglas E/S: {len(id3k.cbe_rules)}"
        )
    if clss:
        info = clss.get_site_and_panel_info()
        print(f"[CLSS  ] Sitio: {info['site_name']} | Lazos: {len(info['loops'])} | Reglas C&E: {info['ce_rules_count']}")

    if args.export_csv:
        export_rows_csv(rows, args.export_csv)
        print(f"[CSV   ] Exportado cruce ({len(rows)} filas) -> {args.export_csv}")

    if clss and (args.out or args.report):
        before_counts = {}
        for d in clss.get_devices():
            before_counts[d.type_code] = before_counts.get(d.type_code, 0) + 1

        profs = cfg.get("default_profiles") or {}
        opts = ConversionOptions(
            force_opal_loops=args.force_opal,
            sounder_profile_id=int(profs.get("sounder_profile_id") or 2),
            strobe_profile_id=int(profs.get("strobe_profile_id") or 3),
            max_label_length=int(cfg.get("max_label_length") or 32),
        )
        stats = {
            "loops_opal": clss.set_all_loops_opal() if opts.force_opal_loops else 0,
            "converted_mcp": 0,
            "converted_wsf": 0,
            "converted_other": 0,
            "labels_updated": 0,
            "zones_updated": 0,
        }
        for r in rows:
            if r.clss_type and (r.needs_type_change or r.needs_label_change):
                res = clss.convert_device(
                    loop=r.loop,
                    is_module=(r.kind == "M"),
                    address=r.address,
                    target_type=r.target_type,
                    new_label=r.target_label if r.needs_label_change else None,
                    options=opts,
                )
                act = res.get("action")
                if act == "converted_mcp":
                    stats["converted_mcp"] += 1
                elif act == "converted_wsf":
                    stats["converted_wsf"] += 1
                elif act and act != "unchanged":
                    stats["converted_other"] += 1
                if res.get("label_updated") == "yes":
                    stats["labels_updated"] += 1

        for zr in zrows:
            if zr.needs_label_change and clss.update_zone_label(zr.zone_uid, zr.target_label):
                stats["zones_updated"] += 1

        rep = clss.validate(max_label_length=opts.max_label_length)
        for chk in rep.checks:
            badge = " OK " if chk.ok else ("AVIS" if chk.severity == "warning" else "FAIL")
            print(f"  [{badge}] {chk.category:<22}: {chk.message}")
        print(f"[COUNT ] {rep.summary_counts} | {rep.device_counts}")

        if args.out and rep.passed:
            clss.save_zip(args.out)
            print(f"[SAVE  ] Paquete OPAL guardado -> {args.out}")

        if args.report:
            info = clss.get_site_and_panel_info()
            saved_rep = generate_html_report(
                output_path=args.report,
                id3k=id3k,
                clss_source_path=clss.source_path,
                site_name=str(info.get("site_name") or ""),
                cross_rows=rows,
                zone_rows=zrows,
                clss_ce_rules=clss.get_ce_rules(),
                before_type_counts=before_counts,
                validation=rep,
                stats=stats,
                exported_zip_path=args.out,
            )
            print(f"[HTML  ] Informe de migración generado -> {saved_rep}")

        if not rep.passed:
            return 1

    return 0


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Herramienta de migración y actualización intermedia ID3000 -> Notifier Inspire E10 (CLSS OPAL)."
    )
    parser.add_argument("--mdb", default="", help="Ruta a la base de datos ID3000 (.mdb)")
    parser.add_argument("--xls", default="", help="Ruta alternativa a la matriz ID3000 (.XLS)")
    parser.add_argument("--zip", default="", help="Ruta al paquete base CLSS (.zip)")
    parser.add_argument("--panel-id", type=int, default=None, help="PanelID a leer en bases de datos multi-panel")
    parser.add_argument("--cli", action="store_true", help="Ejecutar en modo consola sin abrir ventana GUI")
    parser.add_argument("--auto-propose", action="store_true", help="Aplicar sugerencias automáticas OPAL desde ID3000")
    parser.add_argument("--sync-zones", action="store_true", help="Sincronizar nombres de zonas desde ID3000")
    parser.add_argument("--force-opal", action="store_true", default=True, help="Forzar lazos a protocolo OPAL")
    parser.add_argument("--export-csv", default="", help="Exportar tabla de cruce a CSV")
    parser.add_argument("--report", default="", help="Generar informe técnico HTML en la ruta indicada")
    parser.add_argument("--out", default="", help="Ruta de salida para el .zip actualizado (modo CLI)")
    args = parser.parse_args()

    if args.cli:
        return run_cli(args)

    from migrator.gui import launch_gui
    launch_gui(mdb_path=args.mdb, zip_path=args.zip, xls_path=args.xls)
    return 0


if __name__ == "__main__":
    sys.exit(main())
