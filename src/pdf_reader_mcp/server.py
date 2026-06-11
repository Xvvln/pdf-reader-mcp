"""PDF Reader MCP Server - Read PDF files as images or text."""

import base64
import os
from pathlib import Path
from typing import Optional

DEFAULT_MAX_TEXT_PAGES = 50
DEFAULT_MAX_TEXT_CHARS = 200_000
DEFAULT_MAX_IMAGE_PAYLOAD_MB = 20.0

import fitz  # PyMuPDF
from mcp.server.fastmcp import FastMCP

# Initialize MCP server
mcp = FastMCP("PDF Reader")


def _validate_pdf_path(file_path: str) -> Path:
    """Validate and return the PDF file path."""
    path = Path(file_path)
    if not path.exists():
        raise FileNotFoundError(f"文件不存在: {file_path}")
    if not path.suffix.lower() == ".pdf":
        raise ValueError(f"不是PDF文件: {file_path}")
    return path


def _check_pdf_accessible(doc: fitz.Document, file_path: str) -> None:
    """检查PDF是否可访问（未加密或已解密）。"""
    if doc.is_encrypted:
        raise ValueError(
            f"PDF文件已加密，无法读取: {file_path}\n"
            "请使用未加密的PDF文件，或先用其他工具解密。"
        )


def _parse_page_range(pages: Optional[str], total_pages: int) -> list[int]:
    """
    Parse page range string to list of page indices (0-based).

    Supported formats:
    - None, "" or "all": all pages
    - "1": single page
    - "1-5": page range
    - "1-": from page 1 to end
    - "-5": from start to page 5
    - "1,3,5": specific pages
    - "1-3,5,7-9": mixed format

    Invalid parts are silently ignored.
    """
    # 处理空值和特殊值
    if pages is None or pages.strip() == "" or pages.strip().lower() == "all":
        return list(range(total_pages))

    result = []
    parts = pages.split(",")

    for part in parts:
        part = part.strip()
        if not part:
            continue

        try:
            if "-" in part:
                # Range format: "1-5", "1-", "-5"
                split_parts = part.split("-", 1)
                start_str = split_parts[0].strip()
                end_str = split_parts[1].strip()

                # 处理 "1-", "-5", "1-5" 等情况
                start_idx = int(start_str) - 1 if start_str else 0
                end_idx = int(end_str) - 1 if end_str else total_pages - 1

                # Clamp to valid range
                start_idx = max(0, min(start_idx, total_pages - 1))
                end_idx = max(0, min(end_idx, total_pages - 1))

                if start_idx <= end_idx:
                    result.extend(range(start_idx, end_idx + 1))
            else:
                # Single page: "3"
                page_idx = int(part) - 1  # Convert to 0-based
                if 0 <= page_idx < total_pages:
                    result.append(page_idx)
        except ValueError:
            # 忽略无效的页码格式（如 "abc"）
            continue

    # 如果解析结果为空，返回所有页面
    if not result:
        return list(range(total_pages))

    # Remove duplicates and sort
    return sorted(set(result))


def _append_warning(existing_warning: Optional[str], new_warning: str) -> str:
    """Combine warnings into a single message."""
    if existing_warning:
        return f"{existing_warning}\n{new_warning}"
    return new_warning


@mcp.tool()
def get_pdf_info(file_path: str) -> dict:
    """
    获取PDF文件的基本信息。
    
    Args:
        file_path: PDF文件的完整路径
        
    Returns:
        包含以下信息的字典:
        - page_count: 页数
        - title: 标题
        - author: 作者
        - subject: 主题
        - creator: 创建程序
        - producer: 生成程序
        - creation_date: 创建日期
        - modification_date: 修改日期
        - file_size: 文件大小(字节)
        - file_size_mb: 文件大小(MB)
        - is_encrypted: 是否加密
    """
    path = _validate_pdf_path(file_path)
    file_size = os.path.getsize(path)
    
    # 使用with语句确保资源正确释放
    with fitz.open(path) as doc:
        is_encrypted = doc.is_encrypted
        metadata = doc.metadata
        
        info = {
            "file_path": str(path.absolute()),
            "file_name": path.name,
            "page_count": len(doc),
            "title": metadata.get("title", ""),
            "author": metadata.get("author", ""),
            "subject": metadata.get("subject", ""),
            "creator": metadata.get("creator", ""),
            "producer": metadata.get("producer", ""),
            "creation_date": metadata.get("creationDate", ""),
            "modification_date": metadata.get("modDate", ""),
            "file_size": file_size,
            "file_size_mb": round(file_size / (1024 * 1024), 2),
            "is_encrypted": is_encrypted,
        }
        
        return info


