"""Deterministic Markdown cleanups applied before organizing / rendering."""
import re
from typing import Dict, List

_FENCE_RE = re.compile(r"```[ \t]*mermaid[ \t]*\n(.*?)\n[ \t]*```", re.S | re.I)
_NODE_RE = re.compile(r'([A-Za-z_][\w]*)\s*(?:\["(.*?)"\]|\[(.*?)\]|\("(.*?)"\)|\{"(.*?)"\})')
_EDGE_RE = re.compile(r'^\s*([A-Za-z_]\w*)\s*(?:\[.*?\]|\(.*?\)|\{.*?\})?\s*-->\s*(?:\|[^|]*\|\s*)?([A-Za-z_]\w*)')


def _clean_label_part(part: str) -> str:
    part = re.sub(r"<[^>]+>", "", part)
    return re.sub(r"^\s*[•\-\*]\s*", "", part).strip()


def mermaid_to_outline(code: str) -> str:
    """Converts a mermaid flowchart (graph/flowchart) into a clean, legible markdown outline.
    Preserves all node text, avoids excessive nesting that breaks CommonMark parsers,
    and formats linear sequences with clear step indicators."""
    labels: Dict[str, str] = {}
    for m in _NODE_RE.finditer(code):
        text = next((g for g in m.groups()[1:] if g is not None), None)
        if text is not None:
            labels.setdefault(m.group(1), text)

    children: Dict[str, List[str]] = {}
    order: List[str] = []
    targets = set()
    for line in code.splitlines():
        m = _EDGE_RE.match(line)
        if not m:
            continue
        a, b = m.group(1), m.group(2)
        for n in (a, b):
            if n not in order:
                order.append(n)
        children.setdefault(a, []).append(b)
        targets.add(b)

    if not order:
        return ""

    roots = [n for n in order if n not in targets]
    if not roots:
        roots = [order[0]]

    # Check if the graph is a linear chain or predominantly linear
    is_linear = all(len(children.get(n, [])) <= 1 for n in order)

    out: List[str] = []
    seen = set()

    if is_linear:
        # Sequential pipeline / linear flowchart: use a clean numbered sequence
        curr = roots[0]
        step = 1
        while curr and curr not in seen:
            seen.add(curr)
            raw = labels.get(curr, curr)
            parts = [p for p in (_clean_label_part(x) for x in re.split(r"<br\s*/?>", raw)) if p]
            if parts:
                main_title = parts[0]
                details = ", ".join(parts[1:]) if len(parts) > 1 else ""
                desc = f": {details}" if details else ""
                out.append(f"{step}. **{main_title}**{desc}")
            else:
                out.append(f"{step}. **{curr}**")
            step += 1
            next_nodes = children.get(curr, [])
            curr = next_nodes[0] if next_nodes else None
    else:
        # Branching tree: cap depth at 2 to strictly prevent Markdown parser nesting breakdown
        def emit(node: str, depth: int):
            if node in seen or depth > 2:
                return
            seen.add(node)
            raw = labels.get(node, node)
            parts = [p for p in (_clean_label_part(x) for x in re.split(r"<br\s*/?>", raw)) if p]
            starts_with_bullet = bool(re.match(r"^\s*[•\-\*]", re.sub(r"<[^>]+>", "", raw)))
            ind = "  " * min(depth, 2)
            if not parts:
                parts = [node]
            if starts_with_bullet:
                for p in parts:
                    out.append(f"{ind}- {p}")
            else:
                out.append(f"{ind}- **{parts[0]}**" if depth == 0 else f"{ind}- {parts[0]}")
                for p in parts[1:]:
                    out.append(f"{ind}  - {p}")
            for c in children.get(node, []):
                emit(c, depth + 1)

        for r in roots:
            emit(r, 0)

    # In case any disconnected nodes remain:
    for n in order:
        if n not in seen:
            raw = labels.get(n, n)
            parts = [p for p in (_clean_label_part(x) for x in re.split(r"<br\s*/?>", raw)) if p]
            if parts:
                out.append(f"- **{parts[0]}**" + (f": {', '.join(parts[1:])}" if len(parts) > 1 else ""))

    return "\n".join(out)


def replace_mermaid_blocks(md: str) -> str:
    def repl(m):
        outline = mermaid_to_outline(m.group(1))
        return f"\n{outline}\n" if outline else m.group(0)
    return _FENCE_RE.sub(repl, md)


