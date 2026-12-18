# Notifier ID3000 → Inspire E10 (OPAL) Migrator

[![CI & Build Windows EXE](https://github.com/reivajpg/ID3000_Inspire_Migrator/actions/workflows/ci.yml/badge.svg)](https://github.com/reivajpg/ID3000_Inspire_Migrator/actions/workflows/ci.yml)
[![Último Release](https://img.shields.io/github/v/release/reivajpg/ID3000_Inspire_Migrator)](https://github.com/reivajpg/ID3000_Inspire_Migrator/releases)
[![Licencia: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-3776AB.svg)](https://www.python.org/)

> **Idioma:** **[English](README.md)** | **Español**

Aplicación de escritorio portable para Windows (Python / Tkinter, sin dependencias externas en tiempo de ejecución) diseñada para Oficina Técnica en la migración y actualización de centrales **Notifier ID3000 / ID2000** (`.mdb` / `.XLS`) hacia **Notifier Inspire E10** mediante **Honeywell CLSS Configuration Tool** (paquetes `.zip` OPAL).

---

## ¿Por qué esta herramienta?

Al migrar centrales ID3000 con el importador oficial de Honeywell CLSS, es habitual que los lazos queden en protocolo `CLIP`, que los pulsadores (`PUL de Ala`) y módulos monitor (`M. Monitor`) se importen indistintamente como `M710`, que las sirenas de lazo (`SIRENA`) entren como salidas `M701` sin canal `strobe` y que se pierdan múltiples reglas de Matriz de Control (C&E).

**ID3000 → Inspire E10 Migrator** cruza directamente la base de datos original de la ID3000 (`.mdb`) con el paquete `.zip` exportado desde CLSS para automatizar la actualización a OPAL manteniendo **integridad referencial del 100 %** entre `configuration.xml`, `labels.xml`, `<logical_hierarchy>` y `CauseAndEffect.json`.

---

## Funcionalidades principales (v1.1.0)

1. **Lectura directa ID3000 multi-panel (`.mdb`) y respaldo `.XLS`:**
   - Lee `tblDevices`, `tblZoneReference`, `tblLoopSettings`, `tblPanelHeader`, `tblInputCBERules` y `tblOutputCBERules` vía OLEDB nativo de Windows (`ACE 16/12` con respaldo automático `Jet 4.0` 32-bit).
   - Soporta bases de datos con múltiples centrales en red (`PanelID > 1`) y la exportación alternativa `.XLS` de Matriz de Control de ID3000.
2. **Cruce inteligente y reglas corporativas editables (`config/default_mapping.json`):**
   - Catálogo OPAL/CLIP ampliado: `NFXI-OPT`, `NFXI-TDIFF`, `NFXI-SMT2`, `NFXI-TFIX58`, `NFXI-TFIX78`, `M700KAC`, `NFXI-WSF`, `NFXI-BSF`, `NFXI-WCF-WC`, `M710`, `M701` y `M710-CZR`.
   - Distingue automáticamente pulsadores reales (`M700KAC`) de módulos monitor (`M710`) y detecta salidas especiales (indicadores de anulación, relés, retenedores) para no convertirlos ciegamente en `NFXI-WSF`.
   - Palabras clave de exclusión y perfiles por defecto (`sounder_profile_id`, `strobe_profile_id`) editables desde **Herramientas → Editar reglas de mapeo** (guardados en `%APPDATA%\ID3000_Inspire_Migrator\`).
3. **Motor de conversión OPAL con integridad referencial estricta:**
   - Actualiza lazos de `CLIP` a `OPAL` preservando BOM UTF-8, saltos de línea CRLF y espacios de nombres nativos de CLSS.
   - Reutiliza los `p4:uid` originales de cada punto para no perder zonas (`<logical_hierarchy>`), reglas C&E (`configuration.xml` y `CauseAndEffect.json`) ni etiquetas (`labels.xml`).
   - En cada sirena/flash dual (`NFXI-WSF` / `NFXI-BSF`), genera automáticamente el canal `<strobe>` con UUID hexadecimal único de 32 caracteres, lo añade a la misma `<p4:zone>` de alarma, inyecta los perfiles `2`/`3` si faltan y copia su etiqueta en `labels.xml`.
   - Permite revertir conversiones (p. ej. `NFXI-WSF` → `M701`) limpiando automáticamente el canal `<strobe>` sin dejar huérfanos.
4. **Limpieza masiva de etiquetas y edición de Zonas:**
   - Saneamiento en bloque (espacios sobrantes, mayúsculas, eliminación de `???`, rellenado desde ID3000 y aviso/truncado por longitud máxima).
   - Renombrado individual o sincronización masiva de zonas de Detección/Alarma/Control desde `tblZoneReference` de ID3000 (actualiza `configuration.xml` y `labels.xml`).
5. **Sesiones guardables, CSV para Excel, Validación e Informe Técnico HTML/PDF:**
   - Guarda y reabre sesiones de trabajo (`.id3kmap.json`, `Ctrl+S` / `Ctrl+O`).
   - Exportación e importación de la tabla completa de cruce a CSV compatible con Excel (`;`, UTF-8 BOM).
   - Validador integral XML/JSON + **Informe Técnico de Migración HTML** autónomo listo para imprimir a PDF en el dossier de obra.

---

## Inicio rápido

### Opción A — Ejecutable portable de Windows (sin instalar Python)

1. Descarga **`ID3000_Inspire_Migrator.exe`** desde la sección [Releases](https://github.com/reivajpg/ID3000_Inspire_Migrator/releases).
2. Ejecútalo con doble clic.

> **Nota sobre archivos `.mdb`:** La lectura de bases de datos Access utiliza *Microsoft Access Database Engine (ACE 64-bit)* o *Jet 4.0 (32-bit)* integrado en Windows. Si el equipo no dispone de driver Access, puede instalarse *Microsoft Access Database Engine 2016 Redistributable* o usar la importación alternativa de matriz `.XLS`.

### Opción B — Ejecutar desde código fuente (Python 3.10+)

```powershell
# Doble clic en Iniciar_Migrador.bat, o bien:
python main.py
```

### Modo consola (CLI) para automatización

```powershell
python main.py --cli --mdb ruta\central.mdb --zip ruta\configuration.zip --auto-propose --out ruta\configuration_OPAL.zip --report ruta\Informe_Migracion.html
```

---

## Compilar ejecutable único Windows (`.exe`)

El script crea un entorno virtual aislado (`.venv-build`), ejecuta los tests unitarios anonimizados, instala PyInstaller y genera `dist\ID3000_Inspire_Migrator.exe`:

```powershell
.\scripts\build_exe.ps1
```

## Ejecutar pruebas unitarias

Todas las pruebas utilizan fixtures XML/JSON sintéticos y 100 % anonimizados (sin datos reales de clientes):

```powershell
python -m unittest discover -s tests -v
```

---

## Licencia

Distribuido bajo licencia [MIT](LICENSE).
