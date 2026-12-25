from __future__ import annotations

import base64
from pathlib import Path

import pymupdf as fitz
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
    page1_text = (
        "Hello PDF Reader. This is page one with enough searchable text to stay above the "
        "scanned-document threshold. Keyword Alpha appears here for testing."
    )
    page1.insert_textbox(fitz.Rect(72, 72, 520, 220), page1_text)
    page1.insert_link({"kind": fitz.LINK_URI, "from": fitz.Rect(72, 230, 180, 250), "uri": "https://example.com"})

    png_bytes = base64.b64decode(
        "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jK3sAAAAASUVORK5CYII="
    )
    page1.insert_image(fitz.Rect(72, 260, 172, 360), stream=png_bytes)

    page2 = doc.new_page()
    page2_text = (
        "Hello PDF Reader. This is page two with more searchable content for statistics and "
        "comparison checks. Keyword Beta appears here as well."
    )
    page2.insert_textbox(fitz.Rect(72, 72, 520, 220), page2_text)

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


@pytest.fixture()
def multi_page_pdf(tmp_path: Path) -> Path:
    pdf_path = tmp_path / "multi-page.pdf"
    doc = fitz.open()
    for index in range(4):
        page = doc.new_page()
        page.insert_text((72, 72), f"Page {index + 1} content")
    doc.save(pdf_path)
    doc.close()
    return pdf_path


@pytest.fixture()
def text_heavy_pdf(tmp_path: Path) -> Path:
    pdf_path = tmp_path / "text-heavy.pdf"
    doc = fitz.open()
    for index in range(3):
        page = doc.new_page()
        for line_index in range(12):
            text = f"Page {index + 1} line {line_index + 1}: " + ("Long content segment " * 8)
            page.insert_text((48, 72 + line_index * 18), text)
    doc.save(pdf_path)
    doc.close()
    return pdf_path


@pytest.fixture()
def repeated_query_pdf(tmp_path: Path) -> Path:
    pdf_path = tmp_path / "repeated-query.pdf"
    doc = fitz.open()
    page = doc.new_page()
    page.insert_textbox(
        fitz.Rect(72, 72, 520, 260),
        (
            "Keyword context one appears near the top of the page with enough filler text to keep it distinct. "
            "Further down the same page, Keyword context two appears with different neighboring words so the "
            "search context should not duplicate the first match."
        ),
    )
    doc.save(pdf_path)
    doc.close()
    return pdf_path


@pytest.fixture()
def many_images_pdf(tmp_path: Path) -> Path:
    pdf_path = tmp_path / "many-images.pdf"
    doc = fitz.open()
    page = doc.new_page(width=1200, height=1200)
    png_bytes = base64.b64decode(
        "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jK3sAAAAASUVORK5CYII="
    )

    for index in range(21):
        row = index // 7
        col = index % 7
        x0 = 40 + col * 150
        y0 = 40 + row * 150
        page.insert_image(fitz.Rect(x0, y0, x0 + 120, y0 + 120), stream=png_bytes)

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



@pytest.mark.parametrize(
    ("pages", "expected"),
    [(None, [1, 2, 3, 4]), ("ALL", [1, 2, 3, 4]), ("1", [1]),
     ("2-3", [2, 3]), ("3-", [3, 4]), ("-2", [1, 2]),
     ("3, 1-2, 3", [1, 2, 3]), ("1 - 2", [1, 2])],
)
def test_read_pdf_as_text_valid_pages(multi_page_pdf: Path, pages, expected) -> None:
    result = read_pdf_as_text(str(multi_page_pdf), pages=pages)
    assert result["extracted_pages"] == expected


@pytest.mark.parametrize("pages", [
    "", " ", "abc", ",", "99", "99-102", "1,99", "0", "0-2",
    "1-99", "3-1", "1,,2", "-", "1,all", "1--2",
])
def test_read_pdf_as_text_invalid_pages_rejected(sample_pdf: Path, pages: str) -> None:
    with pytest.raises(ValueError, match="无效页码范围"):
        read_pdf_as_text(str(sample_pdf), pages=pages)



