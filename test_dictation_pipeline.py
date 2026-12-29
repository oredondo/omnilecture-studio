import os
import sys
import tempfile
import pytest
from unittest.mock import MagicMock, patch

# Ensure project directory is in sys.path
sys.path.insert(0, os.path.abspath(os.path.dirname(__file__)))

from pipeline.dictation_notes import VoiceDictationNotesGenerator  # noqa: E402


class TestVoiceDictationNotesGenerator:

    @patch('pipeline.dictation_notes.AudioTranscriber')
    def test_transcribe_audio_file_whisper_direct(self, mock_transcriber_cls):
        temp_dir = tempfile.mkdtemp()
        dummy_audio_path = os.path.join(temp_dir, "dictation.wav")
        with open(dummy_audio_path, "w") as f:
            f.write("dummy audio content")

        txt_path = os.path.join(temp_dir, "transcription_temp.txt")
        with open(txt_path, "w", encoding="utf-8") as f:
            f.write("Dictado directo procesado por Whisper IA local")

        mock_instance = MagicMock()
        mock_instance.transcribe.return_value = txt_path
        mock_transcriber_cls.return_value = mock_instance

        generator = VoiceDictationNotesGenerator(output_dir=temp_dir)
        text = generator.transcribe_audio_file(dummy_audio_path)

        assert text == "Dictado directo procesado por Whisper IA local"
        assert mock_transcriber_cls.call_count == 1
        args, kwargs = mock_transcriber_cls.call_args
        assert args[0] == dummy_audio_path
        assert kwargs.get('include_timestamps') is False
        assert "Dictado estructurado" in kwargs.get('initial_prompt', '')
        mock_instance.transcribe.assert_called_once()

    @patch('pipeline.dictation_notes.LLMManager')
    def test_generate_notes_from_text_success(self, mock_llm_cls):
        mock_llm_instance = MagicMock()
        mock_llm_instance.process_node.return_value = "# Apuntes de Dictado\n\n* **Resumen**: Prueba."
        mock_llm_cls.return_value = mock_llm_instance

        temp_dir = tempfile.mkdtemp()
        generator = VoiceDictationNotesGenerator(output_dir=temp_dir)
        generator.llm_manager = mock_llm_instance

        md_path, raw_path = generator.generate_notes_from_text("Dictado de prueba del usuario.")

        assert os.path.exists(md_path)
        assert os.path.exists(raw_path)
        with open(md_path, "r", encoding="utf-8") as f:
            content = f.read()
        assert "# Apuntes de Dictado" in content

    def test_generate_notes_empty_text_error(self):
        temp_dir = tempfile.mkdtemp()
        generator = VoiceDictationNotesGenerator(output_dir=temp_dir)
        with pytest.raises(ValueError, match="Dictation text is empty"):
            generator.generate_notes_from_text("")

    @patch('subprocess.run')
    def test_compress_to_ultra_light_mp3(self, mock_subproc):
        temp_dir = tempfile.mkdtemp()
        generator = VoiceDictationNotesGenerator(output_dir=temp_dir)
        out_mp3 = generator.compress_to_ultra_light_mp3("input.ogg", os.path.join(temp_dir, "test_min.mp3"))

        assert out_mp3 == os.path.join(temp_dir, "test_min.mp3")
        mock_subproc.assert_called_once()
        cmd = mock_subproc.call_args[0][0]
        assert "ffmpeg" in cmd
        assert "32k" in cmd
        assert "22050" in cmd

    @patch('subprocess.run')
    def test_compress_to_ultra_light_mp3_default_naming(self, mock_subproc):
        temp_dir = tempfile.mkdtemp()
        generator = VoiceDictationNotesGenerator(output_dir=temp_dir)
        out_mp3 = generator.compress_to_ultra_light_mp3("20261010_120000_dictado_raw.wav")
        expected_path = os.path.join(generator.raw_dir, "20261010_120000_dictado_min.mp3")
        assert out_mp3 == expected_path

    @patch('gi.repository.Gst.init')
    @patch('gi.repository.Gst.parse_launch')
    @patch('audio_recorder.AudioRecorder._discover_devices')
    def test_audio_recorder_pause_resume(self, mock_discover, mock_parse, mock_gst_init):
        from audio_recorder import AudioRecorder
        mock_pipeline = MagicMock()
        mock_parse.return_value = mock_pipeline
        mock_discover.return_value = ("mic_device", None)

        recorder = AudioRecorder("test.ogg")
        recorder.start()

        assert recorder._is_recording is True
        assert recorder.pause() is True
        assert recorder.is_paused() is True
        assert recorder.resume() is True
        assert recorder.is_paused() is False

    @patch('pipeline.dictation_notes.VoiceDictationNotesGenerator.compress_to_ultra_light_mp3')
    @patch('pipeline.dictation_notes.VoiceDictationNotesGenerator.transcribe_audio_file')
    @patch('pipeline.dictation_notes.LLMManager')
    def test_run_from_audio_full_workflow(self, mock_llm_cls, mock_transcribe, mock_compress):
        mock_transcribe.return_value = "Texto dictado sin compresión"
        mock_llm = MagicMock()
        mock_llm.process_node.return_value = "# Apuntes"
        mock_llm_cls.return_value = mock_llm

        temp_dir = tempfile.mkdtemp()
        mock_compress.return_value = os.path.join(temp_dir, "backup.mp3")

        generator = VoiceDictationNotesGenerator(output_dir=temp_dir)
        generator.llm_manager = mock_llm

        md_path, raw_path, backup_mp3 = generator.run_from_audio("input.wav")

        assert os.path.exists(md_path)
        assert backup_mp3 == os.path.join(temp_dir, "backup.mp3")
        mock_transcribe.assert_called_once_with("input.wav")
        mock_compress.assert_called_once_with("input.wav")

    @patch('pipeline.dictation_notes.VoiceDictationNotesGenerator.compress_to_ultra_light_mp3')
    @patch('pipeline.dictation_notes.VoiceDictationNotesGenerator.transcribe_audio_file')
    @patch('pipeline.dictation_notes.LLMManager')
    def test_run_from_audio_deletes_raw_wav(self, mock_llm_cls, mock_transcribe, mock_compress):
        mock_transcribe.return_value = "Texto dictado para prueba de borrado"
        mock_llm = MagicMock()
        mock_llm.process_node.return_value = "# Apuntes"
        mock_llm_cls.return_value = mock_llm

        temp_dir = tempfile.mkdtemp()
        dummy_wav = os.path.join(temp_dir, "dictado_raw.wav")
        with open(dummy_wav, "wb") as f:
            f.write(b"RIFF dummy wav")

        dummy_mp3 = os.path.join(temp_dir, "dictado_min.mp3")
        with open(dummy_mp3, "wb") as f:
            f.write(b"dummy mp3 data")

        mock_compress.return_value = dummy_mp3

        generator = VoiceDictationNotesGenerator(output_dir=temp_dir)
        generator.llm_manager = mock_llm

        md_path, raw_path, backup_mp3 = generator.run_from_audio(dummy_wav)

        assert os.path.exists(dummy_mp3)
        assert not os.path.exists(dummy_wav)

    @patch('pipeline.dictation_notes.LLMManager')
    def test_dictation_generator_uses_temperature_zero(self, mock_llm_cls):
        temp_dir = tempfile.mkdtemp()
        generator = VoiceDictationNotesGenerator(output_dir=temp_dir)
        mock_llm_cls.assert_called_once_with(temperature=0.0)
        assert generator.temperature == 0.0

    @patch('pipeline.dictation_notes.LLMManager')
    def test_run_from_file_txt_input(self, mock_llm_cls):
        mock_llm = MagicMock()
        mock_llm.process_node.return_value = "# Apuntes desde TXT"
        mock_llm_cls.return_value = mock_llm

        temp_dir = tempfile.mkdtemp()
        dummy_txt_path = os.path.join(temp_dir, "dictado_previo.txt")
        with open(dummy_txt_path, "w", encoding="utf-8") as f:
            f.write("Texto bruto guardado anteriormente")

        generator = VoiceDictationNotesGenerator(output_dir=temp_dir)
        generator.llm_manager = mock_llm

        md_path, raw_path, backup_mp3 = generator.run_from_file(dummy_txt_path)

        assert os.path.exists(md_path)
        assert os.path.exists(raw_path)
        assert backup_mp3 is None
        with open(md_path, "r", encoding="utf-8") as f:
            assert "# Apuntes desde TXT" in f.read()

    def test_dictation_prompt_empirical_rules(self):
        from pipeline.prompts import DICTATION_NOTES_PROMPT
        assert "ELIMINACIÓN TOTAL DE COMANDOS DE VOZ" in DICTATION_NOTES_PROMPT
        assert "DESARROLLO DIRECTO DE CONTENIDOS Y ORDEN SECUENCIAL" in DICTATION_NOTES_PROMPT
        assert "PROHIBIDO INCLUIR ESQUEMA O ÍNDICE INICIAL" in DICTATION_NOTES_PROMPT
        assert "PUNTOS Y SUBPUNTOS DENTRO DE LAS COLUMNAS" in DICTATION_NOTES_PROMPT
        assert "<br>" in DICTATION_NOTES_PROMPT
        assert (
            "PROHIBICIÓN ABSOLUTA DE REPETIR EL TEXTO DE UNA TABLA EN OTRA PARTE DE LOS APUNTES"
            in DICTATION_NOTES_PROMPT
        )
        assert "DELETREO FONÉTICO INTELIGENTE" in DICTATION_NOTES_PROMPT
        assert "PROHIBIDO DEJAR `A-B-C-D` EN LOS APUNTES" in DICTATION_NOTES_PROMPT
        assert "INCLUSIÓN OBLIGATORIA DE PALABRAS EN INGLÉS" in DICTATION_NOTES_PROMPT
        assert "CORRECCIÓN FONÉTICA" in DICTATION_NOTES_PROMPT
        assert "ESTRUCTURA Y FORMATO" in DICTATION_NOTES_PROMPT

    def test_remove_outline_section(self):
        from pipeline.dictation_chunker import DictationAssembler
        text = (
            "# Título\n\n## Esquema General de Contenidos\n\n"
            "1. Punto 1\n   - Sub A\n\n---\n\n## 1. Punto 1\n\nContenido"
        )
        cleaned = DictationAssembler.remove_outline_section(text)
        assert "## Esquema General de Contenidos" not in cleaned
        assert "## 1. Punto 1" in cleaned
        assert "# Título" in cleaned


