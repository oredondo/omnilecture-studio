import os
import sys
import tempfile
import pytest
from unittest.mock import MagicMock, patch

sys.path.insert(0, os.path.abspath(os.path.dirname(__file__)))

from pipeline.pdf_compiler.schemas import (
    MarginsConfig,
    TableMetric,
    DocumentMetrics,
    LayoutStrategy
)
from pipeline.pdf_compiler.analyzer_graph import MDLayoutOptimizerGraph
from pipeline.pdf_compiler.html_generator import HTMLGenerator
from pipeline.pdf_compiler.compiler import compile_markdowns_to_pdf


class TestPDFCompilerSchemas:

    def test_margins_config_css_string(self):
        m = MarginsConfig(top_mm=6.0, bottom_mm=6.0, left_mm=8.0, right_mm=8.0)
        assert m.css_string == "6.0mm 8.0mm 6.0mm 8.0mm"

    def test_layout_strategy_validation(self):
        strategy = LayoutStrategy(
            orientation="landscape",
            columns=1,
            font_size_pt=8.5,
            table_font_size_pt=7.5,
            title="Compendio Test",
            justification="Tablas anchas presentes"
        )
        assert strategy.orientation == "landscape"
        assert strategy.columns == 1
        assert strategy.margins_mm.top_mm == 7.0

    def test_table_metric_wide_flag(self):
        narrow = TableMetric(
            table_index=0,
            column_count=2,
            headers=["Concepto", "Definición"],
            max_cell_chars=20,
            estimated_row_count=3,
            is_wide=False
        )
        assert narrow.is_wide is False

        wide = TableMetric(
            table_index=1,
            column_count=6,
            headers=["Enfermedad", "Agente", "Vector", "Prevención", "Síntomas", "Notificación"],
            max_cell_chars=120,
            estimated_row_count=5,
            is_wide=True
        )
        assert wide.is_wide is True

    def test_apply_font_presets(self):
        strategy = LayoutStrategy(
            orientation="portrait",
            columns=1,
            title="Test Presets",
            justification="Test"
        )
        # Default is small
        assert strategy.font_size_pt == 8.5
        assert strategy.table_font_size_pt == 8.5

        # Normal
        strategy.apply_font_preset("normal")
        assert strategy.font_size_pt == 9.5
        assert strategy.table_font_size_pt == 9.5
        assert strategy.diagram_font_size_pt == 9.5
        assert strategy.line_height == 1.32
        assert strategy.font_size_preset == "normal"

        # Super pequeña / ultra_small
        strategy.apply_font_preset("super_pequeña")
        assert strategy.font_size_pt == 7.2
        assert strategy.table_font_size_pt == 7.2
        assert strategy.diagram_font_size_pt == 7.2
        assert strategy.line_height == 1.15
        assert strategy.font_size_preset == "ultra_small"

        # Small / pequeña
        strategy.apply_font_preset("pequeña")
        assert strategy.font_size_pt == 8.5
        assert strategy.table_font_size_pt == 8.5
        assert strategy.diagram_font_size_pt == 8.5
        assert strategy.line_height == 1.24
        assert strategy.font_size_preset == "small"

        # Medium / mediana (9.0pt)
        strategy.apply_font_preset("medium")
        assert strategy.font_size_pt == 9.0
        assert strategy.table_font_size_pt == 9.0
        assert strategy.diagram_font_size_pt == 9.0
        assert strategy.line_height == 1.28
        assert strategy.font_size_preset == "medium"

        strategy.apply_font_preset("9")
        assert strategy.font_size_pt == 9.0
        assert strategy.table_font_size_pt == 9.0
        assert strategy.diagram_font_size_pt == 9.0
        assert strategy.font_size_preset == "medium"

        # Large / grande (10.5pt)
        strategy.apply_font_preset("large")
        assert strategy.font_size_pt == 10.5
        assert strategy.table_font_size_pt == 10.5
        assert strategy.diagram_font_size_pt == 10.5
        assert strategy.line_height == 1.36
        assert strategy.font_size_preset == "large"

        strategy.apply_font_preset("10.5")
        assert strategy.font_size_pt == 10.5
        assert strategy.table_font_size_pt == 10.5
        assert strategy.diagram_font_size_pt == 10.5
        assert strategy.font_size_preset == "large"

        # Extra Large / muy grande (11.0pt)
        strategy.apply_font_preset("extra_large")
        assert strategy.font_size_pt == 11.0
        assert strategy.table_font_size_pt == 11.0
        assert strategy.diagram_font_size_pt == 11.0
        assert strategy.line_height == 1.40
        assert strategy.font_size_preset == "extra_large"

        strategy.apply_font_preset("11")
        assert strategy.font_size_pt == 11.0
        assert strategy.table_font_size_pt == 11.0
        assert strategy.diagram_font_size_pt == 11.0
        assert strategy.font_size_preset == "extra_large"


