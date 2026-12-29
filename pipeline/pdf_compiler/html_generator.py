import os
import re
import html
import logging
from pathlib import Path
from typing import List, Optional
from urllib.parse import unquote
from markdown_it import MarkdownIt
from pipeline.pdf_compiler.schemas import LayoutStrategy

logger = logging.getLogger("PDFCompiler.HTMLGenerator")


class HTMLGenerator:
    """Transforms merged Markdown into high-density, beautifully styled HTML
    configured specifically for headless Chrome PDF generation."""

    def __init__(self):
        self.md_parser = MarkdownIt().disable("linkify").enable("table")

    def generate(
        self,
        markdown_text: str,
        strategy: LayoutStrategy,
        base_dirs: Optional[List[str]] = None,
    ) -> str:
        """Generates standalone HTML with custom CSS according to LayoutStrategy."""
        from pipeline.pdf_compiler.md_utils import preprocess_markdown
        raw_html = self.md_parser.render(preprocess_markdown(markdown_text))
        processed_html = self._post_process_html(raw_html, strategy)

        # Sanitize and ensure all HTML tags (like <table>, <div>, etc.) are strictly closed,
        # clean accidental empty rows or divider lines, and wrap tables for multi-column layout.
        try:
            from bs4 import BeautifulSoup
            soup = BeautifulSoup(processed_html, "html.parser")

            # Unwrap external wrapper <div>s (e.g. <div style="overflow-x:auto; width:100%;">)
            # that trap tables inside single columns and cause internal scrollbars or horizontal clipping.
            internal_div_classes = {
                "callout", "callout-header", "callout-body",
                "document-separator", "table-container", "content-container",
                "subtable-title", "diagram-block",
            }
            for div in list(soup.find_all("div")):
                div_cls = div.get("class") or []
                if isinstance(div_cls, str):
                    div_cls = div_cls.split()
                if any(c in internal_div_classes for c in div_cls):
                    continue
                style_val = (div.get("style") or "").lower()
                has_overflow_style = any(
                    k in style_val for k in ("overflow", "scroll", "max-height", "min-width")
                )
                wraps_table = div.find("table") is not None
                if has_overflow_style or wraps_table:
                    div.unwrap()

            # Strip print-breaking inline styles (overflow, scroll, fixed min-width/height, nowrap)
            # from any remaining raw HTML elements outside internal diagram/pre blocks.
            for el in soup.find_all(style=True):
                el_cls = el.get("class") or []
                if isinstance(el_cls, str):
                    el_cls = el_cls.split()
                if any(c in ("content-pre", "diagram-block") for c in el_cls) or el.name == "pre":
                    continue
                kept_decls = []
                for decl in el["style"].split(";"):
                    decl_s = decl.strip()
                    if not decl_s or ":" not in decl_s:
                        continue
                    prop, val = [p.strip().lower() for p in decl_s.split(":", 1)]
                    if prop in ("overflow", "overflow-x", "overflow-y", "max-height", "height", "min-width"):
                        continue
                    if prop == "white-space" and val == "nowrap":
                        continue
                    if prop in ("width", "max-width") and "px" in val:
                        continue
                    kept_decls.append(decl_s)
                if kept_decls:
                    el["style"] = "; ".join(kept_decls)
                else:
                    del el["style"]

            def _row_col_count(row) -> int:
                total = 0
                for cell in row.find_all(["th", "td"], recursive=False):
                    try:
                        total += max(1, int(cell.get("colspan", 1)))
                    except (ValueError, TypeError):
                        total += 1
                return total

            for table in soup.find_all("table"):
                is_nested = table.find_parent("table") is not None

                # Strip inline styles on raw HTML tables/cells so our high-density CSS applies uniformly
                if table.has_attr("style"):
                    del table["style"]
                for el in table.find_all(["thead", "tbody", "tr", "th", "td"]):
                    if el.find_parent("table") == table and el.has_attr("style"):
                        del el["style"]

                # Clean any <hr> inside table cells
                for hr in table.find_all("hr"):
                    hr.decompose()

                # Clean any empty or accidental divider rows in table
                for tr in table.find_all("tr"):
                    if tr.find_parent("table") != table:
                        continue
                    cells = tr.find_all(["th", "td"], recursive=False)
                    if not cells:
                        tr.decompose()
                        continue
                    cell_texts = [c.get_text(strip=True) for c in cells]
                    has_media = any(c.find_all(["img", "svg", "table"]) for c in cells)
                    if not has_media:
                        is_empty_row = all(txt == "" for txt in cell_texts)
                        is_dash_row = all(re.match(r"^[-—–_\s]*$", txt) for txt in cell_texts)
                        if is_empty_row or (is_dash_row and (tr.parent.name == "tbody" or tr.find_parent("tbody"))):
                            tr.decompose()

                # Promote large nested subtables (>450 chars) inside a top-level table row into an
                # immediately following full-width <tr class="subtable-row"><td colspan="N"> row so
                # the parent row's other columns don't stretch with blank space and the subtable gets 100% width.
                direct_rows = [r for r in table.find_all("tr") if r.find_parent("table") == table]
                num_cols = max((_row_col_count(r) for r in direct_rows), default=0)
                if not is_nested and num_cols >= 3:
                    for r in list(direct_rows):
                        cells = r.find_all(["th", "td"], recursive=False)
                        for c in cells:
                            nested_tables = [nt for nt in c.find_all("table", recursive=False) if len(nt.get_text(strip=True)) > 300]
                            if not nested_tables:
                                continue
                            # Check remaining text in cell if nested tables are promoted
                            rem_chars = len(c.get_text(strip=True)) - sum(len(nt.get_text(strip=True)) for nt in nested_tables)
                            if rem_chars < 80:
                                continue
                            sub_tr = soup.new_tag("tr", **{"class": ["subtable-row"]})
                            sub_td = soup.new_tag("td", colspan=str(num_cols), **{"class": ["subtable-cell"]})
                            sub_tr.append(sub_td)
                            for nt in nested_tables:
                                # Also check if there is a short title line immediately preceding nt (after a <br>)
                                title_nodes = []
                                curr_prev = nt.previous_sibling
                                while curr_prev is not None and getattr(curr_prev, "name", None) == "br":
                                     prev_br = curr_prev
                                     curr_prev = curr_prev.previous_sibling
                                     prev_br.decompose()
                                temp_nodes = []
                                while curr_prev is not None and getattr(curr_prev, "name", None) != "br" and getattr(curr_prev, "name", None) != "table":
                                    temp_nodes.append(curr_prev)
                                    curr_prev = curr_prev.previous_sibling
                                joined_title = "".join(n.get_text() if hasattr(n, "get_text") else str(n) for n in reversed(temp_nodes)).strip()
                                if temp_nodes and len(joined_title) < 120 and any(k in joined_title.lower() for k in ("subtabla", "minitabla", "tabla", "secuencia", "test de", "cronología", "signos", "tipos", "clasificación", "escala")):
                                    title_div = soup.new_tag("div", **{"class": ["subtable-title"]})
                                    for tn in reversed(temp_nodes):
                                        title_div.append(tn.extract())
                                    sub_td.append(title_div)
                                sub_td.append(nt.extract())
                            r.insert_after(sub_tr)

                # Recompute direct_rows excluding colspan subtable rows for <colgroup> sizing
                direct_rows = [r for r in table.find_all("tr") if r.find_parent("table") == table and "subtable-row" not in (r.get("class") or [])]
                has_cell_spans = any(
                    c.has_attr("colspan") or c.has_attr("rowspan")
                    for r in direct_rows
                    for c in r.find_all(["th", "td"], recursive=False)
                )
                if num_cols >= 2 and not has_cell_spans and not table.find("colgroup", recursive=False):
                    col_text_lens = [0] * num_cols
                    for r in direct_rows:
                        cells = r.find_all(["th", "td"], recursive=False)
                        if len(cells) == num_cols:
                            for j, c in enumerate(cells):
                                t_len = len(c.get_text(" ", strip=True))
                                if c.find("table") is not None:
                                    t_len += 900
                                col_text_lens[j] += t_len

                    min_floor_map = {2: 18.0, 3: 13.5, 4: 11.0, 5: 9.5}
                    min_floor = min_floor_map.get(num_cols, max(7.0, 52.0 / num_cols))
                    rem_pct = max(0.0, 100.0 - num_cols * min_floor)
                    weights = [max(l, 25) ** 0.62 for l in col_text_lens]
                    total_w = sum(weights) or 1.0

                    colgroup = soup.new_tag("colgroup")
                    for w in weights:
                        col_pct = min_floor + rem_pct * (w / total_w)
                        col_tag = soup.new_tag("col", style=f"width: {col_pct:.1f}%;")
                        colgroup.append(col_tag)
                    table.insert(0, colgroup)

                existing_classes = table.get("class", [])
                if isinstance(existing_classes, str):
                    existing_classes = existing_classes.split()
                else:
                    existing_classes = list(existing_classes)

                if "content-table" not in existing_classes:
                    existing_classes.append("content-table")

                if is_nested:
                    if "nested-table" not in existing_classes:
                        existing_classes.append("nested-table")
                    table["class"] = existing_classes
                    continue

                # Top-level table analysis:
                max_cols = num_cols
                max_cell_len = 0
                for r in direct_rows:
                    cells = r.find_all(["th", "td"], recursive=False)
                    for c in cells:
                        max_cell_len = max(max_cell_len, len(c.get_text()))

                total_text_len = len(table.get_text())
                has_nested = table.find("table") is not None
                is_dynamic = strategy.orientation in ("dynamic", "adaptive", "mixed")

                # In multi-column mode:
                # Compact 2-column study tables flow vertically inside a single column.
                # Tables with >= 3 columns, nested tables, or cells > 140 chars expand
                # horizontally across the full page width inline (column-span: all)
                # without forcing page breaks or splitting table headers across columns.
                is_large = (
                    max_cols >= 3 or
                    has_nested or
                    max_cell_len > 140 or
                    total_text_len > 380
                )

                if max_cols >= 6:
                    if "table-cols-6plus" not in existing_classes:
                        existing_classes.append("table-cols-6plus")
                if max_cols >= 7:
                    if "table-cols-7plus" not in existing_classes:
                        existing_classes.append("table-cols-7plus")

                if strategy.columns > 1 and (
                    strategy.table_strategy == "full_width_span" or is_large
                ):
                    if is_large and "table-span-all" not in existing_classes:
                        existing_classes.append("table-span-all")

                table["class"] = existing_classes

                # Wrap top-level table in a block container for inline full-width column-spanning
                wrapper = soup.new_tag("div")
                wrapper_classes = ["table-container"]
                if "table-span-all" in existing_classes:
                    wrapper_classes.append("table-span-all")
                wrapper["class"] = wrapper_classes
                table.wrap(wrapper)

            # Remove redundant <hr> immediately adjacent to tables or headings
            for hr in soup.find_all("hr"):
                prev = hr.find_previous_sibling()
                next_sib = hr.find_next_sibling()

                prev_is_table = prev is not None and (
                    prev.name == "table" or 
                    (prev.name == "div" and any(c in prev.get("class", []) for c in ["table-container", "content-table"]))
                )
                next_is_table_or_heading = next_sib is not None and (
                    next_sib.name in ["table", "h1", "h2", "h3", "h4"] or
                    (next_sib.name == "div" and any(c in next_sib.get("class", []) for c in ["table-container", "content-table"]))
                )

                if prev_is_table or next_is_table_or_heading or hr.find_parent("table") is not None:
                    hr.decompose()

            # In multi-column mode, span main H1 titles and headings that immediately precede
            # a full-width table or diagram so they don't sit in the left column with a blank right half
            if strategy.columns > 1:
                top_elements = [el for el in soup.children if getattr(el, "name", None) is not None]
                for el in top_elements:
                    if el.name == "h1":
                        cls = list(el.get("class", []))
                        if "heading-span-all" not in cls:
                            cls.append("heading-span-all")
                            el["class"] = cls

                def is_span_all_el(el):
                    cls = el.get("class", [])
                    if isinstance(cls, str):
                        cls = cls.split()
                    return any(c in cls for c in ("table-span-all", "diagram-span-all", "heading-span-all", "document-separator"))

                # Propagate span-all backwards to immediately preceding headings (and short intro lines)
                for idx in range(len(top_elements) - 2, -1, -1):
                    curr = top_elements[idx]
                    nxt = top_elements[idx + 1]
                    nxt_cls = nxt.get("class", [])
                    if isinstance(nxt_cls, str):
                        nxt_cls = nxt_cls.split()
                    nxt_spans = any(c in nxt_cls for c in ("table-span-all", "diagram-span-all", "heading-span-all"))
                    if not nxt_spans:
                        continue
                    if curr.name in ("h1", "h2", "h3", "h4"):
                        cls = list(curr.get("class", []))
                        if "heading-span-all" not in cls:
                            cls.append("heading-span-all")
                            curr["class"] = cls
                    elif curr.name == "p" and len(curr.get_text(strip=True)) < 180 and idx > 0 and top_elements[idx - 1].name in ("h1", "h2", "h3", "h4"):
                        cls = list(curr.get("class", []))
                        if "heading-span-all" not in cls:
                            cls.append("heading-span-all")
                            curr["class"] = cls

                # Also span any tiny 1-2 line block (< 220 chars) sandwiched between two span-all elements
                # so it doesn't sit in the left column with an empty right column and a vertical rule line
                for idx in range(1, len(top_elements) - 1):
                    curr = top_elements[idx]
                    if is_span_all_el(curr):
                        continue
                    if is_span_all_el(top_elements[idx - 1]) and is_span_all_el(top_elements[idx + 1]):
                        if len(curr.get_text(strip=True)) < 220:
                            cls = list(curr.get("class", []))
                            if "heading-span-all" not in cls:
                                cls.append("heading-span-all")
                                curr["class"] = cls

            # Resolve relative image paths against source markdown directories so headless Chrome
            # can load local images even when rendering from a temporary HTML file.
            self._resolve_image_sources(soup, base_dirs)

            # Single continuous multi-column container so 2-column vertical text and
            # full-width horizontal tables/diagrams share pages with 0% blank space
            container = soup.new_tag("div", **{"class": "content-container"})
            for child in list(soup.children):
                container.append(child)
            processed_html = str(container)

        except Exception as e:
            logger.warning(f"Error sanitizing HTML with BeautifulSoup: {e}")

        css = self._build_css(strategy)

        badge_font_map = {
            "ultra_small": "SUPER PEQUEÑA",
            "small": "PEQUEÑA",
            "medium": "MEDIANA (9pt)",
            "normal": "NORMAL",
            "large": "GRANDE (10.5pt)",
            "extra_large": "MUY GRANDE (11pt)",
        }
        font_label = badge_font_map.get(strategy.font_size_preset, f"{strategy.font_size_pt}pt".upper())
        if strategy.orientation in ("dynamic", "adaptive", "mixed"):
            orient_label = "ADAPTATIVO DINÁMICO (VERT/HORIZ)"
        else:
            orient_label = strategy.orientation.upper()
        badge_text = f"{orient_label} · {strategy.columns} COL · LETRA {font_label}"

        full_html = f"""<!DOCTYPE html>
<html lang="es">
<head>
<meta charset="utf-8">
<title>{strategy.title}</title>
<style>
{css}
</style>
</head>
<body>
<div class="document-header">
    <div class="header-title">{strategy.title}</div>
    <div class="header-badge">{badge_text}</div>
</div>
{processed_html}
</body>
</html>"""
        return full_html

    @staticmethod
    def _resolve_image_sources(soup, base_dirs: Optional[List[str]]) -> None:
        """Resolves local/relative <img src> attributes to file:// URIs."""
        search_dirs = [os.path.abspath(d) for d in (base_dirs or []) if d]
        for img in soup.find_all("img"):
            raw_src = (img.get("src") or "").strip()
            if not raw_src or raw_src.startswith(("http://", "https://", "data:", "file://")):
                continue

            # Strip query/fragment if present and decode percent-encoding
            clean_src = raw_src.split("#", 1)[0].split("?", 1)[0]
            decoded_src = unquote(clean_src)

            resolved_path = None
            for candidate in dict.fromkeys([decoded_src, clean_src]):
                if os.path.isabs(candidate):
                    if os.path.isfile(candidate):
                        resolved_path = candidate
                        break
                else:
                    for base_dir in search_dirs:
                        joined = os.path.join(base_dir, candidate)
                        if os.path.isfile(joined):
                            resolved_path = joined
                            break
                    if resolved_path:
                        break

            if resolved_path:
                img["src"] = Path(resolved_path).resolve().as_uri()
            else:
                logger.warning(f"No se pudo resolver la ruta de imagen: {raw_src}")

    def _post_process_html(self, html_content: str, strategy: LayoutStrategy) -> str:
        """Transforms blockquotes into Obsidian-style callouts and adds classes to tables."""
        # 1. Transform Obsidian Callouts
        callout_pattern = r'<blockquote>\s*<p>\[!(IMPORTANT|WARNING|NOTE|TIP|CAUTION|question)\](?:\s*<br\s*/?>)?\s*(.*?)</p>\s*(.*?)</blockquote>'

        def callout_replacer(match):
            c_type = match.group(1).lower()
            first_line = match.group(2).strip()
            rest = match.group(3).strip()

            icon_titles = {
                "important": ("📌", "Punto Crítico / Importante"),
                "warning": ("⚠️", "Advertencia / Ojo EIR"),
                "note": ("📝", "Nota Técnica"),
                "tip": ("💡", "Consejo de Estudio"),
                "caution": ("🛑", "Precaución Clínica"),
                "question": ("❓", "Autoevaluación (Active Recall)")
            }
            icon, default_title = icon_titles.get(c_type, ("ℹ️", c_type.capitalize()))

            # If first line contains a custom title (e.g. **Ojo con X**)
            title_text = default_title
            body_first = first_line
            if first_line.startswith("<strong>") and "</strong>" in first_line:
                title_match = re.match(r'^<strong>(.*?)</strong>:?\s*(.*)$', first_line)
                if title_match:
                    title_text = title_match.group(1)
                    body_first = title_match.group(2)

            body_content = ""
            if body_first:
                body_content += f"<p>{body_first}</p>"
            if rest:
                body_content += f"\n{rest}"

            return (
                f'<div class="callout callout-{c_type}">'
                f'<div class="callout-header"><span class="callout-icon">{icon}</span> {title_text}</div>'
                f'<div class="callout-body">{body_content}</div>'
                f'</div>'
            )

        html_content = re.sub(callout_pattern, callout_replacer, html_content, flags=re.DOTALL | re.IGNORECASE)

        # 2. Style star tags (★, ★★) as highlighted badges outside <pre> blocks
        # Protect <pre> blocks first so monospace character grids are never shifted by badge text/padding
        pre_placeholders = []
        def save_pre(m):
            pre_placeholders.append(m.group(0))
            return f"__PRE_BLOCK_{len(pre_placeholders) - 1}__"

        html_content = re.sub(r'<pre(?:\s+[^>]*)?>.*?</pre>', save_pre, html_content, flags=re.DOTALL)
        html_content = re.sub(
            r'(★{1,2})(?:\s*EIR\b)?',
            lambda m: ('<span class="star-badge double-star">★★ EIR</span>' if len(m.group(1)) == 2
                       else '<span class="star-badge single-star">★ EIR</span>'),
            html_content,
        )
        for idx, orig_pre in enumerate(pre_placeholders):
            html_content = html_content.replace(f"__PRE_BLOCK_{idx}__", orig_pre)

        # 4. Process and style code blocks and ASCII / Unicode diagrams
        def pre_tagger(match):
            inner_content = match.group(2) or ""

            # Unescape HTML entities inside inner_content to analyze line lengths and characters
            plain_text = html.unescape(re.sub(r'<[^>]+>', '', inner_content))
            lines = [l.rstrip() for l in plain_text.splitlines() if l.strip()]
            max_line_len = max((len(l) for l in lines), default=0)

            # Check if it contains box-drawing, tree branches or diagrammatic arrows/symbols
            is_diagram = bool(re.search(r'[┌┐└┘├┤┬┴┼─│═║╔╗╚╝╠╣╦╩╬►◄▲▼→←↑↓↔↕]', plain_text))
            if not is_diagram and len(lines) >= 2:
                # Also detect ASCII trees or timeline bars using +, -, |, \, /
                is_diagram = (
                    bool(re.search(r'^\s*[\+\-\|]{1,3}\s+', plain_text, re.MULTILINE)) or
                    bool(re.search(r'(\|[ \t]*[-=]{2,}[ \t]*\|)|(\+[ \t]*[-=]{2,}[ \t]*\+)|(--+>)|(==+>)', plain_text))
                )

            classes = ["content-pre"]
            if is_diagram:
                classes.append("diagram-block")

            is_landscape = strategy.orientation == "landscape"

            # Determine base font size for diagrams: minimum selected font size
            default_pre_font_pt = getattr(strategy, "diagram_font_size_pt", None) or strategy.font_size_pt

            # Usable page width
            page_width_mm = 297.0 if is_landscape else 210.0
            avail_width_mm = page_width_mm - strategy.margins_mm.left_mm - strategy.margins_mm.right_mm - 5.0
            avail_width_pt = avail_width_mm * 2.83465

            # In multi-column mode, determine if diagram needs full page width (span-all)
            col_width_pt = (avail_width_pt - 5.5 * 2.83465) / strategy.columns if strategy.columns > 1 else avail_width_pt
            single_col_max_chars = int(col_width_pt / (default_pre_font_pt * 0.9 * 0.605))

            if strategy.columns > 1 and max_line_len > single_col_max_chars:
                classes.append("diagram-span-all")

            # Width available for this element (accounting for 16pt horizontal padding/border)
            effective_avail_pt = (avail_width_pt if ("diagram-span-all" in classes or strategy.columns == 1) else col_width_pt) - 16.0

            styles = []
            # Keep the selected minimum font size, only scaling down if a wide ASCII diagram (>100 chars)
            # exceeds physical page width and would otherwise be clipped on the right edge
            max_fit_pt = effective_avail_pt / (max(max_line_len, 1) * 0.625)
            if is_diagram and max_line_len > 100 and max_fit_pt < default_pre_font_pt:
                scaled_pt = max(4.2, round(max_fit_pt - 0.1, 2))
                styles.append(f"font-size: {scaled_pt}pt")
                styles.append("line-height: 1.12")
            else:
                styles.append(f"font-size: {default_pre_font_pt}pt")

            style_attr = f' style="{"; ".join(styles)}"' if styles else ""
            class_attr = f'class="{" ".join(classes)}"'

            return f'<pre {class_attr}{style_attr}>{inner_content}</pre>'

        html_content = re.sub(r'<pre(?:\s+([^>]*))?>(.*?)</pre>', pre_tagger, html_content, flags=re.DOTALL)

        return html_content

    def _build_css(self, strategy: LayoutStrategy) -> str:
        """Builds CSS dynamically tuned to the Pydantic layout specification."""
        margins = strategy.margins_mm
        is_dynamic = strategy.orientation in ("dynamic", "adaptive", "mixed")
        is_landscape = strategy.orientation == "landscape"
        page_size_str = "A4 landscape" if is_landscape else "A4 portrait"

        # Theme colors (clinical compact)
        primary_color = "#0f2b48"      # Deep medical navy
        secondary_color = "#1e40af"    # Clinical blue
        accent_color = "#2563eb"
        border_color = "#cbd5e1"
        bg_alt = "#f8fafc"
        text_color = "#1e293b"

        # Column configuration
        if strategy.columns > 1:
            column_css = f"""
            column-count: {strategy.columns};
            column-gap: 5.5mm;
            column-rule: 0.5px solid {border_color};
            column-fill: auto;
            orphans: 1;
            widows: 1;
            """
        else:
            column_css = ""

        h1_size = round(strategy.font_size_pt * 1.3, 1)
        h2_size = round(strategy.font_size_pt * 1.12, 1)
        h3_size = round(strategy.font_size_pt * 1.03, 1)
        header_title_size = max(11.0, round(strategy.font_size_pt * 1.25, 1))

        dynamic_page_rules = f"""
        .content-columns,
        .content-container {{
            {column_css}
        }}
        """

        css = f"""
        @page {{
            size: {page_size_str};
            margin-top: {margins.top_mm}mm;
            margin-bottom: {margins.bottom_mm}mm;
            margin-left: {margins.left_mm}mm;
            margin-right: {margins.right_mm}mm;
            @bottom-right {{
                content: "Página " counter(page);
                font-family: system-ui, -apple-system, sans-serif;
                font-size: 7pt;
                font-weight: 600;
                color: #64748b;
            }}
            @bottom-left {{
                content: "{strategy.title}";
                font-family: system-ui, -apple-system, sans-serif;
                font-size: 6.5pt;
                color: #94a3b8;
            }}
        }}

        {dynamic_page_rules}

        * {{
            box-sizing: border-box;
        }}

        body {{
            font-family: system-ui, -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif;
            font-size: {strategy.font_size_pt}pt;
            line-height: {strategy.line_height};
            color: {text_color};
            margin: 0;
            padding: 0;
            text-rendering: optimizeLegibility;
            -webkit-print-color-adjust: exact;
            print-color-adjust: exact;
        }}

        .document-header {{
            display: flex;
            justify-content: space-between;
            align-items: center;
            border-bottom: 2px solid {primary_color};
            padding-bottom: 3px;
            margin-bottom: 5px;
        }}

        .header-title {{
            font-size: {header_title_size}pt;
            font-weight: 700;
            color: {primary_color};
            letter-spacing: -0.2px;
        }}

        .header-badge {{
            font-size: 6pt;
            font-weight: 700;
            background-color: #e2e8f0;
            color: #334155;
            padding: 2px 6px;
            border-radius: 3px;
            letter-spacing: 0.5px;
        }}

        h1 {{
            font-size: {h1_size}pt;
            color: {primary_color};
            margin: 5px 0 2px 0;
            border-bottom: 1.5px solid {accent_color};
            padding-bottom: 1.5px;
            break-after: avoid;
            page-break-after: avoid;
            break-inside: avoid;
            page-break-inside: avoid;
        }}

        h2 {{
            font-size: {h2_size}pt;
            color: {secondary_color};
            margin: 4px 0 1.5px 0;
            border-bottom: 0.5px solid {border_color};
            padding-bottom: 1px;
            break-after: avoid;
            page-break-after: avoid;
            break-inside: avoid;
            page-break-inside: avoid;
        }}

        h3, h4 {{
            font-size: {h3_size}pt;
            color: #334155;
            margin: 3px 0 1px 0;
            break-after: avoid;
            page-break-after: avoid;
            break-inside: avoid;
            page-break-inside: avoid;
        }}

        .heading-span-all {{
            column-span: all;
        }}

        p {{
            margin: 0 0 2.5px 0;
            text-align: justify;
            orphans: 1;
            widows: 1;
        }}

        ul, ol {{
            margin: 1.5px 0 3px 0;
            padding-left: 15px;
        }}

        li {{
            margin-bottom: 1.5px;
            line-height: 1.22;
            break-inside: auto;
            page-break-inside: auto;
        }}

        li > p {{
            display: inline;
        }}

        /* Prevent any residual wrapper divs from creating internal scrollbars or clipping in PDF */
        .content-container div:not(.callout):not(.diagram-block) {{
            overflow: visible !important;
            overflow-x: visible !important;
            overflow-y: visible !important;
            max-height: none !important;
        }}

        /* High-density medical tables */
        .table-container {{
            width: 100%;
            margin: 3px 0 5px 0;
            overflow: visible !important;
            break-inside: auto !important;
            page-break-inside: auto !important;
        }}

        .table-container.table-span-all {{
            column-span: all;
            margin: 4px 0 6px 0;
        }}

        table.content-table {{
            width: 100%;
            min-width: 0 !important;
            max-width: 100% !important;
            overflow: visible !important;
            border-collapse: collapse;
            margin: 0;
            font-size: {strategy.table_font_size_pt}pt;
            line-height: 1.15;
            break-inside: auto !important;
            page-break-inside: auto !important;
        }}

        /* Tables flow cleanly across pages/columns; rows break naturally so tall cells don't cause overflow or blank pages */
        table.content-table tr {{
            break-inside: auto;
            page-break-inside: auto;
        }}

        table.content-table thead {{
            display: table-header-group;
            break-after: avoid;
            page-break-after: avoid;
        }}

        table.content-table td.subtable-cell {{
            background-color: #f8fafc;
            padding: 3px 6px;
        }}

        .subtable-title {{
            font-weight: 700;
            color: {primary_color};
            margin: 2px 0 2px 0;
        }}

        table.table-span-all {{
            column-span: all;
        }}

        table.content-table th,
        table.content-table td {{
            border: 0.5px solid {border_color};
            padding: 2.2px 4.5px;
            text-align: left;
            vertical-align: top;
            break-inside: auto;
            page-break-inside: auto;
            word-wrap: break-word;
            overflow-wrap: break-word;
            word-break: normal;
            hyphens: none;
        }}

        table.content-table.table-cols-6plus th,
        table.content-table.table-cols-6plus td {{
            padding: 1.8px 3.2px;
        }}

        table.content-table.table-cols-7plus th,
        table.content-table.table-cols-7plus td {{
            padding: 1.4px 2.2px;
            letter-spacing: -0.1px;
        }}

        table.content-table th {{
            background-color: {primary_color};
            color: #ffffff;
            font-weight: 600;
            letter-spacing: 0.2px;
        }}

        table.content-table tr:nth-child(even) {{
            background-color: {bg_alt};
        }}

        /* Nested tables inside table cells */
        table.nested-table {{
            width: 100% !important;
            margin: 2px 0 !important;
            font-size: 1em !important;
            border-collapse: collapse !important;
        }}

        table.content-table hr {{
            display: none !important;
        }}

        /* Obsidian Callouts */
        .callout {{
            border-left: 3px solid #3b82f6;
            background-color: #f0f7ff;
            padding: 2.5px 5.5px;
            margin: 3px 0;
            border-radius: 0 3px 3px 0;
            break-inside: auto;
            page-break-inside: auto;
            font-size: {strategy.font_size_pt}pt;
        }}

        .callout-header {{
            font-weight: 700;
            color: #1e3a8a;
            margin-bottom: 2px;
            display: flex;
            align-items: center;
            gap: 4px;
            break-after: avoid;
            page-break-after: avoid;
        }}

        .callout-icon {{
            font-size: {strategy.font_size_pt}pt;
        }}

        .callout-body p {{
            margin: 0 0 2px 0;
        }}

        .callout-body p:last-child {{
            margin-bottom: 0;
        }}

        .callout-important {{
            border-left-color: #2563eb;
            background-color: #eff6ff;
        }}
        .callout-important .callout-header {{ color: #1e40af; }}

        .callout-warning {{
            border-left-color: #f59e0b;
            background-color: #fffbeb;
        }}
        .callout-warning .callout-header {{ color: #b45309; }}

        .callout-note {{
            border-left-color: #64748b;
            background-color: #f8fafc;
        }}
        .callout-note .callout-header {{ color: #334155; }}

        .callout-question {{
            border-left-color: #8b5cf6;
            background-color: #f5f3ff;
        }}
        .callout-question .callout-header {{ color: #6d28d9; }}

        /* Badges */
        .star-badge {{
            display: inline-block;
            font-size: 6.5pt;
            font-weight: 700;
            padding: 1px 4px;
            border-radius: 2px;
            margin: 0 2px;
            vertical-align: 1px;
        }}

        .star-badge.double-star {{
            background-color: #fef3c7;
            color: #92400e;
            border: 0.5px solid #f59e0b;
        }}

        .star-badge.single-star {{
            background-color: #e0f2fe;
            color: #0369a1;
            border: 0.5px solid #0284c7;
        }}

        .document-separator {{
            border-top: 1px dashed #94a3b8;
            margin: 6px 0;
            column-span: all;
            break-after: auto;
            page-break-after: auto;
        }}

        /* Code blocks and ASCII / Unicode diagrams */
        pre, code {{
            font-family: 'DejaVu Sans Mono', 'Liberation Mono', 'SFMono-Regular', Menlo, Monaco, Consolas, monospace;
        }}

        pre {{
            margin: 4px 0 5px 0;
            padding: 4px 6px;
            background-color: #f8fafc;
            border: 0.5px solid {border_color};
            border-radius: 3px;
            white-space: pre;
            overflow: hidden;
            break-inside: auto;
            page-break-inside: auto;
            line-height: 1.18;
            color: #0f172a;
            font-size: {getattr(strategy, "diagram_font_size_pt", strategy.font_size_pt)}pt;
        }}

        .diagram-block {{
            break-inside: auto;
            page-break-inside: auto;
            margin: 5px 0 6px 0;
            background-color: #f8fafc;
            border: 0.5px solid #94a3b8;
            border-left: 3.5px solid #0284c7;
            padding: 5px 7px;
        }}

        .diagram-span-all {{
            column-span: all;
        }}

        code {{
            font-size: 1em;
            background-color: #f1f5f9;
            padding: 1px 3px;
            border-radius: 2px;
            color: #0f172a;
        }}

        pre code {{
            padding: 0;
            background-color: transparent;
            font-size: inherit;
            color: inherit;
            white-space: inherit;
        }}

        table.content-table pre {{
            background-color: transparent;
            border: none;
            padding: 1px 0;
            margin: 0;
        }}

        hr {{
            border: none;
            border-top: 0.5px solid {border_color};
            margin: 4px 0;
        }}

        img {{
            max-width: 100%;
            height: auto;
            display: block;
            margin: 4px auto;
            break-inside: avoid;
            page-break-inside: avoid;
        }}

        table.content-table img {{
            max-width: 100%;
            max-height: 115mm;
            width: auto;
            height: auto;
            object-fit: contain;
            margin: 4px 0;
        }}
        """
        return css