class TestDictationPreprocessor:

    def test_spoken_punctuation_dos_puntos(self):
        from pipeline.dictation_preprocessor import DictationPreprocessor
        raw = "Fases de la planificación dos puntos diagnóstico y evaluación"
        result = DictationPreprocessor.process(raw)
        assert result == "Fases de la planificación: diagnóstico y evaluación"

    def test_spoken_punctuation_parenthesis(self):
        from pipeline.dictation_preprocessor import DictationPreprocessor
        raw1 = "Raynald Pineault abro paréntesis 1984 cierro paréntesis define el proceso"
        assert DictationPreprocessor.process(raw1) == "Raynald Pineault (1984) define el proceso"

        raw2 = "planificación táctica entre paréntesis cartera de servicios, contratos"
        assert "(cartera de servicios)" in DictationPreprocessor.process(raw2)

        raw3 = "Pineault de pánterismo solución óptima, continúa el plan"
        assert "(solución óptima)" in DictationPreprocessor.process(raw3)

    def test_spoken_punctuation_quotes(self):
        from pipeline.dictation_preprocessor import DictationPreprocessor
        raw = "Se define como abro comillas proceso continuo cierro comillas"
        assert DictationPreprocessor.process(raw) == 'Se define como "proceso continuo"'

    def test_spoken_structure_subpuntos_and_paragraphs(self):
        from pipeline.dictation_preprocessor import DictationPreprocessor
        raw = "Etapas del plan dos puntos subpunto diagnóstico subpunto priorización punto y aparte siguiente tema"
        result = DictationPreprocessor.process(raw)
        assert "- diagnóstico" in result
        assert "- priorización" in result
        assert "\n\n" in result

    def test_remove_repetition_loops(self):
        from pipeline.dictation_preprocessor import DictationPreprocessor
        raw = (
            "Es un proceso de la respiración.\n"
            "Es un proceso de la respiración.\n"
            "Es un proceso de la respiración.\n"
            "Gracias.\n"
            "Gracias.\n"
            "Diagnóstico de certeza.\n"
            "Base de tratamiento.\n"
            "Para el control de síntomas.\n"
            "Base de tratamiento.\n"
            "Para el control de síntomas.\n"
        )
        cleaned = DictationPreprocessor.remove_repetition_loops(raw)
        lines = [line for line in cleaned.splitlines() if line.strip()]
        assert lines == [
            "Es un proceso de la respiración.",
            "Diagnóstico de certeza.",
            "Base de tratamiento.",
            "Para el control de síntomas."
        ]

    def test_normalize_spelled_sequences(self):
        from pipeline.dictation_preprocessor import DictationPreprocessor
        res1 = DictationPreprocessor.process("H-A-P-P-I, griega, S-L-A-P-P-I-N-G")
        assert "H-A-P-P-Y" in res1

        res2 = DictationPreprocessor.process("B-U-L-L-I-Y-N y latina N-G")
        assert "B-U-L-L-I-Y-N-I-N-G" in res2

        res3 = DictationPreprocessor.process("M-A-S-I-N-O-U-D-Oble")
        assert "M-A-S-I-N-O-W" in res3

        res4 = DictationPreprocessor.process("B, D, A, R, D, T, A, L, A, N, F, F y grieban")
        assert "F-Y" in res4

        res5 = DictationPreprocessor.process("B-O-R-R-E-L-L-I. Latina y C-A-R-R-I-O")
        assert "B-O-R-R-E-L-L-I" in res5
        assert "latina" not in res5.lower()

    def test_spoken_formatting_mayusculas(self):
        from pipeline.dictation_preprocessor import DictationPreprocessor
        # Prefix
        res1 = DictationPreprocessor.process("En mayúsculas contraindicada, fisioterapia respiratoria.")
        assert "CONTRAINDICADA" in res1
        assert "en mayúsculas" not in res1.lower()

        # Prefix with ponme
        res2 = DictationPreprocessor.process("Ponme en letras mayúsculas órgano de la palabra.")
        assert "ÓRGANO DE LA PALABRA" in res2

        # Suffix
        res3 = DictationPreprocessor.process("Ponme presión negativa en letras mayúsculas.")
        assert "PRESIÓN NEGATIVA" in res3

        # Suffix with comma
        res4 = DictationPreprocessor.process("expulsión de sangre por la boca, boca en letras mayúsculas, siguiente")
        assert "BOCA" in res4

    def test_spoken_formatting_asteriscos(self):
        from pipeline.dictation_preprocessor import DictationPreprocessor
        # Double asterisks
        res1 = DictationPreprocessor.process("por procesos, asterisco asterisco y gestión clínica")
        assert "★★" in res1
        assert "asterisco" not in res1.lower()

        # Un par de asteriscos
        res2 = DictationPreprocessor.process("vamos a poner aquí un par de asteriscos, que es clave")
        assert "★★" in res2

        # Single asterisk
        res3 = DictationPreprocessor.process("método Hanlon, asteriscos, más utilizado")
        assert "★" in res3

        # Clinical medical term asterixis / asterisis must NOT be altered
        res4 = DictationPreprocessor.process("El paciente presenta flapping o asterisis.")
        assert "asterisis" in res4

    def test_spoken_formatting_resaltado(self):
        from pipeline.dictation_preprocessor import DictationPreprocessor
        res = DictationPreprocessor.process("resalta este dato importante, siguiente tema")
        assert "**este dato importante**" in res