class TestMDLayoutOptimizerGraph:

    def test_extract_metrics_wide_table(self):
        graph = MDLayoutOptimizerGraph()
        md_text = """
# Estudio de Enfermedades

| Enfermedad | Agente Etiológico | Vector / Transmisión | Prevención | Síntomas | Notificación |
|---|---|---|---|---|---|
| Peste | Yersinia pestis | Pulga | Cuarentena | Bubones | EDO Urgente |
| Dengue | Flavivirus | Mosquito Aedes | Repelentes | Fiebre hemorrágica | Semanal |

> [!WARNING]
> Cuidado con la transmisión vectorial en zonas endémicas.
"""
        tables = graph._extract_table_metrics(md_text)
        assert len(tables) == 1
        assert tables[0].column_count == 6
        assert tables[0].is_wide is True

    def test_heuristic_landscape_for_wide_tables(self):
        graph = MDLayoutOptimizerGraph()
        metrics = DocumentMetrics(
            total_files=1,
            file_names=["test.md"],
            total_words=800,
            total_characters=5000,
            total_tables=1,
            max_table_columns=6,
            has_wide_tables=True,
            callouts_count=1,
            headings_count=2,
            inferred_title="Enfermedades Infecciosas"
        )
        strategy = graph._heuristic_layout_strategy(metrics)
        assert strategy.orientation == "landscape"
        assert strategy.columns == 1
        assert "HORIZONTAL" in strategy.justification

    def test_heuristic_portrait_multicol_for_dense_notes(self):
        graph = MDLayoutOptimizerGraph()
        metrics = DocumentMetrics(
            total_files=1,
            file_names=["test.md"],
            total_words=2000,
            total_characters=14000,
            total_tables=0,
            max_table_columns=0,
            has_wide_tables=False,
            callouts_count=3,
            headings_count=6,
            inferred_title="Metodología y Gestión"
        )
        strategy = graph._heuristic_layout_strategy(metrics)
        assert strategy.orientation in ("portrait", "dynamic")
        assert strategy.columns == 2
        assert "2 COLUMNAS" in strategy.justification