@mcp.tool()
def read_pdf_as_images(
    file_path: str,
    pages: Optional[str] = None,
    dpi: int = 150,
    image_format: str = "jpeg",
    quality: int = 85,
    max_total_bytes_mb: float = DEFAULT_MAX_IMAGE_PAYLOAD_MB,
) -> list[dict]:
    """
    将PDF页面转换为图片(base64编码)返回。适合需要保留原始排版、图表、公式的场景。
    
    Args:
        file_path: PDF文件的完整路径
        pages: 要读取的页码，支持多种格式:
               - 不传或"all": 所有页面
               - "1": 单页
               - "1-5": 页码范围
               - "1-": 从第1页到末尾
               - "-5": 从开头到第5页
               - "1,3,5": 指定多页
               - "1-3,5,7-9": 混合格式
        dpi: 图片分辨率，默认150。72=低质量小文件，150=平衡，300=高清大文件
        image_format: 图片格式，"jpeg"(默认，文件小)或"png"(无损，文件大)
        quality: JPEG压缩质量(1-100)，默认85。仅对jpeg格式有效，值越低文件越小但质量越差
        max_total_bytes_mb: 单次调用允许返回的最大图片负载(MB)，默认20

    Returns:
        图片列表，每个元素包含:
        - page_number: 页码(从1开始)
        - image_base64: 图片的base64编码
        - width: 图片宽度(像素)
        - height: 图片高度(像素)
        - format: 图片格式
        - truncated: 是否因大小限制被截断
        - warning: 截断或限制提示（可选）
    """
    path = _validate_pdf_path(file_path)
    
    # 验证参数
    image_format = image_format.lower()
    if image_format not in ("jpeg", "jpg", "png"):
        raise ValueError(f"不支持的图片格式: {image_format}，请使用 'jpeg' 或 'png'")
    if image_format == "jpg":
        image_format = "jpeg"
    
    quality = max(1, min(100, quality))  # 限制在1-100之间
    max_total_bytes = max_total_bytes_mb * 1024 * 1024

    # 使用with语句确保资源正确释放
    with fitz.open(path) as doc:
        # 检查是否加密
        _check_pdf_accessible(doc, file_path)
        
        total_pages = len(doc)
        page_indices = _parse_page_range(pages, total_pages)
        
        # Limit pages to avoid memory issues
        if len(page_indices) > 20:
            raise ValueError(
                f"一次最多读取20页图片，当前请求{len(page_indices)}页。"
                f"请使用pages参数指定页码范围，如 '1-10'"
            )
        
        results = []
        total_payload_bytes = 0
        zoom = dpi / 72  # 72 is the default PDF DPI
        matrix = fitz.Matrix(zoom, zoom)

        for page_idx in page_indices:
            page = doc[page_idx]
            pix = page.get_pixmap(matrix=matrix)

            # Convert to specified format
            if image_format == "jpeg":
                # JPEG格式：更小的文件大小
                image_bytes = pix.tobytes("jpeg", jpg_quality=quality)
            else:
                # PNG格式：无损压缩
                image_bytes = pix.tobytes("png")

            image_base64 = base64.b64encode(image_bytes).decode("utf-8")
            page_payload_bytes = len(image_base64.encode("utf-8"))

            # 及时释放pixmap内存
            del pix

            if page_payload_bytes > max_total_bytes:
                raise ValueError(
                    f"单页渲染结果已超过 {max_total_bytes_mb:g}MB 限制。"
                    "请降低 dpi、使用 jpeg、调低 quality，或缩小 pages 范围。"
                )

            if results and total_payload_bytes + page_payload_bytes > max_total_bytes:
                results[-1]["warning"] = (
                    f"⚠️ 返回图片已达到约 {max_total_bytes_mb:g}MB 负载上限，"
                    f"仅返回前 {len(results)} 页。请缩小 pages 范围，或降低 dpi / quality。"
                )
                break

            total_payload_bytes += page_payload_bytes
            results.append({
                "page_number": page_idx + 1,  # Convert to 1-based
                "image_base64": image_base64,
                "width": page.rect.width * zoom,
                "height": page.rect.height * zoom,
                "format": image_format,
                "truncated": False,
            })

        if len(results) < len(page_indices) and results:
            results[-1]["truncated"] = True

        return results