def test_read_pdf_as_text_limits_pages(multi_page_pdf: Path) -> None:
    result = read_pdf_as_text(str(multi_page_pdf), max_pages=2)
    assert result["extracted_pages"] == [1, 2]
    assert "warning" in result
    assert "仅返回前 2 页" in result["warning"]



def test_read_pdf_as_text_limits_total_chars(text_heavy_pdf: Path) -> None:
    result = read_pdf_as_text(str(text_heavy_pdf), max_chars=120)
    returned_chars = sum(page["char_count"] for page in result["pages"])
    assert returned_chars <= 120
    assert "warning" in result
    assert "120 字符上限" in result["warning"]



def test_read_pdf_as_images(sample_pdf: Path) -> None:
    result = read_pdf_as_images(str(sample_pdf), pages="1", dpi=72, image_format="jpeg", quality=70)
    assert len(result) == 1
    assert result[0]["page_number"] == 1
    assert result[0]["format"] == "jpeg"
    assert base64.b64decode(result[0]["image_base64"])



def test_read_pdf_as_images_limits_total_payload(sample_pdf: Path) -> None:
    first_page = read_pdf_as_images(
        str(sample_pdf),
        pages="1",
        dpi=72,
        image_format="jpeg",
        quality=70,
        max_total_bytes_mb=5,
    )
    first_page_size_mb = len(first_page[0]["image_base64"]) / (1024 * 1024)

    result = read_pdf_as_images(
        str(sample_pdf),
        pages="1-2",
        dpi=72,
        image_format="jpeg",
        quality=70,
        max_total_bytes_mb=first_page_size_mb + 0.001,
    )

    assert len(result) == 1
    assert result[0]["truncated"] is True
    assert "warning" in result[0]



def test_read_pdf_as_images_rejects_single_page_over_payload_limit(sample_pdf: Path) -> None:
    with pytest.raises(ValueError, match="单页渲染结果已超过"):
        read_pdf_as_images(
            str(sample_pdf),
            pages="1",
            dpi=300,
            image_format="png",
            max_total_bytes_mb=0.0001,
        )



def test_get_pdf_outline(sample_pdf: Path) -> None:
    result = get_pdf_outline(str(sample_pdf))
    assert result["has_outline"] is True
    assert result["outline_count"] == 2



def test_search_pdf_text(sample_pdf: Path) -> None:
    result = search_pdf_text(str(sample_pdf), "Keyword")
    assert result["total_matches"] >= 1
    assert result["pages_with_matches"] == [1, 2]


def test_search_pdf_text_reports_full_match_count_and_distinct_contexts(repeated_query_pdf: Path) -> None:
    limited_result = search_pdf_text(str(repeated_query_pdf), "Keyword", max_results=1)
    assert limited_result["total_matches"] == 2
    assert len(limited_result["results"]) == 1

    full_result = search_pdf_text(str(repeated_query_pdf), "Keyword", max_results=10)
    assert full_result["total_matches"] == 2
    assert len(full_result["results"]) == 2
    assert full_result["results"][0]["context"] != full_result["results"][1]["context"]
    assert "context one" in full_result["results"][0]["context"]
    assert "context two" in full_result["results"][1]["context"]



def test_extract_pdf_tables_returns_empty_when_no_table(sample_pdf: Path) -> None:
    result = extract_pdf_tables(str(sample_pdf))
    assert result["total_tables"] == 0
    assert result["tables"] == []



def test_extract_pdf_images(sample_pdf: Path) -> None:
    result = extract_pdf_images(str(sample_pdf), min_width=1, min_height=1)
    assert result["total_images"] >= 1
    assert base64.b64decode(result["images"][0]["image_base64"])


def test_extract_pdf_images_reports_actual_total_when_results_are_truncated(many_images_pdf: Path) -> None:
    result = extract_pdf_images(str(many_images_pdf), min_width=1, min_height=1)
    assert result["total_images"] == 21
    assert len(result["images"]) == 20
    assert "warning" in result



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



