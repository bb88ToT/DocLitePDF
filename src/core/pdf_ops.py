"""Offline PDF processing engine powered by PyMuPDF (fitz) and Pillow.

Provides:
- PDF metadata inspection & first-page thumbnail rendering
- Page range parsing (supports English/Chinese punctuation)
- PDF merging (with optional per-file page ranges)
- PDF splitting (by ranges, fixed page chunks, or single pages)
- PDF compression (light, balanced, strong, and smart target-size mode)
"""

from __future__ import annotations

import io
import os
import re
import shutil
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, List, Optional, Sequence, Tuple

import pymupdf as fitz
from PIL import Image

ProgressCallback = Optional[Callable[[float, str], None]]


@dataclass
class PdfFileInfo:
    path: str
    name: str
    page_count: int
    size_bytes: int
    is_encrypted: bool = False


@dataclass
class MergeItem:
    path: str
    page_range: str = ""  # Empty means all pages


@dataclass
class OperationResult:
    op_type: str  # "merge" | "split" | "compress"
    input_files: List[str]
    output_files: List[str]
    input_size: int
    output_size: int
    page_count: int
    summary: str
    details: dict = field(default_factory=dict)


def format_size(size_bytes: int) -> str:
    """Format byte size into human-readable string."""
    if size_bytes < 0:
        return "0 B"
    if size_bytes < 1024:
        return f"{size_bytes} B"
    kb = size_bytes / 1024
    if kb < 1024:
        return f"{kb:.1f} KB"
    mb = kb / 1024
    if mb < 1024:
        return f"{mb:.2f} MB"
    gb = mb / 1024
    return f"{gb:.2f} GB"


def inspect_pdf(file_path: str) -> PdfFileInfo:
    """Read basic metadata of a PDF file without loading all pages into memory."""
    p = Path(file_path)
    if not p.exists():
        raise FileNotFoundError(f"文件不存在：{file_path}")
    if p.suffix.lower() != ".pdf":
        raise ValueError(f"仅支持 PDF 文件：{p.name}")

    size_bytes = p.stat().st_size
    try:
        with fitz.open(str(p)) as doc:
            is_encrypted = bool(doc.is_encrypted)
            if is_encrypted and not doc.authenticate(""):
                raise ValueError(f"文件已加密，暂不支持带密码的 PDF：{p.name}")
            page_count = len(doc)
    except ValueError:
        raise
    except Exception as exc:
        raise ValueError(f"无法读取 PDF 文件（可能已损坏）：{p.name} ({exc})") from exc

    if page_count <= 0:
        raise ValueError(f"PDF 文件没有有效页面：{p.name}")

    return PdfFileInfo(
        path=str(p.resolve()),
        name=p.name,
        page_count=page_count,
        size_bytes=size_bytes,
        is_encrypted=is_encrypted,
    )


def render_page_thumbnail(
    file_path: str, page_index: int = 0, max_width: int = 200, max_height: int = 260
) -> Image.Image:
    """Render a PDF page to a PIL Image thumbnail for GUI preview."""
    with fitz.open(file_path) as doc:
        if page_index < 0 or page_index >= len(doc):
            page_index = 0
        page = doc[page_index]
        rect = page.rect
        if rect.width <= 0 or rect.height <= 0:
            raise ValueError("页面尺寸无效")
        scale = min(max_width / rect.width, max_height / rect.height)
        scale = max(0.1, min(scale, 2.0))
        pix = page.get_pixmap(matrix=fitz.Matrix(scale, scale), alpha=False)
        return Image.frombytes("RGB", [pix.width, pix.height], pix.samples)


