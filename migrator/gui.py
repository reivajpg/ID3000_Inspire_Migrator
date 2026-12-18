"""Interfaz gráfica de escritorio (Tkinter/ttk) para la herramienta de migración ID3000 -> Inspire E10."""

from __future__ import annotations

import csv
import os
import threading
import tkinter as tk
import webbrowser
from tkinter import filedialog, messagebox, simpledialog, ttk
from typing import Any, Dict, List, Optional, Tuple

from . import __version__
from .clss_engine import CLSSPackage
from .cross_reference import (
    apply_auto_proposals,
    build_cross_rows,
    build_zone_rows,
    clean_device_labels,
    export_rows_csv,
    import_rows_csv,
    sync_zone_labels_from_id3k,
)
from .id3000_reader import read_id3000_matrix_xls, read_id3000_mdb
from .models import (
    ALL_TARGET_TYPES,
    ConversionOptions,
    CrossDeviceRow,
    CrossZoneRow,
    ID3000Project,
    OPAL_MODULE_TYPES,
    OPAL_SENSOR_TYPES,
    TYPE_DESCRIPTIONS,
    ValidationReport,
)
from .report_exporter import generate_html_report
from .settings import (
    get_bundle_base_dir,
    get_logs_dir,
    load_mapping_config,
    load_project_session,
    load_user_prefs,
    reset_user_mapping_config,
    save_project_session,
    save_user_mapping_config,
    save_user_prefs,
    setup_logging,
)

LOGGER = setup_logging()


class EditDeviceDialog(tk.Toplevel):
    """Diálogo modal para editar tipo destino y etiqueta de un equipo concreto."""

    def __init__(self, parent: tk.Widget, row: CrossDeviceRow, max_len: int = 32) -> None:
        super().__init__(parent)
        self.title(f"Editar equipo {row.address_code}")
        self.resizable(False, False)
        self.transient(parent)
        self.grab_set()
        self.result: Optional[Tuple[str, str]] = None

        frm = ttk.Frame(self, padding=14)
        frm.grid(sticky="nsew")

        ttk.Label(frm, text="Dirección:", font=("Segoe UI", 9, "bold")).grid(row=0, column=0, sticky="w", pady=3)
        ttk.Label(frm, text=f"{row.address_code} ({'Módulo' if row.kind == 'M' else 'Detector'})").grid(row=0, column=1, sticky="w", pady=3, padx=(8, 0))

        ttk.Label(frm, text="ID3000 original:", font=("Segoe UI", 9, "bold")).grid(row=1, column=0, sticky="w", pady=3)
        ttk.Label(frm, text=f"{row.id3k_type or '—'} | {row.id3k_label or '—'}").grid(row=1, column=1, sticky="w", pady=3, padx=(8, 0))

        ttk.Label(frm, text="CLSS actual:", font=("Segoe UI", 9, "bold")).grid(row=2, column=0, sticky="w", pady=3)
        ttk.Label(frm, text=f"{row.clss_type or '—'} | {row.clss_label or '—'}").grid(row=2, column=1, sticky="w", pady=3, padx=(8, 0))

        ttk.Separator(frm, orient="horizontal").grid(row=3, column=0, columnspan=2, sticky="ew", pady=8)

        ttk.Label(frm, text="Tipo OPAL destino:", font=("Segoe UI", 9, "bold")).grid(row=4, column=0, sticky="w", pady=4)
        allowed = list(OPAL_MODULE_TYPES if row.kind == "M" else OPAL_SENSOR_TYPES)
        if row.clss_type and row.clss_type not in allowed:
            allowed.insert(0, row.clss_type)
        self.type_var = tk.StringVar(value=row.target_type or row.clss_type)
        cb = ttk.Combobox(frm, textvariable=self.type_var, values=allowed, state="readonly", width=26)
        cb.grid(row=4, column=1, sticky="w", pady=4, padx=(8, 0))

        self.desc_lbl = ttk.Label(frm, text=TYPE_DESCRIPTIONS.get(self.type_var.get(), ""), foreground="#444444")
        self.desc_lbl.grid(row=5, column=1, sticky="w", padx=(8, 0))
        cb.bind("<<ComboboxSelected>>", lambda _e: self.desc_lbl.config(text=TYPE_DESCRIPTIONS.get(self.type_var.get(), "")))

        ttk.Label(frm, text="Etiqueta destino:", font=("Segoe UI", 9, "bold")).grid(row=6, column=0, sticky="w", pady=6)
        self.lbl_var = tk.StringVar(value=row.target_label)
        ent = ttk.Entry(frm, textvariable=self.lbl_var, width=44)
        ent.grid(row=6, column=1, sticky="ew", pady=6, padx=(8, 0))

        self.len_lbl = ttk.Label(frm, text="", foreground="#444444")
        self.len_lbl.grid(row=7, column=1, sticky="w", padx=(8, 0))

        def _upd_len(*_a: object) -> None:
            n = len(self.lbl_var.get())
            color = "#b00020" if n > max_len else "#444444"
            self.len_lbl.config(text=f"Longitud: {n}/{max_len} caracteres", foreground=color)

        self.lbl_var.trace_add("write", _upd_len)
        _upd_len()

        if row.id3k_label:
            ttk.Button(
                frm,
                text="Usar etiqueta de ID3000",
                command=lambda: self.lbl_var.set(row.id3k_label),
            ).grid(row=8, column=1, sticky="w", padx=(8, 0), pady=(4, 4))

        btns = ttk.Frame(frm)
        btns.grid(row=9, column=0, columnspan=2, sticky="e", pady=(10, 0))
        ttk.Button(btns, text="Cancelar", command=self.destroy).pack(side="right", padx=(6, 0))
        ttk.Button(btns, text="Guardar", command=self._on_ok).pack(side="right")

        ent.focus_set()
        self.bind("<Return>", lambda _e: self._on_ok())
        self.bind("<Escape>", lambda _e: self.destroy())
        self.wait_window(self)

    def _on_ok(self) -> None:
        self.result = (self.type_var.get().strip(), self.lbl_var.get())
        self.destroy()


class CleanLabelsDialog(tk.Toplevel):
    """Diálogo modal para saneamiento masivo de etiquetas de equipos."""

    def __init__(self, parent: tk.Widget, default_max_len: int = 32) -> None:
        super().__init__(parent)
        self.title("Limpiar y normalizar etiquetas")
        self.resizable(False, False)
        self.transient(parent)
        self.grab_set()
        self.result: Optional[Dict[str, Any]] = None

        frm = ttk.Frame(self, padding=14)
        frm.grid(sticky="nsew")

        self.v_trim = tk.BooleanVar(value=True)
        self.v_upper = tk.BooleanVar(value=False)
        self.v_qmarks = tk.BooleanVar(value=False)
        self.v_fill = tk.BooleanVar(value=True)
        self.v_trunc = tk.BooleanVar(value=False)
        self.v_maxlen = tk.IntVar(value=default_max_len)

        ttk.Checkbutton(frm, text="Eliminar espacios al inicio/final y espacios dobles", variable=self.v_trim).grid(row=0, column=0, columnspan=2, sticky="w", pady=3)
        ttk.Checkbutton(frm, text="Rellenar etiquetas vacías usando el texto de ID3000", variable=self.v_fill).grid(row=1, column=0, columnspan=2, sticky="w", pady=3)
        ttk.Checkbutton(frm, text="Convertir todas las etiquetas a MAYÚSCULAS", variable=self.v_upper).grid(row=2, column=0, columnspan=2, sticky="w", pady=3)
        ttk.Checkbutton(frm, text="Quitar prefijos de duda ('???')", variable=self.v_qmarks).grid(row=3, column=0, columnspan=2, sticky="w", pady=3)

        row_tr = ttk.Frame(frm)
        row_tr.grid(row=4, column=0, columnspan=2, sticky="w", pady=4)
        ttk.Checkbutton(row_tr, text="Truncar etiquetas que superen longitud máxima:", variable=self.v_trunc).pack(side="left")
        ttk.Spinbox(row_tr, from_=16, to=64, textvariable=self.v_maxlen, width=5).pack(side="left", padx=6)

        btns = ttk.Frame(frm)
        btns.grid(row=5, column=0, columnspan=2, sticky="e", pady=(12, 0))
        ttk.Button(btns, text="Cancelar", command=self.destroy).pack(side="right", padx=(6, 0))
        ttk.Button(btns, text="Aplicar limpieza", command=self._on_ok).pack(side="right")

        self.bind("<Escape>", lambda _e: self.destroy())
        self.wait_window(self)

    def _on_ok(self) -> None:
        self.result = {
            "trim_spaces": self.v_trim.get(),
            "uppercase": self.v_upper.get(),
            "remove_question_marks": self.v_qmarks.get(),
            "fill_empty_from_id3k": self.v_fill.get(),
            "max_length": int(self.v_maxlen.get()) if self.v_trunc.get() else 0,
        }
        self.destroy()


