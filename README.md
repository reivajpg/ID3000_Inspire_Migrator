# Notifier ID3000 → Inspire E10 (OPAL) Migrator

Aplicación de escritorio en Python (sin dependencias externas en ejecución) para asistir a Oficina Técnica en la migración y actualización de proyectos desde **Notifier ID3000 (`.mdb` / `.XLS`)** hacia **Notifier Inspire E10 / Honeywell CLSS Configuration Tool (`.zip`)**.

## Inicio rápido (sin compilar)

- Haz **doble clic** en `Iniciar_Migrador.bat`.
- O desde consola:
  ```bat
  python main.py
  ```

## Funcionalidades principales (v1.1.0)

1. **Lectura directa ID3000 multi-panel (`.mdb`) y respaldo `.XLS`:**
   - Detecta automáticamente todas las centrales (`PanelID`) presentes en bases de datos ID3000 en red.
   - Permite cargar la exportación `.XLS` de Matriz de Control si no se dispone de `.mdb` o driver Access.
2. **Cruce inteligente y reglas corporativas editables (`config/default_mapping.json`):**
   - Catálogo OPAL/CLIP ampliado: `NFXI-OPT`, `NFXI-TDIFF`, `NFXI-SMT2`, `NFXI-TFIX58`, `NFXI-TFIX78`, `M700KAC`, `NFXI-WSF`, `NFXI-BSF`, `NFXI-WCF-WC`, `M710`, `M701`, `M710-CZR`.
   - Exclusiones editables desde **Herramientas → Editar reglas de mapeo** (guardadas en `%APPDATA%\ID3000_Inspire_Migrator\`).
   - Perfiles configurables (`sounder_profile_id`, `strobe_profile_id`) y carga asíncrona con barra de progreso.
3. **Limpieza masiva de etiquetas y edición de Zonas:**
   - Saneamiento en bloque (espacios sobrantes, mayúsculas, eliminación de `???`, rellenado desde ID3000, control de longitud máxima).
   - Renombrado individual o sincronización masiva de zonas CLSS desde `tblZoneReference` de ID3000 (actualiza `configuration.xml` y `labels.xml`).
4. **Sesiones guardables (`.id3kmap.json`) y CSV para Excel:**
   - Guarda/abre el trabajo en curso (`Ctrl+S` / `Ctrl+O`) para retomarlo más tarde o compartirlo.
5. **Validación integral e Informe Técnico HTML/PDF:**
   - Comprueba sintaxis XML/JSON, BOM UTF-8 + CRLF, unicidad de UIDs/IDs, `<logical_hierarchy>`, `<cause_effect>`, `CauseAndEffect.json`, `labels.xml` y longitud de etiquetas.
   - Genera un **Informe Técnico de Migración HTML** autónomo listo para imprimir a PDF en el dossier de obra.

## Pruebas unitarias (fixtures anonimizados)

```powershell
python -m unittest discover -s tests -v
```

## Compilar ejecutable único Windows (`.exe`)

El script crea un entorno virtual aislado (`.venv-build`), ejecuta los tests, instala PyInstaller y genera `dist\ID3000_Inspire_Migrator.exe`:

```powershell
.\scripts\build_exe.ps1
```

> **Nota:** Para máxima estabilidad con PyInstaller se recomienda Python 3.12 o 3.13 (el script lo detecta automáticamente si está instalado; también puedes indicar `-PythonExe C:\ruta\python.exe`). En GitHub Actions (`.github/workflows/ci.yml`), cualquier etiqueta `v*` compila y publica el `.exe` automáticamente en *Releases*.

## Inicializar y subir a Git

```powershell
# 1. Instalar Git for Windows si no está presente: https://git-scm.com/download/win
# 2. Inicializar repo limpio (verifica que no haya .mdb/.zip/.pdf de clientes) y crear commit v1.1.0:
.\scripts\init_git_repo.ps1 -RemoteUrl "https://github.com/<tu-org>/notifier-id3000-inspire-migrator.git"
# 3. Subir al remoto:
git push -u origin main --tags
```