@mcp.tool()
def read_pdf_as_text(
    file_path: str,
    pages: Optional[str] = None,
    max_pages: int = DEFAULT_MAX_TEXT_PAGES,
    max_chars: int = DEFAULT_MAX_TEXT_CHARS,
) -> dict:
    """
    提取PDF的文本内容。适合纯文本PDF，速度快，消耗token少。
    
    注意：对于扫描版PDF（图片PDF），此方法可能无法提取文本，建议使用read_pdf_as_images。
    
    Args:
        file_path: PDF文件的完整路径
        pages: 要读取的页码，支持多种格式:
               - 不传或"all": 所有页面
               - "1": 单页
               - "1-5": 页码范围
               - "1-": 从第1页到末尾
               - "-5": 从开头到第5页
               - "1,3,5": 指定多页
               - "1-3,5,7-9": 混合格式
        max_pages: 单次调用最多返回的页数，默认50
        max_chars: 单次调用最多返回的总字符数，默认200000

    Returns:
        包含以下信息的字典:
        - total_pages: 总页数
        - extracted_pages: 提取的页码列表
        - pages: 每页内容列表，包含page_number和text
        - full_text: 所有页面的合并文本
        - warning: 警告信息（如检测到可能是扫描版PDF或结果被截断）
    """
    path = _validate_pdf_path(file_path)
    
    # 使用with语句确保资源正确释放
    with fitz.open(path) as doc:
        # 检查是否加密
        _check_pdf_accessible(doc, file_path)
        
        total_pages = len(doc)
        page_indices = _parse_page_range(pages, total_pages)
        warning = None

        if len(page_indices) > max_pages:
            page_indices = page_indices[:max_pages]
            warning = _append_warning(
                warning,
                f"⚠️ 请求页数过多，已按 {max_pages} 页上限截断，仅返回前 {max_pages} 页。",
            )

        pages_content = []
        full_text_parts = []
        returned_characters = 0
        truncated_by_chars = False

        for page_idx in page_indices:
            page = doc[page_idx]
            text = page.get_text()
            remaining_chars = max_chars - returned_characters

            if remaining_chars <= 0:
                truncated_by_chars = True
                break

            if len(text) > remaining_chars:
                text = text[:remaining_chars]
                truncated_by_chars = True

            pages_content.append({
                "page_number": page_idx + 1,  # Convert to 1-based
                "text": text,
                "char_count": len(text),
            })
            returned_characters += len(text)

            if text.strip():
                full_text_parts.append(f"--- 第 {page_idx + 1} 页 ---\n{text}")

            if truncated_by_chars:
                break

        # 计算总字符数，检测是否可能是扫描版PDF
        total_chars = sum(p["char_count"] for p in pages_content)
        avg_chars_per_page = total_chars / len(pages_content) if pages_content else 0

        result = {
            "total_pages": total_pages,
            "extracted_pages": [p["page_number"] for p in pages_content],
            "pages": pages_content,
            "full_text": "\n\n".join(full_text_parts),
        }

        if truncated_by_chars:
            warning = _append_warning(
                warning,
                f"⚠️ 返回文本已达到 {max_chars} 字符上限，结果已截断。请缩小 pages 范围继续读取。",
            )

        # 如果平均每页字符少于100，可能是扫描版PDF
        if avg_chars_per_page < 100 and pages_content:
            warning = _append_warning(
                warning,
                (
                    "⚠️ 检测到提取的文本很少（平均每页仅{:.0f}字符），"
                    "这可能是扫描版PDF或图片PDF。建议使用 read_pdf_as_images 来获取内容。"
                ).format(avg_chars_per_page),
            )

        if warning:
            result["warning"] = warning

        return result


