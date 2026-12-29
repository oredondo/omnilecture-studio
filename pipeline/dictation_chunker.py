import re
import logging

logger = logging.getLogger(__name__)


class DictationChunker:
    """Pre-node that intelligently splits long dictation text into coherent
    thematic and semantic chunks to avoid LLM context and output truncation."""

    MIN_SPLIT_THRESHOLD_WORDS = 1400
    TARGET_CHUNK_WORDS = 1100

    TRANSITION_CUES = [
        (
            r"(?i)\b(?:siguiente\s+tema|pasamos\s+a(?:l)?|vamos\s+ahora\s+con|"
            r"otro\s+tema|cambiando\s+de\s+tema|a\s+continuaci[oó]n|"
            r"por\s+otro\s+lado|respecto\s+a(?:l)?|en\s+cuanto\s+a)\b"
        ),
    ]

    @classmethod
    def split(cls, text: str, target_chunk_words: int = None, min_threshold_words: int = None) -> list[str]:
        """Splits long text into thematic chunks. If text is short, returns [text]."""
        if not text or not text.strip():
            return []

        target_words = target_chunk_words or cls.TARGET_CHUNK_WORDS
        threshold = min_threshold_words or cls.MIN_SPLIT_THRESHOLD_WORDS

        words = text.split()
        total_words = len(words)

        if total_words <= threshold:
            return [text.strip()]

        num_chunks = max(2, round(total_words / target_words))
        words_per_chunk = total_words / num_chunks

        logger.info(
            f"DictationChunker: Dividing {total_words} words into {num_chunks} chunks "
            f"(~{int(words_per_chunk)} words each)."
        )

        chunks = []
        current_char_pos = 0
        total_len = len(text)

        for i in range(1, num_chunks):
            # Target character position for cut point i
            target_word_idx = int(i * words_per_chunk)
            # Find char pos corresponding to target_word_idx
            approx_char_pos = cls._find_word_char_pos(text, target_word_idx)

            # Search window around approx_char_pos (±20% of words_per_chunk in chars)
            window_size = int(words_per_chunk * 5 * 0.35)  # ~5 chars per word * 35%
            window_start = max(current_char_pos + 100, approx_char_pos - window_size)
            window_end = min(total_len - 100, approx_char_pos + window_size)

            if window_start >= window_end:
                split_point = approx_char_pos
            else:
                split_point = cls._find_optimal_split_point(text, window_start, window_end, approx_char_pos)

            chunk = text[current_char_pos:split_point].strip()
            if chunk:
                chunks.append(chunk)
            current_char_pos = split_point

        # Remainder
        last_chunk = text[current_char_pos:].strip()
        if last_chunk:
            chunks.append(last_chunk)

        return chunks

    @staticmethod
    def _find_word_char_pos(text: str, word_idx: int) -> int:
        """Finds the approximate character index of the N-th word in text."""
        words_seen = 0
        for match in re.finditer(r'\S+', text):
            words_seen += 1
            if words_seen >= word_idx:
                return match.start()
        return len(text)

    @classmethod
    def _find_optimal_split_point(cls, text: str, start: int, end: int, ideal: int) -> int:
        """Selects the best cut point in [start, end] ordered by:
        1. Transition cues ('siguiente tema', 'pasamos a', etc.)
        2. Double newline (paragraph break)
        3. Single newline followed by heading or bullet
        4. Sentence ending (period + space + capital letter)
        5. Space
        """
        window = text[start:end]

        # 1. Search for paragraph breaks (\n\n), giving strong preference to those introducing transition cues
        best_para = None
        best_para_score = float("inf")
        for m in re.finditer(r'\n\s*\n', window):
            abs_pos = start + m.end()
            dist = abs(abs_pos - ideal)
            following = text[abs_pos:abs_pos + 80]
            has_cue = any(re.search(pat, following) for pat in cls.TRANSITION_CUES)
            score = dist - 800 if has_cue else dist
            if score < best_para_score:
                best_para_score = score
                best_para = abs_pos

        if best_para is not None:
            return best_para

        # 2. Search for transition cues (backtracking to preceding sentence start)
        best_cue = None
        best_cue_dist = float("inf")
        for pattern in cls.TRANSITION_CUES:
            for m in re.finditer(pattern, window):
                cue_start = start + m.start()
                pre_text = text[max(0, cue_start - 80):cue_start]
                sent_match = re.search(r'(?:\.\s+|\n\s*|^)([^\.\n]*)$', pre_text)
                if sent_match and sent_match.group(1):
                    sentence_start_pos = cue_start - len(sent_match.group(1))
                else:
                    sentence_start_pos = cue_start

                dist = abs(sentence_start_pos - ideal)
                if dist < best_cue_dist:
                    best_cue_dist = dist
                    best_cue = sentence_start_pos

        if best_cue is not None:
            return best_cue

        # 3. Search for newline + bullet or dash
        best_bullet = None
        best_bullet_dist = float("inf")
        for m in re.finditer(r'\n(?=[-•*#])', window):
            abs_pos = start + m.start() + 1
            dist = abs(abs_pos - ideal)
            if dist < best_bullet_dist:
                best_bullet_dist = dist
                best_bullet = abs_pos

        if best_bullet is not None:
            return best_bullet

        # 4. Search for sentence ends (. followed by space and uppercase)
        best_sentence = None
        best_sentence_dist = float("inf")
        for m in re.finditer(r'\.\s+(?=[A-ZÁÉÍÓÚÑ])', window):
            abs_pos = start + m.start() + 1  # Cut right after period
            dist = abs(abs_pos - ideal)
            if dist < best_sentence_dist:
                best_sentence_dist = dist
                best_sentence = abs_pos

        if best_sentence is not None:
            return best_sentence

        # 5. Search for any period followed by whitespace
        for m in re.finditer(r'\.\s+', window):
            abs_pos = start + m.start() + 1
            dist = abs(abs_pos - ideal)
            if dist < best_sentence_dist:
                best_sentence_dist = dist
                best_sentence = abs_pos

        if best_sentence is not None:
            return best_sentence

        # 6. Fallback to space nearest to ideal
        best_space = ideal
        best_space_dist = float("inf")
        for m in re.finditer(r'\s+', window):
            abs_pos = start + m.start()
            dist = abs(abs_pos - ideal)
            if dist < best_space_dist:
                best_space_dist = dist
                best_space = abs_pos

        return best_space