class TestHTMLGenerator:

    def test_callout_transformation(self):
        gen = HTMLGenerator()
        strategy = LayoutStrategy(
            orientation="portrait",
            columns=1,
            title="Test Callouts",
            justification="Test"
        )
        md = "> [!IMPORTANT]\n> **Punto Crítico**: Datos de alta frecuencia."
        html = gen.generate(md, strategy)

        assert "callout-important" in html
        assert "Punto Crítico" in html
        assert "📌" in html

    def test_wide_table_tagging_in_multicolumn(self):
        gen = HTMLGenerator()
        strategy = LayoutStrategy(
            orientation="portrait",
            columns=2,
            table_strategy="full_width_span",
            title="Test Tables",
            justification="Test"
        )
        md = """
| Col1 | Col2 | Col3 | Col4 |
|---|---|---|---|
| A | B | C | D |
"""
        html = gen.generate(md, strategy)
        assert "table-span-all" in html

    def test_font_presets_styling(self):
        gen = HTMLGenerator()
        strategy = LayoutStrategy(
            orientation="portrait",
            columns=1,
            title="Test Typography",
            justification="Test"
        )
        strategy.apply_font_preset("ultra_small")
        html = gen.generate("# Título\nContenido de prueba.", strategy)
        assert "font-size: 7.2pt;" in html
        assert "LETRA SUPER PEQUEÑA" in html

        strategy.apply_font_preset("medium")
        html_medium = gen.generate("# Título\nContenido de prueba.", strategy)
        assert "font-size: 9.0pt;" in html_medium
        assert "LETRA MEDIANA (9pt)" in html_medium

    def test_unwrap_overflow_div_and_strip_min_width(self):
        gen = HTMLGenerator()
        strategy = LayoutStrategy(
            orientation="portrait",
            columns=2,
            table_strategy="full_width_span",
            title="Test Overflow Unwrap",
            justification="Test"
        )
        md = """## Tabla con scroll externo
<div style="overflow-x:auto; width:100%;">
<table style="display:table; width:100%; min-width:900px; border-collapse:collapse;">
  <thead><tr><th>Col 1</th><th>Col 2</th><th>Col 3</th></tr></thead>
  <tbody><tr><td>A</td><td>B</td><td>C</td></tr></tbody>
</table>
</div>
"""
        html = gen.generate(md, strategy)
        assert "overflow-x:auto" not in html
        assert "overflow-x: auto" not in html
        assert "min-width:900px" not in html
        assert 'class="table-container table-span-all"' in html
        assert 'class="heading-span-all"' in html

    def test_colspan_table_span_all_no_broken_colgroup(self):
        gen = HTMLGenerator()
        strategy = LayoutStrategy(
            orientation="portrait",
            columns=2,
            table_strategy="full_width_span",
            title="Test Colspan",
            justification="Test"
        )
        md = """<table>
  <thead><tr><th colspan="4">Métodos</th><th>Adultos</th><th>Niños</th></tr></thead>
  <tbody><tr><td rowspan="2">Verbal</td><td colspan="3">Escala</td><td>EVA</td><td>FLACC</td></tr>
  <tr><td>Otro</td><td>A</td><td>B</td><td>C</td><td>D</td></tr></tbody>
</table>"""
        html = gen.generate(md, strategy)
        assert "table-span-all" in html
        assert "table-cols-6plus" in html
        assert "<colgroup>" not in html

    def test_clean_markdown_tables_preserves_subsequent_headings(self):
        from pipeline.pdf_compiler.md_utils import preprocess_markdown

        md = """| Col1 | Col2 |
| :--- | :--- |
| Dato A | Detalle A |

#### 4.2. Título de la Segunda Tabla

| Patología | Tratamiento |
| :--- | :--- |
| Mondor | Reposo |
"""
        # Simulate organize_content_node + HTMLGenerator.generate calling preprocess_markdown twice
        once = preprocess_markdown(md)
        twice = preprocess_markdown(once)
        assert "\n\n#### 4.2. Título de la Segunda Tabla\n\n" in twice

        gen = HTMLGenerator()
        strategy = LayoutStrategy(title="Test Headings", justification="Test")
        html = gen.generate(once, strategy)
        assert "4.2. Título de la Segunda Tabla" in html
        assert html.count("<table") == 2