@mcp.tool()
def get_pdf_outline(file_path: str) -> dict:
    """
    获取PDF的书签/目录结构（大纲）。
    
    Args:
        file_path: PDF文件的完整路径
        
    Returns:
        包含以下信息的字典:
        - has_outline: 是否有目录
        - outline_count: 目录条目数量
        - outline: 目录列表，每个元素包含:
            - level: 层级(1开始)
            - title: 标题
            - page: 页码
    """
    path = _validate_pdf_path(file_path)
    
    with fitz.open(path) as doc:
        _check_pdf_accessible(doc, file_path)
        
        toc = doc.get_toc()  # [[level, title, page], ...]
        
        outline = [
            {"level": item[0], "title": item[1], "page": item[2]}
            for item in toc
        ]
        
        return {
            "has_outline": len(outline) > 0,
            "outline_count": len(outline),
            "outline": outline,
        }


@mcp.tool()
def search_pdf_text(
    file_path: str,
    query: str,
    pages: Optional[str] = None,
    max_results: int = 50
) -> dict:
    """
    在PDF中搜索文本，返回匹配位置和上下文。
    
    Args:
        file_path: PDF文件的完整路径
        query: 搜索关键词
        pages: 搜索的页码范围（可选，默认全部页面）
        max_results: 最大返回结果数，默认50
        
    Returns:
        包含以下信息的字典:
        - query: 搜索关键词
        - total_matches: 匹配总数
        - pages_with_matches: 有匹配的页码列表
        - results: 匹配结果列表，每个包含:
            - page: 页码
            - context: 匹配的上下文文本
    """
    path = _validate_pdf_path(file_path)
    
    if not query or not query.strip():
        raise ValueError("搜索关键词不能为空")
    
    with fitz.open(path) as doc:
        _check_pdf_accessible(doc, file_path)
        
        total_pages = len(doc)
        page_indices = _parse_page_range(pages, total_pages)
        
        results = []
        pages_with_matches = set()
        total_matches = 0
        
        for page_idx in page_indices:
            page = doc[page_idx]
            page_text = page.get_text()
            match_positions = _find_all_query_positions(page_text, query)

            if match_positions:
                total_matches += len(match_positions)
                pages_with_matches.add(page_idx + 1)

                # 为每个匹配提取上下文
                for match_pos in match_positions:
                    if len(results) >= max_results:
                        break

                    context = _extract_context(page_text, query, match_pos, context_chars=50)

                    results.append({
                        "page": page_idx + 1,
                        "context": context,
                    })
        
        return {
            "query": query,
            "total_matches": total_matches,
            "pages_with_matches": sorted(pages_with_matches),
            "results": results,
        }


def _find_all_query_positions(text: str, query: str) -> list[int]:
    """返回查询词在文本中的全部起始位置（大小写不敏感）。"""
    lower_text = text.lower()
    lower_query = query.lower()

    positions = []
    start = 0
    while True:
        pos = lower_text.find(lower_query, start)
        if pos == -1:
            return positions
        positions.append(pos)
        start = pos + max(1, len(lower_query))


def _extract_context(text: str, query: str, match_pos: int, context_chars: int = 50) -> str:
    """从文本中提取指定匹配位置的上下文。"""
    # 计算上下文范围
    start = max(0, match_pos - context_chars)
    end = min(len(text), match_pos + len(query) + context_chars)

    # 提取上下文
    context = text[start:end].strip()

    # 添加省略号
    if start > 0:
        context = "..." + context
    if end < len(text):
        context = context + "..."

    return context


