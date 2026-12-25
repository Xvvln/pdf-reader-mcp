"""Measure output size (bytes/chars, NOT tokens) and reading-order accuracy."""
import json
import statistics
import tempfile
import time
from pathlib import Path

import pymupdf as fitz
from pdf_reader_mcp.server import read_pdf_as_text, render_pdf_region


def measure():
    with tempfile.TemporaryDirectory(prefix="pdf-insight-bench-") as temp:
        file = Path(temp) / "synthetic.pdf"
        with fitz.open() as doc:
            for i in range(20):
                p = doc.new_page(width=600, height=800)
                for j in range(28):
                    p.insert_text((30, 45+j*23),
                        f"Document {i+1}, line {j+1}: Synthetic experiment results for a fixed sample. Case AB-17.")
            doc.save(file)
        kwargs = {"file_path":str(file), "pages":"1-20"}
        regular = read_pdf_as_text(**kwargs)
        compact = read_pdf_as_text(**kwargs, include_full_text=False)
        assert regular["pages"] == compact["pages"]
        size = lambda o: len(json.dumps(o, ensure_ascii=False).encode("utf-8"))
        print("20-page regular JSON bytes", size(regular))
        print("20-page compact JSON bytes", size(compact))
        print("reduction percent", round(100*(1-size(compact)/size(regular)), 2))
        full = render_pdf_region(str(file), 1, dpi=150)
        crop = render_pdf_region(str(file), 1, region=[0,0,0.5,0.5], dpi=150)
        print("full image base64 bytes", len(full[1].data))
        print("quarter image base64 bytes", len(crop[1].data))

        layout_file = Path(temp) / "columns.pdf"
        expected_pages = []
        with fitz.open() as doc:
            for i in range(12):
                p = doc.new_page(width=600, height=800)
                title = f"Synthetic paper {i+1} spanning header"
                footer = f"Synthetic paper {i+1} follow-up"
                left = [f"L{n+1} method content" for n in range(8)]
                right = [f"R{n+1} result content" for n in range(8)]
                p.insert_text((35,40), title)
                for j,(a,b) in enumerate(zip(left,right)):
                    items = [(40,a),(330,b)]
                    for x,v in items if i%2 else items[::-1]:
                        p.insert_text((x,110+j*22),v)
                p.insert_text((35,360),footer)
                expected_pages.append([title]+left+right+[footer])
            doc.save(layout_file)
        for order in ("native","layout"):
            for _ in range(2):
                read_pdf_as_text(str(layout_file), reading_order=order)
            elapsed=[]
            for _ in range(7):
                start = time.perf_counter()
                result = read_pdf_as_text(str(layout_file), reading_order=order)
                elapsed.append(time.perf_counter()-start)
            score=sum(row["text"].splitlines()==expected for row,expected in
                      zip(result["pages"],expected_pages))
            print(order, "exact 12-page sequence", score, "median_ms", round(statistics.median(elapsed)*1000,2))
            assert all(sorted(r["text"].splitlines())==sorted(e)
                       for r,e in zip(result["pages"],expected_pages))

if __name__=="__main__":
    measure()
