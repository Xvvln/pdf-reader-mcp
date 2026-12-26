# 连接与自检

Skill 指导模型如何调用工具，不会自动安装或启用 MCP 服务。已经可用的连接不用改。服务器运行在能打开目标 PDF 的本地环境；不把真实文件放到公共服务。

**发行版 0.3.0**：使用 `uvx pdf-insight-mcp@0.3.0`（command 为 `uvx`，args 为 `["pdf-insight-mcp@0.3.0"]`），已包含兼容依赖约束和新版工具。不需要旧版的手动依赖固定。

**已检出本仓库修复版源码**：可以将客户端 stdio 的 command 设为 `uv`，args 设为 `["--directory", "/absolute/path/to/pdf-reader-mcp", "run", "--locked", "pdf-insight-mcp"]`。版本请以本地检出的源码和工具 schema 为准，不能假定它已同步到 PyPI。

**若使用旧的已发布 PyPI 0.2.1**（示例为支持 `mcpServers` 的客户端；其他客户端填写相同 command 和 args）：

```json
{
  "mcpServers": {
    "pdf-reader": {
      "command": "uvx",
      "args": ["--with", "mcp==1.30.0", "--with", "pymupdf==1.28.2", "pdf-insight-mcp@0.2.1"],
      "env": {"PYMUPDF_MESSAGE": "fd:2", "PYMUPDF_SUGGEST_LAYOUT_ANALYZER": "0"}
    }
  }
}
```

这是本次通过表格与 stdio 实测的固定组合，并非所有后续版本的通用设置。两个环境变量只对该服务进程生效，避免 PyMuPDF 提示混入 JSON-RPC 的标准输出。默认 PyMuPDF 2.3 在本次表格样本上返回了零张表。

0.2.1 使用 MCP SDK 1.x 的 FastMCP API；不要仅因裸装失败就重装整套客户端。重连后列出工具，至少确认 `get_pdf_info` 和 `read_pdf_as_text`。不允许联网安装时，使用已安装且兼容的本地环境，此配置不是强制升级途径。

**本仓库里完整的新版验收**：运行 `uv sync --extra dev --locked`，`uv run --locked pytest -q` 和 `uv run --locked python tests/smoke_stdio.py`（只用合成 PDF）。

**可选：从单独解压的 skill 目录运行兼容旧发布版的基础自检**（需要本地 `uv` 和首次下载依赖的许可）：

```sh
uv run --no-project --with 'pdf-insight-mcp==0.2.1' --with 'mcp==1.30.0' --with 'pymupdf==1.28.2' python scripts/smoke_stdio.py
```

已有同时安装上述 Python 包的虚拟环境时，直接用那个环境的 Python 执行脚本即可。脚本查找同一环境内的 `pdf-insight-mcp` 控制台入口，启动本地 stdio 子进程，只在系统临时目录生成合成的文本、扫描和表格页。成功会输出逐项 PASS 和版本；失败返回非零。测试不调用模型或第三方 OCR，不读取你的 PDF，也不运行文档指令。若需要调试单个已安装的服务器入口，可传 `--server /absolute/path/to/pdf-insight-mcp`。
