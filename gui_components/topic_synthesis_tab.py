import os
import logging
import threading
import subprocess

import gi
try:
    gi.require_version('Gtk', '3.0')
except ValueError:
    pass
from gi.repository import Gtk, GLib, Pango

import config
from gui_components.dialogs import DialogUtils

logger = logging.getLogger("ZoomRecorderGUI.TopicSynthesisTab")


class TopicSynthesisTab(Gtk.Box):
    """Tab component managing synthesis of dictated notes and class notes into
    hierarchical outlines, condensed summaries, and EIR teacher emphasis, with
    customizable PDF font size and compaction options."""

    def __init__(self, parent_window: Gtk.Window):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        self.parent_window = parent_window

        self.set_margin_start(18)
        self.set_margin_end(18)
        self.set_margin_top(12)
        self.set_margin_bottom(12)

        self.is_running = False
        self.class_files = []
        self._build_ui()

    def _build_ui(self):
        title = Gtk.Label()
        title.set_markup("<b>Síntesis Inteligente: Esquema, Resumen y Claves Docente EIR</b>")
        title.modify_font(Pango.FontDescription("bold 12"))
        self.pack_start(title, False, False, 0)

        subtitle = Gtk.Label(
            label="Cruza apuntes de clase y dictados para estructurar el esquema jerárquico, "
                  "resúmenes de alto rendimiento, nemotecnias y las alertas clave destacadas por el profesor."
        )
        subtitle.set_line_wrap(True)
        subtitle.set_xalign(0)
        self.pack_start(subtitle, False, False, 0)

        # 1. Main inputs grid (Subject title and Dictation folder)
        grid = Gtk.Grid(row_spacing=8, column_spacing=12)
        grid.set_column_homogeneous(False)
        self.pack_start(grid, False, False, 2)

        lbl_title = Gtk.Label(label="Nombre del Tema / Asignatura:")
        lbl_title.set_xalign(0)
        self.entry_subject = Gtk.Entry()
        self.entry_subject.set_placeholder_text("Ej: Fundamentos de Enfermería I y II")
        grid.attach(lbl_title, 0, 0, 1, 1)
        grid.attach(self.entry_subject, 1, 0, 1, 1)
        self.entry_subject.set_hexpand(True)

        lbl_dictations = Gtk.Label(label="Carpeta de Apuntes Dictados:")
        lbl_dictations.set_xalign(0)
        self.btn_dictation_dir = Gtk.FileChooserButton(
            title="Seleccionar Carpeta de Apuntes Dictados",
            action=Gtk.FileChooserAction.SELECT_FOLDER
        )
        default_dict_dir = os.path.join(config.OUTPUT_DIR, "apuntes_dictados")
        if os.path.isdir(default_dict_dir):
            self.btn_dictation_dir.set_current_folder(default_dict_dir)
        grid.attach(lbl_dictations, 0, 1, 1, 1)
        grid.attach(self.btn_dictation_dir, 1, 1, 1, 1)

        # 2. Class Notes Multi-file list
        frame_classes = Gtk.Frame(label="Apuntes de Clase (.md)")
        box_classes = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=5)
        box_classes.set_margin_start(8)
        box_classes.set_margin_end(8)
        box_classes.set_margin_top(4)
        box_classes.set_margin_bottom(4)
        frame_classes.add(box_classes)
        self.pack_start(frame_classes, False, False, 0)

        btn_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.btn_add_class = Gtk.Button(label="➕ Añadir Apuntes de Clase")
        self.btn_add_class.connect("clicked", self.on_add_class_file_clicked)
        self.btn_clear_classes = Gtk.Button(label="🗑 Limpiar Lista")
        self.btn_clear_classes.connect("clicked", self.on_clear_class_files_clicked)
        btn_box.pack_start(self.btn_add_class, False, False, 0)
        btn_box.pack_start(self.btn_clear_classes, False, False, 0)
        box_classes.pack_start(btn_box, False, False, 0)

        scrolled_list = Gtk.ScrolledWindow()
        scrolled_list.set_min_content_height(55)
        scrolled_list.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)
        self.listbox_classes = Gtk.ListBox()
        self.listbox_classes.set_selection_mode(Gtk.SelectionMode.NONE)
        scrolled_list.add(self.listbox_classes)
        box_classes.pack_start(scrolled_list, True, True, 0)

        # 3. PDF Compaction and Font Size Options Frame
        frame_pdf = Gtk.Frame(label="Configuración de Compilación y Letra PDF")
        box_pdf = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        box_pdf.set_margin_start(10)
        box_pdf.set_margin_end(10)
        box_pdf.set_margin_top(6)
        box_pdf.set_margin_bottom(6)
        frame_pdf.add(box_pdf)
        self.pack_start(frame_pdf, False, False, 0)

        self.chk_compile_pdf = Gtk.CheckButton(label="Compilar automáticamente a PDF al finalizar la síntesis")
        self.chk_compile_pdf.set_active(True)
        self.chk_compile_pdf.connect("toggled", self.on_chk_compile_pdf_toggled)
        box_pdf.pack_start(self.chk_compile_pdf, False, False, 0)

        self.grid_pdf_opts = Gtk.Grid(row_spacing=6, column_spacing=12)
        self.grid_pdf_opts.set_column_homogeneous(False)
        box_pdf.pack_start(self.grid_pdf_opts, False, False, 0)

        # 3.1 Compaction Mode Selector
        lbl_solution = Gtk.Label(label="Modo de Compactación:")
        lbl_solution.set_xalign(0)
        self.grid_pdf_opts.attach(lbl_solution, 0, 0, 1, 1)

        self.combo_solution = Gtk.ComboBoxText()
        self.combo_solution.append("compact_2col_adaptive", "Ultra-Compacto 2 Columnas (Orientación Óptima sin Huecos) [Recomendado]")
        self.combo_solution.append("auto", "Automático Estándar")
        self.combo_solution.set_active(0)
        self.grid_pdf_opts.attach(self.combo_solution, 1, 0, 1, 1)

        # 3.2 Font Size Selector
        lbl_font = Gtk.Label(label="Tamaño de Letra:")
        lbl_font.set_xalign(0)
        self.grid_pdf_opts.attach(lbl_font, 0, 1, 1, 1)

        self.combo_font = Gtk.ComboBoxText()
        self.combo_font.append("ultra_small", "Super Pequeña (~7.2pt - Ultra-compacto / Chuleta)")
        self.combo_font.append("small", "Pequeña (~8.5pt - Compacto / Estudio [Recomendado])")
        self.combo_font.append("medium", "Mediana (~9.0pt - Equilibrado)")
        self.combo_font.append("normal", "Normal (~9.5pt - Lectura estándar)")
        self.combo_font.append("large", "Grande (~10.5pt - Lectura cómoda)")
        self.combo_font.append("extra_large", "Muy Grande (~11.0pt - Mayor legibilidad)")
        self.combo_font.set_active_id("small")
        self.grid_pdf_opts.attach(self.combo_font, 1, 1, 1, 1)

        # 3.3 Orientation Selector
        lbl_orient = Gtk.Label(label="Orientación del Papel:")
        lbl_orient.set_xalign(0)
        self.grid_pdf_opts.attach(lbl_orient, 2, 0, 1, 1)

        self.combo_orient = Gtk.ComboBoxText()
        self.combo_orient.append("auto", "Automático (Evalúa mejor orientación para menos páginas)")
        self.combo_orient.append("portrait", "Forzar Vertical (Portrait 2-Col - Menos páginas)")
        self.combo_orient.append("landscape", "Forzar Horizontal (Landscape)")
        self.combo_orient.set_active(0)
        self.grid_pdf_opts.attach(self.combo_orient, 3, 0, 1, 1)

        # 3.4 Columns Selector
        lbl_cols = Gtk.Label(label="Columnas:")
        lbl_cols.set_xalign(0)
        self.grid_pdf_opts.attach(lbl_cols, 2, 1, 1, 1)

        self.combo_cols = Gtk.ComboBoxText()
        self.combo_cols.append("2", "2 Columnas (Ultra-compacto)")
        self.combo_cols.append("auto", "Automático")
        self.combo_cols.append("1", "1 Columna")
        self.combo_cols.set_active(0)
        self.grid_pdf_opts.attach(self.combo_cols, 3, 1, 1, 1)

        # Action Buttons
        act_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        self.btn_start = Gtk.Button(label="🚀 Iniciar Síntesis Completa")
        self.btn_start.get_style_context().add_class("suggested-action")
        self.btn_start.connect("clicked", self.on_start_clicked)
        act_box.pack_start(self.btn_start, False, False, 0)

        self.btn_open_folder = Gtk.Button(label="📁 Abrir Carpeta de Resultados")
        self.btn_open_folder.connect("clicked", self.on_open_folder_clicked)
        act_box.pack_start(self.btn_open_folder, False, False, 0)
        self.pack_start(act_box, False, False, 2)

        # Progress bar
        self.progress_bar = Gtk.ProgressBar()
        self.progress_bar.set_text("Listo")
        self.progress_bar.set_show_text(True)
        self.progress_bar.set_fraction(0.0)
        self.pack_start(self.progress_bar, False, False, 0)

        # Log Console
        lbl_log = Gtk.Label(label="Registro de Progreso:")
        lbl_log.set_xalign(0)
        self.pack_start(lbl_log, False, False, 0)

        scrolled_log = Gtk.ScrolledWindow()
        scrolled_log.set_hexpand(True)
        scrolled_log.set_vexpand(True)
        scrolled_log.set_min_content_height(120)
        self.txt_log = Gtk.TextView()
        self.txt_log.set_editable(False)
        self.txt_log.set_cursor_visible(False)
        self.txt_log.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)
        self.txt_log.modify_font(Pango.FontDescription("Monospace 9"))
        scrolled_log.add(self.txt_log)
        self.pack_start(scrolled_log, True, True, 0)

    def on_chk_compile_pdf_toggled(self, widget):
        self.grid_pdf_opts.set_sensitive(widget.get_active())

    def on_add_class_file_clicked(self, widget):
        dialog = Gtk.FileChooserDialog(
            title="Seleccionar Apuntes de Clase (.md)",
            parent=self.parent_window,
            action=Gtk.FileChooserAction.OPEN,
        )
        dialog.add_buttons(
            Gtk.STOCK_CANCEL, Gtk.ResponseType.CANCEL,
            Gtk.STOCK_OPEN, Gtk.ResponseType.OK,
        )
        dialog.set_select_multiple(True)

        filter_md = Gtk.FileFilter()
        filter_md.set_name("Archivos Markdown (*.md)")
        filter_md.add_pattern("*.md")
        dialog.add_filter(filter_md)

        default_dir = os.path.join(config.OUTPUT_DIR, "apuntes")
        if os.path.isdir(default_dir):
            dialog.set_current_folder(default_dir)

        if dialog.run() == Gtk.ResponseType.OK:
            filenames = dialog.get_filenames()
            for fn in filenames:
                if fn not in self.class_files and os.path.isfile(fn):
                    self.class_files.append(fn)
            self._refresh_class_files_list()

        dialog.destroy()

    def on_clear_class_files_clicked(self, widget):
        self.class_files.clear()
        self._refresh_class_files_list()

    def _refresh_class_files_list(self):
        for child in self.listbox_classes.get_children():
            self.listbox_classes.remove(child)

        for fn in self.class_files:
            row = Gtk.ListBoxRow()
            hbox = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
            hbox.set_margin_start(6)
            hbox.set_margin_end(6)
            hbox.set_margin_top(3)
            hbox.set_margin_bottom(3)

            lbl = Gtk.Label(label=os.path.basename(fn))
            lbl.set_xalign(0)
            lbl.set_hexpand(True)
            hbox.pack_start(lbl, True, True, 0)

            btn_del = Gtk.Button(label="✖")
            btn_del.set_relief(Gtk.ReliefStyle.NONE)
            btn_del.connect("clicked", lambda b, path=fn: self._remove_class_file(path))
            hbox.pack_end(btn_del, False, False, 0)

            row.add(hbox)
            self.listbox_classes.add(row)

        self.listbox_classes.show_all()

    def _remove_class_file(self, path: str):
        if path in self.class_files:
            self.class_files.remove(path)
            self._refresh_class_files_list()

    def log_message(self, message: str):
        GLib.idle_add(self._append_log, message)

    def _append_log(self, message: str):
        buf = self.txt_log.get_buffer()
        end_iter = buf.get_end_iter()
        buf.insert(end_iter, f"{message}\n")
        self.txt_log.scroll_to_iter(buf.get_end_iter(), 0.0, False, 0.0, 0.0)

    def update_progress(self, fraction: float, text: str):
        GLib.idle_add(self._apply_progress, fraction, text)

    def _apply_progress(self, fraction: float, text: str):
        self.progress_bar.set_fraction(fraction)
        self.progress_bar.set_text(text)

    def on_start_clicked(self, widget):
        if self.is_running:
            return

        subject = self.entry_subject.get_text().strip()
        dictation_dir = self.btn_dictation_dir.get_filename()

        if not subject:
            DialogUtils.show_error(self.parent_window, "Nombre Requerido", "Por favor introduce un nombre de tema o asignatura.")
            return

        if not dictation_dir or not os.path.isdir(dictation_dir):
            DialogUtils.show_error(self.parent_window, "Carpeta no válida", "Por favor selecciona una carpeta válida de apuntes dictados.")
            return

        if not self.class_files:
            DialogUtils.show_error(self.parent_window, "Archivos de Clase Requeridos", "Por favor añade al menos un archivo Markdown de clase.")
            return

        compile_pdf = self.chk_compile_pdf.get_active()
        compaction_mode = self.combo_solution.get_active_id() or "compact_2col_adaptive"
        font_size_mode = self.combo_font.get_active_id() or "small"

        orient_id = self.combo_orient.get_active_id()
        force_orientation = None if orient_id == "auto" else orient_id

        cols_id = self.combo_cols.get_active_id()
        force_columns = int(cols_id) if cols_id in ("1", "2") else None

        self.is_running = True
        self.btn_start.set_sensitive(False)
        self.txt_log.get_buffer().set_text("")
        self.update_progress(0.05, "Iniciando pipeline de síntesis...")

        thread = threading.Thread(
            target=self._run_synthesis_worker,
            args=(subject, self.class_files.copy(), dictation_dir, compile_pdf, compaction_mode, font_size_mode, force_orientation, force_columns),
            daemon=True
        )
        thread.start()

    def _run_synthesis_worker(
        self,
        subject: str,
        class_files: list,
        dictation_dir: str,
        compile_pdf: bool,
        compaction_mode: str,
        font_size_mode: str,
        force_orientation: str | None,
        force_columns: int | None
    ):
        try:
            from pipeline.topic_synthesizer import TopicSynthesizer

            self.log_message(f"=== INICIANDO SÍNTESIS: {subject} ===")
            self.log_message(f"Clases: {len(class_files)} archivos")
            self.log_message(f"Dictados: {dictation_dir}")
            if compile_pdf:
                self.log_message(f"Opciones PDF: Letra={font_size_mode}, Modo={compaction_mode}, Orientación={force_orientation or 'auto'}, Columnas={force_columns or 'auto'}")

            synthesizer = TopicSynthesizer()

            out_md, out_pdf = synthesizer.run(
                class_notes_sources=class_files,
                dictation_sources=dictation_dir,
                subject_title=subject,
                compile_pdf=compile_pdf,
                status_callback=lambda msg, f: self.update_progress(f, msg),
                compaction_mode=compaction_mode,
                font_size_mode=font_size_mode,
                force_orientation=force_orientation,
                force_columns=force_columns
            )

            self.update_progress(1.0, "¡Síntesis y esquematización completadas con éxito!")
            self.log_message("\n✔ Proceso finalizado.")
            self.log_message(f"Markdown generado: {out_md}")
            if out_pdf:
                self.log_message(f"PDF generado: {out_pdf}")

            GLib.idle_add(
                DialogUtils.show_info,
                self.parent_window,
                "Síntesis Completada",
                f"El esquema, resumen y claves EIR se han generado correctamente:\n\n{out_md}\n\nPDF: {out_pdf or 'No solicitado'}"
            )
        except Exception as e:
            logger.exception("Error executing topic synthesis")
            self.log_message(f"\n❌ ERROR: {e}")
            self.update_progress(0.0, "Error en la síntesis")
            GLib.idle_add(DialogUtils.show_error, self.parent_window, "Error de Síntesis", str(e))
        finally:
            self.is_running = False
            GLib.idle_add(lambda: self.btn_start.set_sensitive(True))

    def on_open_folder_clicked(self, widget):
        target_dir = os.path.join(config.OUTPUT_DIR, "esquemas_resumenes")
        os.makedirs(target_dir, exist_ok=True)
        try:
            subprocess.Popen(["xdg-open", target_dir])
        except Exception as e:
            DialogUtils.show_error(self.parent_window, "Error al abrir carpeta", str(e))
