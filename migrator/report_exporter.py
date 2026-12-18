"""Generador de Informe de Migración HTML autónomo (imprimible a PDF para dossier de obra)."""

from __future__ import annotations

import datetime as dt
import html
import os
from typing import Dict, List, Optional

from . import __version__
from .models import (
    CLSSCERule,
    CrossDeviceRow,
    CrossZoneRow,
    ID3000Project,
    TYPE_DESCRIPTIONS,
    ValidationReport,
)


def _esc(val: object) -> str:
    return html.escape("" if val is None else str(val))


def generate_html_report(
    output_path: str,
    id3k: Optional[ID3000Project],
    clss_source_path: str,
    site_name: str,
    cross_rows: List[CrossDeviceRow],
    zone_rows: List[CrossZoneRow],
    clss_ce_rules: List[CLSSCERule],
    before_type_counts: Dict[str, int],
    validation: ValidationReport,
    stats: Dict[str, int],
    exported_zip_path: str = "",
) -> str:
    """Genera un informe HTML corporativo limpio, sin dependencias externas y listo para imprimir a PDF."""
    now_str = dt.datetime.now().strftime("%d/%m/%Y %H:%M")

    # 1. Tabla comparativa Antes vs Después
    all_types = sorted(set(before_type_counts.keys()) | set(validation.device_counts.keys()))
    comp_rows_html = []
    for tc in all_types:
        b = before_type_counts.get(tc, 0)
        a = validation.device_counts.get(tc, 0)
        diff = a - b
        diff_str = f"+{diff}" if diff > 0 else str(diff)
        diff_cls = "pos" if diff > 0 else ("neg" if diff < 0 else "zero")
        desc = TYPE_DESCRIPTIONS.get(tc, "")
        comp_rows_html.append(
            f"<tr><td><code>{_esc(tc)}</code></td><td>{_esc(desc)}</td>"
            f"<td class='num'>{b}</td><td class='num'><strong>{a}</strong></td>"
            f"<td class='num {diff_cls}'>{diff_str}</td></tr>"
        )

    # 2. Tabla de cambios aplicados por dispositivo
    changed_devs = [r for r in cross_rows if r.needs_type_change or r.needs_label_change]
    review_devs = [r for r in cross_rows if "Revisar" in r.note and r not in changed_devs]
    dev_rows_html = []
    for r in changed_devs:
        dev_rows_html.append(
            f"<tr><td><code>{_esc(r.address_code)}</code></td>"
            f"<td>{_esc(r.id3k_type or '—')}</td>"
            f"<td><code>{_esc(r.clss_type)}</code> &rarr; <strong><code>{_esc(r.target_type)}</code></strong></td>"
            f"<td>{_esc(r.clss_label)}</td>"
            f"<td><strong>{_esc(r.target_label)}</strong></td>"
            f"<td>{_esc(r.clss_zone)}</td>"
            f"<td>{_esc(r.note)}</td></tr>"
        )
    if not dev_rows_html:
        dev_rows_html.append("<tr><td colspan='7' class='muted'>No se aplicaron cambios individuales de tipo o etiqueta.</td></tr>")

    review_rows_html = []
    for r in review_devs:
        review_rows_html.append(
            f"<tr><td><code>{_esc(r.address_code)}</code></td>"
            f"<td>{_esc(r.id3k_type)}</td><td><code>{_esc(r.clss_type)}</code></td>"
            f"<td>{_esc(r.target_label)}</td><td>{_esc(r.note)}</td></tr>"
        )

    # 3. Zonas modificadas
    changed_zones = [z for z in zone_rows if z.needs_label_change]
    zone_rows_html = []
    for z in changed_zones:
        zone_rows_html.append(
            f"<tr><td>{_esc(z.zone_kind)}</td><td>{_esc(z.zone_id)}</td>"
            f"<td>{_esc(z.clss_label)}</td><td><strong>{_esc(z.target_label)}</strong></td>"
            f"<td class='num'>{z.point_count}</td></tr>"
        )

    # 4. Auditoría C&E
    id3k_to_clss: Dict[int, List[int]] = {}
    for cr in clss_ce_rules:
        for ref in cr.id3k_refs:
            id3k_to_clss.setdefault(ref, []).append(cr.rule_number)
    total_id3k_ce = len(id3k.cbe_rules) if id3k else 0
    covered_id3k_ce = sum(1 for r in (id3k.cbe_rules if id3k else []) if r.rule_id in id3k_to_clss)

    # 5. Comprobaciones de validación
    val_rows_html = []
    for chk in validation.checks:
        if chk.ok:
            badge = "<span class='badge ok'>OK</span>"
        elif chk.severity == "warning":
            badge = "<span class='badge warn'>AVISO</span>"
        else:
            badge = "<span class='badge err'>ERROR</span>"
        val_rows_html.append(
            f"<tr><td>{badge}</td><td><strong>{_esc(chk.category)}</strong></td><td>{_esc(chk.message)}</td></tr>"
        )

    overall_badge = (
        "<span class='badge ok'>VALIDADO — APTO PARA IMPORTAR EN CLSS</span>"
        if validation.passed
        else f"<span class='badge err'>CON {validation.error_count} ERROR(ES) — REVISAR</span>"
    )
    sc = validation.summary_counts

    doc_html = f"""<!DOCTYPE html>
<html lang="es">
<head>
<meta charset="utf-8">
<title>Informe de Migración ID3000 → Inspire E10 — {_esc(site_name or (id3k.panel_name if id3k else ''))}</title>
<style>
  body {{ font-family: 'Segoe UI', Arial, sans-serif; color: #1f2937; margin: 28px; line-height: 1.45; }}
  h1 {{ color: #0f2b52; margin-bottom: 4px; font-size: 22px; }}
  h2 {{ color: #1a3c6e; border-bottom: 2px solid #d1dce8; padding-bottom: 4px; margin-top: 26px; font-size: 16px; page-break-after: avoid; }}
  .meta {{ font-size: 13px; color: #4b5563; margin-bottom: 18px; }}
  .cards {{ display: grid; grid-template-columns: repeat(5, 1fr); gap: 10px; margin: 14px 0 20px; }}
  .card {{ background: #f3f6fa; border: 1px solid #d7e0ea; border-radius: 6px; padding: 10px 12px; }}
  .card .k {{ font-size: 11px; text-transform: uppercase; color: #4b5563; }}
  .card .v {{ font-size: 22px; font-weight: 700; color: #0f2b52; margin-top: 2px; }}
  table {{ width: 100%; border-collapse: collapse; margin-top: 8px; font-size: 12.5px; }}
  th, td {{ border: 1px solid #d1d5db; padding: 6px 8px; text-align: left; vertical-align: top; }}
  th {{ background: #e8eef6; color: #0f2b52; font-weight: 600; }}
  tr:nth-child(even) {{ background: #fafbfc; }}
  .num {{ text-align: right; }}
  .pos {{ color: #15803d; font-weight: 600; }}
  .neg {{ color: #b91c1c; font-weight: 600; }}
  .zero {{ color: #6b7280; }}
  .muted {{ color: #6b7280; font-style: italic; text-align: center; }}
  code {{ background: #eef2f6; padding: 1px 4px; border-radius: 3px; font-family: Consolas, monospace; font-size: 12px; }}
  .badge {{ display: inline-block; padding: 2px 8px; border-radius: 4px; font-weight: 700; font-size: 11px; }}
  .badge.ok {{ background: #dcfce7; color: #166534; }}
  .badge.warn {{ background: #fef3c7; color: #92400e; }}
  .badge.err {{ background: #fee2e2; color: #991b1b; }}
  .footer {{ margin-top: 28px; font-size: 11px; color: #6b7280; border-top: 1px solid #e5e7eb; padding-top: 8px; }}
  @media print {{
    body {{ margin: 12mm; }}
    .card {{ break-inside: avoid; }}
    tr {{ break-inside: avoid; }}
  }}
</style>
</head>
<body>
  <h1>Informe Técnico de Migración: Notifier ID3000 &rarr; Inspire E10 (OPAL)</h1>
  <div class="meta">
    <strong>Fecha:</strong> {now_str} &nbsp;|&nbsp;
    <strong>Sitio CLSS:</strong> {_esc(site_name or '—')} &nbsp;|&nbsp;
    <strong>Central ID3000:</strong> {_esc(f"{id3k.panel_name} (Panel #{id3k.panel_id}, {id3k.signature})" if id3k else 'No cargada')}<br>
    <strong>Origen CLSS:</strong> <code>{_esc(os.path.basename(clss_source_path))}</code> &nbsp;|&nbsp;
    <strong>Paquete generado:</strong> <code>{_esc(os.path.basename(exported_zip_path) if exported_zip_path else '(Simulación previa)')}</code> &nbsp;|&nbsp;
    <strong>Estado:</strong> {overall_badge}
  </div>

  <div class="cards">
    <div class="card"><div class="k">Total Equipos</div><div class="v">{sc.get('total', 0)}</div></div>
    <div class="card"><div class="k">Detectores</div><div class="v">{sc.get('detectores', 0)}</div></div>
    <div class="card"><div class="k">Sirenas / Flash OPAL</div><div class="v">{sc.get('sirenas_wsf', 0)}</div></div>
    <div class="card"><div class="k">Pulsadores M700KAC</div><div class="v">{sc.get('pulsadores_kac', 0)}</div></div>
    <div class="card"><div class="k">Otros Módulos</div><div class="v">{sc.get('otros_modulos', 0)}</div></div>
  </div>

  <h2>1. Resumen de Transformaciones y Validación XML/JSON</h2>
  <p style="font-size:13px;">
    Lazos pasados a OPAL: <strong>{stats.get('loops_opal', 0)}</strong> &nbsp;|&nbsp;
    Pulsadores convertidos: <strong>{stats.get('converted_mcp', 0)}</strong> &nbsp;|&nbsp;
    Sirenas/Flash convertidas: <strong>{stats.get('converted_wsf', 0)}</strong> &nbsp;|&nbsp;
    Otras conversiones: <strong>{stats.get('converted_other', 0)}</strong> &nbsp;|&nbsp;
    Etiquetas modificadas: <strong>{stats.get('labels_updated', 0)}</strong> &nbsp;|&nbsp;
    Zonas renombradas: <strong>{stats.get('zones_updated', 0)}</strong> &nbsp;|&nbsp;
    Reglas C&amp;E CLSS: <strong>{len(clss_ce_rules)}</strong> (ID3000 referenciadas: {covered_id3k_ce}/{total_id3k_ce})
  </p>
  <table>
    <thead><tr><th style="width:90px;">Estado</th><th style="width:200px;">Comprobación</th><th>Resultado</th></tr></thead>
    <tbody>{''.join(val_rows_html)}</tbody>
  </table>

  <h2>2. Comparativa de Dispositivos (Antes vs. Después)</h2>
  <table>
    <thead><tr><th>Type Code</th><th>Descripción</th><th class="num">Antes</th><th class="num">Después</th><th class="num">Variación</th></tr></thead>
    <tbody>{''.join(comp_rows_html)}</tbody>
  </table>

  <h2>3. Detalle de Equipos Convertidos / Modificados ({len(changed_devs)})</h2>
  <table>
    <thead><tr><th>Dirección</th><th>Tipo ID3000</th><th>Cambio de Tipo</th><th>Etiqueta Anterior</th><th>Etiqueta Final</th><th>Zona CLSS</th><th>Observaciones</th></tr></thead>
    <tbody>{''.join(dev_rows_html)}</tbody>
  </table>

  {f'''<h2>4. Equipos Marcados para Revisión / Excluidos de Conversión ({len(review_devs)})</h2>
  <table>
    <thead><tr><th>Dirección</th><th>Tipo ID3000</th><th>Tipo Mantenido</th><th>Etiqueta</th><th>Motivo</th></tr></thead>
    <tbody>{''.join(review_rows_html)}</tbody>
  </table>''' if review_rows_html else ''}

  {f'''<h2>5. Zonas Renombradas ({len(changed_zones)})</h2>
  <table>
    <thead><tr><th>Tipo</th><th>Nº</th><th>Nombre Anterior</th><th>Nombre Final</th><th class="num">Puntos</th></tr></thead>
    <tbody>{''.join(zone_rows_html)}</tbody>
  </table>''' if zone_rows_html else ''}

  <div class="footer">
    Generado automáticamente por <strong>Notifier ID3000 &rarr; Inspire E10 Migrator v{__version__}</strong> el {now_str}.
  </div>
</body>
</html>
"""

    out_abs = os.path.abspath(output_path)
    os.makedirs(os.path.dirname(out_abs), exist_ok=True)
    with open(out_abs, "w", encoding="utf-8") as f:
        f.write(doc_html)
    return out_abs
