#!/usr/bin/env python3
"""
Script dedicado para procesar y recuperar la grabación del 20 de noviembre de 2026 (15:40 - 20:58).
Duración total: 5 horas, 18 minutos y 27 segundos.
"""

import os
import sys
import shutil
from datetime import datetime

# Añadir directorio actual
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import config
from processor import MediaProcessor

VIDEO_FILE = "/home/cristina/Vídeos/temp_zoom_video_1795185609.webm"
AUDIO_FILE = "/home/cristina/Documentos/grabarPantalla/.temp/temp_zoom_audio_1795185609.ogg"
OUTPUT_MP4 = "/home/cristina/Documentos/Zoom/20261120_2058.mp4"
OUTPUT_MP3 = "/home/cristina/Documentos/Zoom/20261120_2058.mp3"

def main():
    print("=" * 65)
    print("  RECUPERACIÓN DE GRABACIÓN ZOOM - 20 DE NOVIEMBRE DE 2026")
    print("=" * 65)

    if not os.path.exists(VIDEO_FILE):
        print(f"[ERROR] Archivo de vídeo no encontrado: {VIDEO_FILE}")
        sys.exit(1)

    if not os.path.exists(AUDIO_FILE):
        print(f"[ERROR] Archivo de audio no encontrado: {AUDIO_FILE}")
        sys.exit(1)

    print(f"Vídeo de origen: {VIDEO_FILE} ({os.path.getsize(VIDEO_FILE):,} bytes)")
    print(f"Audio de origen: {AUDIO_FILE} ({os.path.getsize(AUDIO_FILE):,} bytes)")
    print(f"Destino MP4:     {OUTPUT_MP4}")
    print(f"Destino MP3:     {OUTPUT_MP3}")
    print("-" * 65)
    print("Iniciando fusión y compresión FFmpeg...")

    processor = MediaProcessor()

    last_pct = [-1]
    def on_progress(p):
        pct = int(p * 100)
        if pct != last_pct[0] and pct % 5 == 0:
            last_pct[0] = pct
            print(f"  [Progreso] {pct}% completado...")
            sys.stdout.flush()

    # NOTA: En este script de recuperación NO eliminamos los temporales automáticamente
    # hasta que el usuario confirme que el vídeo ha quedado perfecto.
    total_duration = processor.get_duration(VIDEO_FILE)
    if total_duration <= 0.0:
        total_duration = processor.get_duration(AUDIO_FILE)

    sync_offset = getattr(config, "AUDIO_SYNC_OFFSET", 0.2)
    cmd = [
        processor.ffmpeg_path,
        "-y"
    ]
    if sync_offset < 0.0:
        cmd.extend(["-itsoffset", str(abs(sync_offset))])
    cmd.extend(["-i", VIDEO_FILE])
    if sync_offset > 0.0:
        cmd.extend(["-itsoffset", str(sync_offset)])
    cmd.extend(["-i", AUDIO_FILE])

    cmd.extend([
        "-map", "0:v",
        "-map", "1:a",
        "-filter:v", f"fps=fps={config.VIDEO_FRAMERATE}",
        "-c:v", config.VIDEO_CODEC,
        "-crf", str(config.VIDEO_CRF),
        "-preset", config.VIDEO_PRESET,
        "-tune", config.VIDEO_TUNE,
        "-c:a", config.AUDIO_CODEC,
        "-b:a", config.AUDIO_BITRATE,
        "-pix_fmt", config.VIDEO_PIX_FMT,
        "-progress", "pipe:1",
        OUTPUT_MP4,
        "-map", "1:a",
        "-c:a", "libmp3lame",
        "-b:a", getattr(config, "AUDIO_MP3_BITRATE", "128k"),
        OUTPUT_MP3
    ])

    success = processor._run_ffmpeg_command(cmd, OUTPUT_MP4, total_duration, progress_callback=on_progress)
    if success:
        print("\n" + "=" * 65)
        print(" [ÉXITO] Grabación recuperada y guardada correctamente:")
        print(f"   MP4: {OUTPUT_MP4}")
        print(f"   MP3: {OUTPUT_MP3}")
        print("=" * 65)
    else:
        print("\n[ERROR] Hubo un error durante la codificación con FFmpeg.")
        sys.exit(1)

if __name__ == "__main__":
    main()
