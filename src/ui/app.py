"""Main desktop GUI application for DocLite PDF (轻页 PDF)."""

from __future__ import annotations

import os
import subprocess
import sys
import threading
from pathlib import Path
from tkinter import filedialog, messagebox
from typing import Callable, Dict, List, Optional

import customtkinter as ctk

from src import __app_en_name__, __app_name__, __version__
from src.core.pdf_ops import (
    MergeItem,
    OperationResult,
    PdfFileInfo,
    compress_pdf,
    format_size,
    inspect_pdf,
    merge_pdfs,
    render_page_thumbnail,
    split_pdf,
)
from src.core.storage import StateManager, get_app_base_dir
from src.ui.theme import COLORS, FONT_FAMILY


def open_path_in_os(target_path: str) -> None:
    """Open a file or directory using Windows default handler."""
    p = Path(target_path)
    if not p.exists():
        messagebox.showwarning("路径不存在", f"找不到目标文件或目录：\n{target_path}")
        return
    try:
        if sys.platform.startswith("win"):
            os.startfile(str(p))  # type: ignore[attr-defined]
        elif sys.platform == "darwin":
            subprocess.Popen(["open", str(p)])
        else:
            subprocess.Popen(["xdg-open", str(p)])
    except Exception as exc:
        messagebox.showerror("打开失败", f"无法打开目标路径：{exc}")


def reveal_in_explorer(file_path: str) -> None:
    """Highlight a file in Windows File Explorer."""
    p = Path(file_path)
    if not p.exists():
        if p.parent.exists():
            open_path_in_os(str(p.parent))
        else:
            messagebox.showwarning("路径不存在", f"找不到文件：{file_path}")
        return
    try:
        if sys.platform.startswith("win"):
            subprocess.Popen(["explorer", "/select,", str(p.resolve())])
        else:
            open_path_in_os(str(p.parent))
    except Exception:
        open_path_in_os(str(p.parent))


