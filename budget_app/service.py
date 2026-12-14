"""거래 등록 규칙과 카테고리 저장을 연결한다."""

import csv
from dataclasses import dataclass, replace
from collections.abc import Iterator
from datetime import date, datetime
from pathlib import Path
from tempfile import NamedTemporaryFile
from uuid import uuid4

from .models import Transaction
from .repository import TransactionRepository


def search_transactions(repo: TransactionRepository, *, start: date | None = None,
                        end: date | None = None, category: str | None = None,
                        kind: str | None = None, keyword: str | None = None,
                        tag: str | None = None) -> Iterator[Transaction]:
    """기간 양 끝을 포함하고, 입력한 조건을 모두 만족하는 거래만 전달한다."""
    if start and end and start > end:
        raise ValueError("--from 날짜는 --to 날짜와 같거나 이전이어야 합니다.")
    for tx in repo.iter_latest(start.year if start else 1, end.year if end else 9999):
        if start and tx.date < start:
            break  # 파일이 최신순이므로 이후 거래도 모두 시작일보다 오래됐다.
        if end and tx.date > end:
            continue
        if category is not None and tx.category != category:
            continue
        if kind is not None and tx.type != kind:
            continue
        if keyword is not None and keyword.casefold() not in tx.memo.casefold():
            continue
        if tag is not None and tag not in tx.tags:
            continue
        yield tx


@dataclass
class MonthlySummary:
    income: int
    expense: int
    top_categories: list[tuple[str, int]]

    @property
    def balance(self) -> int:
        return self.income - self.expense


def summarize_month(repo: TransactionRepository, month: date, top: int) -> MonthlySummary:
    """해당 연도의 CSV를 한 번 순회해 월 합계와 카테고리별 지출을 계산한다."""
    if top < 1:
        raise ValueError("--top에는 1 이상의 정수를 입력하세요.")
    income = expense = 0
    by_category: dict[str, int] = {}
    for tx in repo.iter_transactions(month.year):
        if tx.date.month != month.month:
            continue
        if tx.type == "income":
            income += tx.amount
        else:
            expense += tx.amount
            by_category[tx.category] = by_category.get(tx.category, 0) + tx.amount
    # 지출 합계가 같으면 카테고리 이름순으로 순위를 고정한다.
    ranking = sorted(by_category.items(), key=lambda item: (-item[1], item[0]))
    return MonthlySummary(income, expense, ranking[:top])


class CategoryStore:
    def __init__(self, directory: Path):
        self.path = directory / "categories.csv"
        directory.mkdir(parents=True, exist_ok=True)
        if not self.path.exists():
            with self.path.open("x", encoding="utf-8-sig", newline="") as stream:
                writer = csv.writer(stream)
                writer.writerow(["name"])
                writer.writerows([name] for name in ("식비", "교통", "주거", "급여", "기타"))

    def names(self) -> list[str]:
        with self.path.open(encoding="utf-8-sig", newline="") as stream:
            reader = csv.DictReader(stream, strict=True)
            if reader.fieldnames != ["name"]:
                raise ValueError("categories.csv의 첫 줄은 name이어야 합니다.")
            return [row["name"] for row in reader]

    def add(self, name: str) -> None:
        if not name.strip():
            raise ValueError("카테고리 이름을 입력하세요.")
        if name in self.names():
            raise ValueError(f"이미 등록된 카테고리입니다: {name}")
        with self.path.open("a", encoding="utf-8", newline="") as stream:
            csv.writer(stream).writerow([name])

    def remove(self, name: str) -> None:
        names = self.names()
        if name not in names:
            raise ValueError(f"등록되지 않은 카테고리입니다: {name}")
        names.remove(name)
        temp = NamedTemporaryFile(mode="w", dir=self.path.parent, delete=False,
                                  encoding="utf-8-sig", newline="")
        temp_path = Path(temp.name)
        try:
            with temp:
                writer = csv.writer(temp)
                writer.writerow(["name"])
                writer.writerows([item] for item in names)
            temp_path.replace(self.path)
        finally:
            temp_path.unlink(missing_ok=True)


class BudgetService:
    def __init__(self, directory: Path):
        self.categories = CategoryStore(directory)
        self.transactions = TransactionRepository(directory)

    def remove_category(self, name: str) -> None:
        # 연도 제한 없이 검사하고, 이 카테고리를 쓰는 첫 거래에서 멈춘다.
        if any(tx.category == name for tx in self.transactions.iter_latest()):
            raise ValueError(f"거래에서 사용 중인 카테고리는 삭제할 수 없습니다: {name}")
        self.categories.remove(name)

    def update(self, transaction_id: str, *, amount: int | None, memo: str | None,
               tags: str | None, day: date | None = None, kind: str | None = None,
               category: str | None = None) -> None:
        if all(value is None for value in (amount, memo, tags, day, kind, category)):
            raise ValueError("수정할 필드를 한 개 이상 지정하세요.")
        if category is not None and category not in self.categories.names():
            raise ValueError("등록된 카테고리를 선택하세요.")
        existing = next((tx for tx in self.transactions.iter_latest()
                         if tx.id == transaction_id), None)
        if existing is None:
            raise ValueError(f"없는 거래 ID입니다: {transaction_id}")
        # replace는 기존 ID와 등록 시각을 유지하고 모델 검증을 다시 실행한다.
        revised = replace(existing, date=day or existing.date, type=kind or existing.type,
                          category=category if category is not None else existing.category,
                          amount=existing.amount if amount is None else amount,
                          memo=existing.memo if memo is None else memo,
                          tags=existing.tags if tags is None else tags.split(","))
        if existing.date.year == revised.date.year:
            self.transactions.update(revised)
        else:
            self.transactions.add(revised)
            try:
                self.transactions.remove_from_year(existing)
            except (OSError, ValueError):
                self.transactions.remove_from_year(revised)
                raise

    def add(self, day: date, kind: str, category: str, amount: int,
            memo: str, tags: list[str]) -> str:
        if category not in self.categories.names():
            raise ValueError("등록된 카테고리를 선택하세요.")
        tx = Transaction(id=str(uuid4()), date=day, type=kind, category=category,
                         amount=amount, created_at=datetime.now(), memo=memo, tags=tags)
        self.transactions.add(tx)
        return tx.id
