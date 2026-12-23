"""거래 등록 규칙과 카테고리 저장을 연결한다."""

import csv
from dataclasses import dataclass, replace
from collections.abc import Iterator
from datetime import date, datetime
from pathlib import Path
from tempfile import NamedTemporaryFile
from uuid import uuid4

from .errors import UserError
from .models import Transaction
from .repository import TransactionRepository

# 조건에 맞는 거래 고르기(거래 필터링)
def search_transactions(repo: TransactionRepository, *, start: date | None = None,
                        end: date | None = None, category: str | None = None,
                        kind: str | None = None, keyword: str | None = None,
                        tag: str | None = None) -> Iterator[Transaction]:
    """기간 양 끝을 포함하고, 입력한 조건을 모두 만족하는 거래만 전달한다."""
    if start and end and start > end: # 시작일이 종료일보다 늦으면 결과가 나올 수 없으니, "결과 없음" 대신 잘못된 입력이라고 알려둠. 
        raise UserError("--from 날짜는 --to 날짜와 같거나 이전이어야 합니다.",
                        "--from과 --to의 날짜 순서를 바꿔 보세요.")
    for tx in repo.iter_latest(start.year if start else 1, end.year if end else 9999): # 시작일이 있으면 그 연도부터, 없으면 1년부터. 종료일이 있으면 그 연도 까지, 없으면 9999년까지. 
        if start and tx.date < start:
            break  # 파일이 최신순이므로 시작일 이전 거래는 찾는 기간에 맞지 않으면 종료.   ex) 시작일이 12/25 tx는 12/20
        if end and tx.date > end:
            continue # 종료일 이후 거래는 찾는 기간에 맞지 않으면 건너뜀.  ex) 종료일 12/25, tx가 12/30
        if category is not None and tx.category != category:
            continue # 카테고리가 None이 아니고 사용자가 찾으려고 입력한 카테고리와 현재 거래의 카테고리가 맞지 않으면 건너뜀. 
        if kind is not None and tx.type != kind:
            continue # kind(수입/지출) 이 None이 아니고 사용자가 찾으려고 입력한 kind와 현재 거래의 kind가 맞지 않으면 건너뜀. 
        if keyword is not None and keyword.casefold() not in tx.memo.casefold():
            continue # 메모에 검색어가 들어 있지 않는 거래는 건너뜀. 
        if tag is not None and tag not in tx.tags:
            continue # tag가 None이 아니고 tags(태그 리스트)안에 tag가 없으면 건너뜀. 
        yield tx # 필터링을 통과한 거래가 전달됨. 

# 월 정산 결과를 담는 상자 : 한 달의 총수입, 총지출, 지출 순위를 묶어둔 클래스 계산은 summarize_month가 하고 이 클래스는 그 결과를 담아 cli.py에 전달. 
@dataclass
class MonthlySummary:
    income: int     #총수입
    expense: int    #총지출
    top_categories: list[tuple[str, int]]   #지출이 큰 카테고리 순위 

    # 월 정산 결과(총수입, 총지출, 지출 순위)를 담는 클래스. 잔액은 저장하지 않고 읽을 때마다 수입 - 지출 로 계산함. 
    @property
    def balance(self) -> int:
        return self.income - self.expense

# 월 합계 계산
def summarize_month(repo: TransactionRepository, month: date, top: int) -> MonthlySummary: # top : 순위 
    """
    무엇을 하는가 : 한 달의 총수입, 총지출, 카테고리별 지출 순위를 계산해서 MonthlySummary에 담아 돌려줌.
    왜 이렇게 했나 : 그 해 파일만 한 건씩 읽으면서 합계만 더함. 거래가 많아도 메모리를 적게씀.
    없으면 어떻게 되나 : summary 명령이 월 합계와 순위를 보여 줄 수 없고, 예산 사용률도 구할 수 없음. 사용률 계산에 총지출이 필요함. 
    """
    if top < 1: # 순위는 1 이상의 정수여야함. 
        raise UserError("--top에는 1 이상의 정수를 입력하세요.",
                        "--top 3처럼 입력하세요.")
    income = expense = 0 # 0으로 초기화 
    by_category: dict[str, int] = {}
    for tx in repo.iter_transactions(month.year):
        if tx.date.month != month.month:
            continue # 꺼내온 month와 사용자가 찾는 month가 다르다면 넘김. 
        if tx.type == "income": # 수입이면 
            income += tx.amount 
        else:
            expense += tx.amount # 수입이 아니면 지출
            by_category[tx.category] = by_category.get(tx.category, 0) + tx.amount # 카테고리 별로 지출을 더함. 처음 나온 카테고리는 0에서 시작 
    # 지출 합계가 같으면 카테고리 이름순으로 순위를 고정한다.
    ranking = sorted(by_category.items(), key=lambda item: (-item[1], item[0]))
    return MonthlySummary(income, expense, ranking[:top])

