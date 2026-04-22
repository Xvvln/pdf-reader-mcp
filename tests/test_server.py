from __future__ import annotations

import base64
from pathlib import Path

import fitz
import pytest

from pdf_reader_mcp.server import (
    compare_pdf_pages,
    extract_pdf_images,
    extract_pdf_links,
    extract_pdf_tables,
    get_pdf_annotations,
    get_pdf_info,
    get_pdf_outline,
    get_pdf_page_info,
    get_pdf_text_stats,
    read_pdf_as_images,
    read_pdf_as_text,
    search_pdf_text,
)


@pytest.fixture()
def sample_pdf(tmp_path: Path) -> Path:
    pdf_path = tmp_path / "sample.pdf"
    doc = fitz.open()

    page1 = doc.new_page()
    page1.insert_text((72, 72), "Hello PDF Reader\nThis is page one\nKeyword Alpha")
    page1.insert_link({"kind": fitz.LINK_URI, "from": fitz.Rect(72, 120, 180, 140), "uri": "https://example.com"})

    image_doc = fitz.open()
    image_page = image_doc.new_page(width=40, height=40)
    image_page.draw_rect(fitz.Rect(0, 0, 40, 40), color=(1, 0, 0), fill=(1, 0, 0))
    image_bytes = image_doc.convert_to_pdf()
    image_doc.close()
    image_pdf = fitz.open("pdf", image_bytes)
    page1.show_pdf_page(fitz.Rect(72, 160, 172, 260), image_pdf, 0)
    image_pdf.close()

    page2 = doc.new_page()
    page2.insert_text((72, 72), "Hello PDF Reader\nThis is page two\nKeyword Beta")

    toc = [
        [1, "Intro", 1],
        [1, "Second Page", 2],
    ]
    doc.set_toc(toc)
    doc.save(pdf_path)
    doc.close()
    return pdf_path


@pytest.fixture()
def annotated_pdf(tmp_path: Path) -> Path:
    pdf_path = tmp_path / "annotated.pdf"
    doc = fitz.open()
    page = doc.new_page()
    page.insert_text((72, 72), "Highlighted content for annotation test")
    annot = page.add_highlight_annot(fitz.Rect(72, 60, 220, 90))
    annot.set_info(content="important", title="tester")
    annot.update()
    doc.save(pdf_path)
    doc.close()
    return pdf_path


def test_get_pdf_info(sample_pdf: Path) -> None:
    result = get_pdf_info(str(sample_pdf))
    assert result["file_name"] == "sample.pdf"
    assert result["page_count"] == 2
    assert result["is_encrypted"] is False


def test_read_pdf_as_text(sample_pdf: Path) -> None:
    result = read_pdf_as_text(str(sample_pdf), pages="1")
    assert result["total_pages"] == 2
    assert result["extracted_pages"] == [1]
    assert "Keyword Alpha" in result["full_text"]


def test_read_pdf_as_text_invalid_pages_fallbacks_to_all(sample_pdf: Path) -> None:
    result = read_pdf_as_text(str(sample_pdf), pages="abc")
    assert result["extracted_pages"] == [1, 2]


def test_read_pdf_as_images(sample_pdf: Path) -> None:
    result = read_pdf_as_images(str(sample_pdf), pages="1", dpi=72, image_format="jpeg", quality=70)
    assert len(result) == 1
    assert result[0]["page_number"] == 1
    assert result[0]["format"] == "jpeg"
    assert base64.b64decode(result[0]["image_base64"])


def test_get_pdf_outline(sample_pdf: Path) -> None:
    result = get_pdf_outline(str(sample_pdf))
    assert result["has_outline"] is True
    assert result["outline_count"] == 2


def test_search_pdf_text(sample_pdf: Path) -> None:
    result = search_pdf_text(str(sample_pdf), "Keyword")
    assert result["total_matches"] >= 1
    assert result["pages_with_matches"] == [1, 2]


def test_extract_pdf_tables_returns_empty_when_no_table(sample_pdf: Path) -> None:
    result = extract_pdf_tables(str(sample_pdf))
    assert result["total_tables"] == 0
    assert result["tables"] == []


def test_extract_pdf_images(sample_pdf: Path) -> None:
    result = extract_pdf_images(str(sample_pdf), min_width=1, min_height=1)
    assert result["total_images"] >= 1
    assert base64.b64decode(result["images"][0]["image_base64"])


def test_get_pdf_page_info(sample_pdf: Path) -> None:
    result = get_pdf_page_info(str(sample_pdf), page=1)
    assert result["page_number"] == 1
    assert result["has_text"] is True
    assert result["link_count"] == 1


def test_extract_pdf_links(sample_pdf: Path) -> None:
    result = extract_pdf_links(str(sample_pdf))
    assert result["total_links"] == 1
    assert result["external_links"][0]["url"] == "https://example.com"


def test_get_pdf_annotations_empty(sample_pdf: Path) -> None:
    result = get_pdf_annotations(str(sample_pdf))
    assert result == {"total_annotations": 0, "annotations": []}


def test_get_pdf_annotations_with_highlight(annotated_pdf: Path) -> None:
    result = get_pdf_annotations(str(annotated_pdf))
    assert result["total_annotations"] == 1
    assert result["annotations"][0]["author"] == "tester"
    assert result["annotations"][0]["content"] == "important"


def test_get_pdf_text_stats(sample_pdf: Path) -> None:
    result = get_pdf_text_stats(str(sample_pdf))
    assert result["total_pages"] == 2
    assert result["total_characters"] > 0
    assert result["is_likely_scanned"] is False


def test_compare_pdf_pages(sample_pdf: Path) -> None:
    result = compare_pdf_pages(str(sample_pdf), page1=1, page2=2)
    assert result["page1"] == 1
    assert result["page2"] == 2
    assert 0 <= result["similarity"] <= 1


def test_read_pdf_as_images_rejects_too_many_pages(tmp_path: Path) -> None:
    pdf_path = tmp_path / "many-pages.pdf"
    doc = fitz.open()
    for index in range(21):
        page = doc.new_page()
        page.insert_text((72, 72), f"Page {index + 1}")
    doc.save(pdf_path)
    doc.close()

    with pytest.raises(ValueError, match="一次最多读取20页图片"):
        read_pdf_as_images(str(pdf_path))
