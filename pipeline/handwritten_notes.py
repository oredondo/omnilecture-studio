import os
import re
import sys
import io
import base64
import time
import cv2
import pytesseract
import logging
import argparse
import shutil
from typing import List, Tuple, Callable, Optional
from datetime import datetime

# Add project root directory to sys.path to import config and pipeline_config
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
import config
import pipeline_config
from pipeline.llm_manager import LLMManager
from pipeline.prompts import (
    HANDWRITTEN_TRANSCRIPTION_PROMPT,
    HANDWRITTEN_VISION_EXTRACT_PROMPT,
    HANDWRITTEN_CONSOLIDATE_PROMPT,
)

_log_handlers: List[logging.Handler] = [logging.StreamHandler(sys.stdout)]
try:
    _log_handlers.append(logging.FileHandler(os.path.join(config.OUTPUT_DIR, "handwritten_notes.log")))
except OSError:
    pass

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s [%(levelname)s] %(name)s: %(message)s',
    handlers=_log_handlers
)
logger = logging.getLogger("HandwrittenNotesGenerator")


def _natural_sort_key(path: str):
    """Sort key that orders numeric filename segments numerically (e.g. 2.HEIC before 10.HEIC)."""
    parts = re.split(r"(\d+)", os.path.basename(path).lower())
    return [(0, int(p)) if p.isdigit() else (1, p) for p in parts]


class HandwrittenOCRExtractor:
    """Extracts text or base64-encoded vision payloads from handwritten note images."""

    def __init__(self, image_paths: List[str]):
        self.image_paths = sorted(
            [os.path.abspath(p) for p in image_paths if os.path.exists(p)],
            key=_natural_sort_key,
        )
        if not self.image_paths:
            raise FileNotFoundError("No valid image files provided for handwritten OCR extraction.")

    def _load_pil_image(self, img_path: str):
        """Loads an image (including HEIC/HEIF) as RGB PIL Image and applies EXIF orientation."""
        import numpy as np
        from PIL import Image, ImageOps

        ext = os.path.splitext(img_path)[1].lower()
        pil_img = None

        if ext in (".heic", ".heif"):
            try:
                import pillow_heif
                pillow_heif.register_heif_opener()
                pil_img = Image.open(img_path).convert("RGB")
            except Exception as e:
                logger.warning(f"Could not load HEIC via pillow_heif ({img_path}): {e}")

        if pil_img is None:
            try:
                pil_img = Image.open(img_path).convert("RGB")
            except Exception:
                cv_img = cv2.imread(img_path)
                if cv_img is not None:
                    pil_img = Image.fromarray(cv2.cvtColor(cv_img, cv2.COLOR_BGR2RGB))

        if pil_img is None:
            logger.warning(f"Could not load image: {img_path}")
            return None

        if not hasattr(pil_img, "thumbnail"):
            pil_img = Image.fromarray(np.uint8(pil_img))

        try:
            pil_img = ImageOps.exif_transpose(pil_img)
        except Exception:
            pass

        return pil_img

    def encode_image_for_vision(self, img_path: str, max_dim: int = 1800) -> Optional[str]:
        """Resizes image preserving handwritten legibility and returns JPEG base64 string."""
        from PIL import Image

        pil_img = self._load_pil_image(img_path)
        if pil_img is None:
            return None

        pil_img.thumbnail((max_dim, max_dim), Image.Resampling.LANCZOS)
        buf = io.BytesIO()
        pil_img.save(buf, format="JPEG", quality=85)
        return base64.b64encode(buf.getvalue()).decode("utf-8")

    def _preprocess_image(self, img_path: str):
        """Applies high-res resizing (max 2400px), grayscale conversion, and CLAHE for Tesseract OCR."""
        import numpy as np
        from PIL import Image

        pil_img = self._load_pil_image(img_path)
        if pil_img is None:
            return None

        pil_img.thumbnail((2400, 2400), Image.Resampling.LANCZOS)
        img = cv2.cvtColor(np.array(pil_img), cv2.COLOR_RGB2BGR)
        gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)

        clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
        return clahe.apply(gray)

    def extract_all(self, status_callback: Optional[Callable[[str, float], None]] = None) -> Tuple[str, List[str]]:
        """Processes all provided images with Tesseract OCR and returns concatenated text and per-page list."""
        page_texts = []
        total = len(self.image_paths)

        for idx, img_path in enumerate(self.image_paths, start=1):
            file_name = os.path.basename(img_path)
            if status_callback:
                progress = 0.1 + (idx / total) * 0.4
                status_callback(f"Procesando imagen {idx}/{total}: {file_name}...", progress)

            logger.info(f"Extracting OCR text from image {idx}/{total}: {file_name}")

            enhanced = self._preprocess_image(img_path)
            if enhanced is None:
                continue

            raw_text = pytesseract.image_to_string(enhanced, lang="spa").strip()
            page_header = f"=== PÁGINA {idx} ({file_name}) ===\n"
            page_content = f"{page_header}{raw_text if raw_text else '[Sin texto detectado]'}\n\n"
            page_texts.append(page_content)

        full_ocr_text = "".join(page_texts)
        return full_ocr_text, page_texts


