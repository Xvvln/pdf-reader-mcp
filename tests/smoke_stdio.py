"""Verify a freshly installed PDF Insight MCP wheel over real stdio."""
import argparse
import asyncio
import base64
import json
import logging
import os
import sysconfig
import tempfile
from importlib.metadata import version
from pathlib import Path

import pymupdf as pdf
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

EXPECTED = set("""get_pdf_info read_pdf_as_text read_pdf_as_images get_pdf_outline
search_pdf_text extract_pdf_tables extract_pdf_images get_pdf_page_info
extract_pdf_links get_pdf_annotations get_pdf_text_stats compare_pdf_pages render_pdf_region""".split())


def check(label, ok):
    if not ok:
        raise AssertionError(label)
    print("PASS", label, flush=True)


def make_fixture(path):
    with pdf.open() as page_source:
        page = page_source.new_page(width=300, height=180)
        page.insert_text((30, 80), "Scanned control: 41", fontsize=16)
        png = page.get_pixmap().tobytes("png")
    with pdf.open() as doc:
        page = doc.new_page(width=300, height=180)
        page.insert_text((30, 50), "Sample ID: 17")
        page.insert_text((30, 80), "Second line")
        quads = page.search_for("Sample ID: 17", quads=True)
        quads += page.search_for("Second line", quads=True)
        page.add_highlight_annot(quads).update()
        page = doc.new_page(width=300, height=180)
        page.insert_image(page.rect, stream=png)
        page = doc.new_page(width=300, height=180)
        for x in (20, 130, 240):
            page.draw_line((x, 30), (x, 110))
        for y in (30, 70, 110):
            page.draw_line((20, y), (240, y))
        for x, y, txt in [(30, 55, "Group"), (140, 55, "Count"),
                          (30, 95, "B"), (140, 95, "7")]:
            page.insert_text((x, y), txt)
        doc.save(path)


async def run(server, path):
    async with stdio_client(StdioServerParameters(command=server)) as (rd, wr):
        async with ClientSession(rd, wr) as session:
            await session.initialize()
            names = {t.name for t in (await session.list_tools()).tools}
            check("13 expected PDF tools advertised", EXPECTED <= names)

            async def call(name, **args):
                reply = await session.call_tool(name, {"file_path": str(path), **args})
                if reply.isError:
                    raise RuntimeError(f"{name}: {reply.content}")
                structured = getattr(reply, "structuredContent", None)
                if structured is not None:
                    if set(structured) == {"result"}:
                        return structured["result"]
                    return structured
                entries = [json.loads(b.text) for b in reply.content if b.type == "text"]
                return entries[0] if len(entries) == 1 else entries

            invalid = await session.call_tool("read_pdf_as_text", {"file_path": str(path), "pages": "99"})
            check("invalid page selector is an MCP tool error",
                  invalid.isError and any(
                      "无效页码范围" in b.text for b in invalid.content if b.type == "text"
                  ))

            annotations = await call("get_pdf_annotations", pages="1")
            check("multi-line markup has both source lines",
                  annotations["annotations"][0]["highlighted_text"] == "Sample ID: 17\nSecond line")
            info = await call("get_pdf_info")
            check("three physical pages", info["page_count"] == 3)
            text = await call("read_pdf_as_text", pages="1")
            check("source value and physical page", text["extracted_pages"] == [1] and
                  "Sample ID: 17" in text["pages"][0]["text"])
            search = await call("search_pdf_text", query="Sample ID")
            check("literal match located", search["pages_with_matches"] == [1])
            image_page = await call("get_pdf_page_info", page=2)
            text = await call("read_pdf_as_text", pages="2")
            check("scan is present but has no extractable text", not image_page["has_text"] and
                  image_page["image_count"] > 0 and text["pages"][0]["text"].strip() == "")
            render = await call("read_pdf_as_images", pages="2", dpi=72, image_format="png")
            row = render[0] if isinstance(render, list) else render
            blob = base64.b64decode(row["image_base64"], validate=True)
            check("same scanned page renders to a PNG", row["page_number"] == 2 and
                  blob.startswith(b"\x89PNG\r\n\x1a\n"))
            images = await call("extract_pdf_images", pages="2", min_width=1, min_height=1)
            check("embedded scan recovered", images["total_images"] == 1 and
                  len(images["images"]) == 1 and bool(images["images"][0]["image_base64"]))
            bounded = await call("extract_pdf_images", pages="2", min_width=1,
                                 min_height=1, max_total_bytes_mb=0.000001)
            check("embedded-image budget preserves count but omits payload",
                  bounded["total_images"] == 1 and bounded["images"] == [] and bool(bounded.get("warning")))
            visual = await session.call_tool("render_pdf_region", {
                "file_path": str(path), "page": 2, "region": [0,0,0.5,0.5], "dpi": 72})
            check("region tool delivers MCP-native PNG image content",
                  not visual.isError and any(b.type == "image" and b.mimeType == "image/png"
                    and base64.b64decode(b.data).startswith(b"\x89PNG") for b in visual.content))
            first = await call("read_pdf_as_text", pages="1", max_chars=6, include_full_text=False)
            next_chunk = await call("read_pdf_as_text", **first["next_cursor"])
            check("compact cursor resumes exact character offset",
                  "full_text" not in first and first["pages"][0]["text"] == "Sample"
                  and next_chunk["pages"][0]["char_start"] == 6)
            check("page quality warns about image-only scan", text["pages"][0]["text_status"] == "image_without_text")
            misses = await call("search_pdf_text", query="Scanned control")
            check("zero-hit search reports unreadable-text pages", misses["total_matches"] == 0 and
                misses["pages_without_text"] == [2] and bool(misses.get("warning")))
            tables = await call("extract_pdf_tables", pages="3")
            check("structured cell B/7 on page 3", any(
                t["page"] == 3 and ["Group", "Count"] in t["data"] and ["B", "7"] in t["data"]
                for t in tables["tables"]))
            text = await call("read_pdf_as_text", pages="1,3", max_pages=1)
            check("text page cap signalled", text["extracted_pages"] == [1] and bool(text.get("warning")))
            text = await call("read_pdf_as_text", pages="1", max_chars=6)
            check("text char cap signalled", text["pages"][0]["text"] == "Sample" and bool(text.get("warning")))


if __name__ == "__main__":
    default_path = Path(sysconfig.get_path("scripts")) / ("pdf-insight-mcp.exe" if os.name == "nt" else "pdf-insight-mcp")
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--server", default=str(default_path))
    options = cli.parse_args()
    print("client env:", ", ".join(f"{n}={version(n)}" for n in ("pdf-insight-mcp", "mcp", "pymupdf")), flush=True)
    with tempfile.TemporaryDirectory(prefix="pdf-insight-smoke-") as tmp:
        fixture = Path(tmp).resolve() / "fixture.pdf"
        make_fixture(fixture)
        class ParseErrorTracker(logging.Handler):
            failed = False
            def emit(self, record):
                if record.levelno >= logging.ERROR:
                    self.failed = True
        errors = ParseErrorTracker()
        logger = logging.getLogger("mcp.client.stdio")
        logger.addHandler(errors)
        try:
            asyncio.run(asyncio.wait_for(run(options.server, fixture), timeout=60))
        finally:
            logger.removeHandler(errors)
        check("no stdio client protocol errors", not errors.failed)