class TestDictationChunkerAndAssembler:

    def test_chunker_short_text_single_chunk(self):
        from pipeline.dictation_chunker import DictationChunker
        short_text = "Dictado breve sobre la fiebre amarilla y el dengue."
        chunks = DictationChunker.split(short_text)
        assert len(chunks) == 1
        assert chunks[0] == short_text

    def test_chunker_long_text_transition_cue(self):
        from pipeline.dictation_chunker import DictationChunker
        para1 = "Tema uno sobre epidemiología y zoonosis de la peste. " * 100
        cue = "Siguiente tema pasamos a las rickettsias y el tifus exantémico. "
        para2 = "Detalles sobre rickettsias y garrapatas de la fiebre botonosa. " * 100
        long_text = f"{para1}\n\n{cue}{para2}"

        chunks = DictationChunker.split(long_text)
        assert len(chunks) == 2
        assert chunks[1].startswith("Siguiente tema")
        assert "rickettsias" in chunks[1]

    def test_chunker_long_text_paragraph_break(self):
        from pipeline.dictation_chunker import DictationChunker
        para1 = "Primer bloque de apuntes clínicos sobre metodología. " * 110
        para2 = "Segundo bloque de apuntes clínicos sobre enfermería comunitaria. " * 110
        long_text = f"{para1}\n\n{para2}"

        chunks = DictationChunker.split(long_text)
        assert len(chunks) == 2
        assert "comunitaria" in chunks[1]

    def test_assembler_single_chunk(self):
        from pipeline.dictation_chunker import DictationAssembler
        single = "---\ntitle: Apuntes\n---\n\n## Tema 1\n* Detalle"
        assert DictationAssembler.assemble([single]) == single

    def test_assembler_multiple_chunks_unifies_yaml_and_questions(self):
        from pipeline.dictation_chunker import DictationAssembler
        c1 = (
            "---\ntitle: Dictado Completo\ndate: 2026-09-30\n---\n\n"
            "## Tema 1: Zoonosis\n* Agente: Yersinia pestis\n\n"
            "## Cuestionario de Autoevaluación\n"
            "> [!question]- ¿Cuál es el vector de la peste?\n"
            "> **Respuesta Clave**: Pulga Xenopsylla cheopis."
        )
        c2 = (
            "---\ntitle: Parte 2\n---\n\n"
            "## Tema 2: Rickettsias\n* Agente: Rickettsia prowazekii\n\n"
            "## Cuestionario de Autoevaluación\n"
            "> [!question]- ¿Cuál es el vector del tifus exantémico?\n"
            "> **Respuesta Clave**: Piojos."
        )

        assembled = DictationAssembler.assemble([c1, c2])
        assert assembled.count("---") == 2
        assert assembled.count("## Cuestionario de Autoevaluación") == 1
        assert "title: Dictado Completo" in assembled
        assert "title: Parte 2" not in assembled
        assert "## Tema 1: Zoonosis" in assembled
        assert "## Tema 2: Rickettsias" in assembled
        assert "¿Cuál es el vector de la peste?" in assembled
        assert "¿Cuál es el vector del tifus exantémico?" in assembled

    def test_clean_generated_markdown_strips_literal_spellings(self):
        from pipeline.dictation_chunker import DictationAssembler
        md = "Autor: **Caplan** (C-A-P-L-A-N) y escala **LIPT-60** de **Leymann** (L-E-Y-M-A-N-N)."
        cleaned = DictationAssembler.clean_generated_markdown(md)
        assert "(C-A-P-L-A-N)" not in cleaned
        assert "(L-E-Y-M-A-N-N)" not in cleaned
        assert "**Caplan**" in cleaned
        assert "**LIPT-60**" in cleaned

    @patch('pipeline.dictation_notes.LLMManager')
    def test_generate_notes_from_long_text_multi_chunk(self, mock_llm_cls):
        from pipeline.dictation_notes import VoiceDictationNotesGenerator

        mock_llm_instance = MagicMock()
        # Mock chunk 1 and chunk 2 responses
        mock_llm_instance.process_node.side_effect = [
            (
                "---\ntitle: Dictado EIR\n---\n\n## Bloque 1\n* Concepto 1\n\n"
                "## Cuestionario de Autoevaluación\n> [!question]- P1?"
            ),
            (
                "---\ntitle: Dictado EIR Parte 2\n---\n\n## Bloque 2\n* Concepto 2\n\n"
                "## Cuestionario de Autoevaluación\n> [!question]- P2?"
            ),
        ]
        mock_llm_cls.return_value = mock_llm_instance

        temp_dir = tempfile.mkdtemp()
        generator = VoiceDictationNotesGenerator(output_dir=temp_dir)
        generator.llm_manager = mock_llm_instance

        # Create a text with ~3100 words to trigger 2 chunks above 2800-word threshold
        long_dictation = (
            ("Tema uno sobre el método Hanlon y priorización de problemas de salud. " * 150) +
            "\n\nSiguiente tema pasamos a la matriz DAFO y la planificación estratégica. " +
            ("Detalles sobre fortalezas, debilidades, oportunidades y amenazas. " * 170)
        )

        callback_msgs = []

        def status_cb(msg, progress):
            callback_msgs.append((msg, progress))

        md_path, raw_path = generator.generate_notes_from_text(long_dictation, status_callback=status_cb)

        assert os.path.exists(md_path)
        assert os.path.exists(raw_path)
        assert mock_llm_instance.process_node.call_count == 2

        with open(md_path, "r", encoding="utf-8") as f:
            content = f.read()

        assert "## Bloque 1" in content
        assert "## Bloque 2" in content
        assert content.count("## Cuestionario de Autoevaluación") == 1
        assert "P1?" in content
        assert "P2?" in content

        # Check status callback received chunk notifications
        chunk_updates = [m for m, p in callback_msgs if "bloque temático" in m.lower()]
        assert len(chunk_updates) >= 2

        # Verify chunk 1 prompt does not request ## ESQUEMA GENERAL DE CONTENIDOS
        first_call_user_content = mock_llm_instance.process_node.call_args_list[0].kwargs.get("user_content", "")
        assert "ESQUEMA GENERAL DE CONTENIDOS" not in first_call_user_content
        assert "SIN ESQUEMA INICIAL" in first_call_user_content

    def test_preprocessor_new_spoken_variants(self):
        from pipeline.dictation_preprocessor import DictationPreprocessor

        raw = (
            "Me vas a poner asterisco, asterisco en cirugía. "
            "El pomesterisco en anticuerpos. "
            "Esto, pónmelo en mayúsculas localizado. "
            "Ponme en mayúsculas presión negativa, y 1T mayúsculas. "
            "Polme mayúscula urgente."
        )
        cleaned = DictationPreprocessor.process(raw)
        assert "★★" in cleaned
        assert "★" in cleaned
        assert "LOCALIZADO" in cleaned
        assert "PRESIÓN NEGATIVA" in cleaned
        assert "1T" in cleaned
        assert "URGENTE" in cleaned
        assert "asteripa" not in cleaned.lower()

    def test_clean_generated_markdown_fixes_orphan_stars(self):
        from pipeline.dictation_chunker import DictationAssembler

        md = (
            "## Cirugía Oncológica\n\n**★★**\n\n- Detalle 1\n\n"
            "### Anticuerpos Monoclonales\n\n- **★★**\n\n- Detalle 2"
        )
        cleaned = DictationAssembler.clean_generated_markdown(md)
        assert "## Cirugía Oncológica (★★)" in cleaned
        assert "### Anticuerpos Monoclonales (★★)" in cleaned
        assert "\n**★★**\n" not in cleaned
        assert "- **★★**" not in cleaned
