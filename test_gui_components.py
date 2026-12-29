import os
import sys
from unittest.mock import MagicMock, patch

import gi
try:
    gi.require_version('Gtk', '3.0')
except ValueError:
    pass

# Ensure the project directory is in the path
sys.path.insert(0, os.path.abspath(os.path.dirname(__file__)))


class TestGUIComponentsImports:
    """Test suite ensuring GUI components and modular tabs initialize properly."""

    @patch('gi.repository.Gtk.Window')
    def test_gui_components_structure(self, mock_window):
        from gui_components.dialogs import DialogUtils
        from gui_components.recorder_tab import RecorderTab
        from gui_components.eir_notes_tab import EIRNotesTab
        from gui_components.handwritten_tab import HandwrittenTab
        from gui_components.dictation_tab import DictationTab
        from gui_components.pdf_compiler_tab import PDFCompilerTab
        from gui_components.topic_synthesis_tab import TopicSynthesisTab

        assert hasattr(DialogUtils, "show_info")
        assert hasattr(DialogUtils, "show_error")
        assert hasattr(DialogUtils, "ask_confirmation")
        assert hasattr(RecorderTab, "on_record_clicked")
        assert hasattr(EIRNotesTab, "on_video_file_set")
        assert hasattr(HandwrittenTab, "on_select_images_clicked")
        assert hasattr(DictationTab, "on_rec_clicked")
        assert hasattr(DictationTab, "on_stop_clicked")
        assert hasattr(DictationTab, "set_remote_whisper")
        assert hasattr(EIRNotesTab, "set_remote_whisper")
        assert hasattr(PDFCompilerTab, "on_compile_clicked")
        assert hasattr(TopicSynthesisTab, "on_start_clicked")

    @patch('gi.repository.Gtk.Window')
    def test_main_gui_class(self, mock_window):
        with patch('gui_components.recorder_tab.RecorderTab'), \
             patch('gui_components.eir_notes_tab.EIRNotesTab'), \
             patch('gui_components.handwritten_tab.HandwrittenTab'), \
             patch('gui_components.dictation_tab.DictationTab'), \
             patch('gui_components.pdf_compiler_tab.PDFCompilerTab'), \
             patch('gui_components.topic_synthesis_tab.TopicSynthesisTab'):
            from gui import ZoomRecorderGUI
            app = ZoomRecorderGUI()
            assert app is not None
            assert hasattr(app, "btn_whisper_toggle")
            assert hasattr(app, "set_use_remote_whisper")

    def test_whisper_toggle_synchronization(self):
        from gui_components.eir_notes_tab import EIRNotesTab
        from gui_components.dictation_tab import DictationTab

        parent = MagicMock()

        # Test EIRNotesTab sync
        eir = EIRNotesTab.__new__(EIRNotesTab)
        eir.parent_window = parent
        eir.chk_remote_whisper = MagicMock()

        eir.set_remote_whisper(False)
        eir.chk_remote_whisper.set_active.assert_called_with(False)

        widget = MagicMock()
        widget.get_active.return_value = False
        eir.on_whisper_mode_toggled(widget)
        parent.set_use_remote_whisper.assert_called_with(False, source=eir)

        # Test DictationTab sync
        dict_tab = DictationTab.__new__(DictationTab)
        dict_tab.parent_window = parent
        dict_tab.chk_remote_whisper = MagicMock()

        dict_tab.set_remote_whisper(True)
        dict_tab.chk_remote_whisper.set_active.assert_called_with(True)

        widget.get_active.return_value = True
        dict_tab.on_whisper_mode_toggled(widget)
        parent.set_use_remote_whisper.assert_called_with(True, source=dict_tab)

    def test_dictation_tab_pause_and_elapsed_time(self):
        from datetime import datetime, timedelta
        from gui_components.dictation_tab import DictationTab

        dict_tab = DictationTab.__new__(DictationTab)
        dict_tab.is_recording = True
        dict_tab.recording_start_time = datetime.now() - timedelta(seconds=60)
        dict_tab.pause_start_time = None
        dict_tab.total_paused_duration = timedelta(0)
        dict_tab.audio_recorder = MagicMock()
        dict_tab.audio_recorder.is_paused.return_value = False
        dict_tab.timer_label = MagicMock()

        # 1. Active recording: elapsed ~ 60s
        elapsed = dict_tab.get_effective_elapsed_seconds()
        assert 59.5 <= elapsed <= 61.5

        # 2. Update timer during active recording
        dict_tab._update_timer()
        dict_tab.timer_label.set_text.assert_called_with("00:01:00")

        # 3. Simulate paused 20 seconds ago
        dict_tab.pause_start_time = datetime.now() - timedelta(seconds=20)
        dict_tab.audio_recorder.is_paused.return_value = True

        # Effective elapsed should be ~40s (60s total - 20s pause)
        elapsed_paused = dict_tab.get_effective_elapsed_seconds()
        assert 39.5 <= elapsed_paused <= 41.5

        # Update timer during pause shows "(Pausa)"
        dict_tab._update_timer()
        dict_tab.timer_label.set_text.assert_called_with("00:00:40 (Pausa)")

        # 4. Resume
        dict_tab.total_paused_duration += (datetime.now() - dict_tab.pause_start_time)
        dict_tab.pause_start_time = None
        dict_tab.audio_recorder.is_paused.return_value = False

        elapsed_resumed = dict_tab.get_effective_elapsed_seconds()
        assert 39.5 <= elapsed_resumed <= 41.5
        dict_tab._update_timer()
        dict_tab.timer_label.set_text.assert_called_with("00:00:40")

    @patch('gi.repository.Gtk.Window')
    def test_topic_synthesis_tab_options(self, mock_window):
        from gui_components.topic_synthesis_tab import TopicSynthesisTab
        tab = TopicSynthesisTab(parent_window=mock_window)
        assert hasattr(tab, "combo_solution")
        assert hasattr(tab, "combo_font")
        assert hasattr(tab, "combo_orient")
        assert hasattr(tab, "combo_cols")
        assert hasattr(tab, "chk_compile_pdf")
        assert hasattr(tab, "grid_pdf_opts")

        # Test toggle disables/enables options grid
        tab.chk_compile_pdf.set_active(False)
        assert not tab.grid_pdf_opts.get_sensitive()
        tab.chk_compile_pdf.set_active(True)
        assert tab.grid_pdf_opts.get_sensitive()

        # Verify font presets are ordered from smallest to largest and default to 'small'
        assert tab.combo_font.get_active_id() == "small"
        model = tab.combo_font.get_model()
        font_ids = [row[1] for row in model]
        assert font_ids == ["ultra_small", "small", "medium", "normal", "large", "extra_large"]

    def test_recorder_tab_compression_state_protection(self):
        from gui_components.recorder_tab import RecorderTab
        tab = RecorderTab.__new__(RecorderTab)
        tab.is_recording = False
        tab.is_waiting_zoom = False
        tab.is_processing = True
        tab.btn_stop = MagicMock()
        tab.btn_record = MagicMock()
        tab.radio_auto = MagicMock()
        tab.radio_manual = MagicMock()
        tab.status_label = MagicMock()
        tab.detector = MagicMock()

        # While is_processing is True:
        # 1. on_stop_clicked should ignore
        tab.on_stop_clicked(None)
        tab.btn_stop.set_sensitive.assert_not_called()

        # 2. on_record_clicked should ignore
        tab.on_record_clicked(None)
        tab.btn_record.set_sensitive.assert_not_called()

        # 3. poll_zoom_status should return False
        assert tab.poll_zoom_status() is False

    def test_recorder_tab_poll_zoom_ends_call_safely(self):
        from gui_components.recorder_tab import RecorderTab
        tab = RecorderTab.__new__(RecorderTab)
        tab.is_recording = True
        tab.is_waiting_zoom = True
        tab.is_processing = False
        tab.status_label = MagicMock()
        tab.detector = MagicMock()
        tab.detector.is_meeting_active.return_value = False
        tab.stop_recording_session_and_process = MagicMock()

        # When meeting ends, poll_zoom_status must return False and set is_waiting_zoom to False
        res = tab.poll_zoom_status()
        assert res is False
        assert tab.is_waiting_zoom is False
        tab.stop_recording_session_and_process.assert_called_once()

    def test_eir_notes_tab_allows_video_without_mp3(self):
        from gui_components.eir_notes_tab import EIRNotesTab

        tab = EIRNotesTab.__new__(EIRNotesTab)
        tab.parent_window = MagicMock()
        tab.video_chooser = MagicMock()
        tab.audio_chooser = MagicMock()
        tab.chk_anki = MagicMock()
        tab.chk_remote_whisper = MagicMock()
        tab.btn_generate = MagicMock()
        tab.pipeline_progress_bar = MagicMock()

        tab.video_chooser.get_filename.return_value = "/tmp/clase.mp4"
        tab.audio_chooser.get_filename.return_value = None
        tab.chk_anki.get_active.return_value = True
        tab.chk_remote_whisper.get_active.return_value = True

        with patch("gui_components.eir_notes_tab.DialogUtils.show_error") as mock_err, \
             patch("gui_components.eir_notes_tab.threading.Thread") as mock_thread:
            tab.on_generate_clicked(None)

        mock_err.assert_not_called()
        mock_thread.assert_called_once()
        assert mock_thread.call_args[1]["args"] == ("/tmp/clase.mp4", None, True, True)

    def test_eir_notes_tab_clears_audio_when_new_video_has_no_mp3(self, tmp_path):
        from gui_components.eir_notes_tab import EIRNotesTab

        video = tmp_path / "solo_video.mp4"
        video.write_bytes(b"mp4")

        tab = EIRNotesTab.__new__(EIRNotesTab)
        tab.audio_chooser = MagicMock()
        widget = MagicMock()
        widget.get_filename.return_value = str(video)

        tab.on_video_file_set(widget)
        tab.audio_chooser.unselect_all.assert_called_once()
        tab.audio_chooser.set_filename.assert_not_called()




