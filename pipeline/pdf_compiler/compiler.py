import os
import glob
import logging
from typing import List, Tuple, Optional, Callable

import config
from pipeline.pdf_compiler.schemas import LayoutStrategy
from pipeline.pdf_compiler.analyzer_graph import MDLayoutOptimizerGraph
from pipeline.pdf_compiler.html_generator import HTMLGenerator
from pipeline.pdf_compiler.pdf_renderer import PDFRenderer

logger = logging.getLogger("PDFCompiler")


def compile_markdowns_to_pdf(
    md_sources: List[str] | str,
    output_pdf_path: Optional[str] = None,
    force_orientation: Optional[str] = None,
    force_columns: Optional[int] = None,
    font_size_mode: Optional[str] = None,
    organize: bool = False,
    status_callback: Optional[Callable[[str, float], None]] = None,
    compaction_mode: Optional[str] = None
) -> Tuple[str, LayoutStrategy]:
    """Compiles one or more Markdown files into an ultra-compact, space-optimized PDF.

    Args:
        md_sources: A single markdown file path, a directory containing .md files,
                    a glob pattern, or a list of markdown file paths.
        output_pdf_path: Destination path for the generated PDF. If None, saves
                         in the same directory alongside the first input file.
        force_orientation: Optional override: 'portrait', 'landscape', or 'dynamic' (adaptive mixed pages).
        force_columns: Optional override: 1, 2 or 3 columns.
        font_size_mode: Optional font size preset: 'ultra_small' (7.2pt), 'small' (8.5pt), 'medium' (9.0pt), 'normal' (9.5pt), 'large' (10.5pt), or 'extra_large' (11pt).
        organize: If False, skips the LLM content-organization step (plain merge, much faster).
        status_callback: Optional progress reporter callback (message: str, progress: float).
        compaction_mode: Optional compaction preset: 'compact_2col_adaptive' (generates 2 columns with dynamic
                         horizontal/vertical pages optimizing space and eliminating gaps) or 'standard'.

    Returns:
        Tuple containing (path_to_generated_pdf, layout_strategy_used).
    """
    # 1. Resolve list of files
    valid_paths = []
    if isinstance(md_sources, str):
        if os.path.isdir(md_sources):
            valid_paths = sorted(glob.glob(os.path.join(md_sources, "*.md")))
        elif "*" in md_sources:
            valid_paths = sorted(glob.glob(md_sources))
        elif os.path.isfile(md_sources):
            valid_paths = [md_sources]
    elif isinstance(md_sources, (list, tuple)):
        for item in md_sources:
            if isinstance(item, str) and os.path.isfile(item) and item.endswith(".md"):
                valid_paths.append(item)

    if not valid_paths:
        raise FileNotFoundError(f"No se encontraron archivos .md válidos en la fuente: {md_sources}")

    logger.info(f"Starting PDF compilation for {len(valid_paths)} Markdown file(s)...")
    if status_callback:
        status_callback(
            f"Preparando {len(valid_paths)} documento(s)...",
            0.03
        )

    # 2. Run LangGraph layout analysis
    graph = MDLayoutOptimizerGraph()

    def graph_progress(message: str, fraction: float):
        # Graph occupies 3%..70% of the overall progress bar
        if status_callback:
            status_callback(message, 0.03 + 0.67 * fraction)

    state = graph.run(md_paths=valid_paths, progress_callback=graph_progress, organize=organize)

    strategy_dict = state.get("layout_strategy", {})
    strategy = LayoutStrategy(**strategy_dict)

    # 3. Apply compaction mode presets and user overrides
    is_adaptive_compaction = (
        compaction_mode in ("compact_2col_adaptive", "ultra_compact", "adaptive", "2col_adaptive")
        or force_orientation in ("dynamic", "adaptive", "mixed")
    )

    if is_adaptive_compaction:
        strategy.compaction_mode = "compact_2col_adaptive"
        if force_orientation in ("portrait", "landscape"):
            strategy.orientation = force_orientation
        else:
            # Continuous 2-column vertical flow with inline full-width horizontal spans (column-span: all)
            # eliminates all page-break gaps while keeping wide tables across the full page width.
            metrics_dict = state.get("metrics", {})
            total_words = metrics_dict.get("total_words", 0)
            has_wide = (
                metrics_dict.get("has_wide_tables", False)
                or metrics_dict.get("max_table_columns", 0) >= 5
                or metrics_dict.get("has_wide_diagrams", False)
            )
            if has_wide and total_words < 800:
                strategy.orientation = "landscape"
            else:
                strategy.orientation = "portrait"

        if force_columns in (1, 2, 3):
            strategy.columns = force_columns
        else:
            strategy.columns = 2

        strategy.table_strategy = "full_width_span"

        # Tune margins and line-height for zero-gap high density compaction
        strategy.margins_mm.top_mm = min(strategy.margins_mm.top_mm, 6.0)
        strategy.margins_mm.bottom_mm = min(strategy.margins_mm.bottom_mm, 6.0)
        strategy.margins_mm.left_mm = min(strategy.margins_mm.left_mm, 6.0)
        strategy.margins_mm.right_mm = min(strategy.margins_mm.right_mm, 6.0)
        strategy.line_height = min(strategy.line_height, 1.22)
    else:
        if force_orientation in ("portrait", "landscape"):
            strategy.orientation = force_orientation
        elif force_orientation in ("dynamic", "adaptive", "mixed") or strategy.orientation in ("dynamic", "adaptive", "mixed"):
            strategy.orientation = "portrait"
            if not force_columns:
                strategy.columns = 2
            strategy.table_strategy = "full_width_span"
        if force_columns in (1, 2, 3):
            strategy.columns = force_columns

    if font_size_mode:
        strategy.apply_font_preset(font_size_mode)

    logger.info(
        f"Layout Strategy determined: orientation={strategy.orientation}, "
        f"columns={strategy.columns}, font_size={strategy.font_size_pt}pt. "
        f"Justification: {strategy.justification}"
    )

    if status_callback:
        status_callback(
            f"Estrategia ({strategy.orientation.upper()}, {strategy.columns} col). Generando HTML maquetado...",
            0.75
        )

    # 4. Generate High-Density HTML
    html_generator = HTMLGenerator()
    merged_md = state.get("merged_markdown", "")
    base_dirs = list(dict.fromkeys(os.path.dirname(os.path.abspath(p)) for p in valid_paths))
    html_content = html_generator.generate(merged_md, strategy, base_dirs=base_dirs)

    # 5. Resolve output path
    if not output_pdf_path:
        first_base = os.path.splitext(os.path.basename(valid_paths[0]))[0]
        if len(valid_paths) > 1:
            pdf_filename = f"compendio_{first_base}_y_otros_optimizado.pdf"
        else:
            pdf_filename = f"{first_base}_optimizado.pdf"

        from datetime import datetime
        stem, ext = os.path.splitext(pdf_filename)
        pdf_filename = f"{stem}_{datetime.now().strftime('%Y%m%d_%H%M%S')}{ext}"

        target_dir = os.path.dirname(os.path.abspath(valid_paths[0]))
        os.makedirs(target_dir, exist_ok=True)
        output_pdf_path = os.path.join(target_dir, pdf_filename)

    # 6. Render PDF
    if status_callback:
        status_callback("Renderizando PDF de alta densidad con Chromium...", 0.85)

    renderer = PDFRenderer()
    final_pdf_path = renderer.render_to_pdf(html_content, output_pdf_path)

    if status_callback:
        status_callback(
            f"¡PDF optimizado generado con éxito! ({os.path.basename(final_pdf_path)})",
            1.0
        )

    return final_pdf_path, strategy