class HandwrittenNotesGenerator:
    """Orchestrates conversion of handwritten/annotated note photographs into structured Markdown."""

    def __init__(
        self,
        image_paths: List[str],
        output_dir: Optional[str] = None,
        use_vision: Optional[bool] = None,
        batch_size: int = 5
    ):
        self.image_paths = sorted(
            [os.path.abspath(p) for p in image_paths if os.path.exists(p)],
            key=_natural_sort_key,
        )
        if not self.image_paths:
            raise FileNotFoundError("No valid image files provided.")

        self.output_dir = output_dir if output_dir else os.path.join(config.OUTPUT_DIR, "apuntes_manuscritos")
        os.makedirs(self.output_dir, exist_ok=True)

        if use_vision is None:
            self.use_vision = getattr(pipeline_config, "USE_VISION_FOR_HANDWRITTEN", True)
        else:
            self.use_vision = use_vision

        self.batch_size = max(1, batch_size)
        self.run_id = f"handwritten_{int(time.time())}"
        self.temp_workspace = os.path.join(config.TEMP_DIR, "handwritten_notes", self.run_id)
        os.makedirs(self.temp_workspace, exist_ok=True)

        self.llm_manager = LLMManager()

    def _chunk_list(self, items: List, size: int) -> List[List]:
        return [items[i:i + size] for i in range(0, len(items), size)]

    def _extract_via_vision(
        self,
        extractor: HandwrittenOCRExtractor,
        status_callback: Optional[Callable[[str, float], None]] = None
    ) -> Tuple[str, List[str]]:
        """Transcribes images in small batches using multimodal LLM vision."""
        batches = self._chunk_list(self.image_paths, self.batch_size)
        batch_markdowns = []
        raw_sections = []
        total_batches = len(batches)

        for b_idx, batch_paths in enumerate(batches, start=1):
            if status_callback:
                progress = 0.10 + (b_idx / total_batches) * 0.65
                status_callback(f"Transcribiendo visualmente lote {b_idx}/{total_batches}...", progress)

            b64_images = []
            names = []
            for p in batch_paths:
                encoded = extractor.encode_image_for_vision(p)
                if encoded:
                    b64_images.append(encoded)
                    names.append(os.path.basename(p))

            if not b64_images:
                continue

            user_msg = (
                f"Lote {b_idx}/{total_batches} — Imágenes en orden: {', '.join(names)}.\n"
                "Transcribe íntegramente texto impreso, anotaciones manuscritas y post-its fusionando zooms."
            )
            batch_md = self.llm_manager.process_vision_node(
                system_prompt=HANDWRITTEN_VISION_EXTRACT_PROMPT,
                user_text=user_msg,
                image_b64_list=b64_images,
            )
            batch_markdowns.append(batch_md)
            raw_sections.append(f"=== LOTE {b_idx} ({', '.join(names)}) ===\n{batch_md}\n\n")

        return "".join(raw_sections), batch_markdowns

    def _consolidate_batches(
        self,
        batch_markdowns: List[str],
        status_callback: Optional[Callable[[str, float], None]] = None
    ) -> str:
        """Consolidates multiple transcribed batches into one ordered Markdown document."""
        if len(batch_markdowns) == 1:
            return batch_markdowns[0]

        if status_callback:
            status_callback("Consolidando y ordenando bloques sin duplicados...", 0.80)

        combined = "\n\n---\n\n".join(batch_markdowns)
        # Keep consolidation within safe context/output limits (~35k chars per pass)
        if len(combined) <= 35000:
            return self.llm_manager.process_node(
                system_prompt=HANDWRITTEN_CONSOLIDATE_PROMPT,
                user_content=combined,
            )

        # Two-level hierarchical consolidation for very large decks
        mid_groups = self._chunk_list(batch_markdowns, 4)
        merged_groups = []
        for idx, grp in enumerate(mid_groups, start=1):
            logger.info(f"Consolidating intermediate group {idx}/{len(mid_groups)}...")
            merged_groups.append(
                self.llm_manager.process_node(
                    system_prompt=HANDWRITTEN_CONSOLIDATE_PROMPT,
                    user_content="\n\n---\n\n".join(grp),
                )
            )
        return "\n\n---\n\n".join(merged_groups)

    def run(self, status_callback: Optional[Callable[[str, float], None]] = None) -> Tuple[str, str]:
        """Runs vision or OCR extraction in batches, consolidates into Markdown, and saves outputs."""
        start_time = time.time()
        logger.info(f"Starting Handwritten Notes Pipeline for {len(self.image_paths)} images...")

        if status_callback:
            status_callback("Iniciando análisis de fotografías manuscritas...", 0.05)

        extractor = HandwrittenOCRExtractor(self.image_paths)
        raw_ocr_text = ""
        markdown_content = ""

        if self.use_vision:
            try:
                raw_ocr_text, batch_markdowns = self._extract_via_vision(extractor, status_callback)
                if batch_markdowns:
                    markdown_content = self._consolidate_batches(batch_markdowns, status_callback)
            except Exception as e:
                logger.warning(f"Vision extraction unavailable or failed ({e}); falling back to Tesseract OCR.")
                markdown_content = ""

        if not markdown_content:
            raw_ocr_text, page_texts = extractor.extract_all(status_callback=status_callback)
            if not raw_ocr_text.strip():
                raise ValueError("No se pudo extraer texto de las imágenes proporcionadas.")

            if status_callback:
                status_callback("Generando Markdown estructurado mediante IA...", 0.60)

            if len(page_texts) <= self.batch_size:
                markdown_content = self.llm_manager.process_node(
                    system_prompt=HANDWRITTEN_TRANSCRIPTION_PROMPT,
                    user_content=raw_ocr_text
                )
            else:
                page_batches = self._chunk_list(page_texts, self.batch_size)
                batch_markdowns = []
                for idx, p_batch in enumerate(page_batches, start=1):
                    if status_callback:
                        status_callback(f"Estructurando bloque OCR {idx}/{len(page_batches)}...", 0.60 + (idx / len(page_batches)) * 0.20)
                    batch_markdowns.append(
                        self.llm_manager.process_node(
                            system_prompt=HANDWRITTEN_TRANSCRIPTION_PROMPT,
                            user_content="".join(p_batch),
                        )
                    )
                markdown_content = self._consolidate_batches(batch_markdowns, status_callback)

        raw_ocr_path = os.path.join(self.temp_workspace, "ocr_manuscrito_bruto.txt")
        with open(raw_ocr_path, "w", encoding="utf-8") as f:
            f.write(raw_ocr_text)

        if status_callback:
            status_callback("Guardando archivos y finalizando...", 0.90)

        now = datetime.now()
        timestamp_str = now.strftime("%Y%m%d_%H%M")

        notes_dir = self.output_dir
        os.makedirs(notes_dir, exist_ok=True)

        output_md_path = os.path.join(notes_dir, f"{timestamp_str}_manuscrito.md")
        with open(output_md_path, "w", encoding="utf-8") as f:
            f.write(markdown_content)

        bruto_dir = os.path.join(notes_dir, "bruto")
        os.makedirs(bruto_dir, exist_ok=True)
        output_raw_path = os.path.join(bruto_dir, f"{timestamp_str}_manuscrito_bruto.txt")
        shutil.copy(raw_ocr_path, output_raw_path)

        try:
            shutil.rmtree(self.temp_workspace)
        except Exception as e:
            logger.warning(f"Could not clean up temp workspace: {e}")

        elapsed = time.time() - start_time
        logger.info(f"Handwritten Notes Pipeline completed in {elapsed:.2f}s. Output: {output_md_path}")

        if status_callback:
            status_callback("¡Apuntes manuscritos generados con éxito!", 1.0)

        return output_md_path, output_raw_path


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Generate Markdown file from Handwritten Note Photographs.")
    parser.add_argument("--images", nargs="+", help="Paths to handwritten note image files (.jpg, .png, etc.)")
    parser.add_argument("--dir", help="Directory containing handwritten note image files.")
    parser.add_argument("--output-dir", help="Output directory for generated .md file.")
    parser.add_argument("--no-vision", action="store_true", help="Disable multimodal vision and force Tesseract OCR.")
    parser.add_argument("--batch-size", type=int, default=5, help="Images/pages per LLM batch (default: 5).")

    args = parser.parse_args()

    input_images = []
    if args.images:
        input_images.extend(args.images)
    if args.dir and os.path.isdir(args.dir):
        valid_exts = (".jpg", ".jpeg", ".png", ".bmp", ".webp", ".tiff", ".heic", ".heif")
        for root, _, files in os.walk(args.dir):
            for f in files:
                if f.lower().endswith(valid_exts):
                    input_images.append(os.path.join(root, f))

    if not input_images:
        print("[ERROR] Please provide --images or --dir with valid image files.")
        sys.exit(1)

    try:
        generator = HandwrittenNotesGenerator(
            input_images,
            output_dir=args.output_dir,
            use_vision=not args.no_vision,
            batch_size=args.batch_size
        )
        md_path, raw_path = generator.run()
        print(f"\n[SUCCESS] Handwritten Notes Markdown generated at: {md_path}")
        print(f"[SUCCESS] Raw OCR backup saved at: {raw_path}\n")
    except Exception as e:
        logger.exception("Handwritten Notes generation failed:")
        sys.exit(1)