# 카테고리 파일 읽고 쓰기(파일을 다뤄 저장소에 가까움. )
class CategoryStore:
    """
    무엇 : categories.csv를 읽고 추가하고 지움. 
    왜 : 프로그램을 껐다 켜도 카테고리를 남기기 위함. 그리고 거래에 사용할 수 있는 카테고리인지 확인할 목적을 가지고 있음. 
    """
    def __init__(self, directory: Path): # 파일 준비 
        self.path = directory / "categories.csv"
        directory.mkdir(parents=True, exist_ok=True)
        if not self.path.exists():
            with self.path.open("x", encoding="utf-8-sig", newline="") as stream:
                writer = csv.writer(stream)
                writer.writerow(["name"])
                writer.writerows([name] for name in ("식비", "교통", "주거", "급여", "기타"))

    def names(self) -> list[str]: # 읽기 
        with self.path.open(encoding="utf-8-sig", newline="") as stream:
            reader = csv.DictReader(stream, strict=True)
            if reader.fieldnames != ["name"]:
                raise UserError("categories.csv의 첫 줄은 name이어야 합니다.",
                                "categories.csv를 열어 첫 줄을 name으로 고치세요.")
            return [row["name"] for row in reader]

    def add(self, name: str) -> None: #추가 
        if not name.strip():
            raise UserError("카테고리 이름을 입력하세요.",
                            "--name 도서처럼 빈칸이 아닌 이름을 입력하세요.")
        if name in self.names():
            raise UserError(f"이미 등록된 카테고리입니다: {name}",
                            "그대로 사용하거나 다른 이름을 입력하세요.")
        with self.path.open("a", encoding="utf-8", newline="") as stream:
            csv.writer(stream).writerow([name])

    def remove(self, name: str) -> None: # 삭제
        """
        없는 이름이면 오류를 냄. 있으면 리스트에서 뺀 뒤 임시 파일에 다쓰고 원본과 바꿈. _write_transaction과 같은 방식. 
        카테고리를 쓰는 거래가 있는지 확인하지 않음. 그 확인은 카테고리와 거래를 둘 다 아는 BudgetService의 remove_category가 해줌. 
        카테고리 파일만 책임짐. 사용중인 카테고리는 지울 수 없다는 규칙은 BudgetService가 확인함. 
        """
        names = self.names()
        if name not in names:
            raise UserError(f"등록되지 않은 카테고리입니다: {name}",
                            "category list로 등록된 이름을 확인하세요.")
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

#규칙을 확인하고 거래 추가, 수정 
class BudgetService:
    """
    무엇 : 카테고리와 거래를 함께 봐야하는 규칙을 확인하고, 실제 파일 작업은 두 저장 클래스에 맡김. (CategoryStore, TransactionRepository)
    왜 : 거래 추가는 직접 입력과 CSV 가져오기, 두곳에서 일어남. 규칙이 여기 한곳으로 두어 어느쪽으로 들어와도 똑같이 검사할 수 있음. 
    """
    def __init__(self, directory: Path):
        self.categories = CategoryStore(directory)
        self.transactions = TransactionRepository(directory)

    def remove_category(self, name: str) -> None: 
        """
        사용중인 카테고리인지 확인 후 CategoryStore의 remove쪽으로 넘김. 
        """
        # 연도 제한 없이 검사하고, 이 카테고리를 쓰는 첫 거래에서 멈춘다.
        if any(tx.category == name for tx in self.transactions.iter_latest()):
            raise UserError(f"거래에서 사용 중인 카테고리는 삭제할 수 없습니다: {name}",
                            "search --category로 거래를 찾아 다른 카테고리로 수정한 뒤 삭제하세요.")
        self.categories.remove(name)

    def update(self, transaction_id: str, *, amount: int | None, memo: str | None,
               tags: str | None, day: date | None = None, kind: str | None = None,
               category: str | None = None) -> None:
        """
        1. 수정 내용, 카테고리, 거래가 있는가 확인. 
        2. 수정본 만들기 
        3. 저장 
        """
        if all(value is None for value in (amount, memo, tags, day, kind, category)):
            raise UserError("수정할 필드를 한 개 이상 지정하세요.",
                            "--amount 8500처럼 바꿀 항목을 함께 입력하세요.")
        if category is not None and category not in self.categories.names():
            raise UserError(f"등록되지 않은 카테고리입니다: {category}",
                            "category list로 등록된 이름을 확인하거나 category add로 먼저 등록하세요.")
        existing = next((tx for tx in self.transactions.iter_latest()
                         if tx.id == transaction_id), None)
        if existing is None:
            raise UserError(f"없는 거래 ID입니다: {transaction_id}",
                            "list 또는 search로 거래 ID를 확인한 뒤 전체를 복사해 입력하세요.")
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
        """
        1. 등록된 카테고리인지 확인.
        2. Transaction을 만듬. 
        3. 저장을 맡기고 화면에 보여줄 ID를 돌려줌. 
        """
        if category not in self.categories.names():
            raise UserError(f"등록되지 않은 카테고리입니다: {category}",
                            "category list로 등록된 이름을 확인하거나 category add로 먼저 등록하세요.")
        # uuid4() 겹칠 가능성이 거의 없는 무작위 ID를 만들어줌. 
        tx = Transaction(id=str(uuid4()), date=day, type=kind, category=category,
                         amount=amount, created_at=datetime.now(), memo=memo, tags=tags)
        self.transactions.add(tx)
        return tx.id