def parse_page_ranges(spec: str, total_pages: int) -> List[List[int]]:
    """Parse a 1-based page range string into groups of 0-based page indices.

    Examples (total_pages=10):
      "1-3, 5, 8-10" -> [[0, 1, 2], [4], [7, 8, 9]]
      "1-3；6-末页" -> [[0, 1, 2], [5, 6, 7, 8, 9]]
    """
    if total_pages <= 0:
        raise ValueError("PDF 总页数必须大于 0")
    cleaned = spec.strip()
    if not cleaned:
        return [list(range(total_pages))]

    # Normalize Chinese punctuation and separators
    normalized = (
        cleaned.replace("，", ",")
        .replace("；", ",")
        .replace(";", ",")
        .replace("、", ",")
        .replace("—", "-")
        .replace("–", "-")
        .replace("~", "-")
        .replace("～", "-")
        .replace("到", "-")
        .replace("至", "-")
    )

    tokens = [t.strip() for t in normalized.split(",") if t.strip()]
    if not tokens:
        raise ValueError("请输入有效的页码范围，例如：1-3, 5, 8-10")

    groups: List[List[int]] = []
    for token in tokens:
        if "-" in token:
            parts = [x.strip() for x in token.split("-")]
            if len(parts) != 2 or not parts[0] or not parts[1]:
                raise ValueError(f"页码范围格式不正确：「{token}」，正确示例：1-3")
            start = _parse_single_page(parts[0], total_pages)
            end = _parse_single_page(parts[1], total_pages)
            if start > end:
                raise ValueError(f"起始页不能大于结束页：「{token}」")
            groups.append(list(range(start - 1, end)))
        else:
            page_num = _parse_single_page(token, total_pages)
            groups.append([page_num - 1])

    return groups


def _parse_single_page(text: str, total_pages: int) -> int:
    lower = text.lower()
    if lower in ("end", "last", "末页", "最后"):
        return total_pages
    if not re.fullmatch(r"\d+", text):
        raise ValueError(f"无法识别页码：「{text}」，请输入正整数")
    val = int(text)
    if val < 1 or val > total_pages:
        raise ValueError(f"页码 {val} 超出范围（该 PDF 共 {total_pages} 页）")
    return val


def ensure_unique_path(path: Path) -> Path:
    """Avoid silently overwriting an existing output file by appending _1, _2..."""
    if not path.exists():
        return path
    stem = path.stem
    suffix = path.suffix
    parent = path.parent
    idx = 1
    while True:
        candidate = parent / f"{stem}_{idx}{suffix}"
        if not candidate.exists():
            return candidate
        idx += 1


def merge_pdfs(
    items: Sequence[MergeItem],
    output_path: str,
    overwrite: bool = False,
    on_progress: ProgressCallback = None,
) -> OperationResult:
    """Merge multiple PDF files (optionally with per-file page ranges) into one PDF."""
    if len(items) < 2:
        raise ValueError("请至少添加 2 个 PDF 文件再执行合并")

    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    if not overwrite:
        out = ensure_unique_path(out)

    total_input_size = 0
    total_pages = 0
    input_paths: List[str] = []

    merged_doc = fitz.open()
    try:
        count = len(items)
        for idx, item in enumerate(items):
            info = inspect_pdf(item.path)
            total_input_size += info.size_bytes
            input_paths.append(info.path)

            if on_progress:
                on_progress(idx / count, f"正在合并 ({idx + 1}/{count})：{info.name}")

            groups = parse_page_ranges(item.page_range, info.page_count)
            flat_pages = [p for grp in groups for p in grp]

            with fitz.open(info.path) as src:
                if item.page_range.strip():
                    for p_idx in flat_pages:
                        merged_doc.insert_pdf(src, from_page=p_idx, to_page=p_idx)
                        total_pages += 1
                else:
                    merged_doc.insert_pdf(src)
                    total_pages += len(src)

        if on_progress:
            on_progress(0.92, "正在写入合并后的 PDF...")
        merged_doc.save(str(out), garbage=3, deflate=True)
    finally:
        merged_doc.close()

    output_size = out.stat().st_size
    if on_progress:
        on_progress(1.0, "合并完成")

    return OperationResult(
        op_type="merge",
        input_files=input_paths,
        output_files=[str(out.resolve())],
        input_size=total_input_size,
        output_size=output_size,
        page_count=total_pages,
        summary=f"合并 {len(items)} 个文件 -> {out.name}（共 {total_pages} 页，{format_size(output_size)}）",
    )