@mcp.tool()
def extract_pdf_tables(
    file_path: str,
    pages: Optional[str] = None
) -> dict:
    """
    提取PDF中的表格数据。
    
    注意：表格提取依赖PDF的结构，对于复杂或扫描版PDF可能效果不佳。
    
    Args:
        file_path: PDF文件的完整路径
        pages: 要提取的页码范围（可选，默认全部页面）
        
    Returns:
        包含以下信息的字典:
        - total_tables: 表格总数
        - tables: 表格列表，每个包含:
            - page: 页码
            - table_index: 该页中的表格索引
            - rows: 行数
            - cols: 列数
            - data: 表格数据（二维数组）
    """
    path = _validate_pdf_path(file_path)
    
    with fitz.open(path) as doc:
        _check_pdf_accessible(doc, file_path)
        
        total_pages = len(doc)
        page_indices = _parse_page_range(pages, total_pages)
        
        all_tables = []
        
        for page_idx in page_indices:
            page = doc[page_idx]
            
            # 使用PyMuPDF的表格查找功能
            try:
                tables = page.find_tables()
                
                for table_idx, table in enumerate(tables):
                    # 提取表格数据
                    table_data = table.extract()
                    
                    if table_data:
                        all_tables.append({
                            "page": page_idx + 1,
                            "table_index": table_idx,
                            "rows": len(table_data),
                            "cols": len(table_data[0]) if table_data else 0,
                            "data": table_data,
                        })
            except Exception:
                # 某些PDF可能不支持表格提取
                continue
        
        return {
            "total_tables": len(all_tables),
            "tables": all_tables,
        }


@mcp.tool()
def extract_pdf_images(
    file_path: str,
    pages: Optional[str] = None,
    min_width: int = 100,
    min_height: int = 100
) -> dict:
    """
    提取PDF中嵌入的图片。
    
    Args:
        file_path: PDF文件的完整路径
        pages: 要提取的页码范围（可选，默认全部页面）
        min_width: 最小图片宽度，过滤小图片，默认100像素
        min_height: 最小图片高度，过滤小图片，默认100像素
        
    Returns:
        包含以下信息的字典:
        - total_images: 图片总数
        - images: 图片列表，每个包含:
            - page: 页码
            - image_index: 该页中的图片索引
            - width: 宽度
            - height: 高度
            - format: 图片格式
            - image_base64: base64编码的图片数据
    """
    path = _validate_pdf_path(file_path)
    
    with fitz.open(path) as doc:
        _check_pdf_accessible(doc, file_path)
        
        total_pages = len(doc)
        page_indices = _parse_page_range(pages, total_pages)
        
        all_images = []
        
        for page_idx in page_indices:
            page = doc[page_idx]
            image_list = page.get_images(full=True)
            
            for img_idx, img_info in enumerate(image_list):
                xref = img_info[0]  # 图片的xref
                
                try:
                    # 提取图片
                    base_image = doc.extract_image(xref)
                    
                    if base_image:
                        width = base_image.get("width", 0)
                        height = base_image.get("height", 0)
                        
                        # 过滤小图片
                        if width < min_width or height < min_height:
                            continue
                        
                        image_bytes = base_image.get("image", b"")
                        image_ext = base_image.get("ext", "png")
                        
                        all_images.append({
                            "page": page_idx + 1,
                            "image_index": img_idx,
                            "width": width,
                            "height": height,
                            "format": image_ext,
                            "image_base64": base64.b64encode(image_bytes).decode("utf-8"),
                        })
                except Exception:
                    # 某些图片可能无法提取
                    continue
        
        total_images = len(all_images)

        # 限制返回的图片数量，避免数据量过大
        if total_images > 20:
            all_images = all_images[:20]
            truncated = True
        else:
            truncated = False
        
        result = {
            "total_images": total_images,
            "images": all_images,
        }
        
        if truncated:
            result["warning"] = "图片数量超过20张，仅返回前20张。请使用pages参数指定页码范围。"
        
        return result


