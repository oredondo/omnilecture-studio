import os
import logging
from datetime import datetime
import tempfile

import config
from pipeline.llm_manager import LLMManager
from pipeline.prompts import DICTATION_NOTES_PROMPT
from pipeline.transcription import AudioTranscriber

logger = logging.getLogger("VoiceDictationNotesGenerator")


class VoiceDictationNotesGenerator:
    """Orchestrator for transcribing audio dictations and generating
    structured AI study notes using remote Leria or local Whisper AI."""

    def __init__(
        self,
        output_dir: str = None,
        temperature: float = 0.0,
        use_remote_whisper: bool = None
    ):
        self.output_dir = output_dir or os.path.join(config.OUTPUT_DIR, "apuntes_dictados")
        self.raw_dir = os.path.join(self.output_dir, "bruto")
        os.makedirs(self.output_dir, exist_ok=True)
        os.makedirs(self.raw_dir, exist_ok=True)
        self.temperature = temperature
        self.llm_manager = LLMManager(temperature=self.temperature)
        if use_remote_whisper is None:
            import pipeline_config
            self.use_remote_whisper = getattr(pipeline_config, "USE_REMOTE_WHISPER", True)
        else:
            self.use_remote_whisper = use_remote_whisper

    def compress_to_ultra_light_mp3(
        self,
        input_audio_path: str,
        output_mp3_path: str = None,
        clean_noise: bool = True,
        remove_silence: bool = True
    ) -> str:
        if not output_mp3_path:
            base_name = os.path.splitext(os.path.basename(input_audio_path))[0]
            if base_name.endswith("_raw"):
                mp3_name = f"{base_name[:-4]}_min.mp3"
            elif not base_name.endswith("_min"):
                mp3_name = f"{base_name}_min.mp3"
            else:
                mp3_name = f"{base_name}.mp3"
            output_mp3_path = os.path.join(self.raw_dir, mp3_name)

        audio_filters = []
        if clean_noise:
            audio_filters.append("highpass=f=100,lowpass=f=4000,afftdn=nr=10")
        if remove_silence:
            audio_filters.append(
                "silenceremove=start_periods=1:start_duration=0.1:start_threshold=-35dB:"
                "stop_periods=-1:stop_duration=0.4:stop_threshold=-35dB"
            )

        cmd = [
            "ffmpeg", "-y",
            "-i", input_audio_path,
            "-ac", "1",
            "-ar", "22050",
            "-b:a", "32k"
        ]
        if audio_filters:
            cmd.extend(["-af", ",".join(audio_filters)])
        cmd.extend(["-codec:a", "libmp3lame", output_mp3_path])

        logger.info(f"Compressing dictation audio with noise/silence filters to ultra-light MP3: {output_mp3_path}")
        import subprocess
        subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True)
        return output_mp3_path

    def transcribe_audio_file(self, audio_path: str, status_callback=None) -> str:
        """Transcribes an audio file (.wav, .mp3, .ogg, .flac, etc.) using Whisper AI (remote or local)."""
        if not os.path.exists(audio_path):
            raise FileNotFoundError(f"Audio file not found: {audio_path}")

        mode_str = "remoto (Leria API)" if self.use_remote_whisper else "local (faster-whisper)"
        logger.info(f"Transcribing dictation audio file directly with Whisper {mode_str}: {audio_path}")

        dictation_prompt = (
            "Dictado estructurado de apuntes de enfermería para la oposición EIR. "
            "Salud Pública y Comunitaria: Johann Peter Frank, Jenner, Semmelweis, John Snow, Winslow, "
            "Sigerist, Stampar, Milton Terris, Laín Entralgo, Salleras, Leavell y Clark, Lalonde, Alma-Ata. "
            "Geriatría: VGI, Marjorie Warren, Rubenstein, Katz, Barthel, Lawton y Brody, MNA, MUST, IRNG, "
            "Yesavage, Pfeiffer, Folstein, Braden, Norton, Downton, Tinetti, Fried, STOPP/START. "
            "Hematología y Oncología: VCM, HCM, ferritina, sideremia, transferrina, reticulocitos, Schilling, "
            "Cooley, TNM, Tis, SIADH, PAAF, Gammagrafía, CEA, PSA, CA-125, AFP, Bence Jones, BRCA1, BRCA2. "
            "Psicosociales: Atkinson, Shiffrin, Tulving, Ebbinghaus, Brown-Peterson, Spearman, Cattell, Horn, "
            "Sternberg, Salovey, Mayer, Piaget, Beck, Ellis, Skinner, Chomsky, Vygotsky, Wechsler, Buckman, "
            "SPIKES, Borrell i Carrió, Bowlby, Parkes, Robertson, Kübler-Ross, Worden, Lazarus, Folkman, "
            "Selye, Maslach, Burnout, Leymann, Mobbing, Olweus, Bullying, Bertalanffy, Peplau, Rogers, Snyder."
        )
        transcriber = AudioTranscriber(
            audio_path,
            tempfile.gettempdir(),
            include_timestamps=False,
            initial_prompt=dictation_prompt,
            use_remote=self.use_remote_whisper
        )
        temp_txt_path = transcriber.transcribe(status_callback=status_callback)

        raw_text = ""
        if os.path.exists(temp_txt_path):
            with open(temp_txt_path, "r", encoding="utf-8") as f:
                raw_text = f.read().strip()
            try:
                os.remove(temp_txt_path)
            except OSError:
                pass

        if not raw_text:
            raise ValueError(
                "No se detectó voz inteligible en el audio. Asegúrate de hablar claro y cerca del micrófono."
            )

        logger.info(f"Whisper {mode_str} transcription completed successfully.")
        return raw_text

    def generate_notes_from_text(self, dictation_text: str, status_callback=None) -> tuple[str, str]:
        """Generates structured markdown study notes from transcribed text via LLM."""
        if not dictation_text or not dictation_text.strip():
            raise ValueError("Dictation text is empty. Cannot generate notes.")

        if status_callback:
            status_callback("Procesando dictado con IA (LangChain)...", 0.5)

        now = datetime.now()
        timestamp = now.strftime("%Y%m%d_%H%M")
        raw_text_filename = f"{timestamp}_dictado_bruto.txt"
        raw_text_path = os.path.join(self.raw_dir, raw_text_filename)

        with open(raw_text_path, "w", encoding="utf-8") as f:
            f.write(dictation_text)

        from pipeline.dictation_preprocessor import DictationPreprocessor
        preprocessed_text = DictationPreprocessor.process(dictation_text)

        from pipeline.dictation_chunker import DictationChunker, DictationAssembler
        chunks = DictationChunker.split(
            preprocessed_text,
            target_chunk_words=1800,
            min_threshold_words=2800
        )
        num_chunks = len(chunks)
        total_words = len(preprocessed_text.split())
        logger.info(f"Dictation pre-node divided input into {num_chunks} chunk(s) (total words: {total_words}).")

        chunk_notes_list = []
        for i, chunk_content in enumerate(chunks):
            if num_chunks > 1:
                chunk_words = len(chunk_content.split())
                logger.info(f"Processing dictation chunk {i+1}/{num_chunks} ({chunk_words} words)...")
                if status_callback:
                    progress = 0.50 + (i / num_chunks) * 0.38
                    status_callback(f"Procesando bloque temático {i+1} de {num_chunks} con IA...", progress)

                if i == 0:
                    chunk_user_content = (
                        f"--- BLOQUE TEMÁTICO 1 DE {num_chunks} DEL DICTADO "
                        f"(INCLUIR # TÍTULO PRINCIPAL Y PASAR DIRECTAMENTE AL DESARROLLO TEMÁTICO SIN ESQUEMA INICIAL) ---\n\n"
                        f"{chunk_content}"
                    )
                else:
                    chunk_user_content = (
                        f"--- BLOQUE TEMÁTICO {i+1} DE {num_chunks} DEL DICTADO "
                        f"(CONTINUACIÓN DIRECTA: NO REPETIR # TÍTULO PRINCIPAL NI ## ESQUEMA GENERAL) ---\n\n"
                        f"{chunk_content}"
                    )
            else:
                logger.info("Sending preprocessed dictation to LLM for structured notes generation...")
                if status_callback:
                    status_callback("Procesando dictado con IA (LangChain)...", 0.6)
                chunk_user_content = preprocessed_text

            formatted_chunk = self.llm_manager.process_node(
                system_prompt=DICTATION_NOTES_PROMPT,
                user_content=chunk_user_content
            )
            chunk_notes_list.append(formatted_chunk)

        if num_chunks > 1:
            if status_callback:
                status_callback("Ensamblando y consolidando apuntes temáticos...", 0.90)
            formatted_notes = DictationAssembler.assemble(chunk_notes_list)
        else:
            formatted_notes = DictationAssembler.clean_generated_markdown(chunk_notes_list[0])

        md_filename = f"{timestamp}_dictado.md"
        md_path = os.path.join(self.output_dir, md_filename)

        with open(md_path, "w", encoding="utf-8") as f:
            f.write(formatted_notes)

        if status_callback:
            status_callback("¡Apuntes de dictado generados con éxito!", 1.0)

        logger.info(f"Dictation study notes saved to: {md_path}")
        return md_path, raw_text_path

    def run_from_audio(self, audio_path: str, status_callback=None) -> tuple[str, str, str]:
        """Full pipeline: transcribes uncompressed audio, generates AI study notes, and saves compressed MP3 backup."""
        if status_callback:
            mode_desc = "Whisper remoto" if self.use_remote_whisper else "Whisper local"
            status_callback(f"Transcribiendo dictado ({mode_desc})...", 0.2)

        if status_callback:
            dictation_text = self.transcribe_audio_file(audio_path, status_callback=status_callback)
        else:
            dictation_text = self.transcribe_audio_file(audio_path)

        md_path, raw_text_path = self.generate_notes_from_text(dictation_text, status_callback=status_callback)

        if status_callback:
            status_callback("Guardando copia de seguridad en MP3 comprimido (32k mono)...", 0.85)

        backup_mp3_path = self.compress_to_ultra_light_mp3(audio_path)

        # Si el audio de entrada es un WAV o se encuentra en TEMP_DIR, eliminarlo tras comprimir a MP3
        if backup_mp3_path and os.path.exists(backup_mp3_path) and os.path.getsize(backup_mp3_path) > 0:
            if audio_path and os.path.exists(audio_path) and audio_path != backup_mp3_path:
                is_in_temp = os.path.abspath(audio_path).startswith(os.path.abspath(config.TEMP_DIR))
                is_wav = audio_path.lower().endswith(".wav")
                if is_in_temp or is_wav:
                    try:
                        os.remove(audio_path)
                        logger.info(f"Eliminado archivo temporal/WAV tras comprimir a MP3: {audio_path}")
                    except Exception as e:
                        logger.warning(f"No se pudo eliminar el archivo temporal {audio_path}: {e}")

        if status_callback:
            status_callback("¡Dictado procesado y respaldado con éxito!", 1.0)

        return md_path, raw_text_path, backup_mp3_path

    def run_from_file(self, file_path: str, status_callback=None) -> tuple[str, str, str | None]:
        """Processes either an audio file or an existing raw text file (.txt)."""
        if file_path.lower().endswith(".txt"):
            if status_callback:
                status_callback("Leyendo texto bruto de dictado...", 0.2)
            with open(file_path, "r", encoding="utf-8") as f:
                dictation_text = f.read()
            md_path, raw_text_path = self.generate_notes_from_text(dictation_text, status_callback=status_callback)
            return md_path, raw_text_path, None
        else:
            return self.run_from_audio(file_path, status_callback=status_callback)
