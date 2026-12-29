import os
import logging
import threading

import gi
try:
    gi.require_version('Gtk', '3.0')
except ValueError:
    pass
from gi.repository import Gtk, GLib, Pango

from gui_components.dialogs import DialogUtils

logger = logging.getLogger("ZoomRecorderGUI.EIRNotesTab")


class EIRNotesTab(Gtk.Box):
    """Tab component managing EIR notes & Anki flashcard generation pipeline."""

    def __init__(self, parent_window: Gtk.Window):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=15)
        self.parent_window = parent_window

        self.set_margin_start(20)
        self.set_margin_end(20)
        self.set_margin_top(20)
        self.set_margin_bottom(20)

        self.is_running_pipeline = False
        self._build_ui()

    def _build_ui(self):
        pipe_title = Gtk.Label()
        pipe_title.set_markup("<b>Generación de Apuntes y Anki</b>")
        pipe_title.modify_font(Pango.FontDescription("bold 12"))
        self.pack_start(pipe_title, False, False, 5)

        grid = Gtk.Grid(row_spacing=10, column_spacing=15)
        grid.set_column_homogeneous(False)
        self.pack_start(grid, False, False, 5)

        # Video Selector
        lbl_video = Gtk.Label(label="Archivo de Vídeo (.mp4):")
        lbl_video.set_xalign(0)
        self.video_chooser = Gtk.FileChooserButton(title="Seleccionar Vídeo (.mp4)", action=Gtk.FileChooserAction.OPEN)
        filter_mp4 = Gtk.FileFilter()
        filter_mp4.set_name("Archivos MP4 (*.mp4)")
        filter_mp4.add_pattern("*.mp4")
        self.video_chooser.add_filter(filter_mp4)
        self.video_chooser.connect("file-set", self.on_video_file_set)

        grid.attach(lbl_video, 0, 0, 1, 1)
        grid.attach(self.video_chooser, 1, 0, 1, 1)
        self.video_chooser.set_hexpand(True)

        # Audio Selector
        lbl_audio = Gtk.Label(label="Archivo de Audio (.mp3, opcional):")
        lbl_audio.set_xalign(0)
        self.audio_chooser = Gtk.FileChooserButton(title="Seleccionar Audio (.mp3)", action=Gtk.FileChooserAction.OPEN)
        self.audio_chooser.set_tooltip_text(
            "Opcional: si no se selecciona ningún .mp3, se usará el .mp3 con el mismo nombre del vídeo "
            "o se extraerá automáticamente del archivo .mp4."
        )
        filter_mp3 = Gtk.FileFilter()
        filter_mp3.set_name("Archivos MP3 (*.mp3)")
        filter_mp3.add_pattern("*.mp3")
        self.audio_chooser.add_filter(filter_mp3)

        grid.attach(lbl_audio, 0, 1, 1, 1)
        grid.attach(self.audio_chooser, 1, 1, 1, 1)

        self.pack_start(Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL), False, False, 5)

        pipe_display = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=5)
        self.pack_start(pipe_display, True, True, 0)

        # Anki Checkbox
        self.chk_anki = Gtk.CheckButton(label="Generar tarjetas de memorización para Anki")
        try:
            import pipeline_config
            self.chk_anki.set_active(getattr(pipeline_config, "GENERATE_ANKI", True))
        except Exception:
            self.chk_anki.set_active(True)
        pipe_display.pack_start(self.chk_anki, False, False, 5)

        # Whisper Remote vs Local Checkbox
        self.chk_remote_whisper = Gtk.CheckButton(label="Usar Whisper Remoto (Leria API)")
        self.chk_remote_whisper.set_tooltip_text(
            "Activo (por defecto): Transcribe con https://leria.gal/api/v1/audio/transcriptions.\n"
            "Desmarcado: Transcribe con Whisper local en CPU (faster-whisper int8)."
        )
        try:
            import pipeline_config
            self.chk_remote_whisper.set_active(getattr(pipeline_config, "USE_REMOTE_WHISPER", True))
        except Exception:
            self.chk_remote_whisper.set_active(True)
        self.chk_remote_whisper.connect("toggled", self.on_whisper_mode_toggled)
        pipe_display.pack_start(self.chk_remote_whisper, False, False, 2)

        self.pipeline_status_label = Gtk.Label(label="Selecciona el vídeo (.mp4) y presiona Generar")
        self.pipeline_status_label.set_line_wrap(True)
        self.pipeline_status_label.set_justify(Gtk.Justification.CENTER)
        self.pipeline_status_label.modify_font(Pango.FontDescription("monospace bold 10"))
        pipe_display.pack_start(self.pipeline_status_label, True, True, 0)

        self.pipeline_progress_bar = Gtk.ProgressBar()
        self.pipeline_progress_bar.set_text("")
        self.pipeline_progress_bar.set_show_text(True)
        self.pipeline_progress_bar.set_no_show_all(True)
        self.pipeline_progress_bar.hide()
        pipe_display.pack_start(self.pipeline_progress_bar, False, False, 5)

        self.btn_generate = Gtk.Button(label="Generar Apuntes y Anki")
        self.btn_generate.get_style_context().add_class("suggested-action")
        self.btn_generate.connect("clicked", self.on_generate_clicked)
        self.pack_start(self.btn_generate, False, False, 0)

    def set_remote_whisper(self, is_remote: bool):
        if hasattr(self, "chk_remote_whisper"):
            self.chk_remote_whisper.handler_block_by_func(self.on_whisper_mode_toggled)
            self.chk_remote_whisper.set_active(is_remote)
            self.chk_remote_whisper.handler_unblock_by_func(self.on_whisper_mode_toggled)

    def on_whisper_mode_toggled(self, widget):
        is_remote = widget.get_active()
        if hasattr(self.parent_window, "set_use_remote_whisper"):
            self.parent_window.set_use_remote_whisper(is_remote, source=self)

    def on_video_file_set(self, widget):
        video_path = widget.get_filename()
        if not video_path:
            return
        base, _ = os.path.splitext(video_path)
        audio_path = base + ".mp3"
        if os.path.exists(audio_path):
            logger.info(f"Auto-selected matching audio: {audio_path}")
            self.audio_chooser.set_filename(audio_path)
        else:
            self.audio_chooser.unselect_all()

    def on_generate_clicked(self, widget):
        video = self.video_chooser.get_filename()
        audio = self.audio_chooser.get_filename()

        if not video:
            DialogUtils.show_error(
                self.parent_window,
                "Falta seleccionar el vídeo",
                "Por favor, selecciona el archivo de vídeo (.mp4) antes de continuar."
            )
            return

        anki_enabled = self.chk_anki.get_active()
        remote_whisper = self.chk_remote_whisper.get_active()
        self.btn_generate.set_sensitive(False)
        self.video_chooser.set_sensitive(False)
        self.audio_chooser.set_sensitive(False)
        self.chk_anki.set_sensitive(False)
        self.chk_remote_whisper.set_sensitive(False)
        if hasattr(self.parent_window, "notebook"):
            self.parent_window.notebook.set_show_tabs(False)

        self.is_running_pipeline = True
        self.pipeline_progress_bar.set_fraction(0.0)
        self.pipeline_progress_bar.set_text("Iniciando análisis...")
        self.pipeline_progress_bar.show()

        threading.Thread(
            target=self._pipeline_worker,
            args=(video, audio, anki_enabled, remote_whisper),
            daemon=True
        ).start()

    def _pipeline_worker(self, video_path: str, audio_path: str, anki_enabled: bool, remote_whisper: bool):
        def progress_cb(message, progress):
            GLib.idle_add(self._update_pipeline_ui, message, progress)

        try:
            from pipeline.generate_notes import NotesGenerator
            generator = NotesGenerator(video_path, audio_path, generate_anki=anki_enabled, use_remote_whisper=remote_whisper)
            _, anki_path = generator.run(status_callback=progress_cb)
            status_msg = "¡Apuntes y Anki generados con éxito!" if anki_path else "¡Apuntes generados con éxito! (Sin Anki)"
            GLib.idle_add(self._on_pipeline_complete, True, status_msg)
        except Exception as e:
            logger.exception("Pipeline failed in GUI:")
            GLib.idle_add(self._on_pipeline_complete, False, f"Error: {str(e)}")

    def _update_pipeline_ui(self, message: str, progress: float):
        self.pipeline_status_label.set_text(message)
        self.pipeline_progress_bar.set_fraction(progress)
        percentage = int(progress * 100)
        self.pipeline_progress_bar.set_text(f"Progreso: {percentage}%")

    def _on_pipeline_complete(self, success: bool, status_text: str):
        self.is_running_pipeline = False
        self.pipeline_progress_bar.hide()
        if hasattr(self.parent_window, "notebook"):
            self.parent_window.notebook.set_show_tabs(True)

        self.btn_generate.set_sensitive(True)
        self.video_chooser.set_sensitive(True)
        self.audio_chooser.set_sensitive(True)
        self.chk_anki.set_sensitive(True)
        self.chk_remote_whisper.set_sensitive(True)

        self.pipeline_status_label.set_text(status_text)
        self.video_chooser.unselect_all()
        self.audio_chooser.unselect_all()

        if success:
            DialogUtils.show_info(self.parent_window, "Proceso Completado", status_text)
        else:
            DialogUtils.show_error(self.parent_window, "Error de Procesamiento", status_text)