def test_get_pdf_info_encrypted(tmp_path: Path) -> None:
    path = tmp_path / "locked.pdf"
    with fitz.open() as doc:
        doc.new_page().insert_text((50, 60), "Fixture only")
        doc.save(path, encryption=fitz.PDF_ENCRYPT_AES_256,
                 owner_pw="fixture-owner", user_pw="fixture-password")
    result = get_pdf_info(str(path))
    assert result["is_encrypted"] is True
    assert result["page_count"] == 1
    assert result["title"] == ""
    with pytest.raises(ValueError, match="已加密"):
        read_pdf_as_text(str(path))


def test_table_positive(tmp_path: Path) -> None:
    path = tmp_path / "table.pdf"
    with fitz.open() as doc:
        page = doc.new_page(width=300, height=180)
        for x in (20, 130, 240):
            page.draw_line((x, 30), (x, 110))
        for y in (30, 70, 110):
            page.draw_line((20, y), (240, y))
        for x, y, text in [(30, 55, "Group"), (140, 55, "Count"),
                           (30, 95, "B"), (140, 95, "7")]:
            page.insert_text((x, y), text)
        doc.save(path)
    result = extract_pdf_tables(str(path), pages="1")
    assert result["total_tables"] == 1
    table = result["tables"][0]
    assert (table["page"], table["rows"], table["cols"]) == (1, 2, 2)
    assert table["data"] == [["Group", "Count"], ["B", "7"]]


def test_table_failure_is_not_reported_as_no_table(sample_pdf: Path, monkeypatch) -> None:
    def fail(self):
        raise RuntimeError("synthetic detector failure")
    monkeypatch.setattr(fitz.Page, "find_tables", fail)
    result = extract_pdf_tables(str(sample_pdf))
    assert result["total_tables"] == 0
    assert result["failed_pages"] == [1, 2]
    assert result["warning"]


def test_extract_pdf_images_skips_unreturned_encodings(many_images_pdf: Path, monkeypatch) -> None:
    from unittest.mock import Mock
    encode = Mock(wraps=base64.b64encode)
    monkeypatch.setattr(base64, "b64encode", encode)
    result = extract_pdf_images(str(many_images_pdf), min_width=1, min_height=1)
    assert result["total_images"] == 21
    assert len(result["images"]) == 20
    assert encode.call_count == len(result["images"])


def test_extract_pdf_images_limits_payload(many_images_pdf: Path, monkeypatch) -> None:
    from unittest.mock import Mock
    args = {"min_width": 1, "min_height": 1}
    full = extract_pdf_images(str(many_images_pdf), **args)
    wanted = full["images"][:2]
    budget = sum(len(item["image_base64"]) for item in wanted) / (1024 * 1024)
    encode = Mock(wraps=base64.b64encode)
    monkeypatch.setattr(base64, "b64encode", encode)
    result = extract_pdf_images(str(many_images_pdf), max_total_bytes_mb=budget, **args)
    assert result["total_images"] == 21
    assert result["images"] == wanted
    assert encode.call_count == 2
    assert result["warning"]


@pytest.mark.parametrize("budget", [0, -1, float("nan"), float("inf")])
def test_extract_pdf_images_rejects_invalid_budget(sample_pdf: Path, budget: float) -> None:
    with pytest.raises(ValueError, match="max_total_bytes_mb"):
        extract_pdf_images(str(sample_pdf), max_total_bytes_mb=budget)


@pytest.mark.parametrize("multiple", [False, True])
def test_markup_text_uses_all_quads(tmp_path: Path, multiple: bool) -> None:
    path = tmp_path / "highlight.pdf"
    with fitz.open() as doc:
        page = doc.new_page()
        page.insert_text((50, 80), "First marked line")
        page.insert_text((50, 100), "Not marked")
        page.insert_text((50, 120), "Second marked line")
        quads = page.search_for("First marked line", quads=True)
        if multiple:
            quads += page.search_for("Second marked line", quads=True)
        page.add_highlight_annot(quads).update()
        doc.save(path)
    result = get_pdf_annotations(str(path))
    expected = "First marked line"
    if multiple:
        expected += "\nSecond marked line"
    assert result["annotations"][0]["highlighted_text"] == expected
