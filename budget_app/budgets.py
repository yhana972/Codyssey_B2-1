"""
월별 예산을 budgets.csv의 month,amount 두 열에 저장한다.
월별 예산을 파일에 저장하고 읽는다. 
"""

import csv
from datetime import date
from pathlib import Path
from tempfile import NamedTemporaryFile


def parse_month(value: str) -> date:
    try:
        month = date.fromisoformat(value + "-01")
        if month.isoformat()[:7] == value:
            return month
    except ValueError:
        pass
    raise ValueError("월은 YYYY-MM 형식으로 입력하세요. 예: 2026-12")


class BudgetStore:
    def __init__(self, directory: Path):
        self.path = directory / "budgets.csv"

    def read(self) -> dict[str, int]:
        if not self.path.exists():
            return {}
        amounts = {}
        with self.path.open(encoding="utf-8-sig", newline="") as stream:
            reader = csv.DictReader(stream, strict=True)
            if reader.fieldnames != ["month", "amount"]:
                raise ValueError("budgets.csv의 헤더는 month,amount여야 합니다.")
            for row in reader:
                try:
                    month = row["month"]
                    parse_month(month)
                    amount = int(row["amount"])
                    if amount <= 0 or month in amounts or None in row:
                        raise ValueError
                except (TypeError, ValueError) as error:
                    raise ValueError(f"{self.path}: {reader.line_num}행의 월·금액·중복을 확인하세요.") from error
                amounts[month] = amount
        return amounts

    def set(self, month: str, amount: int) -> None:
        parse_month(month)
        if amount <= 0:
            raise ValueError("예산 금액은 0보다 큰 정수여야 합니다.")
        amounts = self.read()
        amounts[month] = amount
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temp = NamedTemporaryFile(mode="w", dir=self.path.parent, delete=False,
                                  encoding="utf-8-sig", newline="")
        temp_path = Path(temp.name)
        try:
            with temp:
                writer = csv.writer(temp)
                writer.writerow(["month", "amount"])
                writer.writerows(sorted(amounts.items()))
            temp_path.replace(self.path)
        finally:
            temp_path.unlink(missing_ok=True)
