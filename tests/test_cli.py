"""임시 가계부에서 실제 CLI를 새 프로세스로 실행하는 통합 테스트."""
import csv
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


class MissionCLI(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.db = self.root / "db"

    def cli(self, *args, data=None, ok=True, help_only=False):
        cmd = [sys.executable, "-m", "budget_app", *map(str, args)]
        if not help_only:
            cmd.extend(["--data-dir", str(self.db)])
        r = subprocess.run(cmd, input=data, text=True, encoding="utf8", capture_output=True,
                           cwd=Path(__file__).resolve().parents[1],
                           env={**os.environ, "PYTHONIOENCODING": "utf8"})
        self.assertEqual(r.returncode == 0, ok, (cmd, r.stdout, r.stderr))
        self.assertNotIn("Traceback", r.stderr)
        return r.stdout if ok else r.stderr

    def add(self, day, kind, category, amount, memo="", tags=""):
        out = self.cli("add", data=f"{day}\n{kind}\n{category}\n{amount}\n{memo}\n{tags}\n")
        return out.split("id=")[-1].strip()

    def test_help(self):
        for name in ("", "add", "list", "search", "summary", "update", "delete", "import",
                     "export", "category", "category add", "category list", "category remove",
                     "budget", "budget set"):
            with self.subTest(name=name):
                self.assertIn("--help", self.cli(*name.split(), "--help", help_only=True))

    def test_lifecycle(self):
        self.assertIn("없습니다", self.cli("list"))
        self.cli("category", "add", "--name", "도서")
        a = self.add("2025-12-31", "expense", "도서", 700, "책 구입", "회사,독서")
        b = self.add("2026-01-01", "income", "급여", 1000)
        self.assertIn("도서", self.cli("category", "list"))
        self.cli("category", "remove", "--name", "도서", ok=False)
        self.assertEqual(self.cli("list", "--limit", 1).split()[0], b)
        args = ("search", "--from", "2025-12-31", "--to", "2026-01-01", "--category",
                "도서", "--type", "expense", "--q", "구입", "--tag", "회사")
        self.assertEqual(self.cli(*args).split()[0], a)
        self.assertIn("없습니다", self.cli("search", "--tag", "회"))
        self.cli("update", "--id", a, "--date", "2026-01-02", "--category", "식비",
                 "--type", "expense", "--amount", 1200, "--memo", "점심", "--tags", "식사")
        self.assertIn("없습니다", self.cli(*args))
        self.assertEqual(self.cli("search", "--tag", "식사").split()[0], a)
        self.cli("category", "remove", "--name", "도서")
        self.add("2026-01-03", "expense", "식비", 300)
        self.add("2026-01-04", "expense", "교통", 100)
        self.cli("budget", "set", "--month", "2026-01", "--amount", 1000)
        s = self.cli("summary", "--month", "2026-01", "--top", 1)
        for item in ("총수입: 1,000원", "총지출: 1,600원", "잔액: -600원", "160.0%",
                     "600원 초과", "1. 식비 1,500원"):
            self.assertIn(item, s)
        self.assertNotIn("교통", s)
        self.assertIn("데이터 없음", self.cli("summary", "--month", "2025-12"))
        self.cli("delete", "--id", a)
        self.assertNotIn(a, self.cli("list"))
        self.cli("delete", "--id", a, ok=False)
        self.cli("update", "--id", a, "--amount", 1, ok=False)

    def test_transfer(self):
        source = self.root / "input.csv"
        output = self.root / "export.csv"
        header = ["date", "type", "category", "amount", "memo", "tags"]
        row = ["2024-02-29", "expense", "식비", "500", "점심, 커피\n모임", "회사,식사"]
        with source.open("w", encoding="utf8", newline="") as f:
            csv.writer(f).writerows([header, row, ["2024-03-01","income","급여","800","",""]])
        self.assertIn("2건", self.cli("import", "--from", source))
        for period in [("--month", "2024-02"), ("--from", "2024-02-29", "--to", "2024-02-29")]:
            self.assertIn("1건", self.cli("export", "--out", output, *period))
            with output.open(encoding="utf-8-sig", newline="") as f:
                self.assertEqual(list(csv.reader(f)), [header, row])
        self.cli("export", "--out", output, ok=False)
        self.db = self.root / "new"
        self.assertIn("1건", self.cli("import", "--from", output))
        self.assertIn("500원", self.cli("search", "--tag", "회사"))

    def test_invalid_input(self):
        for data in ["2026-02-30\n", "2026-01-01\nother\n",
                     "2026-01-01\nexpense\n식비\n0\n\n\n"]:
            self.cli("add", data=data, ok=False)
        self.cli("add", data="2026-01-01\nexpense\n없는분류\n취소\n")
        self.assertIn("없습니다", self.cli("list"))
        self.cli("budget", "set", "--month", "2026-01", "--amount", -1, ok=False)
        self.cli("summary", "--month", "2026-13", ok=False)
        self.cli("search", "--from", "2026-02-01", "--to", "2026-01-01", ok=False)