class MappingRulesDialog(tk.Toplevel):
    """Editor sencillo de reglas corporativas de exclusión y perfiles por defecto."""

    def __init__(self, parent: tk.Widget, cfg: Dict[str, Any]) -> None:
        super().__init__(parent)
        self.title("Reglas de mapeo y exclusiones (personalizables)")
        self.resizable(False, False)
        self.transient(parent)
        self.grab_set()
        self.result: Optional[Dict[str, Any]] = None
        self._cfg = cfg

        frm = ttk.Frame(self, padding=14)
        frm.grid(sticky="nsew")

        ttk.Label(
            frm,
            text="Palabras clave que evitan convertir una SIRENA ID3000 en NFXI-WSF (separadas por comas):",
            font=("Segoe UI", 9, "bold"),
        ).grid(row=0, column=0, columnspan=2, sticky="w", pady=(0, 4))
        self.v_non_snd = tk.StringVar(value=", ".join(cfg.get("non_sounder_keywords") or []))
        ttk.Entry(frm, textvariable=self.v_non_snd, width=72).grid(row=1, column=0, columnspan=2, sticky="ew", pady=(0, 8))

        ttk.Label(
            frm,
            text="Marcadores de etiqueta para marcar 'Revisar' (separados por comas):",
            font=("Segoe UI", 9, "bold"),
        ).grid(row=2, column=0, columnspan=2, sticky="w", pady=(0, 4))
        self.v_markers = tk.StringVar(value=", ".join(cfg.get("review_label_markers") or []))
        ttk.Entry(frm, textvariable=self.v_markers, width=72).grid(row=3, column=0, columnspan=2, sticky="ew", pady=(0, 8))

        profs = cfg.get("default_profiles") or {}
        p_row = ttk.Frame(frm)
        p_row.grid(row=4, column=0, columnspan=2, sticky="w", pady=4)
        ttk.Label(p_row, text="Longitud máx. etiqueta (aviso):").pack(side="left")
        self.v_maxlen = tk.IntVar(value=int(cfg.get("max_label_length") or 32))
        ttk.Spinbox(p_row, from_=16, to=80, textvariable=self.v_maxlen, width=5).pack(side="left", padx=(4, 14))

        ttk.Label(p_row, text="Sounder Profile ID:").pack(side="left")
        self.v_snd_prof = tk.IntVar(value=int(profs.get("sounder_profile_id") or 2))
        ttk.Spinbox(p_row, from_=1, to=20, textvariable=self.v_snd_prof, width=4).pack(side="left", padx=(4, 14))

        ttk.Label(p_row, text="Strobe Profile ID:").pack(side="left")
        self.v_str_prof = tk.IntVar(value=int(profs.get("strobe_profile_id") or 3))
        ttk.Spinbox(p_row, from_=1, to=20, textvariable=self.v_str_prof, width=4).pack(side="left", padx=4)

        btns = ttk.Frame(frm)
        btns.grid(row=5, column=0, columnspan=2, sticky="ew", pady=(14, 0))
        ttk.Button(btns, text="Restaurar por defecto", command=self._on_reset).pack(side="left")
        ttk.Button(btns, text="Cancelar", command=self.destroy).pack(side="right", padx=(6, 0))
        ttk.Button(btns, text="Guardar reglas", command=self._on_save).pack(side="right")

        self.bind("<Escape>", lambda _e: self.destroy())
        self.wait_window(self)

    def _on_reset(self) -> None:
        if messagebox.askyesno("Restaurar", "¿Restaurar las reglas de mapeo a sus valores de fábrica?"):
            self.result = reset_user_mapping_config()
            self.destroy()

    def _on_save(self) -> None:
        new_cfg = dict(self._cfg)
        new_cfg["non_sounder_keywords"] = [x.strip() for x in self.v_non_snd.get().split(",") if x.strip()]
        new_cfg["review_label_markers"] = [x.strip() for x in self.v_markers.get().split(",") if x.strip()]
        new_cfg["max_label_length"] = int(self.v_maxlen.get())
        profs = dict(new_cfg.get("default_profiles") or {})
        profs["sounder_profile_id"] = int(self.v_snd_prof.get())
        profs["strobe_profile_id"] = int(self.v_str_prof.get())
        new_cfg["default_profiles"] = profs
        save_user_mapping_config(new_cfg)
        self.result = new_cfg
        self.destroy()