@mcp.tool()
def get_pdf_page_info(
    file_path: str,
    page: int
) -> dict:
    """
    获取PDF指定页面的详细信息。
    
    Args:
        file_path: PDF文件的完整路径
        page: 页码（从1开始）
        
    Returns:
        包含以下信息的字典:
        - page_number: 页码
        - width: 页面宽度(点)
        - height: 页面高度(点)
        - rotation: 旋转角度
        - has_text: 是否包含文本
        - text_length: 文本长度
        - image_count: 图片数量
        - link_count: 链接数量
    """
    path = _validate_pdf_path(file_path)
    
    with fitz.open(path) as doc:
        _check_pdf_accessible(doc, file_path)
        
        total_pages = len(doc)
        page_idx = page - 1  # 转为0-based
        
        if page_idx < 0 or page_idx >= total_pages:
            raise ValueError(f"页码超出范围: {page}，总页数: {total_pages}")
        
        pg = doc[page_idx]
        rect = pg.rect
        text = pg.get_text()
        images = pg.get_images(full=True)
        links = pg.get_links()
        
        return {
            "page_number": page,
            "width": rect.width,
            "height": rect.height,
            "width_inches": round(rect.width / 72, 2),
            "height_inches": round(rect.height / 72, 2),
            "rotation": pg.rotation,
            "has_text": len(text.strip()) > 0,
            "text_length": len(text),
            "image_count": len(images),
            "link_count": len(links),
        }


def main():
    """Entry point for the PDF Reader MCP server."""
    mcp.run()


@mcp.tool()
def extract_pdf_links(
    file_path: str,
    pages: Optional[str] = None
) -> dict:
    """
    提取PDF中的所有链接（URL和内部跳转）。

    Args:
        file_path: PDF文件的完整路径
        pages: 要提取的页码范围（可选，默认全部页面）

    Returns:
        包含以下信息的字典:
        - total_links: 链接总数
        - external_links: 外部URL链接列表
        - internal_links: 内部跳转链接列表
    """
    path = _validate_pdf_path(file_path)

    with fitz.open(path) as doc:
        _check_pdf_accessible(doc, file_path)

        total_pages = len(doc)
        page_indices = _parse_page_range(pages, total_pages)

        external_links = []
        internal_links = []

        for page_idx in page_indices:
            page = doc[page_idx]
            links = page.get_links()

            for link in links:
                link_info = {
                    "page": page_idx + 1,
                }

                # 外部链接
                if link.get("uri"):
                    link_info["url"] = link["uri"]
                    link_info["type"] = "external"
                    external_links.append(link_info)
                # 内部跳转
                elif link.get("page") is not None:
                    link_info["target_page"] = link["page"] + 1  # 转为1-based
                    link_info["type"] = "internal"
                    internal_links.append(link_info)

        return {
            "total_links": len(external_links) + len(internal_links),
            "external_links": external_links,
            "internal_links": internal_links,
        }


@mcp.tool()
def get_pdf_annotations(
    file_path: str,
    pages: Optional[str] = None
) -> dict:
    """
    获取PDF中的注释（批注、高亮、下划线等）。

    Args:
        file_path: PDF文件的完整路径
        pages: 要提取的页码范围（可选，默认全部页面）

    Returns:
        包含以下信息的字典:
        - total_annotations: 注释总数
        - annotations: 注释列表，每个包含:
            - page: 页码
            - type: 注释类型
            - content: 注释内容
            - author: 作者
    """
    path = _validate_pdf_path(file_path)

    with fitz.open(path) as doc:
        _check_pdf_accessible(doc, file_path)

        total_pages = len(doc)
        page_indices = _parse_page_range(pages, total_pages)

        annotations = []

        for page_idx in page_indices:
            page = doc[page_idx]

            for annot in page.annots():
                if annot is None:
                    continue

                annot_info = {
                    "page": page_idx + 1,
                    "type": annot.type[1] if annot.type else "unknown",
                    "content": annot.info.get("content", ""),
                    "author": annot.info.get("title", ""),
                    "creation_date": annot.info.get("creationDate", ""),
                }

                # 如果是高亮/下划线等，尝试获取被标注的文本
                if annot.type[0] in [8, 9, 10, 11]:  # Highlight, Underline, Squiggly, StrikeOut
                    try:
                        quad_points = annot.vertices
                        if quad_points:
                            # 获取标注区域的文本
                            rect = fitz.Rect(quad_points[0], quad_points[2])
                            annot_info["highlighted_text"] = page.get_text("text", clip=rect).strip()
                    except Exception:
                        pass

                annotations.append(annot_info)

        return {
            "total_annotations": len(annotations),
            "annotations": annotations,
        }


