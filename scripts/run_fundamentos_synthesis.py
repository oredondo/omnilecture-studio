#!/usr/bin/env python3
import os
import sys
import logging

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from pipeline.topic_synthesizer import TopicSynthesizer
import config

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s [%(levelname)s] %(name)s: %(message)s'
)
logger = logging.getLogger("RunFundamentosSynthesis")

def main():
    class_notes = [
        "/home/cristina/Documentos/Zoom/apuntes/1. Fundamentos I (1ª)_apuntes_EIR.md",
        "/home/cristina/Documentos/Zoom/apuntes/1. Fundamentos II (1ª)_apuntes_EIR.md",
    ]
    dictations_dir = "/home/cristina/Documentos/Zoom/apuntes_dictados/1. Fundamentos"

    print("====================================================================")
    print(" INICIANDO PIPELINE: ESQUEMA, RESUMEN Y FOCO DOCENTE (PILOTO FUNDAMENTOS)")
    print("====================================================================")
    print("Clases a analizar:")
    for cn in class_notes:
        print(f"  - {cn} (existe: {os.path.exists(cn)})")
    print(f"Directorio de dictados: {dictations_dir} (existe: {os.path.exists(dictations_dir)})")
    print("--------------------------------------------------------------------")

    synthesizer = TopicSynthesizer()

    def print_progress(msg: str, fraction: float):
        pct = int(fraction * 100)
        print(f"[{pct}%] {msg}")

    md_path, pdf_path = synthesizer.run(
        class_notes_sources=class_notes,
        dictation_sources=dictations_dir,
        subject_title="Fundamentos de Enfermería I y II",
        compile_pdf=True,
        status_callback=print_progress
    )

    print("\n====================================================================")
    print(" ¡PROCESAMIENTO FINALIZADO CON ÉXITO!")
    print("====================================================================")
    print(f"Documento Markdown generado: {md_path}")
    print(f"Documento PDF optimizado:    {pdf_path}")
    print("====================================================================")

if __name__ == "__main__":
    main()