class TestPDFCompilerEndToEnd:

    def test_compile_single_and_multiple_markdowns(self):
        temp_dir = tempfile.mkdtemp()
        file1 = os.path.join(temp_dir, "doc1.md")
        file2 = os.path.join(temp_dir, "doc2.md")

        with open(file1, "w", encoding="utf-8") as f:
            f.write("""# Farmacología EIR

## 1. Antibióticos
* **Betalactámicos**: Inhiben la síntesis de pared celular bacteriana.
* **Macrólidos**: Inhiben subunidad ribosomal 50S.

> [!NOTE]
> Recordar que las penicilinas presentan hipersensibilidad cruzada con cefalosporinas (5-10%).
""")

        with open(file2, "w", encoding="utf-8") as f:
            f.write("""# Epidemiología y Zoonosis

| Patología | Agente | Vector |
|---|---|---|
| Lyme | Borrelia | Garrapata |
| Peste | Yersinia | Pulga |

* ★★ **Pregunta Repetida**: La pulga del roedor es Xenopsylla cheopis.
""")

        out_pdf = os.path.join(temp_dir, "compendio_test.pdf")
        pdf_path, strategy = compile_markdowns_to_pdf(
            md_sources=[file1, file2],
            output_pdf_path=out_pdf
        )

        assert os.path.exists(pdf_path)
        assert os.path.getsize(pdf_path) > 1000
        # Verify it has PDF signature
        with open(pdf_path, "rb") as f:
            header = f.read(5)
            assert header == b"%PDF-"

        assert strategy.title is not None
        assert strategy.orientation in ("portrait", "landscape")

    def test_compile_with_font_size_preset(self):
        temp_dir = tempfile.mkdtemp()
        file1 = os.path.join(temp_dir, "doc_font.md")
        with open(file1, "w", encoding="utf-8") as f:
            f.write("# Notas Ultra Densas\nTexto de prueba en letra super pequeña.\n")

        out_pdf = os.path.join(temp_dir, "ultra_small_test.pdf")
        pdf_path, strategy = compile_markdowns_to_pdf(
            md_sources=file1,
            output_pdf_path=out_pdf,
            font_size_mode="super_pequeña"
        )

        assert os.path.exists(pdf_path)
        assert strategy.font_size_pt == 7.2
        assert strategy.table_font_size_pt == 7.2
        assert strategy.font_size_preset == "ultra_small"

    def test_compile_with_large_font_size_presets(self):
        temp_dir = tempfile.mkdtemp()
        file1 = os.path.join(temp_dir, "doc_font_large.md")
        with open(file1, "w", encoding="utf-8") as f:
            f.write("# Notas Grandes\nTexto con letra grande 10.5 y 11.\n")

        # Test 10.5pt preset
        out_pdf = os.path.join(temp_dir, "large_test.pdf")
        pdf_path, strategy = compile_markdowns_to_pdf(
            md_sources=file1,
            output_pdf_path=out_pdf,
            font_size_mode="large"
        )
        assert os.path.exists(pdf_path)
        assert strategy.font_size_pt == 10.5
        assert strategy.table_font_size_pt == 10.5
        assert strategy.font_size_preset == "large"

        # Test 11.0pt preset
        out_pdf2 = os.path.join(temp_dir, "extra_large_test.pdf")
        pdf_path2, strategy2 = compile_markdowns_to_pdf(
            md_sources=file1,
            output_pdf_path=out_pdf2,
            font_size_mode="extra_large"
        )
        assert os.path.exists(pdf_path2)
        assert strategy2.font_size_pt == 11.0
        assert strategy2.table_font_size_pt == 11.0
        assert strategy2.font_size_preset == "extra_large"

    def test_ascii_diagram_detection_and_dynamic_font(self):
        generator = HTMLGenerator()
        strategy_2col = LayoutStrategy(
            orientation="portrait",
            columns=2,
            font_size_pt=8.5,
            title="Diagram Test",
            justification="Test"
        )
        md_text = """# Circulación Fetal
```
AURÍCULA DERECHA ─┬─► (1/3) ──► Foramen Oval ──► Aurícula Izquierda ──► Ventrículo Izquierdo ──► Aorta
                  └─► (2/3) ──► Ventrículo Derecho ──► Arteria Pulmonar ──► Ductus Arterioso
```
"""
        html_out = generator.generate(md_text, strategy_2col)
        assert "diagram-block" in html_out
        assert "diagram-span-all" in html_out
        assert "font-size:" in html_out
        assert "break-inside: avoid" in html_out

    def test_diagram_timeline_periods_font_scaling(self):
        generator = HTMLGenerator()
        # Test with large preset (10.5 pt)
        strategy_large = LayoutStrategy(
            orientation="portrait",
            columns=2,
            font_size_pt=10.5,
            diagram_font_size_pt=10.5,
            title="Periodos de Desarrollo",
            justification="Test"
        )
        # Diagram with timeline horizontal bars of periods
        md_text = """# Etapas de Desarrollo
```
[ Concepción ] ──► [ Sem. 3-8 (Pico Teratogénico) ] ──► [ Periodo Fetal ] ──► [ Perinatal 1 y 2 ]
|------------------|--------------------------------|-------------------|-------------------|
```
"""
        html_large = generator.generate(md_text, strategy_large)
        assert "diagram-block" in html_large
        assert "font-size: 10.5pt" in html_large

        # Test with extra large preset (11.0 pt)
        strategy_xlarge = LayoutStrategy(
            orientation="portrait",
            columns=2,
            font_size_pt=11.0,
            diagram_font_size_pt=11.0,
            title="Periodos de Desarrollo",
            justification="Test"
        )
        html_xlarge = generator.generate(md_text, strategy_xlarge)
        assert "diagram-block" in html_xlarge
        assert "font-size: 11.0pt" in html_xlarge or "font-size: 11pt" in html_xlarge

    def test_clean_empty_table_rows_and_dividers(self):
        from pipeline.pdf_compiler.md_utils import clean_markdown_tables
        # Test clean_markdown_tables removes empty pipe rows and middle divider rows
        raw_md = """
| Col1 | Col2 |
| :--- | :--- |
| Val1 | Val2 |
| | |
| --- | --- |
| Val3 | Val4 |
|    |    |
"""
        cleaned = clean_markdown_tables(raw_md)
        assert "| | |" not in cleaned
        assert "|    |    |" not in cleaned
        assert cleaned.count("| :--- | :--- |") == 1

        # Test HTML generation decomposes any empty tr or redundant adjacent hr
        generator = HTMLGenerator()
        strategy = LayoutStrategy(
            orientation="portrait",
            columns=2,
            title="Clean Table Test",
            justification="Test"
        )
        md_text = """
## Tabla Test
| Col1 | Col2 |
|---|---|
| A | B |
| | |

---

## Siguiente Sección
"""
        html = generator.generate(md_text, strategy)
        from bs4 import BeautifulSoup
        soup = BeautifulSoup(html, "html.parser")
        for tr in soup.find_all("tr"):
            cells = [c.get_text(strip=True) for c in tr.find_all(["th", "td"])]
            assert not all(c == "" for c in cells), f"Found empty TR in table: {tr}"

        # Ensure no <hr> immediately following table container
        for table_box in soup.find_all("div", class_="table-container"):
            next_sib = table_box.find_next_sibling()
            assert next_sib is None or next_sib.name != "hr", "Found redundant <hr> right after table container"

    def test_metrics_detects_wide_diagrams(self):
        graph = MDLayoutOptimizerGraph()
        wide_md = """# Test
```
""" + ("A" * 150) + """
```
"""
        state = {"raw_texts": [wide_md], "md_paths": []}
        res = graph.extract_metrics_node(state)
        metrics = res["metrics"]
        assert metrics["has_wide_diagrams"] is True
        assert metrics["max_diagram_chars"] == 150

    def test_layout_strategy_compaction_mode(self):
        strategy = LayoutStrategy(
            orientation="portrait",
            columns=2,
            compaction_mode="compact_2col_adaptive",
            title="Compendio Compacto",
            justification="Optimización 2 columnas continua sin huecos"
        )
        assert strategy.orientation == "portrait"
        assert strategy.columns == 2
        assert strategy.compaction_mode == "compact_2col_adaptive"

    def test_heuristic_portrait_multicol_for_large_compendium(self):
        graph = MDLayoutOptimizerGraph()
        metrics = DocumentMetrics(
            total_files=1,
            file_names=["mixed.md"],
            total_words=1800,
            total_characters=12000,
            total_tables=2,
            max_table_columns=6,
            has_wide_tables=True,
            callouts_count=2,
            headings_count=5,
            inferred_title="Farmacología Clínica"
        )
        strategy = graph._heuristic_layout_strategy(metrics)
        assert strategy.orientation in ("portrait", "dynamic")
        assert strategy.columns == 2
        assert "2 COLUMNAS" in strategy.justification

    def test_html_generator_continuous_two_columns(self):
        gen = HTMLGenerator()
        strategy = LayoutStrategy(
            orientation="portrait",
            columns=2,
            compaction_mode="compact_2col_adaptive",
            title="Test Two Columns Layout",
            justification="Test"
        )
        md = """# 1. Introducción
Texto de prueba a dos columnas en formato vertical continuo.

## 2. Gran Tabla Comparativa
| Col1 | Col2 | Col3 | Col4 | Col5 | Col6 |
|---|---|---|---|---|---|
| A | B | C | D | E | F |

## 3. Retorno a Texto
Más texto en formato vertical sin huecos ni saltos artificiales.
"""
        html = gen.generate(md, strategy)
        assert "content-container" in html
        assert "table-span-all" in html
        assert "PORTRAIT · 2 COL" in html
        assert "column-count: 2" in html
        assert "column-fill: auto" in html

    def test_compile_adaptive_compact_2col_continuous(self):
        import subprocess
        temp_dir = tempfile.mkdtemp()
        md_file = os.path.join(temp_dir, "adaptive_doc.md")
        with open(md_file, "w", encoding="utf-8") as f:
            f.write("""# Farmacología de Urgencias

Párrafo explicativo introductorio a dos columnas para optimizar espacio vertical.

* **Fármaco A**: Mecanismo alfa.
* **Fármaco B**: Mecanismo beta.

## Gran Tabla Comparativa de Dosificación
| Principio Activo | Vía | Dosis Urgencias | Monitorización | Efectos Adversos | Contraindicaciones |
|---|---|---|---|---|---|
| Adrenalina | SC/IM/IV | 0.5 mg | ECG y PA | Taquiarritmias | Cardiopatía isquémica severa |
| Atropina | IV | 0.5 - 1 mg | Frecuencia cardíaca | Midriasis, sequedad | Glaucoma de ángulo cerrado |
| Amiodarona | IV | 300 mg en bolo | Intervalo QT | Flebitis, hipotensión | Bloqueo AV avanzado |

## Cuidados de Enfermería
Texto final posterior a la tabla que retoma el flujo en dos columnas sin dejar huecos.
""")

        out_pdf = os.path.join(temp_dir, "adaptive_output.pdf")
        pdf_path, strategy = compile_markdowns_to_pdf(
            md_sources=md_file,
            output_pdf_path=out_pdf,
            compaction_mode="compact_2col_adaptive"
        )

        assert os.path.exists(pdf_path)
        assert strategy.orientation in ("portrait", "landscape", "dynamic")
        assert strategy.columns == 2
        assert strategy.compaction_mode == "compact_2col_adaptive"

        # Verify PDF is dense and has no empty initial page
        res = subprocess.run(["pdftotext", "-f", "1", "-l", "1", pdf_path, "-"], capture_output=True, text=True)
        text = res.stdout
        assert "Farmacología de Urgencias" in text
        assert "Fármaco A" in text

    def test_compile_includes_relative_images(self):
        import base64
        import subprocess
        temp_dir = tempfile.mkdtemp()
        img_dir = os.path.join(temp_dir, "imagenes")
        os.makedirs(img_dir, exist_ok=True)
        img_path = os.path.join(img_dir, "sample.png")
        # 1x1 red PNG
        png_bytes = base64.b64decode(
            "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="
        )
        with open(img_path, "wb") as f:
            f.write(png_bytes)

        md_file = os.path.join(temp_dir, "doc_with_img.md")
        with open(md_file, "w", encoding="utf-8") as f:
            f.write("""# Documento con Imágenes

![Imagen Markdown](imagenes/sample.png)

<table><tr><td><img src="imagenes/sample.png" alt="Imagen HTML"></td></tr></table>
""")

        # Check HTML resolution directly
        gen = HTMLGenerator()
        strategy = LayoutStrategy(title="Test Img", justification="Test")
        html_out = gen.generate(open(md_file, encoding="utf-8").read(), strategy, base_dirs=[temp_dir])
        assert "file://" in html_out
        assert 'src="imagenes/sample.png"' not in html_out

        # Check PDF embedding via pdfimages
        out_pdf = os.path.join(temp_dir, "with_img.pdf")
        pdf_path, _ = compile_markdowns_to_pdf(md_sources=md_file, output_pdf_path=out_pdf)
        assert os.path.exists(pdf_path)
        res = subprocess.run(["pdfimages", "-list", pdf_path], capture_output=True, text=True)
        if res.returncode == 0:
            image_rows = [l for l in res.stdout.splitlines() if "image" in l]
            assert len(image_rows) >= 2

        # Check default output path is right alongside the source .md
        default_pdf_path, _ = compile_markdowns_to_pdf(md_sources=md_file)
        assert os.path.dirname(os.path.abspath(default_pdf_path)) == os.path.dirname(os.path.abspath(md_file))