@mcp.tool()
def get_pdf_text_stats(
    file_path: str,
    pages: Optional[str] = None
) -> dict:
    """
    获取PDF文本的统计信息（字数、字符数、段落数等）。

    Args:
        file_path: PDF文件的完整路径
        pages: 要统计的页码范围（可选，默认全部页面）

    Returns:
        包含以下信息的字典:
        - total_pages: 总页数
        - analyzed_pages: 分析的页数
        - total_characters: 总字符数
        - total_characters_no_space: 不含空格的字符数
        - total_words: 总词数（按空格分割）
        - total_lines: 总行数
        - total_paragraphs: 总段落数
        - avg_chars_per_page: 平均每页字符数
        - avg_words_per_page: 平均每页词数
        - is_likely_scanned: 是否可能是扫描版PDF
    """
    path = _validate_pdf_path(file_path)

    with fitz.open(path) as doc:
        _check_pdf_accessible(doc, file_path)

        total_pages = len(doc)
        page_indices = _parse_page_range(pages, total_pages)

        total_chars = 0
        total_chars_no_space = 0
        total_words = 0
        total_lines = 0
        total_paragraphs = 0

        for page_idx in page_indices:
            page = doc[page_idx]
            text = page.get_text()

            total_chars += len(text)
            total_chars_no_space += len(text.replace(" ", "").replace("\n", "").replace("\t", ""))
            total_words += len(text.split())
            total_lines += text.count("\n") + 1
            # 段落以双换行分割
            paragraphs = [p.strip() for p in text.split("\n\n") if p.strip()]
            total_paragraphs += len(paragraphs)

        analyzed_pages = len(page_indices)
        avg_chars = total_chars / analyzed_pages if analyzed_pages > 0 else 0
        avg_words = total_words / analyzed_pages if analyzed_pages > 0 else 0

        return {
            "total_pages": total_pages,
            "analyzed_pages": analyzed_pages,
            "total_characters": total_chars,
            "total_characters_no_space": total_chars_no_space,
            "total_words": total_words,
            "total_lines": total_lines,
            "total_paragraphs": total_paragraphs,
            "avg_chars_per_page": round(avg_chars, 1),
            "avg_words_per_page": round(avg_words, 1),
            "is_likely_scanned": avg_chars < 100,
        }


@mcp.tool()
def compare_pdf_pages(
    file_path: str,
    page1: int,
    page2: int
) -> dict:
    """
    比较PDF中两个页面的文本差异。

    Args:
        file_path: PDF文件的完整路径
        page1: 第一个页码（从1开始）
        page2: 第二个页码（从1开始）

    Returns:
        包含以下信息的字典:
        - page1_chars: 第一页字符数
        - page2_chars: 第二页字符数
        - common_lines: 相同的行数
        - page1_unique_lines: 仅在第一页出现的行数
        - page2_unique_lines: 仅在第二页出现的行数
        - similarity: 相似度（0-1）
    """
    path = _validate_pdf_path(file_path)

    with fitz.open(path) as doc:
        _check_pdf_accessible(doc, file_path)

        total_pages = len(doc)

        if page1 < 1 or page1 > total_pages:
            raise ValueError(f"页码1超出范围: {page1}，总页数: {total_pages}")
        if page2 < 1 or page2 > total_pages:
            raise ValueError(f"页码2超出范围: {page2}，总页数: {total_pages}")

        text1 = doc[page1 - 1].get_text()
        text2 = doc[page2 - 1].get_text()

        lines1 = set(line.strip() for line in text1.split("\n") if line.strip())
        lines2 = set(line.strip() for line in text2.split("\n") if line.strip())

        common = lines1 & lines2
        unique1 = lines1 - lines2
        unique2 = lines2 - lines1

        total_unique = len(lines1 | lines2)
        similarity = len(common) / total_unique if total_unique > 0 else 1.0

        return {
            "page1": page1,
            "page2": page2,
            "page1_chars": len(text1),
            "page2_chars": len(text2),
            "page1_lines": len(lines1),
            "page2_lines": len(lines2),
            "common_lines": len(common),
            "page1_unique_lines": len(unique1),
            "page2_unique_lines": len(unique2),
            "similarity": round(similarity, 3),
        }


if __name__ == "__main__":
    main()
