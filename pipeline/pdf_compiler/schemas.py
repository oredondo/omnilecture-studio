from typing import List, Optional, Literal
from pydantic import BaseModel, Field


class MarginsConfig(BaseModel):
    """Page margins configuration in millimeters."""
    top_mm: float = Field(default=7.0, ge=3.0, le=25.0, description="Margen superior en mm")
    bottom_mm: float = Field(default=7.0, ge=3.0, le=25.0, description="Margen inferior en mm")
    left_mm: float = Field(default=7.0, ge=3.0, le=25.0, description="Margen izquierdo en mm")
    right_mm: float = Field(default=7.0, ge=3.0, le=25.0, description="Margen derecho en mm")

    @property
    def css_string(self) -> str:
        return f"{self.top_mm}mm {self.right_mm}mm {self.bottom_mm}mm {self.left_mm}mm"


class TableMetric(BaseModel):
    """Metrics extracted from a markdown table."""
    table_index: int
    column_count: int
    headers: List[str]
    max_cell_chars: int
    estimated_row_count: int
    is_wide: bool = Field(
        description="True si la tabla tiene 4 o más columnas o texto denso que requiere ancho completo"
    )


class DocumentMetrics(BaseModel):
    """Aggregated structural metrics from all input Markdown documents."""
    total_files: int
    file_names: List[str]
    total_words: int
    total_characters: int
    total_tables: int
    max_table_columns: int
    has_wide_tables: bool
    tables: List[TableMetric] = Field(default_factory=list)
    callouts_count: int
    headings_count: int
    has_wide_diagrams: bool = Field(
        default=False,
        description="True si el documento contiene esquemas ASCII o bloques de código muy anchos"
    )
    max_diagram_chars: int = Field(
        default=0,
        description="Longitud máxima de línea en caracteres de los esquemas o bloques preformateados"
    )
    inferred_title: str


class LayoutStrategy(BaseModel):
    """Pydantic model defining the complete layout, typography, and page strategy
    for maximizing space efficiency in the generated PDF."""

    orientation: Literal["portrait", "landscape", "dynamic"] = Field(
        default="portrait",
        description="Orientación del documento: 'portrait' (vertical), 'landscape' (horizontal) o 'dynamic' (adaptativo: alterna páginas verticales y horizontales según el contenido)"
    )
    columns: int = Field(
        default=2,
        ge=1,
        le=3,
        description="Número de columnas de texto (1 para flujo secuencial, 2 para estilo compendio compacto de alta densidad)"
    )
    compaction_mode: Literal["standard", "compact_2col_adaptive"] = Field(
        default="compact_2col_adaptive",
        description="Solución de compactación: 'compact_2col_adaptive' para diseño a 2 columnas con páginas dinámicas horizontales/verticales optimizadas sin huecos, o 'standard'"
    )
    font_size_pt: float = Field(
        default=8.5,
        ge=6.5,
        le=12.0,
        description="Tamaño de fuente base en puntos tipográficos (pt)"
    )
    table_font_size_pt: float = Field(
        default=8.5,
        ge=6.0,
        le=12.0,
        description="Tamaño de fuente para celdas y cabeceras de tablas en pt"
    )
    diagram_font_size_pt: float = Field(
        default=8.5,
        ge=5.0,
        le=12.0,
        description="Tamaño de fuente base para esquemas, diagramas y bloques preformateados en pt"
    )
    line_height: float = Field(
        default=1.25,
        ge=1.1,
        le=1.6,
        description="Interlineado del cuerpo de texto"
    )
    margins_mm: MarginsConfig = Field(
        default_factory=MarginsConfig,
        description="Configuración de márgenes en milímetros"
    )
    table_strategy: Literal["compact_fit", "full_width_span", "landscape_table"] = Field(
        default="compact_fit",
        description="Estrategia de renderizado para tablas (ej. full_width_span rompe las 2 columnas para usar todo el ancho)"
    )
    title: str = Field(
        description="Título principal para la portada o encabezado superior del compendio consolidado"
    )
    theme: Literal["clinical_compact", "academic_dense", "modern_minimal"] = Field(
        default="clinical_compact",
        description="Tema cromático y visual del documento"
    )
    space_saving_tips: List[str] = Field(
        default_factory=list,
        description="Estrategias activadas para maximizar el aprovechamiento del papel"
    )
    justification: str = Field(
        description="Justificación técnica detallada de por qué se eligieron estos parámetros (orientación, columnas, márgenes)."
    )
    font_size_preset: Optional[str] = Field(
        default="small",
        description="Preajuste de tamaño de letra: 'ultra_small' (7.2pt), 'small' (8.5pt), 'medium' (9.0pt), 'normal' (9.5pt), 'large' (10.5pt), 'extra_large' (11pt)"
    )

    def apply_font_preset(self, preset: str):
        """Adjusts font sizes and line heights according to the requested density preset.
        Guarantees that the selected preset size is the strict MINIMUM font size across
        all document contents (paragraphs, tables, callouts, diagrams).
        """
        preset_clean = preset.lower().strip().replace(" ", "_")
        if preset_clean in ("ultra_small", "super_pequeña", "super_pequena", "superpequeña", "superpequena", "mini", "7.2", "7.2pt"):
            min_size = 7.2
            self.font_size_preset = "ultra_small"
            self.line_height = 1.15
        elif preset_clean in ("small", "pequeña", "pequena", "compact", "compacta", "8.5", "8.5pt"):
            min_size = 8.5
            self.font_size_preset = "small"
            self.line_height = 1.24
        elif preset_clean in ("medium", "mediana", "mediano", "intermedia", "intermedio", "9", "9pt", "9.0", "9.0pt"):
            min_size = 9.0
            self.font_size_preset = "medium"
            self.line_height = 1.28
        elif preset_clean in ("normal", "estándar", "standard", "9.5", "9.5pt"):
            min_size = 9.5
            self.font_size_preset = "normal"
            self.line_height = 1.32
        elif preset_clean in ("large", "grande", "comoda", "10.5", "10.5pt", "10_5", "10,5"):
            min_size = 10.5
            self.font_size_preset = "large"
            self.line_height = 1.36
        elif preset_clean in ("extra_large", "muy_grande", "super_grande", "xlarge", "xl", "11", "11pt", "11.0", "11.0pt"):
            min_size = 11.0
            self.font_size_preset = "extra_large"
            self.line_height = 1.40
        else:
            try:
                min_size = float(preset_clean.replace("pt", "").replace(",", "."))
                self.line_height = round(min(1.5, max(1.15, 1.18 + (min_size - 7.0) * 0.04)), 2)
                if abs(min_size - 7.2) < 0.01:
                    self.font_size_preset = "ultra_small"
                elif abs(min_size - 8.5) < 0.01:
                    self.font_size_preset = "small"
                elif abs(min_size - 9.0) < 0.01:
                    self.font_size_preset = "medium"
                elif abs(min_size - 9.5) < 0.01:
                    self.font_size_preset = "normal"
                elif abs(min_size - 10.5) < 0.01:
                    self.font_size_preset = "large"
                elif abs(min_size - 11.0) < 0.01:
                    self.font_size_preset = "extra_large"
                else:
                    self.font_size_preset = f"{min_size}pt"
            except ValueError:
                min_size = 8.5
                self.font_size_preset = "small"
                self.line_height = 1.24

        self.font_size_pt = min_size
        self.table_font_size_pt = min_size
        self.diagram_font_size_pt = min_size

