"""Automated tests for DocLite PDF core engine and state persistence."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from scripts.generate_samples import generate_all_samples
from src.core.pdf_ops import (
    MergeItem,
    compress_pdf,
    inspect_pdf,
    merge_pdfs,
    parse_page_ranges,
    render_page_thumbnail,
    split_pdf,
)
from src.core.storage import StateManager


class TestDocLiteCore(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._tmp = tempfile.TemporaryDirectory(prefix="doclite_test_")
        cls.work_dir = Path(cls._tmp.name)
        cls.samples_dir = cls.work_dir / "samples"
        cls.sample_files = generate_all_samples(cls.samples_dir)
        cls.resume_pdf, cls.scan_pdf, cls.report_pdf = cls.sample_files

    @classmethod
    def tearDownClass(cls) -> None:
        cls._tmp.cleanup()

    def test_inspect_and_thumbnail(self) -> None:
        info = inspect_pdf(str(self.scan_pdf))
        self.assertEqual(info.page_count, 4)
        self.assertGreater(info.size_bytes, 100 * 1024)
        img = render_page_thumbnail(str(self.scan_pdf), 0, 180, 240)
        self.assertGreater(img.width, 50)
        self.assertGreater(img.height, 50)

    def test_parse_page_ranges(self) -> None:
        self.assertEqual(parse_page_ranges("1-2, 4", 5), [[0, 1], [3]])
        self.assertEqual(parse_page_ranges("1—2，4-末页", 5), [[0, 1], [3, 4]])
        with self.assertRaises(ValueError):
            parse_page_ranges("0-2", 5)
        with self.assertRaises(ValueError):
            parse_page_ranges("4-2", 5)
        with self.assertRaises(ValueError):
            parse_page_ranges("1-9", 5)

    def test_merge_full_and_partial(self) -> None:
        out_full = self.work_dir / "merged_full.pdf"
        res = merge_pdfs(
            [MergeItem(str(self.resume_pdf)), MergeItem(str(self.report_pdf))],
            str(out_full),
        )
        self.assertEqual(res.page_count, 5)
        self.assertEqual(inspect_pdf(res.output_files[0]).page_count, 5)

        out_partial = self.work_dir / "merged_partial.pdf"
        res2 = merge_pdfs(
            [MergeItem(str(self.resume_pdf), "1"), MergeItem(str(self.scan_pdf), "2-3")],
            str(out_partial),
        )
        self.assertEqual(res2.page_count, 3)

    def test_split_three_modes(self) -> None:
        # 1. ranges combined
        r1 = split_pdf(
            str(self.scan_pdf),
            str(self.work_dir / "split_r1"),
            mode="ranges",
            page_ranges="1, 3-4",
            combine_ranges=True,
        )
        self.assertEqual(len(r1.output_files), 1)
        self.assertEqual(r1.page_count, 3)

        # 2. ranges separated
        r2 = split_pdf(
            str(self.scan_pdf),
            str(self.work_dir / "split_r2"),
            mode="ranges",
            page_ranges="1-2, 4",
            combine_ranges=False,
        )
        self.assertEqual(len(r2.output_files), 2)
        self.assertEqual(inspect_pdf(r2.output_files[0]).page_count, 2)
        self.assertEqual(inspect_pdf(r2.output_files[1]).page_count, 1)

        # 3. chunk
        r3 = split_pdf(
            str(self.scan_pdf),
            str(self.work_dir / "split_chunk"),
            mode="chunk",
            chunk_size=2,
        )
        self.assertEqual(len(r3.output_files), 2)

        # 4. single pages
        r4 = split_pdf(
            str(self.scan_pdf),
            str(self.work_dir / "split_single"),
            mode="single",
        )
        self.assertEqual(len(r4.output_files), 4)

    def test_compress_modes_and_target_size(self) -> None:
        orig_size = self.scan_pdf.stat().st_size

        res_bal = compress_pdf(
            str(self.scan_pdf),
            str(self.work_dir / "cmp_balanced.pdf"),
            mode="balanced",
        )
        self.assertLess(res_bal.output_size, orig_size)

        res_strong = compress_pdf(
            str(self.scan_pdf),
            str(self.work_dir / "cmp_strong.pdf"),
            mode="strong",
        )
        self.assertLess(res_strong.output_size, orig_size)

        res_target = compress_pdf(
            str(self.scan_pdf),
            str(self.work_dir / "cmp_target.pdf"),
            mode="target",
            target_mb=0.35,
        )
        self.assertLessEqual(res_target.output_size, int(0.35 * 1024 * 1024))
        self.assertTrue(res_target.details["reached_target"])

    def test_state_persistence_across_restart(self) -> None:
        state_file = self.work_dir / "state" / "app_state.json"
        mgr1 = StateManager(storage_path=state_file)
        mgr1.state.merge_items = [{"path": str(self.resume_pdf), "page_range": "1"}]
        mgr1.state.compress_mode = "target"
        mgr1.state.compress_target_mb = "1.5"
        mgr1.add_history(
            op_type="compress",
            summary="测试记录",
            input_files=[str(self.scan_pdf)],
            output_files=[str(self.resume_pdf)],
            input_size=2000000,
            output_size=400000,
            page_count=4,
        )

        # Simulate reopening the application
        mgr2 = StateManager(storage_path=state_file)
        self.assertEqual(len(mgr2.state.merge_items), 1)
        self.assertEqual(mgr2.state.compress_target_mb, "1.5")
        self.assertEqual(len(mgr2.state.history), 1)
        self.assertEqual(mgr2.state.history[0]["summary"], "测试记录")


if __name__ == "__main__":
    unittest.main(verbosity=2)
