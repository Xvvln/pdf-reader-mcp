"""Run with the Python env containing mcp>=1,<2, PyMuPDF, and pdf-insight-mcp."""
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
extract_pdf_links get_pdf_annotations get_pdf_text_stats compare_pdf_pages""".split())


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
    async with stdio_client(StdioServerParameters(command=server, env={"PYMUPDF_MESSAGE": "fd:2", "PYMUPDF_SUGGEST_LAYOUT_ANALYZER": "0"})) as (rd, wr):
        async with ClientSession(rd, wr) as session:
            await session.initialize()
            names = {t.name for t in (await session.list_tools()).tools}
            check("12 expected PDF tools advertised", EXPECTED <= names)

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
