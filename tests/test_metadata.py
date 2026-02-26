"""Unit tests for doc_metadata module."""
import csv
import json
import os
import sys
import tempfile
from pathlib import Path

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import doc_metadata

SAMPLES_DIR = Path(__file__).parent / "samples"


class TestExtractMetadata:
    """Test individual file metadata extraction."""

    def test_pdf_metadata(self):
        meta = doc_metadata.extract_metadata(SAMPLES_DIR / "sample.pdf")
        assert meta["format"] == "PDF"
        assert meta["error"] == ""
        assert int(meta["size"]) > 0
        assert int(meta["page_count"]) == 2
        assert meta["dimensions"] != ""
        assert meta["encoding"] == "binary"

    def test_docx_metadata(self):
        meta = doc_metadata.extract_metadata(SAMPLES_DIR / "sample.docx")
        assert meta["format"] == "DOCX"
        assert meta["error"] == ""
        assert int(meta["size"]) > 0
        assert meta["encoding"] == "UTF-8"

    def test_pptx_metadata(self):
        meta = doc_metadata.extract_metadata(SAMPLES_DIR / "sample.pptx")
        assert meta["format"] == "PPTX"
        assert meta["error"] == ""
        assert int(meta["page_count"]) == 1
        assert meta["dimensions"] != ""

    def test_jpg_metadata(self):
        meta = doc_metadata.extract_metadata(SAMPLES_DIR / "sample.jpg")
        assert meta["format"] == "JPG"
        assert meta["error"] == ""
        assert meta["dimensions"] == "100x80"
        assert meta["has_images"] == "True"
        assert meta["color_space"] == "RGB"

    def test_png_metadata(self):
        meta = doc_metadata.extract_metadata(SAMPLES_DIR / "sample.png")
        assert meta["format"] == "PNG"
        assert meta["error"] == ""
        assert meta["dimensions"] == "200x150"
        assert meta["has_images"] == "True"
        assert meta["color_space"] == "RGBA"

    def test_corrupted_file_graceful(self):
        meta = doc_metadata.extract_metadata(SAMPLES_DIR / "corrupted.pdf")
        assert meta["format"] == "PDF"
        assert meta["error"] != ""
        assert meta["filename"] == "corrupted.pdf"

    def test_unsupported_format(self):
        # Create a temp file with unsupported extension
        with tempfile.NamedTemporaryFile(suffix=".xyz", delete=False) as f:
            f.write(b"test")
            tmp = f.name
        try:
            meta = doc_metadata.extract_metadata(tmp)
            assert "Unsupported format" in meta["error"]
        finally:
            os.unlink(tmp)


class TestProcessBatch:
    """Test batch processing with CSV and JSON output."""

    def test_batch_processing(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            csv_path = os.path.join(tmpdir, "metadata.csv")
            json_path = os.path.join(tmpdir, "summary.json")

            summary = doc_metadata.process_batch(
                str(SAMPLES_DIR), csv_path, json_path
            )

            # Check summary
            assert summary["total_files"] == 6  # 5 valid + 1 corrupted
            assert summary["successful"] >= 5
            assert summary["failed"] >= 1
            assert summary["processing_time_seconds"] >= 0

            # Check CSV is valid
            assert os.path.exists(csv_path)
            with open(csv_path, "r") as f:
                reader = csv.DictReader(f)
                rows = list(reader)
            assert len(rows) == 6
            assert set(reader.fieldnames) == set(doc_metadata.CSV_FIELDS)

            # Check JSON is valid
            assert os.path.exists(json_path)
            with open(json_path, "r") as f:
                data = json.load(f)
            assert "total_files" in data
            assert "format_counts" in data
            assert "errors" in data

    def test_invalid_directory(self):
        with pytest.raises(ValueError):
            doc_metadata.process_batch("/nonexistent/dir", "out.csv", "out.json")

    def test_empty_directory(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            empty_dir = os.path.join(tmpdir, "empty")
            os.makedirs(empty_dir)
            csv_path = os.path.join(tmpdir, "metadata.csv")
            json_path = os.path.join(tmpdir, "summary.json")

            summary = doc_metadata.process_batch(empty_dir, csv_path, json_path)
            assert summary["total_files"] == 0
            assert summary["successful"] == 0
            assert summary["failed"] == 0
