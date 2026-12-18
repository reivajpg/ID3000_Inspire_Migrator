# Notifier ID3000 → Inspire E10 (OPAL) Migrator

[![CI & Build Windows EXE](https://github.com/reivajpg/ID3000_Inspire_Migrator/actions/workflows/ci.yml/badge.svg)](https://github.com/reivajpg/ID3000_Inspire_Migrator/actions/workflows/ci.yml)
[![Latest Release](https://img.shields.io/github/v/release/reivajpg/ID3000_Inspire_Migrator)](https://github.com/reivajpg/ID3000_Inspire_Migrator/releases)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-3776AB.svg)](https://www.python.org/)

> **Language:** **English** | **[Español](README.es.md)**

Standalone Windows desktop tool (Python / Tkinter, zero runtime third-party dependencies) designed for fire-detection engineering teams migrating legacy **Notifier ID3000 / ID2000** panels (`.mdb` / `.XLS`) to **Notifier Inspire E10** via **Honeywell CLSS Configuration Tool** (`.zip` OPAL packages).

---

## Why This Tool?

When migrating legacy ID3000 panels using Honeywell's built-in migration import, loops often remain in legacy `CLIP` mode, manual call points (`PUL de Ala`) and monitor modules (`M. Monitor`) are both collapsed into generic `M710` modules, loop sounders (`SIRENA`) are imported as `M701` outputs without strobe channels, and several Cause & Effect (C&E) rules are dropped.

**ID3000 → Inspire E10 Migrator** bridges that gap by cross-referencing the original ID3000 database (`.mdb`) directly against the exported CLSS `.zip` configuration, automating OPAL upgrades while preserving **100% referential integrity** across `configuration.xml`, `labels.xml`, `<logical_hierarchy>`, and `CauseAndEffect.json`.

---

## Key Features (v1.1.0)

1. **Direct ID3000 `.mdb` Reader (Multi-Panel) & `.XLS` Fallback:**
   - Reads `tblDevices`, `tblZoneReference`, `tblLoopSettings`, `tblPanelHeader`, `tblInputCBERules`, and `tblOutputCBERules` via Windows OLEDB (`ACE 16/12` with automatic 32-bit `Jet 4.0` fallback).
   - Supports networked multi-panel databases (`PanelID > 1`) and alternative ID3000 Control Matrix `.XLS` exports.
2. **Smart Cross-Reference & Editable Mapping Rules (`config/default_mapping.json`):**
   - Extended OPAL / CLIP device catalog: `NFXI-OPT`, `NFXI-TDIFF`, `NFXI-SMT2`, `NFXI-TFIX58`, `NFXI-TFIX78`, `M700KAC`, `NFXI-WSF`, `NFXI-BSF`, `NFXI-WCF-WC`, `M710`, `M701`, and `M710-CZR`.
   - Automatically distinguishes real call points (`M700KAC`) from monitor modules (`M710`) and flags special outputs (e.g., indicator relays/override indicators) so they are not blindly converted to `NFXI-WSF`.
   - Editable exclusion keywords and default profiles (`sounder_profile_id`, `strobe_profile_id`) saved per user in `%APPDATA%\ID3000_Inspire_Migrator\`.
3. **Referential-Integrity OPAL Conversion Engine:**
   - Upgrades loops from `CLIP` to `OPAL` and preserves UTF-8 BOM, CRLF line endings, and native CLSS XML namespaces.
   - Reuses existing point `p4:uid` values so zones (`<logical_hierarchy>`), C&E rules (`configuration.xml` and `CauseAndEffect.json`), and `labels.xml` remain intact.
   - For dual-channel OPAL sounder/strobes (`NFXI-WSF` / `NFXI-BSF`), generates a unique 32-char hex UUID for `<strobe>`, assigns it to the same alarm `<p4:zone>`, injects missing alarm profiles (`2`/`3`), and copies its label into `labels.xml`.
   - Cleanly supports bidirectional reverts (e.g., `NFXI-WSF` → `M701`) without leaving orphaned `<strobe>` UIDs.
4. **Bulk Label Sanitization & Editable Zones:**
   - Normalize device labels in bulk (trim extra spaces, uppercase, remove `???`, fill blanks from ID3000, warn/truncate over max length).
   - Rename CLSS Detection/Alarm/Control zones individually or sync zone names from ID3000 `tblZoneReference` (updates both `configuration.xml` and `labels.xml`).
5. **Project Sessions, Excel CSV, Validation & HTML/PDF Migration Report:**
   - Save/reopen work-in-progress sessions (`.id3kmap.json`, `Ctrl+S` / `Ctrl+O`).
   - Export/import the full device cross-reference table as Excel-compatible CSV (`;` delimiter, UTF-8 BOM).
   - Built-in strict XML/JSON & UID integrity validator plus standalone printable **HTML Migration Report** (ready to Print to PDF for project handovers).

---

## Quick Start

### Option A — Portable Windows Executable (No Python required)

1. Download **`ID3000_Inspire_Migrator.exe`** from the [Releases](https://github.com/reivajpg/ID3000_Inspire_Migrator/releases) page.
2. Double-click to launch.

> **Note for `.mdb` reading:** On Windows, reading Access `.mdb` files uses either *Microsoft Access Database Engine (ACE 64-bit)* or built-in *Jet 4.0 (32-bit)*. If your PC lacks ACE/Access, you can install Microsoft Access Database Engine 2016 Redistributable or use the `.XLS` matrix fallback.

### Option B — Run from Source (Python 3.10+)

```powershell
# Double-click Iniciar_Migrador.bat, or run:
python main.py
```

### CLI Automation Mode

```powershell
python main.py --cli --mdb path\to\panel.mdb --zip path\to\configuration.zip --auto-propose --out path\to\configuration_OPAL.zip --report path\to\Migration_Report.html
```

---

## Building the Standalone `.exe`

The included build script creates an isolated `.venv-build` environment, runs the anonymized unit test suite, installs PyInstaller, and outputs `dist\ID3000_Inspire_Migrator.exe`:

```powershell
.\scripts\build_exe.ps1
```

## Running Unit Tests

All tests use synthetic, 100% anonymized XML/JSON fixtures (no customer data is stored in this repository):

```powershell
python -m unittest discover -s tests -v
```

---

## License

Licensed under the [MIT License](LICENSE).