def split_pdf(
    input_path: str,
    output_dir: str,
    mode: str = "ranges",  # "ranges" | "chunk" | "single"
    page_ranges: str = "",
    combine_ranges: bool = True,
    chunk_size: int = 1,
    prefix: str = "",
    on_progress: ProgressCallback = None,
) -> OperationResult:
    """Split a PDF by page ranges, fixed page chunks, or into individual pages."""
    info = inspect_pdf(input_path)
    out_dir = Path(output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    base_name = prefix.strip() or Path(info.path).stem

    # Build list of (label, page_indices)
    jobs: List[Tuple[str, List[int]]] = []
    if mode == "ranges":
        if not page_ranges.strip():
            raise ValueError("请输入需要提取的页码范围，例如：1-3, 5")
        groups = parse_page_ranges(page_ranges, info.page_count)
        if combine_ranges:
            all_pages = [p for g in groups for p in g]
            label = f"{base_name}_提取_{len(all_pages)}页"
            jobs.append((label, all_pages))
        else:
            for i, g in enumerate(groups, start=1):
                if len(g) == 1:
                    span = f"P{g[0] + 1}"
                else:
                    span = f"P{g[0] + 1}-P{g[-1] + 1}"
                jobs.append((f"{base_name}_第{i}段_{span}", g))
    elif mode == "chunk":
        if chunk_size < 1:
            raise ValueError("每份页数必须为大于等于 1 的整数")
        for start in range(0, info.page_count, chunk_size):
            end = min(start + chunk_size, info.page_count)
            pages = list(range(start, end))
            jobs.append((f"{base_name}_P{start + 1}-P{end}", pages))
    elif mode == "single":
        for p_idx in range(info.page_count):
            jobs.append((f"{base_name}_第{p_idx + 1:03d}页", [p_idx]))
    else:
        raise ValueError(f"未知的拆分模式：{mode}")

    output_files: List[str] = []
    total_output_size = 0
    exported_pages = 0

    with fitz.open(info.path) as src:
        total_jobs = len(jobs)
        for idx, (label, pages) in enumerate(jobs):
            if on_progress:
                on_progress(idx / total_jobs, f"正在导出 ({idx + 1}/{total_jobs})：{label}.pdf")
            out_path = ensure_unique_path(out_dir / f"{label}.pdf")
            new_doc = fitz.open()
            try:
                for p_idx in pages:
                    new_doc.insert_pdf(src, from_page=p_idx, to_page=p_idx)
                new_doc.save(str(out_path), garbage=3, deflate=True)
            finally:
                new_doc.close()

            output_files.append(str(out_path.resolve()))
            total_output_size += out_path.stat().st_size
            exported_pages += len(pages)

    if on_progress:
        on_progress(1.0, "拆分完成")

    return OperationResult(
        op_type="split",
        input_files=[info.path],
        output_files=output_files,
        input_size=info.size_bytes,
        output_size=total_output_size,
        page_count=exported_pages,
        summary=f"拆分 {info.name} -> 生成 {len(output_files)} 个 PDF（共导出 {exported_pages} 页）",
        details={"mode": mode, "file_count": len(output_files)},
    )


def _save_structural_optimized(
    src_path: str, dst_path: str, image_max_px: Optional[int], jpeg_quality: Optional[int]
) -> None:
    """Optimize PDF structure and optionally recompress embedded images while keeping vector text."""
    with fitz.open(src_path) as doc:
        if image_max_px is not None and jpeg_quality is not None:
            processed_xrefs = set()
            for page in doc:
                for img_info in page.get_images(full=True):
                    xref = img_info[0]
                    smask = img_info[1]
                    if xref in processed_xrefs or smask > 0:
                        continue
                    processed_xrefs.add(xref)
                    try:
                        base_img = doc.extract_image(xref)
                        raw_bytes = base_img.get("image")
                        if not raw_bytes or len(raw_bytes) < 12 * 1024:
                            continue
                        pil_img = Image.open(io.BytesIO(raw_bytes))
                        if pil_img.mode in ("RGBA", "LA", "P"):
                            continue
                        if pil_img.mode not in ("RGB", "L"):
                            pil_img = pil_img.convert("RGB")

                        w, h = pil_img.size
                        longest = max(w, h)
                        if longest > image_max_px:
                            ratio = image_max_px / float(longest)
                            new_size = (max(1, int(w * ratio)), max(1, int(h * ratio)))
                            pil_img = pil_img.resize(new_size, Image.Resampling.LANCZOS)

                        buf = io.BytesIO()
                        pil_img.save(buf, format="JPEG", quality=jpeg_quality, optimize=True)
                        new_bytes = buf.getvalue()
                        if len(new_bytes) < len(raw_bytes) * 0.92:
                            page.replace_image(xref, stream=new_bytes)
                    except Exception:
                        # Skip unusual image encodings safely
                        continue

        try:
            doc.subset_fonts()
        except Exception:
            pass
        doc.save(
            dst_path,
            garbage=4,
            deflate=True,
            clean=True,
        )


def _save_rasterized(src_path: str, dst_path: str, dpi: int, jpeg_quality: int) -> None:
    """Render each page as a compressed JPEG page for aggressive size reduction on scans."""
    out_doc = fitz.open()
    try:
        with fitz.open(src_path) as src:
            zoom = dpi / 72.0
            mat = fitz.Matrix(zoom, zoom)
            for page in src:
                pix = page.get_pixmap(matrix=mat, alpha=False)
                pil_img = Image.frombytes("RGB", [pix.width, pix.height], pix.samples)
                buf = io.BytesIO()
                pil_img.save(buf, format="JPEG", quality=jpeg_quality, optimize=True)
                rect = page.rect
                new_page = out_doc.new_page(width=rect.width, height=rect.height)
                new_page.insert_image(rect, stream=buf.getvalue())
        out_doc.save(dst_path, garbage=4, deflate=True)
    finally:
        out_doc.close()


def compress_pdf(
    input_path: str,
    output_path: str,
    mode: str = "balanced",  # "light" | "balanced" | "strong" | "target"
    target_mb: float = 2.0,
    overwrite: bool = False,
    on_progress: ProgressCallback = None,
) -> OperationResult:
    """Compress a PDF using structural optimization, image recompression, or smart target sizing."""
    info = inspect_pdf(input_path)
    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    if not overwrite:
        out = ensure_unique_path(out)

    # Ensure output path is distinct from input path
    if out.resolve() == Path(info.path).resolve():
        out = ensure_unique_path(out.with_name(f"{out.stem}_compressed.pdf"))

    if mode == "target" and target_mb <= 0.05:
        raise ValueError("目标体积必须大于 0.05 MB")

    target_bytes = int(target_mb * 1024 * 1024)
    reached_target = True
    strategy_used = ""

    with tempfile.TemporaryDirectory(prefix="doclite_cmp_") as tmp_dir:
        tmp_root = Path(tmp_dir)
        best_file: Optional[Path] = None
        best_size: int = info.size_bytes

        def evaluate_candidate(candidate_path: Path, label: str) -> int:
            nonlocal best_file, best_size, strategy_used
            sz = candidate_path.stat().st_size
            if best_file is None or sz < best_size:
                best_file = candidate_path
                best_size = sz
                strategy_used = label
            return sz

        if mode == "light":
            if on_progress:
                on_progress(0.25, "正在执行轻度无损结构压缩...")
            cand = tmp_root / "light.pdf"
            _save_structural_optimized(info.path, str(cand), image_max_px=2000, jpeg_quality=85)
            evaluate_candidate(cand, "轻度压缩（清晰优先）")

        elif mode == "balanced":
            if on_progress:
                on_progress(0.25, "正在执行均衡压缩（保留矢量文字 + 优化图像）...")
            cand = tmp_root / "balanced.pdf"
            _save_structural_optimized(info.path, str(cand), image_max_px=1400, jpeg_quality=72)
            evaluate_candidate(cand, "均衡压缩（推荐）")

        elif mode == "strong":
            if on_progress:
                on_progress(0.2, "正在执行强力图像瘦身...")
            cand1 = tmp_root / "strong_struct.pdf"
            _save_structural_optimized(info.path, str(cand1), image_max_px=1000, jpeg_quality=52)
            evaluate_candidate(cand1, "强力结构+图像压缩")

            if on_progress:
                on_progress(0.6, "正在对比深度光栅压缩效果...")
            cand2 = tmp_root / "strong_raster.pdf"
            _save_rasterized(info.path, str(cand2), dpi=105, jpeg_quality=52)
            evaluate_candidate(cand2, "强力深度瘦身（105 DPI）")

        elif mode == "target":
            # Progressive steps from highest clarity to smallest size
            steps = [
                ("light", "结构优化（高清晰度）", lambda p: _save_structural_optimized(info.path, p, 2000, 85)),
                ("balanced", "均衡压缩（文字矢量保留）", lambda p: _save_structural_optimized(info.path, p, 1400, 72)),
                ("strong_s", "强力图像重采样", lambda p: _save_structural_optimized(info.path, p, 1000, 50)),
                ("raster_120", "深度压缩（120 DPI）", lambda p: _save_rasterized(info.path, p, 120, 62)),
                ("raster_96", "深度压缩（96 DPI）", lambda p: _save_rasterized(info.path, p, 96, 50)),
                ("raster_75", "极限瘦身（75 DPI）", lambda p: _save_rasterized(info.path, p, 75, 40)),
            ]
            reached_target = info.size_bytes <= target_bytes
            if reached_target:
                # Already under target, still run light cleanup to tidy up
                if on_progress:
                    on_progress(0.3, "原文件已小于目标体积，正在执行轻度优化...")
                cand = tmp_root / "already_small.pdf"
                _save_structural_optimized(info.path, str(cand), 2000, 85)
                evaluate_candidate(cand, "已达目标体积（轻度优化）")
            else:
                for idx, (tag, label, runner) in enumerate(steps):
                    if on_progress:
                        on_progress(
                            (idx + 0.2) / len(steps),
                            f"目标 ≤ {target_mb:.2f} MB：正在尝试第 {idx + 1} 档（{label}）...",
                        )
                    cand = tmp_root / f"{tag}.pdf"
                    runner(str(cand))
                    sz = evaluate_candidate(cand, label)
                    if sz <= target_bytes:
                        reached_target = True
                        break
        else:
            raise ValueError(f"未知的压缩模式：{mode}")

        if on_progress:
            on_progress(0.92, "正在保存最优压缩结果...")

        # Never output a file larger than the original
        if best_file is not None and best_size < info.size_bytes:
            shutil.copy2(best_file, out)
        else:
            shutil.copy2(info.path, out)
            best_size = info.size_bytes
            strategy_used = "原文件已是最简状态（无损保留原样）"

    output_size = out.stat().st_size
    saved_bytes = max(0, info.size_bytes - output_size)
    ratio = (saved_bytes / info.size_bytes * 100.0) if info.size_bytes > 0 else 0.0

    if on_progress:
        on_progress(1.0, "压缩完成")

    target_note = ""
    if mode == "target":
        if reached_target and output_size <= target_bytes:
            target_note = f"（已达成 ≤ {target_mb:.2f} MB 目标）"
        else:
            target_note = f"（已尽力压缩至最小，略高于 {target_mb:.2f} MB 目标）"

    summary = (
        f"压缩 {info.name}：{format_size(info.size_bytes)} -> {format_size(output_size)}"
        f"（减少 {ratio:.1f}%）{target_note}"
    )

    return OperationResult(
        op_type="compress",
        input_files=[info.path],
        output_files=[str(out.resolve())],
        input_size=info.size_bytes,
        output_size=output_size,
        page_count=info.page_count,
        summary=summary,
        details={
            "mode": mode,
            "strategy": strategy_used,
            "ratio": round(ratio, 1),
            "reached_target": reached_target,
            "target_mb": target_mb,
        },
    )
