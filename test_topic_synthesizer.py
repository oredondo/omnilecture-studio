import os
import sys
import tempfile
import pytest
from unittest.mock import MagicMock, patch

sys.path.insert(0, os.path.abspath(os.path.dirname(__file__)))

from pipeline.topic_synthesizer import TopicSynthesizer


class TestTopicSynthesizer:

    def test_resolve_paths_and_read_documents(self):
        temp_dir = tempfile.mkdtemp()
        f1 = os.path.join(temp_dir, "doc1.md")
        f2 = os.path.join(temp_dir, "doc2.md")
        f_txt = os.path.join(temp_dir, "ignore.txt")

        with open(f1, "w", encoding="utf-8") as f:
            f.write("# Doc 1\nContenido 1")
        with open(f2, "w", encoding="utf-8") as f:
            f.write("# Doc 2\nContenido 2")
        with open(f_txt, "w", encoding="utf-8") as f:
            f.write("No markdown")

        synth = TopicSynthesizer(output_dir=temp_dir)
        paths = synth._resolve_paths(temp_dir)
        assert len(paths) == 2
        assert f1 in paths and f2 in paths
        assert f_txt not in paths

        text = synth._read_documents(paths)
        assert "Contenido 1" in text
        assert "Contenido 2" in text

    def test_extract_h2_sections(self):
        md = """# Título General
Intro de prueba

## Historia de la Enfermería
Contenido sobre Nightingale y Collier.

## Proceso de Atención de Enfermería
Contenido sobre fases y valoración.
"""
        sections = TopicSynthesizer._extract_h2_sections(md)
        assert len(sections) == 3
        assert sections[0][0] == "Introducción General"
        assert sections[1][0] == "Historia de la Enfermería"
        assert sections[2][0] == "Proceso de Atención de Enfermería"
        assert "Nightingale" in sections[1][1]
        assert "valoración" in sections[2][1]

    def test_group_sections_into_pillars(self):
        synth = TopicSynthesizer()
        sections = [
            ("Sección 1", "Texto corto 1"),
            ("Sección 2", "Texto corto 2"),
            ("Cuestionario de Autoevaluación", "Preguntas a ignorar"),
            ("Sección 3", "Texto largo " * 500),
            ("Sección 4", "Texto final"),
        ]
        pillars = synth.group_sections_into_pillars(sections, max_chars_per_pillar=500)
        assert len(pillars) >= 2
        # Cuestionario should be excluded from pillars
        assert not any("Cuestionario" in p[0] for p in pillars)

    @patch("pipeline.topic_synthesizer.LLMManager")
    def test_synthesizer_run_flow(self, mock_llm_cls):
        mock_llm = MagicMock()
        mock_llm.process_node.side_effect = [
            "### 1. 📐 Esquema Bloque 1\n* Punto 1\n### 2. 📝 Resumen\nResumen\n### 3. 🎯 Foco Docente\nOjo EIR",
            "## ⚡ Arsenal Rápido de Examen\n| Concepto | Clave |\n|---|---|\n| Henderson | SACO |",
            "## 🧠 Cuestionario de Autoevaluación Activa\n> [!question]- ¿Pregunta?\n> Respuesta"
        ]
        mock_llm_cls.return_value = mock_llm

        temp_dir = tempfile.mkdtemp()
        cn_file = os.path.join(temp_dir, "clase_test_apuntes_EIR.md")
        dict_file = os.path.join(temp_dir, "dictado_test.md")

        with open(cn_file, "w", encoding="utf-8") as f:
            f.write("## Tema 1: Modelos de Cuidados\nExplicación verbal del profesor con asteriscos ★★.")
        with open(dict_file, "w", encoding="utf-8") as f:
            f.write("# Dictado 1\n| Autora | Palabra |\n|---|---|\n| Orem | Autocuidado |")

        synth = TopicSynthesizer(output_dir=temp_dir, llm_manager=mock_llm)
        out_md, out_pdf = synth.run(
            class_notes_sources=cn_file,
            dictation_sources=dict_file,
            subject_title="Fundamentos Test",
            compile_pdf=False
        )

        assert os.path.exists(out_md)
        with open(out_md, "r", encoding="utf-8") as f:
            content = f.read()

        assert "title: \"Fundamentos Test - Esquema Maestro y Resumen de Alto Rendimiento\"" in content
        assert "Arsenal Rápido de Examen" in content
        assert "Esquema Bloque 1" in content
        assert "Cuestionario de Autoevaluación Activa" in content
