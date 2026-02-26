"""
Multi-Format Document Metadata Extraction Utility.

Processes batches of mixed-format documents (PDF, DOCX, PPTX, JPG, PNG)
and extracts standardized metadata to CSV + summary JSON.
"""

import csv
import json
import os
import sys
import time
from datetime import datetime
from pathlib import Path

# PDF
try:
    from PyPDF2 import PdfReader
except ImportError:
    PdfReader = None

# DOCX
try:
    from docx import Document as DocxDocument
except ImportError:
    DocxDocument = None

# PPTX
try:
    from pptx import Presentation
except ImportError:
    Presentation = None

# Images
try:
    from PIL import Image
    from PIL.ExifTags import TAGS
except ImportError:
    Image = None

SUPPORTED_FORMATS = {
    ".pdf": "PDF",
    ".docx": "DOCX",
    ".pptx": "PPTX",
    ".jpg": "JPG",
    ".jpeg": "JPG",
    ".png": "PNG",
}

CSV_FIELDS = [
    "filename",
    "size",
    "format",
    "page_count",
    "creation_date",
    "modification_date",
    "dimensions",
    "encoding",
    "has_images",
    "color_space",
    "error",
]


def _safe_str(val):
    """Convert a value to string safely, return empty string for None."""
    if val is None:
        return ""
    if isinstance(val, datetime):
        return val.isoformat()
    return str(val)


def _get_file_basics(filepath):
    """Get basic file info: size and modification date from OS."""
    stat = os.stat(filepath)
    mod_time = datetime.fromtimestamp(stat.st_mtime).isoformat()
    return stat.st_size, mod_time


def extract_pdf_metadata(filepath):
    """Extract metadata from a PDF file."""
    if PdfReader is None:
        raise ImportError("PyPDF2 is not installed")
    reader = PdfReader(filepath)
    info = reader.metadata or {}
    page_count = len(reader.pages)

    creation_date = ""
    if info.get("/CreationDate"):
        creation_date = str(info["/CreationDate"])
    modification_date = ""
    if info.get("/ModDate"):
        modification_date = str(info["/ModDate"])

    # Check for images
    has_images = False
    for page in reader.pages:
        if "/XObject" in (page.get("/Resources") or {}):
            xobject = page["/Resources"]["/XObject"].get_object()
            for obj_name in xobject:
                obj = xobject[obj_name].get_object()
                if obj.get("/Subtype") == "/Image":
                    has_images = True
                    break
        if has_images:
            break

    # Dimensions from first page
    dimensions = ""
    if page_count > 0:
        box = reader.pages[0].mediabox
        w = float(box.width)
        h = float(box.height)
        dimensions = f"{w:.1f}x{h:.1f}"

    return {
        "page_count": page_count,
        "creation_date": creation_date,
        "modification_date": modification_date,
        "dimensions": dimensions,
        "encoding": "binary",
        "has_images": str(has_images),
        "color_space": "",
    }


def extract_docx_metadata(filepath):
    """Extract metadata from a DOCX file."""
    if DocxDocument is None:
        raise ImportError("python-docx is not installed")
    doc = DocxDocument(filepath)
    props = doc.core_properties

    creation_date = _safe_str(props.created)
    modification_date = _safe_str(props.modified)

    # Count pages (approximation — DOCX doesn't store page count reliably)
    # We count paragraphs as a proxy; actual page_count from properties if available
    page_count = ""

    # Check for images
    has_images = False
    for rel in doc.part.rels.values():
        if "image" in rel.reltype:
            has_images = True
            break

    return {
        "page_count": page_count,
        "creation_date": creation_date,
        "modification_date": modification_date,
        "dimensions": "",
        "encoding": "UTF-8",
        "has_images": str(has_images),
        "color_space": "",
    }


def extract_pptx_metadata(filepath):
    """Extract metadata from a PPTX file."""
    if Presentation is None:
        raise ImportError("python-pptx is not installed")
    prs = Presentation(filepath)
    props = prs.core_properties

    creation_date = _safe_str(props.created)
    modification_date = _safe_str(props.modified)
    page_count = len(prs.slides)

    # Slide dimensions
    w = prs.slide_width
    h = prs.slide_height
    dimensions = ""
    if w and h:
        dimensions = f"{w}x{h}"

    # Check for images
    has_images = False
    for slide in prs.slides:
        for shape in slide.shapes:
            if shape.shape_type and shape.shape_type == 13:  # Picture
                has_images = True
                break
        if has_images:
            break

    return {
        "page_count": page_count,
        "creation_date": creation_date,
        "modification_date": modification_date,
        "dimensions": dimensions,
        "encoding": "UTF-8",
        "has_images": str(has_images),
        "color_space": "",
    }