class MigratorApp(tk.Tk):
    """Aplicación principal de escritorio para migración/actualización ID3000 -> Inspire E10."""

    def __init__(self, initial_mdb: str = "", initial_zip: str = "", initial_xls: str = "") -> None:
        super().__init__()
        self.title(f"Notifier ID3000 → Inspire E10 (OPAL) | Herramienta de Migración v{__version__}")
        self.geometry("1380x860")
        self.minsize(1120, 720)
        icon_path = os.path.join(get_bundle_base_dir(), "assets", "app_icon.ico")
        if os.path.isfile(icon_path):
            try:
                self.iconbitmap(icon_path)
            except Exception:
                pass

        style = ttk.Style(self)
        for theme in ("vista", "xpnative", "clam"):
            if theme in style.theme_names():
                style.theme_use(theme)
                break
        style.configure("Treeview", rowheight=23, font=("Segoe UI", 9))
        style.configure("Treeview.Heading", font=("Segoe UI", 9, "bold"))
        style.configure("Header.TLabel", font=("Segoe UI", 12, "bold"), foreground="#0f2b52")

        # Reglas y preferencias persistentes
        self.mapping_cfg: Dict[str, Any] = load_mapping_config()
        self.user_prefs: Dict[str, Any] = load_user_prefs()
        profs = self.mapping_cfg.get("default_profiles") or {}

        # Variables de estado
        self.mdb_path_var = tk.StringVar(value=initial_mdb or self.user_prefs.get("last_mdb", ""))
        self.xls_path_var = tk.StringVar(value=initial_xls or self.user_prefs.get("last_xls", ""))
        self.zip_path_var = tk.StringVar(value=initial_zip or self.user_prefs.get("last_zip", ""))
        self.panel_choice_var = tk.StringVar(value="Auto (Panel 1)")
        self.force_opal_var = tk.BooleanVar(value=bool(self.user_prefs.get("force_opal", True)))
        self.snd_prof_var = tk.IntVar(value=int(profs.get("sounder_profile_id") or 2))
        self.str_prof_var = tk.IntVar(value=int(profs.get("strobe_profile_id") or 3))
        self.status_var = tk.StringVar(value="Listo. Selecciona el archivo .mdb/.XLS de ID3000 y/o el .zip de CLSS.")

        self.id3k_project: Optional[ID3000Project] = None
        self.clss_package: Optional[CLSSPackage] = None
        self.cross_rows: List[CrossDeviceRow] = []
        self.row_by_code: Dict[str, CrossDeviceRow] = {}
        self.zone_rows: List[CrossZoneRow] = []
        self.zone_by_uid: Dict[str, CrossZoneRow] = {}
        self.last_validation: Optional[ValidationReport] = None
        self.last_stats: Dict[str, int] = {}
        self.last_exported_zip: str = ""
        self.current_session_path: str = ""
        self._sort_reverse: Dict[str, bool] = {}
        self._busy = False

        self._build_menu()
        self._build_ui()

        if not self.mdb_path_var.get() and not self.zip_path_var.get():
            self._autodetect_workspace_files()

    # ------------------------------------------------------------------
    # Menú superior e interfaz
    # ------------------------------------------------------------------

    def _build_menu(self) -> None:
        mbar = tk.Menu(self)

        m_file = tk.Menu(mbar, tearoff=0)
        m_file.add_command(label="Abrir proyecto de migración (.id3kmap.json)...", command=self._action_open_session, accelerator="Ctrl+O")
        m_file.add_command(label="Guardar proyecto (.id3kmap.json)...", command=self._action_save_session, accelerator="Ctrl+S")
        m_file.add_separator()
        m_file.add_command(label="Seleccionar base de datos ID3000 (.mdb)...", command=self._browse_mdb)
        m_file.add_command(label="Seleccionar matriz ID3000 alternativa (.XLS)...", command=self._browse_xls)
        m_file.add_command(label="Seleccionar paquete CLSS (.zip)...", command=self._browse_zip)
        m_file.add_separator()
        m_file.add_command(label="Salir", command=self.destroy)
        mbar.add_cascade(label="Archivo", menu=m_file)

        m_tools = tk.Menu(mbar, tearoff=0)
        m_tools.add_command(label="Auto-proponer tipos OPAL desde ID3000", command=self._action_auto_propose)
        m_tools.add_command(label="Limpiar y normalizar etiquetas...", command=self._action_clean_labels)
        m_tools.add_command(label="Sincronizar nombres de zonas desde ID3000", command=lambda: self._action_sync_zones(only_empty=False))
        m_tools.add_separator()
        m_tools.add_command(label="Editar reglas de mapeo y exclusiones...", command=self._action_edit_mapping_rules)
        m_tools.add_command(label="Generar Informe de Migración (HTML/PDF)...", command=self._action_export_html_report)
        m_tools.add_separator()
        m_tools.add_command(label="Abrir carpeta de logs", command=self._action_open_logs_folder)
        mbar.add_cascade(label="Herramientas", menu=m_tools)

        self.config(menu=mbar)
        self.bind_all("<Control-o>", lambda _e: self._action_open_session())
        self.bind_all("<Control-s>", lambda _e: self._action_save_session())

    def _build_ui(self) -> None:
        top = ttk.Frame(self, padding=(12, 8, 12, 4))
        top.pack(fill="x")
        ttk.Label(
            top,
            text="Migrador / Actualizador Intermedio: Notifier ID3000 (.mdb / .XLS) ↔ Inspire E10 CLSS (.zip OPAL)",
            style="Header.TLabel",
        ).pack(side="left")

        self.nb = ttk.Notebook(self)
        self.nb.pack(fill="both", expand=True, padx=10, pady=(2, 6))

        self.tab_home = ttk.Frame(self.nb, padding=12)
        self.tab_devices = ttk.Frame(self.nb, padding=10)
        self.tab_zones = ttk.Frame(self.nb, padding=10)
        self.tab_ce = ttk.Frame(self.nb, padding=10)
        self.tab_export = ttk.Frame(self.nb, padding=12)

        self.nb.add(self.tab_home, text="  1. Proyecto y Resumen  ")
        self.nb.add(self.tab_devices, text="  2. Equipos (ID3000 ↔ CLSS)  ")
        self.nb.add(self.tab_zones, text="  3. Zonas (Editable)  ")
        self.nb.add(self.tab_ce, text="  4. Matriz C&E  ")
        self.nb.add(self.tab_export, text="  5. Validar, Exportar e Informe  ")

        self._build_tab_home()
        self._build_tab_devices()
        self._build_tab_zones()
        self._build_tab_ce()
        self._build_tab_export()

        # Barra de estado + progreso
        sbar = ttk.Frame(self, relief="sunken", padding=(8, 4))
        sbar.pack(fill="x", side="bottom")
        ttk.Label(sbar, textvariable=self.status_var).pack(side="left")
        self.progress = ttk.Progressbar(sbar, mode="indeterminate", length=180)
        self.progress.pack(side="right", padx=(8, 0))

    def _build_tab_home(self) -> None:
        fbox = ttk.LabelFrame(self.tab_home, text="Archivos de entrada y perfiles OPAL", padding=12)
        fbox.pack(fill="x", pady=(0, 10))
        fbox.columnconfigure(1, weight=1)

        ttk.Label(fbox, text="Base de datos ID3000 (.mdb):", font=("Segoe UI", 9, "bold")).grid(row=0, column=0, sticky="w", pady=3)
        ttk.Entry(fbox, textvariable=self.mdb_path_var).grid(row=0, column=1, sticky="ew", padx=8, pady=3)
        ttk.Button(fbox, text="Examinar .mdb...", command=self._browse_mdb).grid(row=0, column=2, pady=3)

        ttk.Label(fbox, text="Matriz ID3000 alternativa (.XLS):", font=("Segoe UI", 9)).grid(row=1, column=0, sticky="w", pady=3)
        ttk.Entry(fbox, textvariable=self.xls_path_var).grid(row=1, column=1, sticky="ew", padx=8, pady=3)
        ttk.Button(fbox, text="Examinar .XLS...", command=self._browse_xls).grid(row=1, column=2, pady=3)

        ttk.Label(fbox, text="Paquete CLSS Inspire E10 (.zip):", font=("Segoe UI", 9, "bold")).grid(row=2, column=0, sticky="w", pady=3)
        ttk.Entry(fbox, textvariable=self.zip_path_var).grid(row=2, column=1, sticky="ew", padx=8, pady=3)
        ttk.Button(fbox, text="Examinar .zip...", command=self._browse_zip).grid(row=2, column=2, pady=3)

        # Fila de panel y perfiles
        opts1 = ttk.Frame(fbox)
        opts1.grid(row=3, column=0, columnspan=3, sticky="ew", pady=(8, 4))
        ttk.Label(opts1, text="Central en .mdb:").pack(side="left")
        self.cb_panel = ttk.Combobox(opts1, textvariable=self.panel_choice_var, values=["Auto (Panel 1)"], state="readonly", width=26)
        self.cb_panel.pack(side="left", padx=(4, 14))
        self.cb_panel.bind("<<ComboboxSelected>>", lambda _e: self._on_panel_changed())

        ttk.Label(opts1, text="Perfil Sirena (sounder_profile_id):").pack(side="left")
        ttk.Spinbox(opts1, from_=1, to=20, textvariable=self.snd_prof_var, width=4).pack(side="left", padx=(4, 12))
        ttk.Label(opts1, text="Perfil Flash (strobe_profile_id):").pack(side="left")
        ttk.Spinbox(opts1, from_=1, to=20, textvariable=self.str_prof_var, width=4).pack(side="left", padx=(4, 14))
        ttk.Checkbutton(opts1, text="Forzar todos los lazos a protocolo OPAL", variable=self.force_opal_var).pack(side="left")

        # Fila de botones de carga / sesión
        opts2 = ttk.Frame(fbox)
        opts2.grid(row=4, column=0, columnspan=3, sticky="ew", pady=(6, 0))
        ttk.Button(opts2, text="Abrir proyecto (.id3kmap.json)...", command=self._action_open_session).pack(side="left", padx=(0, 6))
        ttk.Button(opts2, text="Guardar proyecto...", command=self._action_save_session).pack(side="left", padx=(0, 6))
        ttk.Button(opts2, text="Reglas de mapeo...", command=self._action_edit_mapping_rules).pack(side="left")

        self.btn_load_auto = ttk.Button(
            opts2,
            text="  Cargar + Auto-proponer OPAL  ",
            command=lambda: self._load_and_cross_async(auto_propose=True),
        )
        self.btn_load_auto.pack(side="right", padx=(8, 0))
        self.btn_load = ttk.Button(
            opts2,
            text="Cargar y Cruzar Datos",
            command=lambda: self._load_and_cross_async(auto_propose=False),
        )
        self.btn_load.pack(side="right")

        cards = ttk.Frame(self.tab_home)
        cards.pack(fill="both", expand=True)
        cards.columnconfigure(0, weight=1)
        cards.columnconfigure(1, weight=1)
        cards.rowconfigure(0, weight=1)

        left_card = ttk.LabelFrame(cards, text="Resumen ID3000 (.mdb / .XLS)", padding=10)
        left_card.grid(row=0, column=0, sticky="nsew", padx=(0, 6))
        self.txt_id3k_summary = tk.Text(left_card, wrap="word", font=("Consolas", 9), state="disabled", bg="#f9fafc")
        self.txt_id3k_summary.pack(fill="both", expand=True)

        right_card = ttk.LabelFrame(cards, text="Resumen CLSS Inspire E10 (.zip)", padding=10)
        right_card.grid(row=0, column=1, sticky="nsew", padx=(6, 0))
        self.txt_clss_summary = tk.Text(right_card, wrap="word", font=("Consolas", 9), state="disabled", bg="#f9fafc")
        self.txt_clss_summary.pack(fill="both", expand=True)

    def _build_tab_devices(self) -> None:
        flt = ttk.LabelFrame(self.tab_devices, text="Filtros de visualización", padding=8)
        flt.pack(fill="x", pady=(0, 6))

        self.flt_loop = tk.StringVar(value="Todos")
        self.flt_kind = tk.StringVar(value="Todos")
        self.flt_id3k_type = tk.StringVar(value="Todos")
        self.flt_status = tk.StringVar(value="Todos")
        self.flt_search = tk.StringVar(value="")

        ttk.Label(flt, text="Lazo:").pack(side="left")
        self.cb_flt_loop = ttk.Combobox(flt, textvariable=self.flt_loop, values=["Todos"], state="readonly", width=10)
        self.cb_flt_loop.pack(side="left", padx=(4, 10))

        ttk.Label(flt, text="Categoría:").pack(side="left")
        cb_k = ttk.Combobox(flt, textvariable=self.flt_kind, values=["Todos", "Detectores", "Módulos"], state="readonly", width=12)
        cb_k.pack(side="left", padx=(4, 10))

        ttk.Label(flt, text="Tipo ID3000:").pack(side="left")
        self.cb_flt_id3k = ttk.Combobox(flt, textvariable=self.flt_id3k_type, values=["Todos"], state="readonly", width=16)
        self.cb_flt_id3k.pack(side="left", padx=(4, 10))

        ttk.Label(flt, text="Estado:").pack(side="left")
        cb_st = ttk.Combobox(
            flt,
            textvariable=self.flt_status,
            values=["Todos", "Con cambios pendientes", "Requiere revisión", "Etiqueta larga", "Sin cambios (OK)", "Solo en uno"],
            state="readonly",
            width=21,
        )
        cb_st.pack(side="left", padx=(4, 10))

        ttk.Label(flt, text="Buscar:").pack(side="left")
        ttk.Entry(flt, textvariable=self.flt_search, width=22).pack(side="left", padx=(4, 6), fill="x", expand=True)
        ttk.Button(flt, text="Limpiar", command=self._clear_device_filters).pack(side="left")

        for w in (self.cb_flt_loop, cb_k, self.cb_flt_id3k, cb_st):
            w.bind("<<ComboboxSelected>>", lambda _e: self._refresh_devices_table())
        self.flt_search.trace_add("write", lambda *_a: self._refresh_devices_table())

        bar = ttk.Frame(self.tab_devices)
        bar.pack(fill="x", pady=(0, 6))

        ttk.Button(bar, text="Auto-proponer OPAL", command=self._action_auto_propose).pack(side="left", padx=(0, 8))

        ttk.Label(bar, text="Cambiar seleccionados a:").pack(side="left")
        self.bulk_type_var = tk.StringVar(value="M700KAC")
        ttk.Combobox(bar, textvariable=self.bulk_type_var, values=list(ALL_TARGET_TYPES), state="readonly", width=13).pack(side="left", padx=4)
        ttk.Button(bar, text="Aplicar tipo", command=self._action_bulk_type).pack(side="left", padx=(0, 8))

        ttk.Button(bar, text="Copiar etiqueta ID3000", command=self._action_copy_id3k_labels).pack(side="left", padx=(0, 6))
        ttk.Button(bar, text="Limpiar etiquetas...", command=self._action_clean_labels).pack(side="left", padx=(0, 6))
        ttk.Button(bar, text="Revertir seleccionados", command=self._action_revert_selected).pack(side="left", padx=(0, 8))

        ttk.Button(bar, text="Importar CSV...", command=self._action_import_csv).pack(side="right", padx=(6, 0))
        ttk.Button(bar, text="Exportar CSV...", command=self._action_export_csv).pack(side="right")

        cols = (
            "addr", "id3k_type", "id3k_label", "id3k_zone",
            "clss_type", "clss_label", "clss_zone",
            "target_type", "target_label", "status", "note",
        )
        headings = {
            "addr": "Dirección", "id3k_type": "ID3000 Tipo", "id3k_label": "ID3000 Etiqueta",
            "id3k_zone": "ID3000 Zona", "clss_type": "CLSS Actual", "clss_label": "CLSS Etiqueta",
            "clss_zone": "CLSS Zona", "target_type": "Destino OPAL", "target_label": "Destino Etiqueta",
            "status": "Estado", "note": "Observaciones",
        }
        widths = {
            "addr": 92, "id3k_type": 95, "id3k_label": 175, "id3k_zone": 130,
            "clss_type": 86, "clss_label": 175, "clss_zone": 145,
            "target_type": 95, "target_label": 175, "status": 135, "note": 210,
        }

        tbl_frame = ttk.Frame(self.tab_devices)
        tbl_frame.pack(fill="both", expand=True)

        self.tree_devs = ttk.Treeview(tbl_frame, columns=cols, show="headings", selectmode="extended")
        for c in cols:
            self.tree_devs.heading(c, text=headings[c], command=lambda col=c: self._sort_tree(self.tree_devs, col))
            self.tree_devs.column(c, width=widths[c], minwidth=65, stretch=False)

        self.tree_devs.tag_configure("ok", background="#ffffff")
        self.tree_devs.tag_configure("changed", background="#fff6d6")
        self.tree_devs.tag_configure("review", background="#dceeff")
        self.tree_devs.tag_configure("missing", background="#ffe2e2")

        vsb = ttk.Scrollbar(tbl_frame, orient="vertical", command=self.tree_devs.yview)
        hsb = ttk.Scrollbar(tbl_frame, orient="horizontal", command=self.tree_devs.xview)
        self.tree_devs.configure(yscrollcommand=vsb.set, xscrollcommand=hsb.set)

        self.tree_devs.grid(row=0, column=0, sticky="nsew")
        vsb.grid(row=0, column=1, sticky="ns")
        hsb.grid(row=1, column=0, sticky="ew")
        tbl_frame.rowconfigure(0, weight=1)
        tbl_frame.columnconfigure(0, weight=1)

        self.tree_devs.bind("<Double-1>", self._on_device_double_click)

        self.lbl_dev_footer = ttk.Label(self.tab_devices, text="Doble clic sobre una fila para editar manualmente tipo OPAL o etiqueta. Selección múltiple con Shift/Ctrl.")
        self.lbl_dev_footer.pack(anchor="w", pady=(5, 0))

    def _build_tab_zones(self) -> None:
        bar = ttk.Frame(self.tab_zones)
        bar.pack(fill="x", pady=(0, 6))
        ttk.Button(bar, text="Sincronizar todas las zonas desde ID3000", command=lambda: self._action_sync_zones(only_empty=False)).pack(side="left", padx=(0, 6))
        ttk.Button(bar, text="Rellenar solo zonas CLSS vacías", command=lambda: self._action_sync_zones(only_empty=True)).pack(side="left", padx=(0, 6))
        ttk.Button(bar, text="Revertir nombres de zonas", command=self._action_revert_zones).pack(side="left")
        ttk.Label(bar, text="Doble clic sobre una zona CLSS (derecha) para renombrarla.", foreground="#444444").pack(side="right")

        paned = ttk.PanedWindow(self.tab_zones, orient="horizontal")
        paned.pack(fill="both", expand=True)

        f_left = ttk.LabelFrame(paned, text="Zonas ID3000 (tblZoneReference)", padding=6)
        f_right = ttk.LabelFrame(paned, text="Zonas CLSS Inspire E10 (doble clic para editar etiqueta)", padding=6)
        paned.add(f_left, weight=2)
        paned.add(f_right, weight=3)

        self.tree_z_id3k = ttk.Treeview(f_left, columns=("zid", "cat", "desc", "cnt"), show="headings")
        for c, t, w in (("zid", "Zona", 60), ("cat", "Cat.", 75), ("desc", "Descripción ID3000", 250), ("cnt", "Equipos", 65)):
            self.tree_z_id3k.heading(c, text=t)
            self.tree_z_id3k.column(c, width=w)
        vs1 = ttk.Scrollbar(f_left, orient="vertical", command=self.tree_z_id3k.yview)
        self.tree_z_id3k.configure(yscrollcommand=vs1.set)
        self.tree_z_id3k.pack(side="left", fill="both", expand=True)
        vs1.pack(side="right", fill="y")

        self.tree_z_clss = ttk.Treeview(f_right, columns=("kind", "zid", "clss_lbl", "target_lbl", "id3k_lbl", "cnt"), show="headings")
        for c, t, w in (
            ("kind", "Tipo", 88),
            ("zid", "Nº", 45),
            ("clss_lbl", "Etiqueta Actual", 180),
            ("target_lbl", "Etiqueta Destino", 190),
            ("id3k_lbl", "Ref. ID3000", 160),
            ("cnt", "Puntos", 60),
        ):
            self.tree_z_clss.heading(c, text=t)
            self.tree_z_clss.column(c, width=w)
        self.tree_z_clss.tag_configure("changed", background="#fff6d6")
        self.tree_z_clss.bind("<Double-1>", self._on_zone_double_click)
        vs2 = ttk.Scrollbar(f_right, orient="vertical", command=self.tree_z_clss.yview)
        self.tree_z_clss.configure(yscrollcommand=vs2.set)
        self.tree_z_clss.pack(side="left", fill="both", expand=True)
        vs2.pack(side="right", fill="y")

    def _build_tab_ce(self) -> None:
        top = ttk.Frame(self.tab_ce)
        top.pack(fill="x", pady=(0, 6))
        ttk.Label(top, text="Filtrar reglas C&E:").pack(side="left")
        self.ce_search_var = tk.StringVar()
        ttk.Entry(top, textvariable=self.ce_search_var, width=32).pack(side="left", padx=6)
        self.ce_search_var.trace_add("write", lambda *_a: self._refresh_ce_tables())
        ttk.Button(top, text="Exportar auditoría C&E a CSV...", command=self._action_export_ce_csv).pack(side="right")

        paned = ttk.PanedWindow(self.tab_ce, orient="vertical")
        paned.pack(fill="both", expand=True)

        f_top = ttk.LabelFrame(paned, text="Matriz de Control original ID3000 (tblInputCBERules + tblOutputCBERules / .XLS)", padding=6)
        f_bot = ttk.LabelFrame(paned, text="Reglas Causa-Efecto actuales en CLSS (CauseAndEffect.json)", padding=6)
        paned.add(f_top, weight=3)
        paned.add(f_bot, weight=2)

        self.tree_ce_id3k = ttk.Treeview(f_top, columns=("rid", "in", "delay", "out", "mode", "mapped"), show="headings")
        for c, t, w in (
            ("rid", "ID3K #", 65), ("in", "Evento de Entrada", 320), ("delay", "Retardo", 75),
            ("out", "Evento de Salida", 340), ("mode", "Modo", 65), ("mapped", "Estado en CLSS", 190),
        ):
            self.tree_ce_id3k.heading(c, text=t)
            self.tree_ce_id3k.column(c, width=w)
        self.tree_ce_id3k.tag_configure("mapped", background="#e6f7e6")
        self.tree_ce_id3k.tag_configure("unmapped", background="#fff2e0")
        vs1 = ttk.Scrollbar(f_top, orient="vertical", command=self.tree_ce_id3k.yview)
        self.tree_ce_id3k.configure(yscrollcommand=vs1.set)
        self.tree_ce_id3k.pack(side="left", fill="both", expand=True)
        vs1.pack(side="right", fill="y")

        self.tree_ce_clss = ttk.Treeview(f_bot, columns=("rnum", "name", "ins", "outs"), show="headings")
        for c, t, w in (("rnum", "CLSS #", 65), ("name", "Nombre Regla CLSS", 320), ("ins", "Entradas", 320), ("outs", "Salidas", 360)):
            self.tree_ce_clss.heading(c, text=t)
            self.tree_ce_clss.column(c, width=w)
        vs2 = ttk.Scrollbar(f_bot, orient="vertical", command=self.tree_ce_clss.yview)
        self.tree_ce_clss.configure(yscrollcommand=vs2.set)
        self.tree_ce_clss.pack(side="left", fill="both", expand=True)
        vs2.pack(side="right", fill="y")

    def _build_tab_export(self) -> None:
        bar = ttk.Frame(self.tab_export)
        bar.pack(fill="x", pady=(0, 10))

        ttk.Button(bar, text="  1. Simular cambios y Validar integridad XML/JSON  ", command=self._action_validate_preview).pack(side="left", padx=(0, 10))
        ttk.Button(bar, text="  2. Generar y Guardar .ZIP OPAL actualizado...  ", command=self._action_export_zip).pack(side="left", padx=(0, 10))
        ttk.Button(bar, text="  3. Generar Informe de Migración (HTML/PDF)...  ", command=self._action_export_html_report).pack(side="left")

        self.lbl_val_banner = ttk.Label(
            self.tab_export,
            text="Pulsa 'Simular cambios y Validar' para comprobar integridad referencial, UIDs, zonas y conteos.",
            font=("Segoe UI", 10, "bold"),
        )
        self.lbl_val_banner.pack(anchor="w", pady=(0, 8))

        self.txt_validation = tk.Text(self.tab_export, wrap="word", font=("Consolas", 10), state="disabled", bg="#f9fafc")
        self.txt_validation.pack(fill="both", expand=True)

    # ------------------------------------------------------------------
    # Autodetección, selección y carga asíncrona con threading
    # ------------------------------------------------------------------

    def _autodetect_workspace_files(self) -> None:
        """Detecta de forma genérica un .mdb y un configuration.zip en la carpeta de trabajo si no hay historial."""
        cwd = os.getcwd()
        if not self.zip_path_var.get():
            cand_zip = os.path.join(cwd, "configuration.zip")
            if os.path.isfile(cand_zip):
                self.zip_path_var.set(cand_zip)
        if not self.mdb_path_var.get():
            try:
                for fn in sorted(os.listdir(cwd)):
                    if fn.lower().endswith(".mdb"):
                        self.mdb_path_var.set(os.path.join(cwd, fn))
                        break
            except OSError:
                pass

    def _browse_mdb(self) -> None:
        p = filedialog.askopenfilename(title="Seleccionar base de datos ID3000 (.mdb)", filetypes=[("Base de datos ID3000 (*.mdb)", "*.mdb"), ("Todos", "*.*")])
        if p:
            self.mdb_path_var.set(p)
            self.panel_choice_var.set("Auto (Panel 1)")

    def _browse_xls(self) -> None:
        p = filedialog.askopenfilename(title="Seleccionar matriz ID3000 (.XLS)", filetypes=[("Matriz ID3000 (*.xls)", "*.xls;*.XLS"), ("Todos", "*.*")])
        if p:
            self.xls_path_var.set(p)

    def _browse_zip(self) -> None:
        p = filedialog.askopenfilename(title="Seleccionar paquete CLSS (.zip)", filetypes=[("Paquete CLSS (*.zip)", "*.zip"), ("Todos", "*.*")])
        if p:
            self.zip_path_var.set(p)

    def _get_selected_panel_id(self) -> Optional[int]:
        txt = self.panel_choice_var.get().strip()
        if txt.startswith("Panel "):
            try:
                return int(txt.split()[1].rstrip(":"))
            except ValueError:
                return None
        return None

    def _on_panel_changed(self) -> None:
        if self.mdb_path_var.get().strip() and not self._busy:
            self._load_and_cross_async(auto_propose=False)

    def _set_busy(self, busy: bool, message: str = "") -> None:
        self._busy = busy
        state = "disabled" if busy else "normal"
        self.btn_load.config(state=state)
        self.btn_load_auto.config(state=state)
        self.config(cursor="watch" if busy else "")
        if busy:
            self.progress.start(12)
        else:
            self.progress.stop()
        if message:
            self.status_var.set(message)

    def _load_and_cross_async(self, auto_propose: bool = False, session_data: Optional[Dict[str, Any]] = None) -> None:
        if self._busy:
            return
        mdb_p = self.mdb_path_var.get().strip()
        xls_p = self.xls_path_var.get().strip()
        zip_p = self.zip_path_var.get().strip()
        if not mdb_p and not xls_p and not zip_p:
            messagebox.showwarning("Faltan archivos", "Selecciona al menos un archivo .mdb/.XLS de ID3000 o un .zip de CLSS.")
            return

        sel_pid = self._get_selected_panel_id()
        if session_data and session_data.get("panel_id") is not None:
            sel_pid = int(session_data["panel_id"])

        self._set_busy(True, "Leyendo archivos en segundo plano y cruzando configuración...")

        def _worker() -> None:
            try:
                id3k = None
                if mdb_p:
                    id3k = read_id3000_mdb(mdb_p, panel_id=sel_pid)
                elif xls_p:
                    id3k = read_id3000_matrix_xls(xls_p)
                clss = CLSSPackage(zip_p) if zip_p else None
                rows = build_cross_rows(id3k, clss, auto_propose=auto_propose, mapping_cfg=self.mapping_cfg)
                zrows = build_zone_rows(id3k, clss)
                self.after(0, lambda: self._on_load_complete(id3k, clss, rows, zrows, auto_propose, session_data))
            except Exception as exc:
                LOGGER.exception("Error cargando datos")
                self.after(0, lambda err=exc: self._on_load_error(err))

        threading.Thread(target=_worker, daemon=True).start()

    def _load_and_cross_sync(self, auto_propose: bool = False) -> None:
        """Versión síncrona útil para pruebas automatizadas sin bucle de eventos."""
        mdb_p = self.mdb_path_var.get().strip()
        xls_p = self.xls_path_var.get().strip()
        zip_p = self.zip_path_var.get().strip()
        id3k = read_id3000_mdb(mdb_p, panel_id=self._get_selected_panel_id()) if mdb_p else (read_id3000_matrix_xls(xls_p) if xls_p else None)
        clss = CLSSPackage(zip_p) if zip_p else None
        rows = build_cross_rows(id3k, clss, auto_propose=auto_propose, mapping_cfg=self.mapping_cfg)
        zrows = build_zone_rows(id3k, clss)
        self._on_load_complete(id3k, clss, rows, zrows, auto_propose, None)

    def _on_load_error(self, exc: Exception) -> None:
        self._set_busy(False, f"Error: {exc}")
        messagebox.showerror("Error al cargar archivos", str(exc))

    def _on_load_complete(
        self,
        id3k: Optional[ID3000Project],
        clss: Optional[CLSSPackage],
        rows: List[CrossDeviceRow],
        zrows: List[CrossZoneRow],
        auto_propose: bool,
        session_data: Optional[Dict[str, Any]],
    ) -> None:
        self.id3k_project = id3k
        self.clss_package = clss
        self.cross_rows = rows
        self.row_by_code = {r.address_code: r for r in rows}
        self.zone_rows = zrows
        self.zone_by_uid = {z.zone_uid: z for z in zrows}

        # Actualizar selector de paneles disponibles en .mdb
        if id3k and id3k.available_panels:
            panel_opts = [
                f"Panel {p.panel_id}: {p.panel_name} ({p.device_count} eq.)"
                for p in id3k.available_panels
            ]
            self.cb_panel["values"] = panel_opts
            cur_opt = next((o for o in panel_opts if o.startswith(f"Panel {id3k.panel_id}:")), panel_opts[0])
            self.panel_choice_var.set(cur_opt)

        # Aplicar overrides si venimos de abrir un proyecto .id3kmap.json
        if session_data:
            dev_ov: Dict[str, Dict[str, str]] = session_data.get("device_overrides") or {}
            for code, ov in dev_ov.items():
                r = self.row_by_code.get(code)
                if r:
                    if "target_type" in ov:
                        r.target_type = ov["target_type"]
                    if "target_label" in ov:
                        r.target_label = ov["target_label"]
                    if "note" in ov:
                        r.note = ov["note"]
            zone_ov: Dict[str, str] = session_data.get("zone_overrides") or {}
            for zuid, zlbl in zone_ov.items():
                zr = self.zone_by_uid.get(zuid)
                if zr:
                    zr.target_label = zlbl
            opts = session_data.get("options") or {}
            if "force_opal_loops" in opts:
                self.force_opal_var.set(bool(opts["force_opal_loops"]))
            if "sounder_profile_id" in opts:
                self.snd_prof_var.set(int(opts["sounder_profile_id"]))
            if "strobe_profile_id" in opts:
                self.str_prof_var.set(int(opts["strobe_profile_id"]))

        # Guardar preferencias de últimos archivos en %APPDATA%
        self.user_prefs.update({
            "last_mdb": self.mdb_path_var.get().strip(),
            "last_xls": self.xls_path_var.get().strip(),
            "last_zip": self.zip_path_var.get().strip(),
            "force_opal": self.force_opal_var.get(),
        })
        save_user_prefs(self.user_prefs)

        # Actualizar filtros
        loops = sorted({r.loop for r in self.cross_rows})
        self.cb_flt_loop["values"] = ["Todos"] + [f"Lazo {l}" for l in loops]
        self.flt_loop.set("Todos")

        id3k_types = sorted({r.id3k_type for r in self.cross_rows if r.id3k_type})
        self.cb_flt_id3k["values"] = ["Todos"] + id3k_types
        self.flt_id3k_type.set("Todos")

        self._refresh_summary_cards()
        self._refresh_devices_table()
        self._refresh_zones_tables()
        self._refresh_ce_tables()

        n_chg = sum(1 for r in self.cross_rows if r.needs_type_change or r.needs_label_change)
        n_zchg = sum(1 for z in self.zone_rows if z.needs_label_change)
        self._set_busy(
            False,
            f"Cargado correctamente: {len(self.cross_rows)} equipos cruzados | {n_chg} cambios de equipo | {n_zchg} zonas modificadas.",
        )
        if auto_propose:
            self.nb.select(self.tab_devices)

    # ------------------------------------------------------------------
    # Refresco de vistas
    # ------------------------------------------------------------------

    def _set_text_box(self, widget: tk.Text, content: str) -> None:
        widget.config(state="normal")
        widget.delete("1.0", "end")
        widget.insert("1.0", content)
        widget.config(state="disabled")

    def _refresh_summary_cards(self) -> None:
        if self.id3k_project:
            p = self.id3k_project
            by_phys: Dict[str, int] = {}
            for d in p.devices:
                k = f"{'Módulo' if d.is_module else 'Detector'}: {d.physical_dev_type}"
                by_phys[k] = by_phys.get(k, 0) + 1
            lines = [
                f"Archivo   : {os.path.basename(p.source_path)}",
                f"Central   : Panel #{p.panel_id} — {p.panel_name} ({p.signature})",
                f"Paneles BD: {len(p.available_panels) or 1}  |  Lazos: {p.num_loops}  |  OpalSwitch={p.opal_switch}",
                f"Equipos   : {len(p.devices)} ({sum(1 for d in p.devices if not d.is_module)} detectores, {sum(1 for d in p.devices if d.is_module)} módulos)",
                f"Zonas ref.: {len(p.zones)}",
                f"Reglas E/S: {len(p.cbe_rules)}",
                "",
                "Desglose por tipo físico en ID3000:",
            ]
            for k, v in sorted(by_phys.items()):
                lines.append(f"  - {k:<30}: {v:>3}")
            self._set_text_box(self.txt_id3k_summary, "\n".join(lines))
        else:
            self._set_text_box(self.txt_id3k_summary, "(Sin archivo .mdb / .XLS de ID3000 cargado)")

        if self.clss_package:
            info = self.clss_package.get_site_and_panel_info()
            devs = self.clss_package.get_devices()
            by_tc: Dict[str, int] = {}
            for d in devs:
                by_tc[d.type_code] = by_tc.get(d.type_code, 0) + 1
            n_chg = sum(1 for r in self.cross_rows if r.needs_type_change or r.needs_label_change)
            n_zchg = sum(1 for z in self.zone_rows if z.needs_label_change)
            lines = [
                f"Archivo   : {os.path.basename(self.clss_package.source_path)}",
                f"Sitio     : {info['site_name']}",
                f"Equipos   : {len(devs)} ({sum(1 for d in devs if not d.is_module)} detectores, {sum(1 for d in devs if d.is_module)} módulos)",
                f"Reglas C&E: {info['ce_rules_count']}",
                f"Pendientes: {n_chg} equipo(s)  |  {n_zchg} zona(s) renombrada(s)",
                "",
                "Lazos en CLSS:",
            ]
            for lp in info["loops"]:
                lines.append(f"  - Lazo {lp['id']}: protocolo={lp['protocol']} | {lp['sensors']} detectores, {lp['modules']} módulos")
            lines.append("")
            lines.append("Desglose actual por type_code en CLSS:")
            for k, v in sorted(by_tc.items()):
                lines.append(f"  - {k:<16}: {v:>3}")
            self._set_text_box(self.txt_clss_summary, "\n".join(lines))
        else:
            self._set_text_box(self.txt_clss_summary, "(Sin paquete .zip de CLSS cargado)")

    def _clear_device_filters(self) -> None:
        self.flt_loop.set("Todos")
        self.flt_kind.set("Todos")
        self.flt_id3k_type.set("Todos")
        self.flt_status.set("Todos")
        self.flt_search.set("")
        self._refresh_devices_table()

    def _refresh_devices_table(self) -> None:
        tree = self.tree_devs
        tree.delete(*tree.get_children())

        lp_f = self.flt_loop.get()
        kd_f = self.flt_kind.get()
        it_f = self.flt_id3k_type.get()
        st_f = self.flt_status.get()
        q = self.flt_search.get().strip().lower()
        max_len = int(self.mapping_cfg.get("max_label_length") or 32)

        shown = 0
        pending = 0
        long_cnt = 0
        for r in self.cross_rows:
            if r.needs_type_change or r.needs_label_change:
                pending += 1
            is_long = len(r.target_label.strip()) > max_len
            if is_long:
                long_cnt += 1

            if lp_f.startswith("Lazo ") and r.loop != int(lp_f.split()[1]):
                continue
            if kd_f == "Detectores" and r.kind != "S":
                continue
            if kd_f == "Módulos" and r.kind != "M":
                continue
            if it_f != "Todos" and r.id3k_type != it_f:
                continue

            has_chg = r.needs_type_change or r.needs_label_change
            needs_rev = "Revisar" in r.note
            only_one = (not r.clss_type) or (not r.id3k_type)

            if st_f == "Con cambios pendientes" and not has_chg:
                continue
            if st_f == "Requiere revisión" and not needs_rev:
                continue
            if st_f == "Etiqueta larga" and not is_long:
                continue
            if st_f == "Sin cambios (OK)" and (has_chg or only_one):
                continue
            if st_f == "Solo en uno" and not only_one:
                continue

            if q:
                hay = f"{r.address_code} {r.id3k_type} {r.id3k_label} {r.id3k_zone} {r.clss_type} {r.clss_label} {r.clss_zone} {r.target_type} {r.target_label} {r.note}".lower()
                if q not in hay:
                    continue

            tag = "ok"
            if not r.clss_type or (self.id3k_project and self.id3k_project.devices and not r.id3k_type):
                tag = "missing"
            elif needs_rev or is_long:
                tag = "review"
            elif has_chg:
                tag = "changed"

            note_disp = r.note
            if is_long:
                extra = f"Etiqueta >{max_len} chars ({len(r.target_label.strip())})"
                note_disp = f"{note_disp} | {extra}" if note_disp else extra

            tree.insert(
                "",
                "end",
                iid=r.address_code,
                values=(
                    r.address_code, r.id3k_type, r.id3k_label, r.id3k_zone,
                    r.clss_type, r.clss_label, r.clss_zone,
                    r.target_type, r.target_label, r.status, note_disp,
                ),
                tags=(tag,),
            )
            shown += 1

        self.lbl_dev_footer.config(
            text=f"Mostrando {shown}/{len(self.cross_rows)} equipos  |  Cambios pendientes: {pending}  |  Etiquetas >{max_len} chars: {long_cnt}  |  Doble clic para editar."
        )

    def _refresh_zones_tables(self) -> None:
        self.tree_z_id3k.delete(*self.tree_z_id3k.get_children())
        self.tree_z_clss.delete(*self.tree_z_clss.get_children())

        if self.id3k_project:
            counts: Dict[int, int] = {}
            for d in self.id3k_project.devices:
                counts[d.internal_zone] = counts.get(d.internal_zone, 0) + 1
            cat_names = {0: "Detección", 1: "Alarma", 2: "Control/RF"}
            for zid in sorted(set(self.id3k_project.zones.keys()) | set(counts.keys())):
                if zid == 0:
                    continue
                z = self.id3k_project.zones.get(zid)
                cat = cat_names.get(z.module_category, str(z.module_category)) if z else "—"
                desc = z.description if z else "(Sin descripción)"
                self.tree_z_id3k.insert("", "end", values=(f"Z{zid:03d}", cat, desc, counts.get(zid, 0)))

        for zr in self.zone_rows:
            tags = ("changed",) if zr.needs_label_change else ()
            self.tree_z_clss.insert(
                "",
                "end",
                iid=zr.zone_uid,
                values=(zr.zone_kind, zr.zone_id, zr.clss_label, zr.target_label, zr.id3k_label, zr.point_count),
                tags=tags,
            )

    def _refresh_ce_tables(self) -> None:
        self.tree_ce_id3k.delete(*self.tree_ce_id3k.get_children())
        self.tree_ce_clss.delete(*self.tree_ce_clss.get_children())
        q = self.ce_search_var.get().strip().lower()

        clss_rules = self.clss_package.get_ce_rules() if self.clss_package else []
        id3k_to_clss: Dict[int, List[int]] = {}
        for cr in clss_rules:
            for ref in cr.id3k_refs:
                id3k_to_clss.setdefault(ref, []).append(cr.rule_number)
            if not q or q in f"{cr.rule_number} {cr.rule_name} {cr.inputs_text} {cr.outputs_text}".lower():
                self.tree_ce_clss.insert("", "end", values=(f"#{cr.rule_number}", cr.rule_name, cr.inputs_text, cr.outputs_text))

        if self.id3k_project:
            for ir in self.id3k_project.cbe_rules:
                refs = id3k_to_clss.get(ir.rule_id, [])
                mapped_txt = "Migrada → CLSS " + ", ".join(f"#{n}" for n in refs) if refs else "Sin referencia explícita"
                if not q or q in f"{ir.rule_id} {ir.input_summary} {ir.output_summary} {mapped_txt}".lower():
                    tag = "mapped" if refs else "unmapped"
                    self.tree_ce_id3k.insert(
                        "",
                        "end",
                        values=(ir.rule_id, ir.input_summary, ir.delay_text, ir.output_summary, ir.pulse_mode, mapped_txt),
                        tags=(tag,),
                    )

    # ------------------------------------------------------------------
    # Acciones sobre equipos, zonas, sesiones y reglas
    # ------------------------------------------------------------------

    def _sort_tree(self, tree: ttk.Treeview, col: str) -> None:
        rev = not self._sort_reverse.get(col, False)
        self._sort_reverse[col] = rev
        items = [(tree.set(k, col), k) for k in tree.get_children("")]
        items.sort(key=lambda t: t[0].lower(), reverse=rev)
        for idx, (_val, k) in enumerate(items):
            tree.move(k, "", idx)

    def _on_device_double_click(self, _event: tk.Event) -> None:
        sel = self.tree_devs.selection()
        if not sel:
            return
        row = self.row_by_code.get(sel[0])
        if not row or not row.clss_type:
            return
        max_len = int(self.mapping_cfg.get("max_label_length") or 32)
        dlg = EditDeviceDialog(self, row, max_len=max_len)
        if dlg.result is not None:
            row.target_type, row.target_label = dlg.result
            row.note = "Editado manualmente"
            self._refresh_devices_table()
            self._refresh_summary_cards()

    def _on_zone_double_click(self, _event: tk.Event) -> None:
        sel = self.tree_z_clss.selection()
        if not sel:
            return
        zr = self.zone_by_uid.get(sel[0])
        if not zr:
            return
        new_name = simpledialog.askstring(
            "Renombrar zona CLSS",
            f"Zona {zr.zone_kind} #{zr.zone_id}\nEtiqueta actual: {zr.clss_label}\nReferencia ID3000: {zr.id3k_label or '—'}\n\nNueva etiqueta:",
            initialvalue=zr.target_label,
            parent=self,
        )
        if new_name is not None:
            zr.target_label = new_name.strip()
            self._refresh_zones_tables()
            self._refresh_summary_cards()

    def _action_sync_zones(self, only_empty: bool = False) -> None:
        if not self.zone_rows:
            return
        n = sync_zone_labels_from_id3k(self.zone_rows, only_empty=only_empty)
        self._refresh_zones_tables()
        self._refresh_summary_cards()
        self.status_var.set(f"Zonas actualizadas desde ID3000: {n} cambio(s) pendiente(s).")

    def _action_revert_zones(self) -> None:
        for zr in self.zone_rows:
            zr.target_label = zr.clss_label
        self._refresh_zones_tables()
        self._refresh_summary_cards()
        self.status_var.set("Nombres de zonas revertidos al estado original de CLSS.")

    def _action_auto_propose(self) -> None:
        if not self.cross_rows:
            return
        n = apply_auto_proposals(self.cross_rows, mapping_cfg=self.mapping_cfg)
        self._refresh_devices_table()
        self._refresh_summary_cards()
        self.status_var.set(f"Auto-propuesta completada: {n} cambio(s) sugerido(s) desde ID3000.")

    def _action_bulk_type(self) -> None:
        sel = self.tree_devs.selection()
        if not sel:
            messagebox.showinfo("Sin selección", "Selecciona uno o más equipos en la tabla primero.")
            return
        new_type = self.bulk_type_var.get()
        is_sensor_type = new_type in OPAL_SENSOR_TYPES
        applied = 0
        skipped = 0
        for code in sel:
            r = self.row_by_code.get(code)
            if not r or not r.clss_type:
                skipped += 1
                continue
            if (r.kind == "S" and not is_sensor_type) or (r.kind == "M" and is_sensor_type):
                skipped += 1
                continue
            r.target_type = new_type
            r.note = "Asignación masiva"
            applied += 1
        self._refresh_devices_table()
        self._refresh_summary_cards()
        msg = f"Tipo '{new_type}' aplicado a {applied} equipo(s)."
        if skipped:
            msg += f" ({skipped} omitido(s) por categoría incompatible o ausencia en CLSS)."
        self.status_var.set(msg)

    def _action_copy_id3k_labels(self) -> None:
        sel = self.tree_devs.selection()
        if not sel:
            messagebox.showinfo("Sin selección", "Selecciona uno o más equipos en la tabla primero.")
            return
        cnt = 0
        for code in sel:
            r = self.row_by_code.get(code)
            if r and r.clss_type and r.id3k_label:
                r.target_label = r.id3k_label
                cnt += 1
        self._refresh_devices_table()
        self._refresh_summary_cards()
        self.status_var.set(f"Etiquetas copiadas desde ID3000 en {cnt} equipo(s).")

    def _action_clean_labels(self) -> None:
        if not self.cross_rows:
            return
        dlg = CleanLabelsDialog(self, default_max_len=int(self.mapping_cfg.get("max_label_length") or 32))
        if dlg.result is None:
            return
        n = clean_device_labels(self.cross_rows, **dlg.result)
        self._refresh_devices_table()
        self._refresh_summary_cards()
        self.status_var.set(f"Limpieza completada: {n} etiqueta(s) normalizada(s).")

    def _action_revert_selected(self) -> None:
        sel = self.tree_devs.selection()
        if not sel:
            return
        for code in sel:
            r = self.row_by_code.get(code)
            if r:
                r.target_type = r.clss_type
                r.target_label = r.clss_label
                r.note = ""
        self._refresh_devices_table()
        self._refresh_summary_cards()
        self.status_var.set(f"Revertidos {len(sel)} equipo(s) al estado original de CLSS.")

    def _action_edit_mapping_rules(self) -> None:
        dlg = MappingRulesDialog(self, self.mapping_cfg)
        if dlg.result is not None:
            self.mapping_cfg = dlg.result
            profs = self.mapping_cfg.get("default_profiles") or {}
            self.snd_prof_var.set(int(profs.get("sounder_profile_id") or 2))
            self.str_prof_var.set(int(profs.get("strobe_profile_id") or 3))
            self._refresh_devices_table()
            self.status_var.set("Reglas de mapeo guardadas en tu configuración local.")

    def _action_save_session(self) -> None:
        if not self.cross_rows and not self.mdb_path_var.get() and not self.zip_path_var.get():
            messagebox.showinfo("Sin datos", "Carga un proyecto antes de guardar la sesión.")
            return
        init_file = os.path.basename(self.current_session_path) if self.current_session_path else "proyecto_migracion.id3kmap.json"
        p = filedialog.asksaveasfilename(
            title="Guardar sesión de proyecto",
            defaultextension=".id3kmap.json",
            initialfile=init_file,
            filetypes=[("Proyecto Migrador (*.id3kmap.json)", "*.id3kmap.json"), ("JSON (*.json)", "*.json")],
        )
        if not p:
            return
        dev_ov: Dict[str, Dict[str, str]] = {}
        for r in self.cross_rows:
            if r.needs_type_change or r.needs_label_change or r.note:
                dev_ov[r.address_code] = {
                    "target_type": r.target_type,
                    "target_label": r.target_label,
                    "note": r.note,
                }
        zone_ov = {z.zone_uid: z.target_label for z in self.zone_rows if z.needs_label_change}
        opts = {
            "force_opal_loops": self.force_opal_var.get(),
            "sounder_profile_id": int(self.snd_prof_var.get()),
            "strobe_profile_id": int(self.str_prof_var.get()),
        }
        save_project_session(
            p,
            mdb_path=self.mdb_path_var.get().strip(),
            xls_path=self.xls_path_var.get().strip(),
            zip_path=self.zip_path_var.get().strip(),
            panel_id=self.id3k_project.panel_id if self.id3k_project else None,
            options=opts,
            device_overrides=dev_ov,
            zone_overrides=zone_ov,
        )
        self.current_session_path = p
        self.status_var.set(f"Sesión guardada ({len(dev_ov)} equipos y {len(zone_ov)} zonas) en {os.path.basename(p)}")

    def _action_open_session(self) -> None:
        p = filedialog.askopenfilename(
            title="Abrir sesión de proyecto",
            filetypes=[("Proyecto Migrador (*.id3kmap.json)", "*.id3kmap.json"), ("JSON (*.json)", "*.json")],
        )
        if not p:
            return
        try:
            sdata = load_project_session(p)
        except Exception as exc:
            messagebox.showerror("Error abriendo sesión", str(exc))
            return
        self.current_session_path = p
        self.mdb_path_var.set(sdata.get("mdb_path", ""))
        self.xls_path_var.set(sdata.get("xls_path", ""))
        self.zip_path_var.set(sdata.get("zip_path", ""))
        self._load_and_cross_async(auto_propose=False, session_data=sdata)

    def _action_export_csv(self) -> None:
        if not self.cross_rows:
            return
        p = filedialog.asksaveasfilename(
            title="Exportar tabla de cruce a CSV",
            defaultextension=".csv",
            initialfile="Cruce_ID3000_InspireE10.csv",
            filetypes=[("CSV separado por punto y coma (*.csv)", "*.csv")],
        )
        if not p:
            return
        export_rows_csv(self.cross_rows, p)
        self.status_var.set(f"Tabla exportada a {p}")
        messagebox.showinfo("CSV exportado", f"Archivo guardado en:\n{p}\n\nPuedes editar 'Destino_Tipo_OPAL' y 'Destino_Etiqueta' en Excel y reimportarlo.")

    def _action_import_csv(self) -> None:
        if not self.cross_rows:
            return
        p = filedialog.askopenfilename(title="Importar tabla de cruce desde CSV", filetypes=[("CSV (*.csv)", "*.csv"), ("Todos", "*.*")])
        if not p:
            return
        updated, warns = import_rows_csv(self.cross_rows, p)
        self._refresh_devices_table()
        self._refresh_summary_cards()
        msg = f"Se actualizaron {updated} fila(s) desde el CSV."
        if warns:
            msg += "\n\nAvisos:\n" + "\n".join(warns[:15])
        messagebox.showinfo("Importación CSV", msg)

    def _action_export_ce_csv(self) -> None:
        if not self.id3k_project and not self.clss_package:
            return
        p = filedialog.asksaveasfilename(
            title="Exportar auditoría Matriz C&E a CSV",
            defaultextension=".csv",
            initialfile="Auditoria_CE_ID3000_vs_CLSS.csv",
            filetypes=[("CSV (*.csv)", "*.csv")],
        )
        if not p:
            return
        clss_rules = self.clss_package.get_ce_rules() if self.clss_package else []
        id3k_to_clss: Dict[int, List[str]] = {}
        for cr in clss_rules:
            for ref in cr.id3k_refs:
                id3k_to_clss.setdefault(ref, []).append(f"#{cr.rule_number} ({cr.rule_name})")

        with open(p, "w", encoding="utf-8-sig", newline="") as f:
            w = csv.writer(f, delimiter=";")
            w.writerow(["Regla_ID3000", "Entrada_ID3000", "Retardo", "Salida_ID3000", "Modo", "Cobertura_CLSS"])
            if self.id3k_project:
                for ir in self.id3k_project.cbe_rules:
                    cov = " | ".join(id3k_to_clss.get(ir.rule_id, [])) or "SIN REFERENCIA EXPLÍCITA"
                    w.writerow([ir.rule_id, ir.input_summary, ir.delay_text, ir.output_summary, ir.pulse_mode, cov])
        messagebox.showinfo("Auditoría exportada", f"Auditoría C&E guardada en:\n{p}")

    def _action_open_logs_folder(self) -> None:
        try:
            os.startfile(get_logs_dir())
        except Exception as exc:
            messagebox.showinfo("Carpeta de logs", f"Ruta de logs:\n{get_logs_dir()}\n({exc})")

    # ------------------------------------------------------------------
    # Construcción limpia + Validación + Exportación .ZIP + Informe HTML
    # ------------------------------------------------------------------

    def _current_options(self) -> ConversionOptions:
        profs = self.mapping_cfg.get("default_profiles") or {}
        return ConversionOptions(
            force_opal_loops=self.force_opal_var.get(),
            sounder_profile_id=int(self.snd_prof_var.get()),
            strobe_profile_id=int(self.str_prof_var.get()),
            opal_blink_mode=str(profs.get("opal_blink_mode") or "BLINK_GREEN"),
            module_blink_mode=str(profs.get("module_blink_mode") or "BLINK_RED"),
            max_label_length=int(self.mapping_cfg.get("max_label_length") or 32),
        )

    def _build_updated_package(self) -> Tuple[CLSSPackage, Dict[str, int]]:
        if not self.clss_package:
            raise RuntimeError("No hay ningún paquete .zip de CLSS cargado.")

        opts = self._current_options()
        pkg = CLSSPackage(self.clss_package.source_path)
        stats = {
            "loops_opal": 0,
            "converted_mcp": 0,
            "converted_wsf": 0,
            "converted_other": 0,
            "labels_updated": 0,
            "zones_updated": 0,
        }

        if opts.force_opal_loops:
            stats["loops_opal"] = pkg.set_all_loops_opal()

        for r in self.cross_rows:
            if not r.clss_type:
                continue
            if not r.needs_type_change and not r.needs_label_change:
                continue
            info = pkg.convert_device(
                loop=r.loop,
                is_module=(r.kind == "M"),
                address=r.address,
                target_type=r.target_type,
                new_label=r.target_label if r.needs_label_change else None,
                options=opts,
            )
            act = info.get("action")
            if act == "converted_mcp":
                stats["converted_mcp"] += 1
            elif act == "converted_wsf":
                stats["converted_wsf"] += 1
            elif act and act != "unchanged":
                stats["converted_other"] += 1
            if info.get("label_updated") == "yes":
                stats["labels_updated"] += 1

        for zr in self.zone_rows:
            if zr.needs_label_change:
                if pkg.update_zone_label(zr.zone_uid, zr.target_label):
                    stats["zones_updated"] += 1

        return pkg, stats

    def _render_validation(self, report: ValidationReport, stats: Dict[str, int], saved_path: str = "") -> None:
        lines = []
        if saved_path:
            lines.append(f"ARCHIVO EXPORTADO: {saved_path}")
            lines.append("=" * 78)
        lines.append("RESUMEN DE CAMBIOS APLICADOS:")
        lines.append(f"  - Lazos actualizados a OPAL  : {stats.get('loops_opal', 0)}")
        lines.append(f"  - Pulsadores → M700KAC       : {stats.get('converted_mcp', 0)}")
        lines.append(f"  - Sirenas → NFXI-WSF/BSF     : {stats.get('converted_wsf', 0)}")
        lines.append(f"  - Otras conversiones de tipo : {stats.get('converted_other', 0)}")
        lines.append(f"  - Etiquetas de equipos       : {stats.get('labels_updated', 0)}")
        lines.append(f"  - Zonas renombradas          : {stats.get('zones_updated', 0)}")
        lines.append("")
        lines.append("COMPROBACIONES DE INTEGRIDAD:")
        for chk in report.checks:
            if chk.ok:
                badge = "[ OK ]"
            elif chk.severity == "warning":
                badge = "[AVIS]"
            else:
                badge = "[FAIL]"
            lines.append(f"  {badge} {chk.category:<24}: {chk.message}")
        lines.append("")
        lines.append("CONTEO FINAL DE DISPOSITIVOS:")
        sc = report.summary_counts
        lines.append(
            f"  TOTAL = {sc.get('total', 0)}  |  Detectores: {sc.get('detectores', 0)}  |  "
            f"Sirenas/Flash OPAL: {sc.get('sirenas_wsf', 0)}  |  "
            f"Pulsadores M700KAC: {sc.get('pulsadores_kac', 0)}  |  "
            f"Otros módulos: {sc.get('otros_modulos', 0)}"
        )
        for tc, cnt in report.device_counts.items():
            lines.append(f"    · {tc:<14}: {cnt:>3}")

        self._set_text_box(self.txt_validation, "\n".join(lines))
        if report.passed:
            warn_txt = f" ({report.warning_count} aviso(s) informativo(s))" if report.warning_count else ""
            self.lbl_val_banner.config(
                text=f"VALIDACIÓN SUPERADA{warn_txt} — Paquete listo para importar en CLSS Configuration Tool.",
                foreground="#136f2d",
            )
        else:
            self.lbl_val_banner.config(
                text=f"VALIDACIÓN CON {report.error_count} ERROR(ES) — Revisa el detalle antes de importar.",
                foreground="#b00020",
            )

    def _action_validate_preview(self) -> None:
        if not self.clss_package:
            messagebox.showwarning("Sin paquete CLSS", "Carga primero un archivo .zip de CLSS.")
            return
        self.config(cursor="watch")
        self.update_idletasks()
        try:
            pkg, stats = self._build_updated_package()
            rep = pkg.validate(max_label_length=int(self.mapping_cfg.get("max_label_length") or 32))
            self.last_validation = rep
            self.last_stats = stats
            self._render_validation(rep, stats)
            self.status_var.set("Validación completada: OK." if rep.passed else f"Validación con {rep.error_count} error(es).")
        except Exception as exc:
            LOGGER.exception("Error en validación")
            messagebox.showerror("Error en validación", str(exc))
        finally:
            self.config(cursor="")

    def _action_export_zip(self) -> None:
        if not self.clss_package:
            messagebox.showwarning("Sin paquete CLSS", "Carga primero un archivo .zip de CLSS.")
            return

        default_dir = os.path.dirname(self.clss_package.source_path)
        out_path = filedialog.asksaveasfilename(
            title="Guardar paquete CLSS OPAL actualizado",
            initialdir=default_dir,
            initialfile="configuration_OPAL_actualizado.zip",
            defaultextension=".zip",
            filetypes=[("Paquete CLSS (*.zip)", "*.zip")],
        )
        if not out_path:
            return

        self.config(cursor="watch")
        self.update_idletasks()
        try:
            pkg, stats = self._build_updated_package()
            rep = pkg.validate(max_label_length=int(self.mapping_cfg.get("max_label_length") or 32))
            self.last_validation = rep
            self.last_stats = stats
            if not rep.passed:
                self._render_validation(rep, stats)
                if not messagebox.askyesno(
                    "Errores de validación",
                    f"Se detectaron {rep.error_count} error(es) en la validación.\n¿Deseas guardar el archivo .zip de todas formas?",
                ):
                    return
            pkg.save_zip(out_path)
            self.last_exported_zip = out_path
            self._render_validation(rep, stats, saved_path=out_path)
            self.status_var.set(f"Paquete exportado correctamente en: {out_path}")
            messagebox.showinfo(
                "Exportación completada",
                f"Paquete generado y validado correctamente:\n\n{out_path}\n\n"
                f"Total equipos: {rep.summary_counts.get('total', 0)} "
                f"(Detectores: {rep.summary_counts.get('detectores', 0)}, "
                f"Sirenas/Flash OPAL: {rep.summary_counts.get('sirenas_wsf', 0)}, "
                f"Pulsadores M700KAC: {rep.summary_counts.get('pulsadores_kac', 0)}, "
                f"Otros módulos: {rep.summary_counts.get('otros_modulos', 0)}).",
            )
        except Exception as exc:
            LOGGER.exception("Error exportando .zip")
            messagebox.showerror("Error al exportar .zip", str(exc))
        finally:
            self.config(cursor="")

    def _action_export_html_report(self) -> None:
        if not self.clss_package:
            messagebox.showwarning("Sin paquete CLSS", "Carga primero un archivo .zip de CLSS.")
            return

        default_dir = os.path.dirname(self.last_exported_zip or self.clss_package.source_path)
        out_path = filedialog.asksaveasfilename(
            title="Guardar Informe Técnico de Migración (HTML imprimible a PDF)",
            initialdir=default_dir,
            initialfile="Informe_Migracion_ID3000_InspireE10.html",
            defaultextension=".html",
            filetypes=[("Informe HTML (*.html)", "*.html")],
        )
        if not out_path:
            return

        self.config(cursor="watch")
        self.update_idletasks()
        try:
            # Conteos antes de aplicar cambios
            before_counts: Dict[str, int] = {}
            for d in self.clss_package.get_devices():
                before_counts[d.type_code] = before_counts.get(d.type_code, 0) + 1

            pkg, stats = self._build_updated_package()
            rep = pkg.validate(max_label_length=int(self.mapping_cfg.get("max_label_length") or 32))
            self.last_validation = rep
            self.last_stats = stats
            self._render_validation(rep, stats, saved_path=self.last_exported_zip)

            info = self.clss_package.get_site_and_panel_info()
            saved = generate_html_report(
                output_path=out_path,
                id3k=self.id3k_project,
                clss_source_path=self.clss_package.source_path,
                site_name=str(info.get("site_name") or ""),
                cross_rows=self.cross_rows,
                zone_rows=self.zone_rows,
                clss_ce_rules=self.clss_package.get_ce_rules(),
                before_type_counts=before_counts,
                validation=rep,
                stats=stats,
                exported_zip_path=self.last_exported_zip,
            )
            self.status_var.set(f"Informe HTML generado en: {saved}")
            if messagebox.askyesno("Informe generado", f"Informe guardado en:\n{saved}\n\n¿Deseas abrirlo ahora en el navegador (listo para imprimir a PDF)?"):
                webbrowser.open(f"file:///{saved.replace(os.sep, '/')}")
        except Exception as exc:
            LOGGER.exception("Error generando informe HTML")
            messagebox.showerror("Error al generar informe", str(exc))
        finally:
            self.config(cursor="")


def launch_gui(mdb_path: str = "", zip_path: str = "", xls_path: str = "") -> None:
    app = MigratorApp(initial_mdb=mdb_path, initial_zip=zip_path, initial_xls=xls_path)
    app.mainloop()
