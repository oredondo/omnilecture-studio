import os
import re
import glob
import logging
from datetime import datetime
from typing import List, Dict, Any, Optional, Tuple, Callable

import config
from pipeline.llm_manager import LLMManager
from pipeline.prompts import TOPIC_SYNTHESIS_PROMPT

logger = logging.getLogger("TopicSynthesizer")


class TopicSynthesizer:
    """Pipeline that ingests class notes and dictation markdown documents,
    extracts the teacher's verbal focus and exam emphasis, and synthesizes
    a master hierarchical outline, high-yield summary, and EIR focus block."""

    def __init__(
        self,
        output_dir: Optional[str] = None,
        llm_manager: Optional[LLMManager] = None,
        temperature: float = 0.2
    ):
        base_output = output_dir or getattr(config, "OUTPUT_DIR", None) or "/tmp"
        self.output_dir = os.path.join(base_output, "esquemas_resumenes")
        os.makedirs(self.output_dir, exist_ok=True)
        self.llm_manager = llm_manager or LLMManager(temperature=temperature)

    @staticmethod
    def _resolve_paths(sources: List[str] | str) -> List[str]:
        """Resolves file paths, directories, or glob patterns into a sorted list of markdown files."""
        valid_paths = []
        if isinstance(sources, str):
            if os.path.isdir(sources):
                valid_paths = sorted(glob.glob(os.path.join(sources, "*.md")))
            elif "*" in sources:
                valid_paths = sorted(glob.glob(sources))
            elif os.path.isfile(sources) and sources.endswith(".md"):
                valid_paths = [sources]
        elif isinstance(sources, (list, tuple)):
            for item in sources:
                if isinstance(item, str):
                    if os.path.isdir(item):
                        valid_paths.extend(sorted(glob.glob(os.path.join(item, "*.md"))))
                    elif os.path.isfile(item) and item.endswith(".md"):
                        valid_paths.append(item)
        return sorted(list(set(valid_paths)))

    @staticmethod
    def _read_documents(paths: List[str]) -> str:
        """Reads and joins the text from a list of markdown file paths."""
        docs = []
        for p in paths:
            if os.path.isfile(p):
                try:
                    with open(p, "r", encoding="utf-8") as f:
                        content = f.read().strip()
                        if content:
                            docs.append(f"<!-- ORIGEN: {os.path.basename(p)} -->\n{content}")
                except Exception as e:
                    logger.warning(f"No se pudo leer el archivo {p}: {e}")
        return "\n\n".join(docs)

    @staticmethod
    def _extract_h2_sections(markdown_text: str) -> List[Tuple[str, str]]:
        """Splits markdown into (h2_heading, section_text) tuples."""
        sections = []
        lines = markdown_text.splitlines()
        current_title = "Introducción General"
        current_lines = []

        for line in lines:
            if line.startswith("## "):
                if current_lines:
                    sections.append((current_title, "\n".join(current_lines).strip()))
                current_title = line[3:].strip()
                current_lines = [line]
            else:
                current_lines.append(line)

        if current_lines:
            sections.append((current_title, "\n".join(current_lines).strip()))

        return sections

    def group_sections_into_pillars(
        self,
        class_sections: List[Tuple[str, str]],
        max_chars_per_pillar: int = 35000
    ) -> List[Tuple[str, str]]:
        """Groups sequential sections into logical thematic pillars with balanced sizes."""
        if not class_sections:
            return []

        pillars = []
        current_pillar_titles = []
        current_pillar_text = []
        current_chars = 0

        for title, text in class_sections:
            # Skip empty autoevaluation sections from raw class notes to avoid noise
            if "cuestionario" in title.lower() or "autoevaluación" in title.lower():
                continue

            sec_chars = len(text)
            if current_chars + sec_chars > max_chars_per_pillar and current_pillar_text:
                pillar_name = " - ".join(current_pillar_titles[:2])
                pillars.append((pillar_name, "\n\n".join(current_pillar_text)))
                current_pillar_titles = [title]
                current_pillar_text = [text]
                current_chars = sec_chars
            else:
                current_pillar_titles.append(title)
                current_pillar_text.append(text)
                current_chars += sec_chars

        if current_pillar_text:
            pillar_name = " - ".join(current_pillar_titles[:2])
            pillars.append((pillar_name, "\n\n".join(current_pillar_text)))

        return pillars

    def synthesize_pillar(
        self,
        pillar_title: str,
        class_content: str,
        dictations_content: str
    ) -> str:
        """Processes a single thematic pillar using LLM to extract teacher emphasis,
        hierarchical outline, and high-yield summary."""
        user_message = f"""--- UNIDAD TEMÁTICA: {pillar_title} ---

--- FUENTE 1: APUNTES DE CLASE (Énfasis verbal del profesor, alertas, ejemplos y explicaciones) ---
{class_content}

--- FUENTE 2: APUNTES DICTADOS (Definiciones canónicas, tablas estructuradas y clasificaciones oficiales) ---
{dictations_content}

Genera para esta unidad temática:
1. ### 1. 📐 Esquema Jerárquico y Visual (con tabla de asociación rápida)
2. ### 2. 📝 Resumen de Alto Rendimiento (Ultra-Condensado)
3. ### 3. 🎯 Foco del Docente y Claves EIR (Prioridad Máxima: citas verbales, mnemotecnias, trampas y niveles 1 vs 2)
"""
        logger.info(f"Synthesizing thematic pillar '{pillar_title}' with LLM...")
        return self.llm_manager.process_node(TOPIC_SYNTHESIS_PROMPT, user_message)

    def generate_executive_arsenal(self, subject_title: str, pillars_summary: str) -> str:
        """Generates an upfront executive cheat-sheet table summarizing all teacher mnemonics,
        critical author-concept pairs, and exam traps for the entire subject."""
        prompt = """Eres un docente experto en oposiciones EIR. A partir de los resúmenes y esquemas de los temas provistos, elabora la sección inicial de apertura:
"## ⚡ Arsenal Rápido de Examen: Foco Docente y Mnemotecnias Clave".

Debe incluir obligatoriamente:
1. **Tabla Maestra de Asociación Rápida**: Columnas:
   `Concepto / Autor | Término Clave Canónico | Mnemotecnia o Regla Mnemotécnica del Docente | Clave / Trampa EIR`
2. **Los 10 Mandamientos del Tema según el Profesor**: Lista de los 10 datos indiscutibles de Nivel 1 que el docente recalcó como imprescindibles para acertar preguntas en el examen.

Sé conciso, técnico y directo al grano. Formatea en Markdown estándar con tablas limpias. Escribe en Español."""

        user_content = f"Asignatura: {subject_title}\n\nContenido sintetizado de los bloques:\n{pillars_summary}"
        logger.info(f"Generating executive exam arsenal for {subject_title}...")
        return self.llm_manager.process_node(prompt, user_content)

    def generate_active_recall(self, subject_title: str, pillars_summary: str) -> str:
        """Generates a high-retention active recall questionnaire based on teacher emphasis."""
        prompt = """Eres un preparador EIR experto en metodologías de estudio activo. A partir del temario sintetizado, elabora una sección final titulada:
"## 🧠 Cuestionario de Autoevaluación Activa (Active Recall)".

Genera entre 5 y 8 preguntas de alta dificultad sobre los conceptos más enfatizados por el docente y las trampas de examen comentadas.
Usa obligatoriamente la sintaxis de callout ocultable de Obsidian para cada pregunta:
> [!question]- ¿[Pregunta analítica de examen]?
> **Respuesta Clave**: [Respuesta precisa en un máximo de dos oraciones destacando el porqué].
> **Trampa habitual**: [Qué suele contestar erróneamente el opositor].

Escribe en Español sin textos introductorios."""

        logger.info(f"Generating active recall section for {subject_title}...")
        return self.llm_manager.process_node(prompt, pillars_summary)

    def run(
        self,
        class_notes_sources: List[str] | str,
        dictation_sources: List[str] | str,
        subject_title: Optional[str] = None,
        compile_pdf: bool = True,
        status_callback: Optional[Callable[[str, float], None]] = None,
        compaction_mode: str = "compact_2col_adaptive",
        font_size_mode: str = "small",
        force_orientation: Optional[str] = None,
        force_columns: Optional[int] = None
    ) -> Tuple[str, Optional[str]]:
        """Executes the full pipeline:
        1. Ingests and aligns class notes and dictations.
        2. Segments into thematic pillars.
        3. Extracts teacher focus, generates outlines and high-yield summaries.
        4. Synthesizes executive exam arsenal and active recall questions.
        5. Writes master Markdown and compiles optimized 2-column PDF.

        Returns:
            Tuple of (output_markdown_path, output_pdf_path).
        """
        if status_callback:
            status_callback("Localizando e indexando documentos de clase y dictados...", 0.05)

        class_paths = self._resolve_paths(class_notes_sources)
        dict_paths = self._resolve_paths(dictation_sources)

        if not class_paths and not dict_paths:
            raise FileNotFoundError("No se encontraron archivos Markdown válidos en las fuentes especificadas.")

        logger.info(f"Loaded {len(class_paths)} class note file(s) and {len(dict_paths)} dictation file(s).")

        raw_class_text = self._read_documents(class_paths)
        raw_dict_text = self._read_documents(dict_paths)

        if not subject_title:
            if class_paths:
                base = os.path.splitext(os.path.basename(class_paths[0]))[0]
                clean = re.sub(r'^\d+[\._\s]*', '', base).replace('_apuntes_EIR', '').strip()
                subject_title = clean or "Temario EIR"
            else:
                subject_title = "Temario Consolidado"

        if status_callback:
            status_callback(f"Estructurando temas de {subject_title}...", 0.15)

        class_sections = self._extract_h2_sections(raw_class_text)
        pillars = self.group_sections_into_pillars(class_sections)
        logger.info(f"Formed {len(pillars)} thematic pillar(s) for synthesis.")

        synthesized_blocks = []
        total_pillars = max(len(pillars), 1)

        for idx, (p_title, p_content) in enumerate(pillars):
            prog = 0.20 + 0.50 * ((idx + 1) / total_pillars)
            if status_callback:
                status_callback(
                    f"Analizando y sintetizando bloque {idx+1}/{total_pillars}: {p_title[:45]}...",
                    prog
                )
            # Pass a relevant subset or full dictations text
            # If dictation text is very large, pass the relevant slice or first 30k chars
            dict_slice = raw_dict_text if len(raw_dict_text) < 40000 else raw_dict_text[:40000]
            block_result = self.synthesize_pillar(p_title, p_content, dict_slice)
            synthesized_blocks.append(block_result)

        all_pillars_combined = "\n\n---\n\n".join(synthesized_blocks)

        if status_callback:
            status_callback("Generando Arsenal Rápido de Examen y Mnemotecnias Docentes...", 0.75)

        executive_arsenal = self.generate_executive_arsenal(subject_title, all_pillars_combined[:25000])

        if status_callback:
            status_callback("Elaborando preguntas de autoevaluación activa (Active Recall)...", 0.85)

        active_recall = self.generate_active_recall(subject_title, all_pillars_combined[:25000])

        # Final Assembly
        safe_name = re.sub(r'[^\w\-_]+', '_', subject_title).strip('_')
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        md_filename = f"{safe_name}_esquema_resumen_{timestamp}.md"
        out_md_path = os.path.join(self.output_dir, md_filename)

        frontmatter = f"""---
title: "{subject_title} - Esquema Maestro y Resumen de Alto Rendimiento"
date: "{datetime.now().strftime('%Y-%m-%d')}"
course: "Oposición EIR - Enfermería"
topics: ["{subject_title}", "Esquema", "Resumen", "Foco Docente", "EIR"]
difficulty: high
status: finalized
---

# {subject_title}: Esquema Maestro, Resumen de Alto Rendimiento y Foco del Docente

> [!NOTE]
> Este documento ha sido generado por el **Pipeline de Síntesis y Esquematización**.
> Integra la totalidad de los **apuntes de clase** (explicaciones y matices orales del profesor) con los **apuntes dictados** (definiciones canónicas y tablas maestras), priorizando con máxima jerarquía las advertencias, mnemotecnias y conceptos de examen recalcados en la sesión.

---

{executive_arsenal}

---

# 📚 Desarrollo Temático: Esquemas, Resúmenes y Foco Docente

{all_pillars_combined}

---

{active_recall}
"""

        with open(out_md_path, "w", encoding="utf-8") as f:
            f.write(frontmatter)

        logger.info(f"Master markdown successfully created at: {out_md_path}")

        pdf_path = None
        if compile_pdf:
            if status_callback:
                status_callback("Compilando PDF a 2 columnas con optimización ultra-compacta...", 0.92)
            try:
                from pipeline.pdf_compiler.compiler import compile_markdowns_to_pdf
                pdf_target = os.path.join(
                    getattr(config, "OUTPUT_DIR", None) or os.path.dirname(out_md_path),
                    "apuntes_pdf",
                    f"{safe_name}_esquema_resumen_{timestamp}.pdf"
                )
                pdf_path, strat = compile_markdowns_to_pdf(
                    md_sources=out_md_path,
                    output_pdf_path=pdf_target,
                    compaction_mode=compaction_mode,
                    font_size_mode=font_size_mode,
                    force_orientation=force_orientation,
                    force_columns=force_columns
                )
                logger.info(f"Space-optimized PDF compiled at: {pdf_path}")
            except Exception as e:
                logger.warning(f"Error compiling PDF for synthesized notes: {e}")

        if status_callback:
            status_callback("¡Proceso completado con éxito!", 1.0)

        return out_md_path, pdf_path