class DocLiteApp(ctk.CTk):
    """Main window with sidebar navigation and 4 workspaces: Merge, Split, Compress, History."""

    def __init__(self) -> None:
        super().__init__()
        self.state_mgr = StateManager()
        self.app_state = self.state_mgr.state

        ctk.set_appearance_mode(self.app_state.appearance_mode or "Light")
        ctk.set_default_color_theme("blue")

        self.title(f"{__app_name__} ({__app_en_name__} v{__version__}) — 离线 PDF 合并 / 拆分 / 压缩工具")
        self.geometry("1120x740")
        self.minsize(980, 650)
        self.configure(fg_color=COLORS["bg_app"])

        # Runtime state
        self._busy = False
        self._merge_rows: List[Dict] = []  # [{info: PdfFileInfo, range_var: StringVar}]
        self._split_info: Optional[PdfFileInfo] = None
        self._compress_info: Optional[PdfFileInfo] = None
        self._thumb_refs: Dict[str, ctk.CTkImage] = {}
        self._last_compress_result: Optional[OperationResult] = None

        self._build_layout()
        self._restore_workspace()
        self.protocol("WM_DELETE_WINDOW", self._on_close)

    # ------------------------------------------------------------------
    # Fonts helper
    # ------------------------------------------------------------------
    def _font(self, size: int = 13, bold: bool = False) -> ctk.CTkFont:
        return ctk.CTkFont(family=FONT_FAMILY, size=size, weight="bold" if bold else "normal")

    # ------------------------------------------------------------------
    # Layout skeleton
    # ------------------------------------------------------------------
    def _build_layout(self) -> None:
        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(0, weight=1)

        # Sidebar
        self.sidebar = ctk.CTkFrame(
            self,
            width=232,
            corner_radius=0,
            fg_color=COLORS["bg_sidebar"],
            border_width=1,
            border_color=COLORS["border"],
        )
        self.sidebar.grid(row=0, column=0, rowspan=2, sticky="nsew")
        self.sidebar.grid_propagate(False)
        self._build_sidebar()

        # Content container
        self.content_holder = ctk.CTkFrame(self, fg_color="transparent", corner_radius=0)
        self.content_holder.grid(row=0, column=1, sticky="nsew", padx=22, pady=(18, 8))
        self.content_holder.grid_columnconfigure(0, weight=1)
        self.content_holder.grid_rowconfigure(0, weight=1)

        self.views: Dict[str, ctk.CTkFrame] = {
            "merge": self._build_merge_view(),
            "split": self._build_split_view(),
            "compress": self._build_compress_view(),
            "history": self._build_history_view(),
        }

        # Bottom status bar
        self._build_status_bar()

        self._switch_tab("merge")

    def _build_sidebar(self) -> None:
        # Brand area
        brand = ctk.CTkFrame(self.sidebar, fg_color="transparent")
        brand.pack(fill="x", padx=16, pady=(16, 10))

        title_row = ctk.CTkFrame(brand, fg_color="transparent")
        title_row.pack(fill="x")
        badge = ctk.CTkLabel(
            title_row,
            text="PDF",
            width=36,
            height=26,
            corner_radius=7,
            fg_color=COLORS["accent"],
            text_color="#FFFFFF",
            font=self._font(11, bold=True),
        )
        badge.pack(side="left")

        ctk.CTkLabel(
            title_row,
            text=f" {__app_name__}",
            font=self._font(18, bold=True),
            text_color=COLORS["text_primary"],
        ).pack(side="left", padx=(6, 0))

        ctk.CTkLabel(
            brand,
            text="100% 离线 · 零会员 · 不传云端",
            font=self._font(11),
            text_color=COLORS["text_secondary"],
            anchor="w",
        ).pack(fill="x", pady=(4, 0))

        # Navigation buttons
        nav_frame = ctk.CTkFrame(self.sidebar, fg_color="transparent")
        nav_frame.pack(fill="x", padx=12, pady=4)

        self.nav_buttons: Dict[str, ctk.CTkButton] = {}
        nav_items = [
            ("merge", "合并 PDF", "多份文件按序拼合"),
            ("split", "拆分 PDF", "按页提取或均分"),
            ("compress", "压缩 PDF", "瘦身 / 目标体积"),
            ("history", "处理历史", "本地留存与回溯"),
        ]
        for key, label, _desc in nav_items:
            btn = ctk.CTkButton(
                nav_frame,
                text=f"  {label}",
                anchor="w",
                height=38,
                corner_radius=9,
                font=self._font(13, bold=True),
                fg_color="transparent",
                text_color=COLORS["text_primary"],
                hover_color=COLORS["bg_subtle"],
                command=lambda k=key: self._switch_tab(k),
            )
            btn.pack(fill="x", pady=3)
            self.nav_buttons[key] = btn

        # Spacer
        ctk.CTkFrame(self.sidebar, fg_color="transparent").pack(fill="both", expand=True)

        # Quick demo samples button
        demo_card = ctk.CTkFrame(
            self.sidebar,
            corner_radius=10,
            fg_color=COLORS["bg_subtle"],
        )
        demo_card.pack(fill="x", padx=12, pady=(0, 8))
        ctk.CTkLabel(
            demo_card,
            text="内置演示样例（10 秒体验）",
            font=self._font(11, bold=True),
            text_color=COLORS["text_primary"],
            anchor="w",
        ).pack(fill="x", padx=10, pady=(8, 4))
        ctk.CTkButton(
            demo_card,
            text="一键载入演示样例",
            height=30,
            corner_radius=7,
            font=self._font(12, bold=True),
            fg_color=COLORS["accent"],
            hover_color=COLORS["accent_hover"],
            command=self._load_demo_samples,
        ).pack(fill="x", padx=10, pady=(0, 8))

        # Output folder box
        out_card = ctk.CTkFrame(
            self.sidebar,
            corner_radius=10,
            fg_color=COLORS["bg_subtle"],
        )
        out_card.pack(fill="x", padx=12, pady=(0, 8))

        ctk.CTkLabel(
            out_card,
            text="默认输出目录",
            font=self._font(11, bold=True),
            text_color=COLORS["text_secondary"],
            anchor="w",
        ).pack(fill="x", padx=10, pady=(8, 2))

        self.output_dir_label = ctk.CTkLabel(
            out_card,
            text="",
            font=self._font(10),
            text_color=COLORS["text_primary"],
            anchor="w",
            wraplength=184,
            justify="left",
        )
        self.output_dir_label.pack(fill="x", padx=10, pady=(0, 6))

        out_btns = ctk.CTkFrame(out_card, fg_color="transparent")
        out_btns.pack(fill="x", padx=10, pady=(0, 8))
        ctk.CTkButton(
            out_btns,
            text="更改",
            width=82,
            height=26,
            corner_radius=6,
            font=self._font(11),
            fg_color=COLORS["bg_card"],
            text_color=COLORS["text_primary"],
            hover_color=COLORS["border"],
            command=self._choose_output_dir,
        ).pack(side="left", padx=(0, 6))
        ctk.CTkButton(
            out_btns,
            text="打开目录",
            width=92,
            height=26,
            corner_radius=6,
            font=self._font(11),
            fg_color=COLORS["bg_card"],
            text_color=COLORS["text_primary"],
            hover_color=COLORS["border"],
            command=lambda: open_path_in_os(self.app_state.output_dir),
        ).pack(side="left")

        # Theme switch & version
        footer = ctk.CTkFrame(self.sidebar, fg_color="transparent")
        footer.pack(fill="x", padx=14, pady=(2, 12))
        self.theme_switch = ctk.CTkSwitch(
            footer,
            text="深色模式",
            font=self._font(12),
            text_color=COLORS["text_secondary"],
            command=self._toggle_theme,
        )
        if self.app_state.appearance_mode == "Dark":
            self.theme_switch.select()
        self.theme_switch.pack(side="left")

        ctk.CTkLabel(
            footer,
            text=f"v{__version__}",
            font=self._font(11),
            text_color=COLORS["text_secondary"],
        ).pack(side="right")

    def _build_status_bar(self) -> None:
        bar = ctk.CTkFrame(
            self,
            height=46,
            corner_radius=12,
            fg_color=COLORS["bg_card"],
            border_width=1,
            border_color=COLORS["border"],
        )
        bar.grid(row=1, column=1, sticky="ew", padx=22, pady=(0, 14))
        bar.grid_propagate(False)

        self.status_label = ctk.CTkLabel(
            bar,
            text="就绪 · 所有 PDF 处理均在本地离线完成，文件不上传任何服务器",
            font=self._font(12),
            text_color=COLORS["text_secondary"],
            anchor="w",
        )
        self.status_label.pack(side="left", fill="x", expand=True, padx=14)

        self.progress_bar = ctk.CTkProgressBar(bar, width=190, height=10, corner_radius=5)
        self.progress_bar.set(0)
        self.progress_bar.pack(side="right", padx=14)

    def _switch_tab(self, tab_key: str) -> None:
        for key, frame in self.views.items():
            if key == tab_key:
                frame.grid(row=0, column=0, sticky="nsew")
            else:
                frame.grid_forget()

        for key, btn in self.nav_buttons.items():
            if key == tab_key:
                btn.configure(fg_color=COLORS["accent_soft"], text_color=COLORS["accent"])
            else:
                btn.configure(fg_color="transparent", text_color=COLORS["text_primary"])

        if tab_key == "history":
            self._render_history_list()

    # ------------------------------------------------------------------
    # View 1: Merge PDF
    # ------------------------------------------------------------------
    def _build_merge_view(self) -> ctk.CTkFrame:
        view = ctk.CTkFrame(self.content_holder, fg_color="transparent")
        view.grid_columnconfigure(0, weight=1)
        view.grid_rowconfigure(2, weight=1)

        # Header
        header = ctk.CTkFrame(view, fg_color="transparent")
        header.grid(row=0, column=0, sticky="ew", pady=(0, 12))
        ctk.CTkLabel(
            header,
            text="合并 PDF",
            font=self._font(22, bold=True),
            text_color=COLORS["text_primary"],
            anchor="w",
        ).pack(fill="x")
        ctk.CTkLabel(
            header,
            text="将简历、成绩单、证书扫描件或多份课程报告按顺序合并为一份完整 PDF；支持单独指定每份文件的页码范围。",
            font=self._font(12),
            text_color=COLORS["text_secondary"],
            anchor="w",
        ).pack(fill="x", pady=(3, 0))

        # Toolbar
        toolbar = ctk.CTkFrame(
            view,
            corner_radius=12,
            fg_color=COLORS["bg_card"],
            border_width=1,
            border_color=COLORS["border"],
        )
        toolbar.grid(row=1, column=0, sticky="ew", pady=(0, 12))

        ctk.CTkButton(
            toolbar,
            text="+ 添加 PDF 文件",
            height=36,
            corner_radius=8,
            font=self._font(13, bold=True),
            fg_color=COLORS["accent"],
            hover_color=COLORS["accent_hover"],
            command=self._merge_add_files,
        ).pack(side="left", padx=(14, 8), pady=10)

        ctk.CTkButton(
            toolbar,
            text="清空队列",
            height=36,
            width=96,
            corner_radius=8,
            font=self._font(12),
            fg_color=COLORS["bg_subtle"],
            text_color=COLORS["text_primary"],
            hover_color=COLORS["border"],
            command=self._merge_clear,
        ).pack(side="left", padx=4, pady=10)

        self.merge_stats_label = ctk.CTkLabel(
            toolbar,
            text="当前队列：0 个文件",
            font=self._font(12),
            text_color=COLORS["text_secondary"],
        )
        self.merge_stats_label.pack(side="right", padx=16)

        # Scrollable queue list
        list_card = ctk.CTkFrame(
            view,
            corner_radius=12,
            fg_color=COLORS["bg_card"],
            border_width=1,
            border_color=COLORS["border"],
        )
        list_card.grid(row=2, column=0, sticky="nsew", pady=(0, 12))
        list_card.grid_columnconfigure(0, weight=1)
        list_card.grid_rowconfigure(1, weight=1)

        # Table header
        th = ctk.CTkFrame(list_card, fg_color=COLORS["bg_subtle"], corner_radius=8, height=34)
        th.grid(row=0, column=0, sticky="ew", padx=10, pady=(10, 4))
        ctk.CTkLabel(th, text="顺序", width=52, font=self._font(12, bold=True), text_color=COLORS["text_secondary"]).pack(side="left", padx=(8, 4))
        ctk.CTkLabel(th, text="文件信息（名称 / 页数 / 大小）", font=self._font(12, bold=True), text_color=COLORS["text_secondary"], anchor="w").pack(side="left", fill="x", expand=True, padx=6)
        ctk.CTkLabel(th, text="页码范围（可选）", width=136, font=self._font(12, bold=True), text_color=COLORS["text_secondary"]).pack(side="left", padx=6)
        ctk.CTkLabel(th, text="排序与移除", width=116, font=self._font(12, bold=True), text_color=COLORS["text_secondary"]).pack(side="right", padx=(6, 10))

        self.merge_scroll = ctk.CTkScrollableFrame(list_card, fg_color="transparent")
        self.merge_scroll.grid(row=1, column=0, sticky="nsew", padx=8, pady=(0, 8))

        # Bottom execution bar
        exec_card = ctk.CTkFrame(
            view,
            corner_radius=12,
            fg_color=COLORS["bg_card"],
            border_width=1,
            border_color=COLORS["border"],
        )
        exec_card.grid(row=3, column=0, sticky="ew")

        ctk.CTkLabel(
            exec_card,
            text="输出文件名：",
            font=self._font(13, bold=True),
            text_color=COLORS["text_primary"],
        ).pack(side="left", padx=(14, 6), pady=12)

        self.merge_name_var = ctk.StringVar(value=self.app_state.merge_output_name or "合并文档.pdf")
        self.merge_name_entry = ctk.CTkEntry(
            exec_card,
            textvariable=self.merge_name_var,
            width=260,
            height=36,
            corner_radius=8,
            font=self._font(13),
        )
        self.merge_name_entry.pack(side="left", padx=(0, 12), pady=12)

        self.merge_run_btn = ctk.CTkButton(
            exec_card,
            text="开始合并 PDF",
            width=160,
            height=38,
            corner_radius=9,
            font=self._font(14, bold=True),
            fg_color=COLORS["accent"],
            hover_color=COLORS["accent_hover"],
            command=self._run_merge,
        )
        self.merge_run_btn.pack(side="right", padx=14, pady=10)

        return view

    def _merge_add_files(self) -> None:
        paths = filedialog.askopenfilenames(
            title="选择要合并的 PDF 文件",
            filetypes=[("PDF 文件", "*.pdf")],
        )
        if not paths:
            return
        self._append_merge_paths(list(paths))

    def _append_merge_paths(self, paths: List[str]) -> None:
        errors = []
        added = 0
        for p in paths:
            try:
                info = inspect_pdf(p)
                self._merge_rows.append({"info": info, "range_var": ctk.StringVar(value="")})
                added += 1
            except Exception as exc:
                errors.append(str(exc))
        self._render_merge_list()
        self._persist_merge_state()
        if added:
            self._set_status(f"已添加 {added} 个 PDF 到合并队列")
        if errors:
            messagebox.showwarning("部分文件无法读取", "\n".join(errors[:5]))

    def _merge_clear(self) -> None:
        self._merge_rows.clear()
        self._render_merge_list()
        self._persist_merge_state()
        self._set_status("已清空合并队列")

    def _merge_move(self, index: int, delta: int) -> None:
        new_idx = index + delta
        if 0 <= new_idx < len(self._merge_rows):
            self._merge_rows[index], self._merge_rows[new_idx] = (
                self._merge_rows[new_idx],
                self._merge_rows[index],
            )
            self._render_merge_list()
            self._persist_merge_state()

    def _merge_remove(self, index: int) -> None:
        if 0 <= index < len(self._merge_rows):
            self._merge_rows.pop(index)
            self._render_merge_list()
            self._persist_merge_state()

    def _render_merge_list(self) -> None:
        for w in self.merge_scroll.winfo_children():
            w.destroy()

        if not self._merge_rows:
            empty = ctk.CTkFrame(self.merge_scroll, fg_color="transparent")
            empty.pack(fill="both", expand=True, pady=56)
            ctk.CTkLabel(
                empty,
                text="暂无待合并的 PDF 文件",
                font=self._font(15, bold=True),
                text_color=COLORS["text_secondary"],
            ).pack()
            ctk.CTkLabel(
                empty,
                text="点击上方「+ 添加 PDF 文件」，或点击左侧「一键载入演示样例」快速体验",
                font=self._font(12),
                text_color=COLORS["text_secondary"],
            ).pack(pady=(6, 0))
            self.merge_stats_label.configure(text="当前队列：0 个文件")
            return

        total_pages = sum(r["info"].page_count for r in self._merge_rows)
        total_size = sum(r["info"].size_bytes for r in self._merge_rows)
        self.merge_stats_label.configure(
            text=f"共 {len(self._merge_rows)} 个文件 · 合计 {total_pages} 页 · 原体积 {format_size(total_size)}"
        )

        for idx, row in enumerate(self._merge_rows):
            info: PdfFileInfo = row["info"]
            item_frame = ctk.CTkFrame(
                self.merge_scroll,
                corner_radius=10,
                fg_color=COLORS["bg_subtle"],
            )
            item_frame.pack(fill="x", pady=4, padx=2)

            ctk.CTkLabel(
                item_frame,
                text=f"#{idx + 1}",
                width=42,
                height=26,
                corner_radius=6,
                fg_color=COLORS["accent_soft"],
                text_color=COLORS["accent"],
                font=self._font(12, bold=True),
            ).pack(side="left", padx=(10, 10), pady=10)

            meta = ctk.CTkFrame(item_frame, fg_color="transparent")
            meta.pack(side="left", fill="x", expand=True, pady=6)
            ctk.CTkLabel(
                meta,
                text=info.name,
                font=self._font(13, bold=True),
                text_color=COLORS["text_primary"],
                anchor="w",
            ).pack(fill="x")
            ctk.CTkLabel(
                meta,
                text=f"{info.page_count} 页 · {format_size(info.size_bytes)} · {Path(info.path).parent}",
                font=self._font(11),
                text_color=COLORS["text_secondary"],
                anchor="w",
            ).pack(fill="x")

            range_entry = ctk.CTkEntry(
                item_frame,
                placeholder_text="全部（如 1-3）",
                width=128,
                height=30,
                corner_radius=7,
                font=self._font(12),
            )
            saved_rng = row["range_var"].get().strip()
            if saved_rng:
                range_entry.insert(0, saved_rng)
            range_entry.pack(side="left", padx=8)

            def _sync_range(_e, r=row, entry=range_entry):
                r["range_var"].set(entry.get().strip())
                self._persist_merge_state()

            range_entry.bind("<KeyRelease>", lambda e, r=row, entry=range_entry: r["range_var"].set(entry.get().strip()))
            range_entry.bind("<FocusOut>", _sync_range)

            ops = ctk.CTkFrame(item_frame, fg_color="transparent")
            ops.pack(side="right", padx=(4, 10))
            ctk.CTkButton(
                ops,
                text="↑",
                width=30,
                height=28,
                corner_radius=6,
                font=self._font(12, bold=True),
                fg_color=COLORS["bg_card"],
                text_color=COLORS["text_primary"],
                hover_color=COLORS["border"],
                state="normal" if idx > 0 else "disabled",
                command=lambda i=idx: self._merge_move(i, -1),
            ).pack(side="left", padx=2)
            ctk.CTkButton(
                ops,
                text="↓",
                width=30,
                height=28,
                corner_radius=6,
                font=self._font(12, bold=True),
                fg_color=COLORS["bg_card"],
                text_color=COLORS["text_primary"],
                hover_color=COLORS["border"],
                state="normal" if idx < len(self._merge_rows) - 1 else "disabled",
                command=lambda i=idx: self._merge_move(i, 1),
            ).pack(side="left", padx=2)
            ctk.CTkButton(
                ops,
                text="✕",
                width=30,
                height=28,
                corner_radius=6,
                font=self._font(12, bold=True),
                fg_color=COLORS["danger"],
                hover_color=COLORS["danger_hover"],
                text_color="#FFFFFF",
                command=lambda i=idx: self._merge_remove(i),
            ).pack(side="left", padx=(4, 0))

    def _persist_merge_state(self) -> None:
        self.app_state.merge_items = [
            {"path": r["info"].path, "page_range": r["range_var"].get().strip()}
            for r in self._merge_rows
        ]
        self.app_state.merge_output_name = self.merge_name_var.get().strip() or "合并文档.pdf"
        self.state_mgr.save()

    def _run_merge(self) -> None:
        if len(self._merge_rows) < 2:
            messagebox.showinfo("提示", "请至少添加 2 个 PDF 文件后再执行合并。")
            return
        self._persist_merge_state()
        out_name = self.merge_name_var.get().strip() or "合并文档.pdf"
        if not out_name.lower().endswith(".pdf"):
            out_name += ".pdf"
        output_path = str(Path(self.app_state.output_dir) / out_name)
        items = [
            MergeItem(path=r["info"].path, page_range=r["range_var"].get().strip())
            for r in self._merge_rows
        ]

        def worker(on_prog: Callable[[float, str], None]) -> OperationResult:
            return merge_pdfs(items, output_path=output_path, on_progress=on_prog)

        def on_done(res: OperationResult) -> None:
            self._record_result(res)
            if messagebox.askyesno(
                "合并完成",
                f"{res.summary}\n\n输出路径：\n{res.output_files[0]}\n\n是否立即打开输出文件所在文件夹？",
            ):
                reveal_in_explorer(res.output_files[0])

        self._run_async(worker, on_done)

    # ------------------------------------------------------------------
    # View 2: Split PDF
    # ------------------------------------------------------------------
    def _build_split_view(self) -> ctk.CTkFrame:
        view = ctk.CTkFrame(self.content_holder, fg_color="transparent")
        view.grid_columnconfigure(0, weight=3)
        view.grid_columnconfigure(1, weight=2)
        view.grid_rowconfigure(1, weight=1)

        header = ctk.CTkFrame(view, fg_color="transparent")
        header.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, 12))
        ctk.CTkLabel(
            header,
            text="拆分 PDF",
            font=self._font(22, bold=True),
            text_color=COLORS["text_primary"],
            anchor="w",
        ).pack(fill="x")
        ctk.CTkLabel(
            header,
            text="从长文档或整本扫描件中按页码提取指定页，或按每 N 页均分、逐页拆分为多个独立 PDF。",
            font=self._font(12),
            text_color=COLORS["text_secondary"],
            anchor="w",
        ).pack(fill="x", pady=(3, 0))

        # Left panel: picker + options
        left = ctk.CTkFrame(
            view,
            corner_radius=12,
            fg_color=COLORS["bg_card"],
            border_width=1,
            border_color=COLORS["border"],
        )
        left.grid(row=1, column=0, sticky="nsew", padx=(0, 12))

        file_row = ctk.CTkFrame(left, fg_color=COLORS["bg_subtle"], corner_radius=10)
        file_row.pack(fill="x", padx=16, pady=(16, 14))
        self.split_file_label = ctk.CTkLabel(
            file_row,
            text="尚未选择 PDF 文件",
            font=self._font(13, bold=True),
            text_color=COLORS["text_primary"],
            anchor="w",
        )
        self.split_file_label.pack(side="left", fill="x", expand=True, padx=12, pady=12)
        ctk.CTkButton(
            file_row,
            text="选择 PDF",
            width=102,
            height=34,
            corner_radius=8,
            font=self._font(12, bold=True),
            fg_color=COLORS["accent"],
            hover_color=COLORS["accent_hover"],
            command=self._split_choose_file,
        ).pack(side="right", padx=10, pady=8)

        # Modes
        ctk.CTkLabel(
            left,
            text="选择拆分方式",
            font=self._font(14, bold=True),
            text_color=COLORS["text_primary"],
            anchor="w",
        ).pack(fill="x", padx=18, pady=(2, 8))

        self.split_mode_var = ctk.StringVar(value=self.app_state.split_mode or "ranges")

        # Option 1: Ranges
        opt1 = ctk.CTkFrame(left, fg_color=COLORS["bg_subtle"], corner_radius=10)
        opt1.pack(fill="x", padx=16, pady=5)
        ctk.CTkRadioButton(
            opt1,
            text="按页码范围提取（例如：1-2, 4 或 1-3, 5-末页）",
            variable=self.split_mode_var,
            value="ranges",
            font=self._font(13, bold=True),
            command=self._persist_split_state,
        ).pack(anchor="w", padx=12, pady=(10, 6))

        r_row = ctk.CTkFrame(opt1, fg_color="transparent")
        r_row.pack(fill="x", padx=32, pady=(0, 8))
        self.split_ranges_var = ctk.StringVar(value=self.app_state.split_ranges or "1-2")
        r_entry = ctk.CTkEntry(
            r_row,
            textvariable=self.split_ranges_var,
            placeholder_text="输入页码，如 1-3, 5",
            height=32,
            corner_radius=7,
            font=self._font(12),
        )
        r_entry.pack(side="left", fill="x", expand=True, padx=(0, 10))
        r_entry.bind("<FocusOut>", lambda _e: self._persist_split_state())

        self.split_combine_var = ctk.BooleanVar(value=bool(self.app_state.split_combine))
        ctk.CTkCheckBox(
            r_row,
            text="合并为单份输出",
            variable=self.split_combine_var,
            font=self._font(12),
            command=self._persist_split_state,
        ).pack(side="right")

        # Option 2: Chunk
        opt2 = ctk.CTkFrame(left, fg_color=COLORS["bg_subtle"], corner_radius=10)
        opt2.pack(fill="x", padx=16, pady=5)
        ctk.CTkRadioButton(
            opt2,
            text="按固定页数均分",
            variable=self.split_mode_var,
            value="chunk",
            font=self._font(13, bold=True),
            command=self._persist_split_state,
        ).pack(anchor="w", padx=12, pady=(10, 6))

        c_row = ctk.CTkFrame(opt2, fg_color="transparent")
        c_row.pack(fill="x", padx=32, pady=(0, 10))
        ctk.CTkLabel(c_row, text="每份包含页数：", font=self._font(12), text_color=COLORS["text_secondary"]).pack(side="left")
        self.split_chunk_var = ctk.StringVar(value=str(self.app_state.split_chunk_size or 2))
        c_entry = ctk.CTkEntry(c_row, textvariable=self.split_chunk_var, width=72, height=30, corner_radius=7, font=self._font(12))
        c_entry.pack(side="left", padx=6)
        c_entry.bind("<FocusOut>", lambda _e: self._persist_split_state())
        ctk.CTkLabel(c_row, text="页 / 份", font=self._font(12), text_color=COLORS["text_secondary"]).pack(side="left")

        # Option 3: Single pages
        opt3 = ctk.CTkFrame(left, fg_color=COLORS["bg_subtle"], corner_radius=10)
        opt3.pack(fill="x", padx=16, pady=5)
        ctk.CTkRadioButton(
            opt3,
            text="逐页拆分为单页 PDF（每 1 页生成一个文件）",
            variable=self.split_mode_var,
            value="single",
            font=self._font(13, bold=True),
            command=self._persist_split_state,
        ).pack(anchor="w", padx=12, pady=12)

        # Prefix & Run button
        action = ctk.CTkFrame(left, fg_color="transparent")
        action.pack(fill="x", side="bottom", padx=16, pady=16)

        ctk.CTkLabel(action, text="输出前缀（可选）：", font=self._font(12), text_color=COLORS["text_secondary"]).pack(side="left")
        self.split_prefix_var = ctk.StringVar(value="")
        ctk.CTkEntry(
            action,
            textvariable=self.split_prefix_var,
            placeholder_text="默认沿用原文件名",
            width=180,
            height=34,
            corner_radius=8,
            font=self._font(12),
        ).pack(side="left", padx=(6, 10))

        self.split_run_btn = ctk.CTkButton(
            action,
            text="开始拆分 PDF",
            width=150,
            height=38,
            corner_radius=9,
            font=self._font(14, bold=True),
            fg_color=COLORS["accent"],
            hover_color=COLORS["accent_hover"],
            command=self._run_split,
        )
        self.split_run_btn.pack(side="right")

        # Right panel: live preview card
        right = ctk.CTkFrame(
            view,
            corner_radius=12,
            fg_color=COLORS["bg_card"],
            border_width=1,
            border_color=COLORS["border"],
        )
        right.grid(row=1, column=1, sticky="nsew")

        ctk.CTkLabel(
            right,
            text="首页预览与文档信息",
            font=self._font(14, bold=True),
            text_color=COLORS["text_primary"],
        ).pack(pady=(16, 10))

        self.split_thumb_label = ctk.CTkLabel(
            right,
            text="选择 PDF 后\n自动显示首页缩略图",
            width=220,
            height=290,
            corner_radius=10,
            fg_color=COLORS["bg_subtle"],
            text_color=COLORS["text_secondary"],
            font=self._font(12),
        )
        self.split_thumb_label.pack(pady=8, padx=20)

        self.split_meta_label = ctk.CTkLabel(
            right,
            text="未加载文档",
            font=self._font(12),
            text_color=COLORS["text_secondary"],
            justify="center",
        )
        self.split_meta_label.pack(pady=(8, 16), padx=16)

        return view

    def _split_choose_file(self) -> None:
        path = filedialog.askopenfilename(title="选择要拆分的 PDF 文件", filetypes=[("PDF 文件", "*.pdf")])
        if path:
            self._load_split_file(path)

    def _load_split_file(self, path: str) -> None:
        try:
            info = inspect_pdf(path)
        except Exception as exc:
            messagebox.showerror("无法读取 PDF", str(exc))
            return
        self._split_info = info
        self.split_file_label.configure(text=info.name)
        self.split_meta_label.configure(
            text=f"总页数：{info.page_count} 页\n文件体积：{format_size(info.size_bytes)}"
        )
        self._update_thumbnail("split", info.path, self.split_thumb_label)
        self.app_state.split_file = info.path
        self.state_mgr.save()
        self._set_status(f"已载入待拆分文件：{info.name}（{info.page_count} 页）")

    def _persist_split_state(self) -> None:
        self.app_state.split_mode = self.split_mode_var.get()
        self.app_state.split_ranges = self.split_ranges_var.get().strip()
        self.app_state.split_combine = bool(self.split_combine_var.get())
        try:
            self.app_state.split_chunk_size = max(1, int(self.split_chunk_var.get().strip()))
        except ValueError:
            pass
        self.state_mgr.save()

    def _run_split(self) -> None:
        if not self._split_info:
            messagebox.showinfo("提示", "请先选择一个需要拆分的 PDF 文件。")
            return
        mode = self.split_mode_var.get()
        ranges_str = self.split_ranges_var.get().strip()
        combine = bool(self.split_combine_var.get())
        chunk_size = 1
        if mode == "chunk":
            try:
                chunk_size = int(self.split_chunk_var.get().strip())
                if chunk_size < 1:
                    raise ValueError
            except ValueError:
                messagebox.showwarning("参数错误", "每份页数请输入大于等于 1 的正整数。")
                return

        self._persist_split_state()
        target_file = self._split_info.path
        prefix = self.split_prefix_var.get().strip()
        out_dir = self.app_state.output_dir

        def worker(on_prog: Callable[[float, str], None]) -> OperationResult:
            return split_pdf(
                input_path=target_file,
                output_dir=out_dir,
                mode=mode,
                page_ranges=ranges_str,
                combine_ranges=combine,
                chunk_size=chunk_size,
                prefix=prefix,
                on_progress=on_prog,
            )

        def on_done(res: OperationResult) -> None:
            self._record_result(res)
            first_out = res.output_files[0]
            if messagebox.askyesno(
                "拆分完成",
                f"{res.summary}\n\n输出目录：\n{Path(first_out).parent}\n\n是否立即打开所在文件夹查看？",
            ):
                reveal_in_explorer(first_out)

        self._run_async(worker, on_done)

    # ------------------------------------------------------------------
    # View 3: Compress PDF
    # ------------------------------------------------------------------
    def _build_compress_view(self) -> ctk.CTkFrame:
        view = ctk.CTkFrame(self.content_holder, fg_color="transparent")
        view.grid_columnconfigure(0, weight=3)
        view.grid_columnconfigure(1, weight=2)
        view.grid_rowconfigure(1, weight=1)

        header = ctk.CTkFrame(view, fg_color="transparent")
        header.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, 12))
        ctk.CTkLabel(
            header,
            text="离线压缩 PDF",
            font=self._font(22, bold=True),
            text_color=COLORS["text_primary"],
            anchor="w",
        ).pack(fill="x")
        ctk.CTkLabel(
            header,
            text="无需联网上传，支持「按目标体积智能瘦身」（专为网申、学习通、教务系统 ≤2MB / ≤5MB 限制打造）。",
            font=self._font(12),
            text_color=COLORS["text_secondary"],
            anchor="w",
        ).pack(fill="x", pady=(3, 0))

        # Left config panel
        left = ctk.CTkFrame(
            view,
            corner_radius=12,
            fg_color=COLORS["bg_card"],
            border_width=1,
            border_color=COLORS["border"],
        )
        left.grid(row=1, column=0, sticky="nsew", padx=(0, 12))

        file_row = ctk.CTkFrame(left, fg_color=COLORS["bg_subtle"], corner_radius=10)
        file_row.pack(fill="x", padx=16, pady=(16, 12))
        self.compress_file_label = ctk.CTkLabel(
            file_row,
            text="尚未选择 PDF 文件",
            font=self._font(13, bold=True),
            text_color=COLORS["text_primary"],
            anchor="w",
        )
        self.compress_file_label.pack(side="left", fill="x", expand=True, padx=12, pady=12)
        ctk.CTkButton(
            file_row,
            text="选择 PDF",
            width=102,
            height=34,
            corner_radius=8,
            font=self._font(12, bold=True),
            fg_color=COLORS["accent"],
            hover_color=COLORS["accent_hover"],
            command=self._compress_choose_file,
        ).pack(side="right", padx=10, pady=8)

        ctk.CTkLabel(
            left,
            text="压缩档位与目标设置",
            font=self._font(14, bold=True),
            text_color=COLORS["text_primary"],
            anchor="w",
        ).pack(fill="x", padx=18, pady=(2, 6))

        self.compress_mode_var = ctk.StringVar(value=self.app_state.compress_mode or "target")

        # Mode 1: Smart Target Size (hero differentiating feature!)
        m_target = ctk.CTkFrame(left, fg_color=COLORS["bg_subtle"], corner_radius=10)
        m_target.pack(fill="x", padx=16, pady=4)
        ctk.CTkRadioButton(
            m_target,
            text="智能目标体积（推荐 · 自动匹配最高清晰度档位）",
            variable=self.compress_mode_var,
            value="target",
            font=self._font(13, bold=True),
            command=self._persist_compress_state,
        ).pack(anchor="w", padx=12, pady=(10, 6))

        t_row = ctk.CTkFrame(m_target, fg_color="transparent")
        t_row.pack(fill="x", padx=30, pady=(0, 10))
        ctk.CTkLabel(t_row, text="压至 ≤", font=self._font(12), text_color=COLORS["text_secondary"]).pack(side="left")
        self.compress_target_var = ctk.StringVar(value=self.app_state.compress_target_mb or "2.0")
        t_entry = ctk.CTkEntry(t_row, textvariable=self.compress_target_var, width=68, height=28, corner_radius=7, font=self._font(12))
        t_entry.pack(side="left", padx=6)
        t_entry.bind("<FocusOut>", lambda _e: self._persist_compress_state())
        ctk.CTkLabel(t_row, text="MB", font=self._font(12, bold=True), text_color=COLORS["text_primary"]).pack(side="left", padx=(0, 10))

        for preset_mb, label in [("1.0", "1 MB"), ("2.0", "2 MB 网申"), ("5.0", "5 MB"), ("10.0", "10 MB")]:
            ctk.CTkButton(
                t_row,
                text=label,
                width=66,
                height=26,
                corner_radius=6,
                font=self._font(11),
                fg_color=COLORS["bg_card"],
                text_color=COLORS["accent"],
                hover_color=COLORS["accent_soft"],
                command=lambda v=preset_mb: self._set_target_preset(v),
            ).pack(side="left", padx=3)

        # Other 3 presets
        presets = [
            ("balanced", "均衡压缩（日常推荐）", "保留文字清晰矢量，对内嵌扫描图适度重采样"),
            ("light", "轻度压缩（清晰优先）", "清理冗余对象与流压缩，尽量保持原始画质"),
            ("strong", "强力瘦身（极限体积）", "深度压缩高分辨率扫描件，大幅减小体积"),
        ]
        for val, title, desc in presets:
            card = ctk.CTkFrame(left, fg_color=COLORS["bg_subtle"], corner_radius=10)
            card.pack(fill="x", padx=16, pady=4)
            ctk.CTkRadioButton(
                card,
                text=f"{title}  —  {desc}",
                variable=self.compress_mode_var,
                value=val,
                font=self._font(12, bold=True),
                command=self._persist_compress_state,
            ).pack(anchor="w", padx=12, pady=10)

        # Action button
        bottom = ctk.CTkFrame(left, fg_color="transparent")
        bottom.pack(fill="x", side="bottom", padx=16, pady=14)
        self.compress_run_btn = ctk.CTkButton(
            bottom,
            text="开始离线压缩",
            width=170,
            height=40,
            corner_radius=9,
            font=self._font(14, bold=True),
            fg_color=COLORS["accent"],
            hover_color=COLORS["accent_hover"],
            command=self._run_compress,
        )
        self.compress_run_btn.pack(side="right")

        # Right panel: preview + live comparison card
        right = ctk.CTkFrame(
            view,
            corner_radius=12,
            fg_color=COLORS["bg_card"],
            border_width=1,
            border_color=COLORS["border"],
        )
        right.grid(row=1, column=1, sticky="nsew")

        ctk.CTkLabel(
            right,
            text="文档预览与压缩对比",
            font=self._font(14, bold=True),
            text_color=COLORS["text_primary"],
        ).pack(pady=(16, 8))

        self.compress_thumb_label = ctk.CTkLabel(
            right,
            text="选择 PDF 后\n自动显示首页缩略图",
            width=200,
            height=240,
            corner_radius=10,
            fg_color=COLORS["bg_subtle"],
            text_color=COLORS["text_secondary"],
            font=self._font(12),
        )
        self.compress_thumb_label.pack(pady=6, padx=20)

        self.compress_meta_label = ctk.CTkLabel(
            right,
            text="未加载文档",
            font=self._font(12),
            text_color=COLORS["text_secondary"],
        )
        self.compress_meta_label.pack(pady=(4, 10))

        # Result comparison card
        self.compress_res_card = ctk.CTkFrame(right, fg_color=COLORS["bg_subtle"], corner_radius=10)
        self.compress_res_card.pack(fill="x", padx=16, pady=(4, 14))
        self.compress_res_title = ctk.CTkLabel(
            self.compress_res_card,
            text="压缩结果对比",
            font=self._font(12, bold=True),
            text_color=COLORS["text_secondary"],
        )
        self.compress_res_title.pack(pady=(10, 4))
        self.compress_res_body = ctk.CTkLabel(
            self.compress_res_card,
            text="点击「开始离线压缩」后\n将在此展示体积对比与节省比例",
            font=self._font(12),
            text_color=COLORS["text_secondary"],
            justify="center",
            wraplength=260,
        )
        self.compress_res_body.pack(padx=12, pady=(0, 8))

        self.compress_open_row = ctk.CTkFrame(self.compress_res_card, fg_color="transparent")
        self.compress_open_row.pack(pady=(0, 10))
        self.compress_open_file_btn = ctk.CTkButton(
            self.compress_open_row,
            text="打开压缩文件",
            width=108,
            height=28,
            corner_radius=6,
            font=self._font(11, bold=True),
            state="disabled",
            command=self._open_last_compress_file,
        )
        self.compress_open_file_btn.pack(side="left", padx=4)
        self.compress_open_dir_btn = ctk.CTkButton(
            self.compress_open_row,
            text="定位文件夹",
            width=96,
            height=28,
            corner_radius=6,
            font=self._font(11),
            fg_color=COLORS["bg_card"],
            text_color=COLORS["text_primary"],
            hover_color=COLORS["border"],
            state="disabled",
            command=self._reveal_last_compress_file,
        )
        self.compress_open_dir_btn.pack(side="left", padx=4)

        return view

    def _set_target_preset(self, value: str) -> None:
        self.compress_mode_var.set("target")
        self.compress_target_var.set(value)
        self._persist_compress_state()

    def _compress_choose_file(self) -> None:
        path = filedialog.askopenfilename(title="选择要压缩的 PDF 文件", filetypes=[("PDF 文件", "*.pdf")])
        if path:
            self._load_compress_file(path)

    def _load_compress_file(self, path: str) -> None:
        try:
            info = inspect_pdf(path)
        except Exception as exc:
            messagebox.showerror("无法读取 PDF", str(exc))
            return
        self._compress_info = info
        self.compress_file_label.configure(text=info.name)
        self.compress_meta_label.configure(
            text=f"原始体积：{format_size(info.size_bytes)}  ·  共 {info.page_count} 页"
        )
        self._update_thumbnail("compress", info.path, self.compress_thumb_label)
        self.app_state.compress_file = info.path
        self.state_mgr.save()
        self._set_status(f"已载入待压缩文件：{info.name}（{format_size(info.size_bytes)}）")

    def _persist_compress_state(self) -> None:
        self.app_state.compress_mode = self.compress_mode_var.get()
        self.app_state.compress_target_mb = self.compress_target_var.get().strip() or "2.0"
        self.state_mgr.save()

    def _run_compress(self) -> None:
        if not self._compress_info:
            messagebox.showinfo("提示", "请先选择一个需要压缩的 PDF 文件。")
            return
        mode = self.compress_mode_var.get()
        target_mb = 2.0
        if mode == "target":
            try:
                target_mb = float(self.compress_target_var.get().strip())
                if target_mb <= 0.05:
                    raise ValueError
            except ValueError:
                messagebox.showwarning("参数错误", "请输入大于 0.05 的目标体积数值（单位：MB）。")
                return

        self._persist_compress_state()
        src_path = self._compress_info.path
        stem = Path(src_path).stem
        out_path = str(Path(self.app_state.output_dir) / f"{stem}_压缩.pdf")

        def worker(on_prog: Callable[[float, str], None]) -> OperationResult:
            return compress_pdf(
                input_path=src_path,
                output_path=out_path,
                mode=mode,
                target_mb=target_mb,
                on_progress=on_prog,
            )

        def on_done(res: OperationResult) -> None:
            self._record_result(res)
            self._last_compress_result = res
            ratio = res.details.get("ratio", 0.0)
            strategy = res.details.get("strategy", "")
            self.compress_res_card.configure(fg_color=COLORS["success_soft"])
            self.compress_res_title.configure(
                text=f"压缩完成 · 体积减少 {ratio:.1f}%",
                text_color=COLORS["success"],
            )
            self.compress_res_body.configure(
                text=(
                    f"{format_size(res.input_size)}  →  {format_size(res.output_size)}\n"
                    f"策略：{strategy}\n"
                    f"文件：{Path(res.output_files[0]).name}"
                ),
                text_color=COLORS["text_primary"],
            )
            self.compress_open_file_btn.configure(state="normal")
            self.compress_open_dir_btn.configure(state="normal")

        self._run_async(worker, on_done)

    def _open_last_compress_file(self) -> None:
        if self._last_compress_result and self._last_compress_result.output_files:
            open_path_in_os(self._last_compress_result.output_files[0])

    def _reveal_last_compress_file(self) -> None:
        if self._last_compress_result and self._last_compress_result.output_files:
            reveal_in_explorer(self._last_compress_result.output_files[0])

    # ------------------------------------------------------------------
    # View 4: History (Data Retention Proof)
    # ------------------------------------------------------------------
    def _build_history_view(self) -> ctk.CTkFrame:
        view = ctk.CTkFrame(self.content_holder, fg_color="transparent")
        view.grid_columnconfigure(0, weight=1)
        view.grid_rowconfigure(1, weight=1)

        header = ctk.CTkFrame(view, fg_color="transparent")
        header.grid(row=0, column=0, sticky="ew", pady=(0, 12))

        left_h = ctk.CTkFrame(header, fg_color="transparent")
        left_h.pack(side="left", fill="x", expand=True)
        ctk.CTkLabel(
            left_h,
            text="本地处理历史",
            font=self._font(22, bold=True),
            text_color=COLORS["text_primary"],
            anchor="w",
        ).pack(fill="x")
        ctk.CTkLabel(
            left_h,
            text="所有处理记录与参数配置自动保存在本地 JSON 中，关闭软件重新打开依然完整保留。",
            font=self._font(12),
            text_color=COLORS["text_secondary"],
            anchor="w",
        ).pack(fill="x", pady=(3, 0))

        ctk.CTkButton(
            header,
            text="清空历史记录",
            width=116,
            height=34,
            corner_radius=8,
            font=self._font(12),
            fg_color=COLORS["bg_card"],
            text_color=COLORS["danger"],
            border_width=1,
            border_color=COLORS["border"],
            hover_color=COLORS["bg_subtle"],
            command=self._clear_history,
        ).pack(side="right", pady=6)

        card = ctk.CTkFrame(
            view,
            corner_radius=12,
            fg_color=COLORS["bg_card"],
            border_width=1,
            border_color=COLORS["border"],
        )
        card.grid(row=1, column=0, sticky="nsew")
        card.grid_columnconfigure(0, weight=1)
        card.grid_rowconfigure(0, weight=1)

        self.history_scroll = ctk.CTkScrollableFrame(card, fg_color="transparent")
        self.history_scroll.grid(row=0, column=0, sticky="nsew", padx=10, pady=10)

        return view

    def _render_history_list(self) -> None:
        for w in self.history_scroll.winfo_children():
            w.destroy()

        entries = self.app_state.history
        if not entries:
            empty = ctk.CTkFrame(self.history_scroll, fg_color="transparent")
            empty.pack(fill="both", expand=True, pady=70)
            ctk.CTkLabel(
                empty,
                text="暂无处理记录",
                font=self._font(15, bold=True),
                text_color=COLORS["text_secondary"],
            ).pack()
            ctk.CTkLabel(
                empty,
                text="完成任意一次合并、拆分或压缩操作后，结果会自动留存在这里。",
                font=self._font(12),
                text_color=COLORS["text_secondary"],
            ).pack(pady=(6, 0))
            return

        badge_map = {
            "merge": ("合并", COLORS["accent"], COLORS["accent_soft"]),
            "split": ("拆分", COLORS["purple"], COLORS["purple_soft"]),
            "compress": ("压缩", COLORS["success"], COLORS["success_soft"]),
        }

        for entry in entries:
            op = entry.get("op_type", "merge")
            tag_text, fg, bg = badge_map.get(op, ("处理", COLORS["accent"], COLORS["accent_soft"]))
            outputs = entry.get("output_files") or []
            first_out = outputs[0] if outputs else ""

            row = ctk.CTkFrame(self.history_scroll, corner_radius=10, fg_color=COLORS["bg_subtle"])
            row.pack(fill="x", pady=5, padx=2)

            top = ctk.CTkFrame(row, fg_color="transparent")
            top.pack(fill="x", padx=12, pady=(10, 4))

            ctk.CTkLabel(
                top,
                text=tag_text,
                width=48,
                height=22,
                corner_radius=6,
                fg_color=bg,
                text_color=fg,
                font=self._font(11, bold=True),
            ).pack(side="left")

            ctk.CTkLabel(
                top,
                text=entry.get("summary", ""),
                font=self._font(13, bold=True),
                text_color=COLORS["text_primary"],
                anchor="w",
            ).pack(side="left", padx=10, fill="x", expand=True)

            ctk.CTkLabel(
                top,
                text=entry.get("timestamp", ""),
                font=self._font(11),
                text_color=COLORS["text_secondary"],
            ).pack(side="right")

            bottom = ctk.CTkFrame(row, fg_color="transparent")
            bottom.pack(fill="x", padx=12, pady=(0, 10))

            path_text = first_out if len(outputs) <= 1 else f"{first_out} 等 {len(outputs)} 个文件"
            ctk.CTkLabel(
                bottom,
                text=path_text,
                font=self._font(11),
                text_color=COLORS["text_secondary"],
                anchor="w",
            ).pack(side="left", fill="x", expand=True)

            if first_out:
                ctk.CTkButton(
                    bottom,
                    text="打开文件",
                    width=74,
                    height=26,
                    corner_radius=6,
                    font=self._font(11),
                    fg_color=COLORS["bg_card"],
                    text_color=COLORS["text_primary"],
                    hover_color=COLORS["border"],
                    command=lambda p=first_out: open_path_in_os(p),
                ).pack(side="right", padx=(4, 0))
                ctk.CTkButton(
                    bottom,
                    text="定位目录",
                    width=74,
                    height=26,
                    corner_radius=6,
                    font=self._font(11),
                    fg_color=COLORS["bg_card"],
                    text_color=COLORS["text_primary"],
                    hover_color=COLORS["border"],
                    command=lambda p=first_out: reveal_in_explorer(p),
                ).pack(side="right", padx=4)

            entry_id = entry.get("id", "")
            ctk.CTkButton(
                bottom,
                text="删除",
                width=50,
                height=26,
                corner_radius=6,
                font=self._font(11),
                fg_color="transparent",
                text_color=COLORS["danger"],
                hover_color=COLORS["bg_card"],
                command=lambda eid=entry_id: self._delete_history_entry(eid),
            ).pack(side="right", padx=2)

    def _delete_history_entry(self, entry_id: str) -> None:
        self.state_mgr.delete_history(entry_id)
        self._render_history_list()

    def _clear_history(self) -> None:
        if not self.app_state.history:
            return
        if messagebox.askyesno("确认清空", "确定要清空全部本地处理历史记录吗？（不会删除已生成的 PDF 文件）"):
            self.state_mgr.clear_history()
            self._render_history_list()
            self._set_status("已清空历史记录")

    # ------------------------------------------------------------------
    # Shared helpers: Thumbnails, Demo Samples, Async Runner, Restore
    # ------------------------------------------------------------------
    def _update_thumbnail(self, slot: str, pdf_path: str, label_widget: ctk.CTkLabel) -> None:
        try:
            pil_img = render_page_thumbnail(pdf_path, page_index=0, max_width=200, max_height=250)
            ctk_img = ctk.CTkImage(light_image=pil_img, dark_image=pil_img, size=pil_img.size)
            self._thumb_refs[slot] = ctk_img
            label_widget.configure(image=ctk_img, text="")
        except Exception:
            label_widget.configure(image=None, text="无法渲染首页预览")

    def _load_demo_samples(self) -> None:
        samples_dir = get_app_base_dir() / "samples"
        pdfs = sorted(samples_dir.glob("*.pdf")) if samples_dir.exists() else []
        if not pdfs:
            # Generate samples on demand so portable packages always work
            try:
                from scripts.generate_samples import generate_all_samples

                generate_all_samples(samples_dir)
                pdfs = sorted(samples_dir.glob("*.pdf"))
            except Exception as exc:
                messagebox.showwarning(
                    "未找到演示样例",
                    f"在 {samples_dir} 中未找到样例 PDF，且自动生成失败：{exc}",
                )
                return

        self._merge_rows.clear()
        self._append_merge_paths([str(p) for p in pdfs])

        # Also preload split & compress tabs with realistic sample files
        scan_pdf = next((p for p in pdfs if "扫描" in p.name or "证书" in p.name), pdfs[-1])
        self._load_split_file(str(scan_pdf))
        self._load_compress_file(str(scan_pdf))

        self._set_status(f"已载入 {len(pdfs)} 份演示样例到「合并」「拆分」「压缩」工作区，可直接体验！")
        messagebox.showinfo(
            "演示样例已就绪",
            "已自动将内置演示样例载入到：\n"
            "• 合并 PDF：3 份求职/成绩单/报告样例\n"
            "• 拆分 PDF：4 页扫描件样例（可直接测试提取 1-2 页）\n"
            "• 压缩 PDF：含高分辨率扫描图的 PDF（可直接测试压至 ≤ 1 MB）",
        )

    def _choose_output_dir(self) -> None:
        chosen = filedialog.askdirectory(title="选择默认输出目录", initialdir=self.app_state.output_dir)
        if chosen:
            self.app_state.output_dir = chosen
            self.state_mgr.save()
            self._refresh_output_dir_label()
            self._set_status(f"已更新默认输出目录：{chosen}")

    def _refresh_output_dir_label(self) -> None:
        p = self.app_state.output_dir
        short = p if len(p) <= 34 else f"...{p[-31:]}"
        self.output_dir_label.configure(text=short)

    def _toggle_theme(self) -> None:
        mode = "Dark" if self.theme_switch.get() == 1 else "Light"
        ctk.set_appearance_mode(mode)
        self.app_state.appearance_mode = mode
        self.state_mgr.save()

    def _set_status(self, message: str, progress: Optional[float] = None) -> None:
        self.status_label.configure(text=message)
        if progress is not None:
            self.progress_bar.set(max(0.0, min(1.0, progress)))

    def _set_busy(self, busy: bool) -> None:
        self._busy = busy
        state = "disabled" if busy else "normal"
        self.merge_run_btn.configure(state=state)
        self.split_run_btn.configure(state=state)
        self.compress_run_btn.configure(state=state)

    def _run_async(
        self,
        worker: Callable[[Callable[[float, str], None]], OperationResult],
        on_done: Callable[[OperationResult], None],
    ) -> None:
        if self._busy:
            messagebox.showinfo("正在处理中", "请等待当前任务完成。")
            return
        self._set_busy(True)
        self._set_status("正在处理，请稍候...", 0.05)

        def progress_cb(ratio: float, text: str) -> None:
            self.after(0, lambda: self._set_status(text, ratio))

        def target() -> None:
            try:
                result = worker(progress_cb)
            except Exception as exc:
                err_msg = str(exc)
                self.after(0, lambda: self._on_worker_error(err_msg))
                return
            self.after(0, lambda: self._on_worker_success(result, on_done))

        threading.Thread(target=target, daemon=True).start()

    def _on_worker_error(self, err_msg: str) -> None:
        self._set_busy(False)
        self._set_status(f"处理失败：{err_msg}", 0.0)
        messagebox.showerror("操作失败", err_msg)

    def _on_worker_success(
        self, result: OperationResult, on_done: Callable[[OperationResult], None]
    ) -> None:
        self._set_busy(False)
        self._set_status(result.summary, 1.0)
        on_done(result)

    def _record_result(self, res: OperationResult) -> None:
        self.state_mgr.add_history(
            op_type=res.op_type,
            summary=res.summary,
            input_files=res.input_files,
            output_files=res.output_files,
            input_size=res.input_size,
            output_size=res.output_size,
            page_count=res.page_count,
        )

    def _restore_workspace(self) -> None:
        self._refresh_output_dir_label()

        # Restore merge queue
        for item in self.app_state.merge_items:
            try:
                info = inspect_pdf(item["path"])
                self._merge_rows.append(
                    {"info": info, "range_var": ctk.StringVar(value=item.get("page_range", ""))}
                )
            except Exception:
                continue
        self._render_merge_list()

        # Restore split file
        if self.app_state.split_file and Path(self.app_state.split_file).exists():
            self._load_split_file(self.app_state.split_file)

        # Restore compress file
        if self.app_state.compress_file and Path(self.app_state.compress_file).exists():
            self._load_compress_file(self.app_state.compress_file)

    def _on_close(self) -> None:
        self._persist_merge_state()
        self._persist_split_state()
        self._persist_compress_state()
        self.destroy()


def run_app() -> None:
    app = DocLiteApp()
    app.mainloop()