def extract_image_metadata(filepath):
    """Extract metadata from an image file (JPG/PNG)."""
    if Image is None:
        raise ImportError("Pillow is not installed")
    img = Image.open(filepath)
    w, h = img.size
    color_space = img.mode

    # Try to get creation date from EXIF
    creation_date = ""
    try:
        exif_data = img._getexif()
        if exif_data:
            for tag_id, value in exif_data.items():
                tag = TAGS.get(tag_id, tag_id)
                if tag == "DateTimeOriginal":
                    creation_date = str(value)
                    break
    except (AttributeError, Exception):
        pass

    encoding = img.format or filepath.suffix.upper().lstrip(".")

    return {
        "page_count": 1,
        "creation_date": creation_date,
        "modification_date": "",
        "dimensions": f"{w}x{h}",
        "encoding": encoding,
        "has_images": "True",
        "color_space": color_space,
    }


EXTRACTORS = {
    "PDF": extract_pdf_metadata,
    "DOCX": extract_docx_metadata,
    "PPTX": extract_pptx_metadata,
    "JPG": extract_image_metadata,
    "PNG": extract_image_metadata,
}


def extract_metadata(filepath):
    """Extract metadata from a single file. Returns a dict with CSV_FIELDS keys."""
    filepath = Path(filepath)
    ext = filepath.suffix.lower()
    fmt = SUPPORTED_FORMATS.get(ext)

    if fmt is None:
        return {
            "filename": filepath.name,
            "size": "",
            "format": ext,
            "page_count": "",
            "creation_date": "",
            "modification_date": "",
            "dimensions": "",
            "encoding": "",
            "has_images": "",
            "color_space": "",
            "error": f"Unsupported format: {ext}",
        }

    try:
        size, os_mod_date = _get_file_basics(filepath)
        extractor = EXTRACTORS[fmt]
        meta = extractor(filepath)

        # Use OS modification date as fallback
        if not meta.get("modification_date"):
            meta["modification_date"] = os_mod_date

        return {
            "filename": filepath.name,
            "size": size,
            "format": fmt,
            "page_count": meta.get("page_count", ""),
            "creation_date": meta.get("creation_date", ""),
            "modification_date": meta.get("modification_date", ""),
            "dimensions": meta.get("dimensions", ""),
            "encoding": meta.get("encoding", ""),
            "has_images": meta.get("has_images", ""),
            "color_space": meta.get("color_space", ""),
            "error": "",
        }
    except Exception as e:
        # Gracefully skip corrupted files
        size = ""
        try:
            size = os.path.getsize(filepath)
        except OSError:
            pass
        return {
            "filename": filepath.name,
            "size": size,
            "format": fmt,
            "page_count": "",
            "creation_date": "",
            "modification_date": "",
            "dimensions": "",
            "encoding": "",
            "has_images": "",
            "color_space": "",
            "error": str(e),
        }


def process_batch(input_dir, output_csv, output_json):
    """
    Process all supported documents in input_dir.
    Write per-file metadata to output_csv and aggregated summary to output_json.
    """
    input_path = Path(input_dir)
    if not input_path.is_dir():
        raise ValueError(f"Input directory does not exist: {input_dir}")

    files = [
        f for f in input_path.iterdir()
        if f.is_file() and f.suffix.lower() in SUPPORTED_FORMATS
    ]

    start_time = time.time()
    results = []
    errors = []

    for f in sorted(files):
        meta = extract_metadata(f)
        results.append(meta)
        if meta["error"]:
            errors.append({"filename": meta["filename"], "error": meta["error"]})

    elapsed = time.time() - start_time

    # Write CSV
    with open(output_csv, "w", newline="", encoding="utf-8") as csvfile:
        writer = csv.DictWriter(csvfile, fieldnames=CSV_FIELDS)
        writer.writeheader()
        writer.writerows(results)

    # Build summary
    format_counts = {}
    total_size = 0
    successful = 0
    for r in results:
        fmt = r["format"]
        format_counts[fmt] = format_counts.get(fmt, 0) + 1
        if not r["error"]:
            successful += 1
            try:
                total_size += int(r["size"])
            except (ValueError, TypeError):
                pass

    summary = {
        "total_files": len(results),
        "successful": successful,
        "failed": len(errors),
        "processing_time_seconds": round(elapsed, 2),
        "total_size_bytes": total_size,
        "format_counts": format_counts,
        "errors": errors,
    }

    with open(output_json, "w", encoding="utf-8") as jf:
        json.dump(summary, jf, indent=2)

    return summary


def main():
    """CLI entry point."""
    import argparse

    parser = argparse.ArgumentParser(
        description="Extract metadata from mixed-format documents."
    )
    parser.add_argument("input_dir", help="Directory containing documents to process")
    parser.add_argument(
        "-o", "--output-csv", default="metadata.csv", help="Output CSV path"
    )
    parser.add_argument(
        "-j", "--output-json", default="summary.json", help="Output JSON path"
    )
    args = parser.parse_args()

    summary = process_batch(args.input_dir, args.output_csv, args.output_json)
    print(f"Processed {summary['total_files']} files in {summary['processing_time_seconds']}s")
    print(f"  Successful: {summary['successful']}")
    print(f"  Failed: {summary['failed']}")
    print(f"  CSV: {args.output_csv}")
    print(f"  JSON: {args.output_json}")


if __name__ == "__main__":
    main()
