# Changelog

Todos los cambios relevantes de este proyecto se documentan en este archivo siguiendo [Semantic Versioning](https://semver.org/).

## [1.1.0] - 2026-12-18

### Añadido
- **Reglas de mapeo editables** (`config/default_mapping.json` + personalización por usuario en `%APPDATA%\ID3000_Inspire_Migrator\custom_mapping.json`).
- **Sesiones de proyecto guardables** (`.id3kmap.json`, atajos `Ctrl+S` / `Ctrl+O`) con equipos, zonas y perfiles.
- **Soporte Multi-Panel** en bases de datos `.mdb` de ID3000 (`PanelID > 1`) y lector alternativo de matrices **`.XLS`**.
- **Catálogo OPAL/CLIP ampliado:** `NFXI-TFIX58`, `NFXI-TFIX78`, `NFXI-BSF`, `NFXI-WCF-WC` y perfiles `sounder_profile_id` / `strobe_profile_id` configurables.
- **Edición y sincronización de Zonas** CLSS desde `tblZoneReference` de ID3000 (`configuration.xml` + `labels.xml`).
- **Saneamiento masivo de etiquetas** (espacios, mayúsculas, prefijos `???`, rellenado desde ID3000 y aviso de longitud máxima).
- **Informe Técnico de Migración HTML** autónomo e imprimible a PDF (`migrator/report_exporter.py`).
- **Carga asíncrona en segundo plano** con barra de progreso y log rotativo en `%APPDATA%`.
- **Suite de pruebas unitarias anonimizadas** (`tests/`) y scripts de empaquetado a `.exe` único con PyInstaller (`scripts/build_exe.ps1` + `migrator.spec`).

## [1.0.0] - 2026-12-04

### Añadido
- Lector directo de bases de datos Access `.mdb` de Notifier ID3000/ID2000 (equipos, tipos físicos reales, textos, zonas y matriz E/S).
- Motor DOM XML/JSON para paquetes `configuration.zip` de Honeywell CLSS Configuration Tool con preservación de BOM UTF-8, CRLF, espacios de nombres e integridad referencial de UIDs.
- Conversión masiva a OPAL (`M700KAC`, `NFXI-WSF` con generación automática de canal `<strobe>` y etiqueta, sensores `NFXI-*`).
- Validador completo de sintaxis XML/JSON, `<logical_hierarchy>`, `<cause_effect>`, `CauseAndEffect.json` y `labels.xml`.
- Interfaz gráfica de escritorio Tkinter/ttk con 5 pestañas y exportación/importación CSV.
