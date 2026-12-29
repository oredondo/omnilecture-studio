import os
import sys
import pytest
import numpy as np
from unittest.mock import MagicMock, patch

# Add project root directory to path
sys.path.insert(0, os.path.abspath(os.path.dirname(__file__)))

from pipeline.handwritten_notes import HandwrittenOCRExtractor, HandwrittenNotesGenerator

class TestHandwrittenOCRExtractor:
    
    @patch('cv2.imread')
    @patch('pytesseract.image_to_string')
    def test_extract_all_success(self, mock_tesseract, mock_imread, tmp_path):
        # Create a real dummy image file
        test_img = tmp_path / "dummy_page1.jpg"
        test_img.write_text("fake image content")
        
        # Mock cv2 image array
        dummy_img = np.zeros((100, 100, 3), dtype=np.uint8)
        mock_imread.return_value = dummy_img
        
        # Mock Tesseract text
        mock_tesseract.return_value = "Apuntes manuscritos de prueba\n- Punto 1\n- Punto 2"
        
        extractor = HandwrittenOCRExtractor([str(test_img)])
        full_text, pages = extractor.extract_all()
        
        assert "Apuntes manuscritos de prueba" in full_text
        assert len(pages) == 1
        mock_tesseract.assert_called()

    @patch('pillow_heif.register_heif_opener')
    @patch('PIL.Image.open')
    @patch('pytesseract.image_to_string')
    def test_extract_heic_image_success(self, mock_tesseract, mock_pil_open, mock_heif_reg, tmp_path):
        test_heic = tmp_path / "photo.heic"
        test_heic.write_text("fake heic content")
        
        mock_pil_img = MagicMock()
        mock_pil_img.convert.return_value = np.zeros((100, 100, 3), dtype=np.uint8)
        mock_pil_open.return_value = mock_pil_img
        
        mock_tesseract.return_value = "Texto desde archivo HEIC"
        
        extractor = HandwrittenOCRExtractor([str(test_heic)])
        full_text, pages = extractor.extract_all()
        
        assert "Texto desde archivo HEIC" in full_text
        assert len(pages) == 1

class TestHandwrittenNotesGenerator:

    @patch('pipeline.handwritten_notes.HandwrittenOCRExtractor.extract_all')
    @patch('pipeline.handwritten_notes.LLMManager.process_node')
    @patch('builtins.open')
    @patch('shutil.copy')
    @patch('shutil.rmtree')
    def test_generator_run_success(self, mock_rmtree, mock_copy, mock_open, mock_llm_process, mock_extract_all, tmp_path):
        test_img = tmp_path / "dummy1.jpg"
        test_img.write_text("fake image content")
        
        mock_extract_all.return_value = ("Texto OCR manuscrito", ["Texto OCR manuscrito"])
        mock_llm_process.return_value = "# Apuntes Manuscritos\n\n- Punto 1\n- Punto 2"
        
        # Mock file writing
        mock_file = MagicMock()
        mock_open.return_value.__enter__.return_value = mock_file
        
        out_dir = tmp_path / "dummy_out"
        generator = HandwrittenNotesGenerator([str(test_img)], output_dir=str(out_dir), use_vision=False)
        md_path, raw_path = generator.run()
        
        assert md_path.endswith("_manuscrito.md")
        assert raw_path.endswith("_manuscrito_bruto.txt")
        mock_llm_process.assert_called_once()
        mock_copy.assert_called_once()

    @patch('pipeline.handwritten_notes.HandwrittenOCRExtractor.encode_image_for_vision')
    @patch('pipeline.handwritten_notes.LLMManager.process_vision_node')
    @patch('pipeline.handwritten_notes.LLMManager.process_node')
    def test_generator_vision_batching_and_consolidation(
        self, mock_process_node, mock_vision_node, mock_encode, tmp_path
    ):
        imgs = []
        for i in range(3):
            p = tmp_path / f"page_{i}.jpg"
            p.write_text("img")
            imgs.append(str(p))

        mock_encode.return_value = "ZmFrZV9iNjQ="
        mock_vision_node.side_effect = ["## Bloque 1\n- Dato A", "## Bloque 2\n- Dato B"]
        mock_process_node.return_value = "# Tema\n\n## 1. Bloque 1\n- Dato A\n\n## 2. Bloque 2\n- Dato B"

        out_dir = tmp_path / "out_vision"
        generator = HandwrittenNotesGenerator(imgs, output_dir=str(out_dir), use_vision=True, batch_size=2)
        md_path, raw_path = generator.run()

        assert os.path.exists(md_path)
        assert os.path.exists(raw_path)
        assert mock_vision_node.call_count == 2
        mock_process_node.assert_called_once()
        with open(md_path, "r", encoding="utf-8") as f:
            assert "## 1. Bloque 1" in f.read()

    @patch('pipeline.handwritten_notes.HandwrittenOCRExtractor.encode_image_for_vision')
    @patch('pipeline.handwritten_notes.LLMManager.process_vision_node')
    @patch('pipeline.handwritten_notes.HandwrittenOCRExtractor.extract_all')
    @patch('pipeline.handwritten_notes.LLMManager.process_node')
    def test_generator_vision_fallback_to_ocr(
        self, mock_process_node, mock_extract_all, mock_vision_node, mock_encode, tmp_path
    ):
        p = tmp_path / "page_0.jpg"
        p.write_text("img")

        mock_encode.return_value = "ZmFrZV9iNjQ="
        mock_vision_node.side_effect = RuntimeError("Vision not supported")
        mock_extract_all.return_value = ("Texto OCR fallback", ["=== PÁGINA 1 ===\nTexto OCR fallback"])
        mock_process_node.return_value = "# Apuntes\n\n## 1. Sección\n- Dato OCR"

        out_dir = tmp_path / "out_fallback"
        generator = HandwrittenNotesGenerator([str(p)], output_dir=str(out_dir), use_vision=True)
        md_path, raw_path = generator.run()

        assert os.path.exists(md_path)
        mock_extract_all.assert_called_once()
        mock_process_node.assert_called_once()

    @patch('pipeline.handwritten_notes.LLMManager')
    def test_natural_sort_order(self, mock_llm_cls, tmp_path):
        names = ["1.HEIC", "10.HEIC", "2.HEIC", "15.HEIC", "3.HEIC"]
        paths = []
        for n in names:
            p = tmp_path / n
            p.write_text("img")
            paths.append(str(p))

        generator = HandwrittenNotesGenerator(paths, output_dir=str(tmp_path / "out"), use_vision=True)
        ordered = [os.path.basename(p) for p in generator.image_paths]
        assert ordered == ["1.HEIC", "2.HEIC", "3.HEIC", "10.HEIC", "15.HEIC"]
