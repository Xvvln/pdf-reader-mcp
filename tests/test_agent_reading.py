"""Synthetic evidence tests for optional agent-oriented features."""
import base64
import json
from pathlib import Path

import pymupdf as pdf
import pytest

from pdf_reader_mcp.server import (
    read_pdf_as_text, render_pdf_region, search_pdf_text,
)


def new_case(tmp_path, count=3):
    path = tmp_path / "reading.pdf"
    with pdf.open() as doc:
        page = doc.new_page()
        for i in range(8):
            page.insert_text((40, 80+i*21), f"Line {i+1}: synthetic reading data; λ = 17.")
        with pdf.open() as source:
            source.new_page().insert_text((70, 70), "Image-only term")
            doc.new_page().insert_image(pdf.Rect(15, 15, 300, 300),
                                        stream=source[0].get_pixmap().tobytes("png"))
        doc.new_page()  # genuinely blank
        for i in range(4, count+1):
            doc.new_page().insert_text((40, 80), f"Page {i} contents")
        doc.save(path)
    return path


def test_continuation_reconstructs_all_text_across_page_and_character_cap(tmp_path):
    path = new_case(tmp_path, 5)
    full = read_pdf_as_text(str(path), pages="1,3-5")
    expected = {r["page_number"]: r["text"] for r in full["pages"]}
    assembled = {}
    offsets = {}
    params = {"pages": "1,3-5", "max_chars": 17, "max_pages": 2, "include_full_text": False}
    for _ in range(100):
        result = read_pdf_as_text(str(path), **params)
        assert "full_text" not in result
        assert sum(r["char_count"] for r in result["pages"]) <= 17
        for row in result["pages"]:
            num = row["page_number"]
            assert row["char_start"] == offsets.get(num, 0)
            assembled[num] = assembled.get(num, "") + row["text"]
            offsets[num] = row["char_end"]
        if "next_cursor" not in result:
            break
        params = result["next_cursor"]
    else:
        pytest.fail("cursor did not terminate")
    assert assembled == expected


@pytest.mark.parametrize("args", [{"max_chars": 0}, {"max_pages": -1},
                                  {"start_char": -1}, {"start_char": 999999}])
def test_invalid_cursor_or_budget(tmp_path, args):
    with pytest.raises(ValueError):
        read_pdf_as_text(str(new_case(tmp_path)), **args)


def test_page_specific_quality_and_zero_hit_coverage(tmp_path):
    path = new_case(tmp_path)
    result = read_pdf_as_text(str(path))
    assert [p["text_status"] for p in result["pages"]] == [
        "native_text", "image_without_text", "no_text"
    ]
    assert result["warning"]
    match = search_pdf_text(str(path), "Image-only term")
    assert match["total_matches"] == 0
    assert match["pages_without_text"] == [2, 3]
    assert match["searched_page_count"] == 3
    assert match["warning"]


def test_search_matches_whitespace_and_preserves_original_offsets(tmp_path):
    path = tmp_path / "phrase.pdf"
    with pdf.open() as doc:
        p = doc.new_page()
        p.insert_text((40, 60), "Term I. [x] result")
        p.insert_text((40, 80), "next line Result")
        doc.save(path)
    query = "result next"
    result = search_pdf_text(str(path), query)
    assert result["total_matches"] == 1
    hit = result["results"][0]
    assert hit["match_text"].lower() == "result\nnext"
    text = read_pdf_as_text(str(path))["pages"][0]["text"]
    assert text[hit["char_start"]:hit["char_end"]] == hit["match_text"]
    assert search_pdf_text(str(path), query, normalize_whitespace=False)["total_matches"] == 0
    assert search_pdf_text(str(path), "[x]")["total_matches"] == 1
    limited = search_pdf_text(str(path), "result", max_results=1)
    assert limited["total_matches"] == 2 and limited["truncated"]


@pytest.mark.parametrize("reversed_draw_order", [True, False])
def test_two_column_order_and_headings(tmp_path, reversed_draw_order):
    path = tmp_path / "paper.pdf"
    with pdf.open() as doc:
        p = doc.new_page(width=600,height=800)
        title = "Research summary: synthetic paper, page-one spanning title"
        p.insert_text((36,35),title)
        for i in range(5):
            points = [(330,f"Right {i+1} results"), (40,f"Left {i+1} methods")]
            for x,text in points if reversed_draw_order else points[::-1]:
                p.insert_text((x,110+i*24),text)
        footer = "Full page follow-up discussion"
        p.insert_text((36,280),footer)
        doc.save(path)
    native = read_pdf_as_text(str(path))["pages"][0]
    result = read_pdf_as_text(str(path), reading_order="layout")["pages"][0]
    expected = [title] + [f"Left {i+1} methods" for i in range(5)] + [
        f"Right {i+1} results" for i in range(5)
    ] + [footer]
    assert result["text"].splitlines() == expected
    assert native["text"].splitlines() != expected
    assert result["reading_order"] == "two_column_heuristic"
    assert sorted(native["text"].splitlines()) == sorted(result["text"].splitlines())
    assert search_pdf_text(str(path), "methods Left", reading_order="layout")["total_matches"] == 4


def test_layout_does_not_change_single_column_native_text(tmp_path):
    path = new_case(tmp_path)
    native = read_pdf_as_text(str(path), pages="1")
    layout = read_pdf_as_text(str(path), pages="1", reading_order="layout")
    assert native["pages"][0]["text"] == layout["pages"][0]["text"]
    assert layout["pages"][0]["reading_order"] == "native"


@pytest.mark.parametrize("region", [[0,0,0,1], [0,0,2,1], [0,0,float("nan"),1], [0,1], [0,1,1,0]])
def test_invalid_render_region(tmp_path, region):
    with pytest.raises(ValueError):
        render_pdf_region(str(new_case(tmp_path)), 1, region)


@pytest.mark.parametrize("rotation", [0, 90])
def test_region_renders_actual_selected_pixels_and_mcp_image(tmp_path, rotation):
    path = tmp_path / "colors.pdf"
    with pdf.open() as doc:
        p = doc.new_page(width=200, height=100)
        p.draw_rect(pdf.Rect(0,0,100,100), color=(1,0,0), fill=(1,0,0))
        p.draw_rect(pdf.Rect(100,0,200,100), color=(0,0,1), fill=(0,0,1))
        p.set_rotation(rotation)
        doc.save(path)
    region = [0,0,.5,1] if rotation == 0 else [0,0,1,.5]
    content = render_pdf_region(str(path), 1, region, dpi=72)
    assert content[0].type == "text"
    assert content[1].type == "image" and content[1].mimeType == "image/png"
    pixmap = pdf.Pixmap(base64.b64decode(content[1].data))
    assert pixmap.width == pixmap.height == 100
    assert pixmap.pixel(40,40) == (255,0,0)


def test_compact_text_removes_duplicate_not_facts(tmp_path):
    path = new_case(tmp_path)
    regular = read_pdf_as_text(str(path))
    compact = read_pdf_as_text(str(path), include_full_text=False)
    assert regular["pages"] == compact["pages"]
    assert "full_text" not in compact
    assert len(json.dumps(compact)) < len(json.dumps(regular))
