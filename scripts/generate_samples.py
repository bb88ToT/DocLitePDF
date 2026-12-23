"""Generate realistic sample PDF files for testing and first-time demos.

Produces 3 files in ./samples/:
1. 01_个人求职简历_样例.pdf (2 pages, clean vector document)
2. 02_成绩单与获奖证书扫描件_样例.pdf (4 pages, high-res embedded images ~2-3 MB to showcase compression)
3. 03_课程结课报告_样例.pdf (3 pages, mixed text + diagram)
"""

from __future__ import annotations

import io
import random
from pathlib import Path
from typing import Optional

import pymupdf as fitz
from PIL import Image, ImageDraw


def _find_cn_font() -> Optional[str]:
    candidates = [
        Path(r"C:\Windows\Fonts\msyh.ttc"),
        Path(r"C:\Windows\Fonts\simhei.ttf"),
        Path(r"C:\Windows\Fonts\simsun.ttc"),
    ]
    for c in candidates:
        if c.exists():
            return str(c)
    return None


def _draw_text(page: fitz.Page, pos: tuple[float, float], text: str, fontsize: float, color=(0.1, 0.14, 0.22), fontfile: Optional[str] = None) -> None:
    if fontfile:
        page.insert_text(pos, text, fontsize=fontsize, fontname="cnfont", fontfile=fontfile, color=color)
    else:
        page.insert_text(pos, text, fontsize=fontsize, fontname="china-s", color=color)


def _make_scan_image(width: int, height: int, seed: int, accent_rgb: tuple[int, int, int]) -> bytes:
    """Create a high-resolution simulated scanned certificate/transcript PNG (large byte size for realistic compression demos)."""
    rng = random.Random(seed)
    img = Image.new("RGB", (width, height), (249, 248, 244))
    draw = ImageDraw.Draw(img)

    # Subtle paper texture noise so PNG is realistic (~500-700 KB per page)
    pixels = img.load()
    for y in range(0, height, 3):
        for x in range(0, width, 3):
            delta = rng.randint(-10, 10)
            r = max(0, min(255, 245 + delta))
            g = max(0, min(255, 244 + delta))
            b = max(0, min(255, 238 + delta))
            pixels[x, y] = (r, g, b)

    # Outer double border like an official certificate/transcript
    draw.rectangle([48, 48, width - 48, height - 48], outline=accent_rgb, width=8)
    draw.rectangle([68, 68, width - 68, height - 68], outline=accent_rgb, width=3)

    # Header banner
    draw.rectangle([110, 120, width - 110, 220], fill=accent_rgb)

    # Simulated table rows / text bars
    for row in range(12):
        y = 290 + row * 95
        draw.rectangle([120, y, width - 120, y + 2], fill=(205, 210, 220))
        bar_w = rng.randint(360, width - 360)
        draw.rectangle([140, y + 28, 140 + bar_w, y + 52], fill=(70, 82, 102))
        draw.rectangle([width - 310, y + 28, width - 150, y + 52], fill=(110, 125, 145))

    # Official red stamp circle in bottom-right
    cx, cy, rad = width - 250, height - 250, 110
    draw.ellipse([cx - rad, cy - rad, cx + rad, cy + rad], outline=(205, 42, 42), width=10)
    draw.ellipse([cx - rad + 22, cy - rad + 22, cx + rad - 22, cy + rad - 22], outline=(205, 42, 42), width=3)

    buf = io.BytesIO()
    # Save as PNG (uncompressed scan style) so compression gains are genuine and visible
    img.save(buf, format="PNG")
    return buf.getvalue()