class DictationAssembler:
    """Post-node that combines chunk-level generated notes into a cohesive,
    fully-structured Markdown document with consolidated metadata and questionnaire."""

    QUESTIONNAIRE_PATTERNS = [
        (
            r"(?m)^#{2,3}\s+(?:Cuestionario\s+de\s+Autoevaluaci[oó]n|"
            r"Autoevaluaci[oó]n(?:\s*\(Active\s+Recall\))?|"
            r"Cuestionario\s+Active\s+Recall)\b"
        ),
    ]

    @classmethod
    def assemble(cls, chunk_notes: list[str]) -> str:
        """Assembles multiple Markdown chunks into a single document."""
        if not chunk_notes:
            return ""

        valid_chunks = [c.strip() for c in chunk_notes if c and c.strip()]
        if not valid_chunks:
            return ""

        if len(valid_chunks) == 1:
            return valid_chunks[0]

        yaml_header = ""
        combined_bodies = []
        all_questions = []

        for idx, note in enumerate(valid_chunks):
            note_content = note

            # Extract YAML from first chunk if present, strip it from subsequent chunks
            if note_content.startswith("---"):
                parts = note_content.split("---", 2)
                if len(parts) >= 3:
                    if idx == 0 and not yaml_header:
                        yaml_header = f"---{parts[1]}---\n\n"
                    note_content = parts[2].strip()

            # Separate questionnaire section if present
            for pattern in cls.QUESTIONNAIRE_PATTERNS:
                match = re.search(pattern, note_content)
                if match:
                    body = note_content[:match.start()].strip()
                    q_part = note_content[match.end():].strip()
                    note_content = body
                    if q_part:
                        all_questions.append(q_part)
                    break

            if note_content:
                combined_bodies.append(note_content)

        # Build final markdown
        assembled_parts = []
        if yaml_header:
            assembled_parts.append(yaml_header.strip())

        if combined_bodies:
            assembled_parts.append("\n\n".join(combined_bodies))

        if all_questions:
            assembled_parts.append(
                "## Cuestionario de Autoevaluación\n\n" + "\n\n".join(all_questions)
            )

        final_doc = "\n\n".join(assembled_parts)
        return cls.clean_generated_markdown(final_doc)

    @staticmethod
    def _split_outline_subpoints(subs_raw: str) -> list[str]:
        """Splits a parenthetical subpoint list into individual subpoint items."""
        raw_parts = [p.strip().rstrip(".") for p in re.split(r"[,;]\s+(?![^()]*\))", subs_raw) if p.strip()]
        merged = []
        in_colon_list = False
        for part in raw_parts:
            if ":" in part:
                merged.append(part)
                in_colon_list = True
            elif in_colon_list and part and part[0].islower():
                merged[-1] = f"{merged[-1]}, {part}"
            else:
                in_colon_list = False
                merged.append(part)
        return merged

    @classmethod
    def remove_outline_section(cls, md_text: str) -> str:
        """Removes any ## Esquema General de Contenidos section if present."""
        if not md_text:
            return ""
        pattern = re.compile(
            r"(^|\n)##\s+Esquema\s+General\s+de\s+Contenidos\s*\n+.*?(?=\n+(?:---|\#\#\s+)|\Z)",
            re.DOTALL
        )
        cleaned = pattern.sub(r"\1", md_text)
        # Clean up any leftover duplicate divider right after title
        cleaned = re.sub(r'(^#\s+[^\n]+\n+)(?:---\s*\n+)+', r'\1', cleaned)
        return cleaned

    @classmethod
    def format_classic_outline(cls, md_text: str) -> str:
        """Deprecated outline formatter: strips ## Esquema General de Contenidos."""
        return cls.remove_outline_section(md_text)

    @classmethod
    def normalize_html_tables(cls, md_text: str) -> str:
        """Ensures HTML table cells align top-left and bullets inside cells have no leading indentation."""
        if not md_text or "<table" not in md_text:
            return md_text

        def _update_cell_tag(match):
            tag = match.group(1)
            attrs = match.group(2)
            if "style=" in attrs:
                def _fix_style(sm):
                    q = sm.group(1)
                    val = sm.group(2).strip()
                    if val and not val.endswith(";"):
                        val += ";"
                    if "vertical-align" not in val:
                        val += " vertical-align:top;"
                    else:
                        val = re.sub(r"vertical-align\s*:\s*[^;]+", "vertical-align:top", val)
                    if "text-align" not in val:
                        val += " text-align:left;"
                    else:
                        val = re.sub(r"text-align\s*:\s*[^;]+", "text-align:left", val)
                    return f"style={q}{val.strip()}{q}"
                attrs = re.sub(r"style=([\"'])(.*?)\1", _fix_style, attrs)
            else:
                attrs = f' style="vertical-align:top; text-align:left;"{attrs}'
            return f"<{tag}{attrs}>"

        result = re.sub(r"<(td|th)(\b[^>]*)>", _update_cell_tag, md_text)
        result = re.sub(r"\n[ \t]+•", "\n•", result)
        result = re.sub(r"(<(?:td|th)[^>]*>)\s+•", r"\1•", result)
        result = re.sub(r"<br\s*/?>[ \t]+•", "<br>•", result)
        return result

    @classmethod
    def clean_generated_markdown(cls, md_text: str) -> str:
        """Removes any leftover parenthetical letter-by-letter spellings (e.g. '(C-A-P-L-A-N)'),
        removes the initial outline section, normalizes HTML tables, and normalizes spacing."""
        if not md_text:
            return ""
        cleaned = md_text
        # Remove parenthetical literal spellings of 3+ single uppercase letters separated by hyphens
        cleaned = re.sub(
            r'[ \t]*\([A-ZÁÉÍÓÚÑÜ](?:-[A-ZÁÉÍÓÚÑÜ]){2,}\)',
            '',
            cleaned
        )
        # Attach orphan star lines right below a heading onto the heading itself
        cleaned = re.sub(
            r'(?m)^(#{1,6}\s+[^\n]+?)\n+(?:[-*]\s+)?\*{0,2}(★{1,2})\*{0,2}[ \t]*$',
            lambda m: m.group(1) if '★' in m.group(1) else f"{m.group(1)} ({m.group(2)})",
            cleaned
        )
        # Remove any remaining empty star-only bullet lines
        cleaned = re.sub(
            r'(?m)^[ \t]*[-*][ \t]*\*{0,2}★{1,2}\*{0,2}[ \t]*$\n?',
            '',
            cleaned
        )
        cleaned = cls.remove_outline_section(cleaned)
        cleaned = cls.normalize_html_tables(cleaned)
        # Ensure clean spacing around headers
        cleaned = re.sub(r'\n{3,}', '\n\n', cleaned)
        return cleaned.strip()