def clean_latex(md: str) -> str:
    """Replaces inline and block LaTeX expressions with clean Unicode text."""
    subs_map = str.maketrans("0123456789+-=()", "₀₁₂₃₄₅₆₇₈₉₊₋₌₍₎")
    sups_map = str.maketrans("0123456789+-=()", "⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻⁼⁽⁾")

    def fix(expr: str) -> str:
        expr = re.sub(r"\\(?:long)?rightarrow|\\to\b", "→", expr)
        expr = re.sub(r"\\(?:long)?leftarrow", "←", expr)
        expr = re.sub(r"\\uparrow\b", "↑", expr)
        expr = re.sub(r"\\downarrow\b", "↓", expr)
        expr = re.sub(r"\\geq?\b", "≥", expr)
        expr = re.sub(r"\\leq?\b", "≤", expr)
        expr = re.sub(r"\\pm\b", "±", expr)
        expr = re.sub(r"\\times\b", "×", expr)
        expr = re.sub(r"\\approx\b", "≈", expr)
        expr = re.sub(r"\\neq?\b", "≠", expr)
        expr = re.sub(r"\\(?:text|textbf|textit|mathbf|mathrm)\{([^{}]*)\}", r"\1", expr)
        expr = re.sub(r"\\frac\{([^{}]*)\}\{([^{}]*)\}", r"(\1) / (\2)", expr)
        expr = re.sub(r"_\{([0-9+\-=()]+)\}", lambda m: m.group(1).translate(subs_map), expr)
        expr = re.sub(r"_([0-9])", lambda m: m.group(1).translate(subs_map), expr)
        expr = re.sub(r"\^\{([0-9+\-=()]+)\}", lambda m: m.group(1).translate(sups_map), expr)
        expr = re.sub(r"\^([0-9])", lambda m: m.group(1).translate(sups_map), expr)
        return expr.strip()

    md = re.sub(r"\$\$(.+?)\$\$", lambda m: fix(m.group(1)), md, flags=re.S)
    md = re.sub(r"\$([^$\n]+)\$", lambda m: fix(m.group(1)), md)
    # Also clean bare \ge, \le, \pm, \times, \rightarrow outside $...$
    md = re.sub(r"\\geq?\b\s*", "≥ ", md)
    md = re.sub(r"\\leq?\b\s*", "≤ ", md)
    md = re.sub(r"\\pm\b\s*", "± ", md)
    md = re.sub(r"\\times\b", "×", md)
    md = re.sub(r"\\(?:long)?rightarrow\b", "→", md)
    return md


def dedent_code_blocks(md: str) -> str:
    """Removes redundant common leading indentation from code blocks so diagrams don't waste width."""
    import textwrap
    def repl(m):
        lang = m.group(1) or ""
        content = m.group(2)
        return f"```{lang}\n{textwrap.dedent(content).rstrip()}\n```"
    return re.sub(r"```([a-zA-Z0-9_\-]*)\n(.*?)\n```", repl, md, flags=re.DOTALL)


def clean_markdown_tables(md: str) -> str:
    """Removes accidental empty rows and redundant divider lines from Markdown tables."""
    # Match contiguous markdown table blocks without consuming trailing newlines
    # so blank lines separating tables from subsequent headings/paragraphs are preserved.
    table_block_re = re.compile(
        r"^[ \t]*\|[^\n]*\|[ \t]*(?:\r?\n[ \t]*\|[^\n]*\|[ \t]*)*",
        re.MULTILINE,
    )

    def clean_table(m):
        lines = m.group(0).splitlines()
        new_lines = []
        for line in lines:
            if re.match(r"^[ \t]*\|(?:[ \t]*\|)+[ \t]*$", line):
                continue
            is_divider = bool(re.match(r"^[ \t]*\|(?:[ \t]*:?[-—–]+:?[ \t]*\|)+[ \t]*$", line))
            if is_divider and len(new_lines) > 1:
                # Extra divider in table body: omit it
                continue
            new_lines.append(line)
        return "\n".join(new_lines)

    return table_block_re.sub(clean_table, md)


def clean_html_tables(md: str) -> str:
    """Removes blank lines inside HTML <table>...</table> blocks so CommonMark does not
    prematurely terminate the HTML block and escape subsequent <tr>/<td> tags as raw text.
    Also converts inline Markdown bold/italic inside HTML table cells."""
    lines = md.splitlines()
    out = []
    depth = 0
    for line in lines:
        opens = len(re.findall(r"<table\b", line, re.IGNORECASE))
        closes = len(re.findall(r"</table>", line, re.IGNORECASE))
        if depth > 0:
            if line.strip() == "":
                continue
            # Convert inline **bold** and *italic* inside HTML table lines
            line = re.sub(r"\*\*(?=\S)([^*\n]+?)(?<=\S)\*\*", r"<b>\1</b>", line)
            line = re.sub(r"(?<!\*)\*(?=\S)([^*\n]+?)(?<=\S)\*(?!\*)", r"<i>\1</i>", line)
        out.append(line)
        prev_depth = depth
        depth += opens - closes
        if depth < 0:
            depth = 0
        if prev_depth > 0 and depth == 0:
            out.append("")
    return "\n".join(out)


def preprocess_markdown(md: str) -> str:
    return clean_latex(dedent_code_blocks(replace_mermaid_blocks(clean_html_tables(clean_markdown_tables(md)))))
