# pdf-reader-mcp

A feature-rich MCP server for reading and analyzing PDF files with LLM clients.

## Features

| Tool | Description |
| --- | --- |
| `get_pdf_info` | Read document metadata, page count, size, and encryption status |
| `read_pdf_as_text` | Extract text content from selected pages |
| `read_pdf_as_images` | Render selected pages as base64-encoded images |
| `get_pdf_outline` | Read bookmarks and outline structure |
| `search_pdf_text` | Search text with per-page context |
| `extract_pdf_tables` | Extract structured tables when detectable |
| `extract_pdf_images` | Extract embedded images from the PDF |
| `get_pdf_page_info` | Inspect a page's dimensions, text, images, and links |
| `extract_pdf_links` | Extract external URLs and internal page jumps |
| `get_pdf_annotations` | Read comments, highlights, and related annotation data |
| `get_pdf_text_stats` | Compute text, line, paragraph, and scan-likelihood stats |
| `compare_pdf_pages` | Compare text similarity between two pages |

## Why this project

PDF workflows in LLM tools usually need more than raw text extraction. This server gives MCP clients a single interface for:

- text-heavy PDFs
- scanned or layout-sensitive PDFs
- table and image extraction
- metadata and structure inspection
- annotation and link analysis

## Installation

### Prerequisites

- Python 3.10+
- `uv` or another Python environment manager

Install `uv`:

```bash
curl -LsSf https://astral.sh/uv/install.sh | sh
```

On Windows PowerShell:

```powershell
irm https://astral.sh/uv/install.ps1 | iex
```

### Local setup

```bash
uv sync
```

### Run the server

```bash
uv run pdf-reader-mcp
```

## Configure in an MCP client

Example configuration for a local checkout:

```json
{
  "mcpServers": {
    "pdf-reader": {
      "command": "uv",
      "args": [
        "--directory",
        "/absolute/path/to/pdf-reader-mcp",
        "run",
        "pdf-reader-mcp"
      ]
    }
  }
}
```

Replace `/absolute/path/to/pdf-reader-mcp` with your local repository path.

## Usage notes

- `read_pdf_as_images` returns base64 image data and can produce large payloads.
- Image rendering is limited to 20 pages per call to avoid excessive memory usage.
- `read_pdf_as_text` warns when the PDF looks like a scanned document.
- Table extraction depends on the PDF's internal structure and may not work well on scanned files.

## Development

Install dev dependencies:

```bash
uv sync --extra dev
```

Run tests:

```bash
uv run pytest
```

## Tech stack

- Python 3.10+
- [MCP Python SDK](https://github.com/modelcontextprotocol/python-sdk)
- [PyMuPDF](https://pymupdf.readthedocs.io/)

## License

MIT