def _create_resume_sample(out_path: Path, fontfile: Optional[str]) -> None:
    doc = fitz.open()
    for p_idx in range(2):
        page = doc.new_page(width=595, height=842)
        page.draw_rect(fitz.Rect(0, 0, 595, 110), color=None, fill=(0.14, 0.38, 0.92))
        if p_idx == 0:
            _draw_text(page, (46, 52), "个人求职简历（演示样例）", 24, color=(1, 1, 1), fontfile=fontfile)
            _draw_text(page, (46, 82), "河北金融学院 · 应届毕业生 · 网申材料合并测试文档", 12, color=(0.88, 0.93, 1.0), fontfile=fontfile)
            lines = [
                "一、基本信息",
                "姓名：示例同学    专业：商务英语 / 经管方向    求职意向：外贸业务 / 运营专员",
                "",
                "二、教育背景",
                "2023.09 - 2027.06  河北金融学院  本科  主修国际贸易实务、商务写作、创新创业管理",
                "",
                "三、实习与校园项目经历",
                "1. 某跨境电商公司实习生：协助整理海外客户询盘文档与报价单，缩短响应时间 35%。",
                "2. 校园创新项目：针对网申 PDF 大小限制与合并痛点，设计并交付轻页 PDF 离线工具。",
            ]
        else:
            _draw_text(page, (46, 52), "个人求职简历 · 附页（第 2 页）", 20, color=(1, 1, 1), fontfile=fontfile)
            lines = [
                "四、技能与证书",
                "• 语言能力：英语专业四级 / BEC 中级 / 熟练撰写英文商务函电",
                "• 办公软件：熟练使用 Excel 数据透视、PPT 汇报、PDF 文档排版",
                "",
                "五、自我评价",
                "具备良好的沟通表达与跨团队协作能力，注重流程效率与数据细节。",
            ]
        y = 160
        for line in lines:
            is_heading = line.startswith(("一、", "二、", "三、", "四、", "五、"))
            _draw_text(
                page,
                (46, y),
                line,
                14 if is_heading else 11.5,
                color=(0.12, 0.32, 0.78) if is_heading else (0.18, 0.22, 0.3),
                fontfile=fontfile,
            )
            y += 28 if is_heading else 24
    doc.subset_fonts()
    doc.save(str(out_path), garbage=4, deflate=True)
    doc.close()


def _create_scan_sample(out_path: Path, fontfile: Optional[str]) -> None:
    doc = fitz.open()
    titles = [
        ("本科成绩单扫描件（第 1 页）", (37, 99, 235)),
        ("英语等级考试证书扫描件（第 2 页）", (21, 128, 61)),
        ("校级奖学金荣誉证书扫描件（第 3 页）", (180, 83, 9)),
        ("企业实习证明扫描件（第 4 页）", (124, 58, 237)),
    ]
    for idx, (title, rgb) in enumerate(titles):
        page = doc.new_page(width=595, height=842)
        img_bytes = _make_scan_image(1240, 1754, seed=100 + idx, accent_rgb=rgb)
        page.insert_image(fitz.Rect(20, 20, 575, 822), stream=img_bytes)
        _draw_text(page, (75, 112), title, 18, color=(1, 1, 1), fontfile=fontfile)
    doc.subset_fonts()
    doc.save(str(out_path), garbage=3, deflate=True)
    doc.close()


def _create_report_sample(out_path: Path, fontfile: Optional[str]) -> None:
    doc = fitz.open()
    sections = [
        ("课程结课报告 · 封面（样例）", "《创新创业管理》期末实训演示文档 · 共 3 页"),
        ("正文第一部分：用户痛点分析", "高校学生在学习通提交材料与企业网申时，常遇到 PDF 过大或需合并多份证明的问题。"),
        ("正文第二部分：方案总结", "通过离线工具实现合并、拆分、目标体积智能压缩与本地记录留存，兼顾隐私与效率。"),
    ]
    for idx, (heading, body) in enumerate(sections, start=1):
        page = doc.new_page(width=595, height=842)
        _draw_text(page, (50, 90), heading, 20, color=(0.1, 0.25, 0.55), fontfile=fontfile)
        _draw_text(page, (50, 145), body, 12, color=(0.2, 0.24, 0.3), fontfile=fontfile)
        _draw_text(page, (50, 790), f"第 {idx} 页 / 共 3 页 — DocLite PDF 演示样例", 10, color=(0.5, 0.55, 0.62), fontfile=fontfile)
    doc.subset_fonts()
    doc.save(str(out_path), garbage=4, deflate=True)
    doc.close()


def generate_all_samples(target_dir: Path) -> list[Path]:
    target_dir.mkdir(parents=True, exist_ok=True)
    fontfile = _find_cn_font()
    f1 = target_dir / "01_个人求职简历_样例.pdf"
    f2 = target_dir / "02_成绩单与获奖证书扫描件_样例.pdf"
    f3 = target_dir / "03_课程结课报告_样例.pdf"

    _create_resume_sample(f1, fontfile)
    _create_scan_sample(f2, fontfile)
    _create_report_sample(f3, fontfile)
    return [f1, f2, f3]


if __name__ == "__main__":
    out_dir = Path(__file__).resolve().parents[1] / "samples"
    created = generate_all_samples(out_dir)
    for p in created:
        print(f"Generated: {p.name} ({p.stat().st_size / 1024:.1f} KB)")
