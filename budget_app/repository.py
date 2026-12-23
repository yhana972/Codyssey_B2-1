"""연도별 CSV에 거래를 저장하고 한 건씩 읽는 저장소."""

import csv
from collections.abc import Iterator
from datetime import date, datetime
from pathlib import Path
from tempfile import NamedTemporaryFile

from .errors import UserError, explain_error
from .models import Transaction


def _csv_row(tx: Transaction) -> dict:
    """한 거래를 CSV 열에 대응시킨다. 쉼표와 줄바꿈 인용은 DictWriter가 처리한다."""
    return dict(id=tx.id, date=tx.date.isoformat(), type=tx.type, amount=tx.amount,
                category=tx.category, created_at=tx.created_at.isoformat(),
                memo=tx.memo, tags=",".join(tx.tags), recurring_rule_id=tx.recurring_rule_id)


class TransactionRepository:
    """데이터 폴더 아래 transactions/<연도>.csv를 읽어 거래 객체를 제공한다.

    프로젝트 폴더에서 사용하는 예:
        from pathlib import Path
        from budget_app.repository import TransactionRepository

        repo = TransactionRepository(Path("data"))
        for tx in repo.iter_transactions(2026):
            print(tx.date, tx.amount)
    """

    def __init__(self, data_dir: Path):
        self.directory = data_dir / "transactions"

    def add(self, transaction: Transaction) -> None:
        """repo.add(transaction)으로 발생 연도 파일에 최신순으로 삽입한다."""
        self._write_transaction(transaction, operation="add")

    def update(self, transaction: Transaction) -> None:
        """같은 연도에 있는 기존 거래를 교체한다."""
        self._write_transaction(transaction, operation="update")

    def delete(self, transaction_id: str) -> None:
        """연도별 파일에서 ID를 찾아 해당 연도의 CSV만 다시 쓴다."""
        target = next((tx for tx in self.iter_latest() if tx.id == transaction_id), None)
        if target is None:
            raise UserError(f"없는 거래 ID입니다: {transaction_id}",
                            "list 또는 search로 거래 ID를 확인한 뒤 전체를 복사해 입력하세요.")
        self.remove_from_year(target)

    def remove_from_year(self, target: Transaction) -> None:
        self._write_transaction(target, operation="delete")

    def _write_transaction(self, transaction: Transaction, *, operation: str) -> None:
        year = transaction.date.year
        self.directory.mkdir(parents=True, exist_ok=True)
        target = self.directory / f"{year}.csv"
        new_row = _csv_row(transaction)
        new_key = (transaction.date, transaction.created_at)
        temp = NamedTemporaryFile(mode="w", encoding="utf-8-sig", newline="",
                                  dir=self.directory, delete=False)
        temp_path = Path(temp.name)
        # 원본의 거래를 하나씩 읽어 임시 파일에 옮겨 적으면서 추가,수정,삭제할 거래 하나만 다르게 처리하고 다 적으면 원본과 바꿈. 
        try:
            with temp:
                writer = csv.DictWriter(temp, fieldnames=list(new_row))
                writer.writeheader()
                inserted = False    # 새 내용을 이미 적었는가?
                found = False       # 고치거나 지울 거래를 찾았는가?
                for current in self.iter_transactions(year): #하나씩 읽음 옮겨 적기 
                    if current.id == transaction.id: # 같은 id가 있을때 
                        if operation in ("update", "delete") and not found: #수정, 삭제 시 찾던 거래 
                            found = True
                            continue # 다음 거래로 넘어감. 적지 않으면 지우는 것. 
                        raise UserError(f"이미 존재하는 거래 ID입니다: {current.id}") #추가면 이미 같은 id가 있어서 오류를 냄. 
                    # 처음으로 더 오래된 거래를 만나면 그 바로 앞에 새 거래를 쓴다.
                    if operation != "delete" and not inserted and new_key > (current.date, current.created_at):
                        # 새 거래(추가하거나 수정한 거래)를 적음.
                        writer.writerow(new_row)
                        inserted = True
                    writer.writerow(_csv_row(current)) # 읽은 거래를 그대로 옮겨 적음.
                if operation != "add" and not found: # 고치거나 지울 거래가 없었으면 오류. 그냥 지나가면 삭제라고 오해할 수 있어서 오류 한번 보여주기. 
                    raise UserError(f"없는 거래 ID입니다: {transaction.id}",
                                    "list 또는 search로 거래 ID를 확인한 뒤 전체를 복사해 입력하세요.")
                if operation != "delete" and not inserted:
                    writer.writerow(new_row)
            temp_path.replace(target)
        finally:
            temp_path.unlink(missing_ok=True)

    def iter_latest(self, first_year: int = 1, last_year: int = 9999) -> Iterator[Transaction]:
        """연도만 정렬하고, 각 파일에 최신순으로 저장된 거래를 차례로 전달한다."""
        years = []
        for path in self.directory.glob("*.csv"):
            name = path.stem
            if name.isascii() and name.isdecimal() and name == str(int(name)):
                if first_year <= int(name) <= last_year and path.is_file():
                    years.append(int(name))
        for year in sorted(years, reverse=True):
            yield from self.iter_transactions(year)

    def iter_transactions(self, year: int) -> Iterator[Transaction]:
        """지정한 연도의 거래를 파일에 기록된 순서대로 한 건씩 제공한다.

        for 또는 next()로 순회를 시작할 때 파일을 연다. 파일이 없으면 빈 순회로
        끝난다. CSV 형식이나 거래 값에 문제가 있으면 순회 중 ValueError가 발생한다.
        """
        path = self.directory / f"{year}.csv"
        try:
            # 엑셀에서 저장한 UTF-8 BOM도 처리하고, 줄바꿈 해석은 csv 모듈에 맡긴다.
            stream = path.open(encoding="utf-8-sig", newline="")
        except FileNotFoundError:
            return

        with stream:
            reader = csv.DictReader(stream, strict=True, restval="")
            try:
                required = {"id", "date", "type", "amount", "category", "created_at"}
                missing = required.difference(reader.fieldnames or [])
                if missing:
                    raise UserError("필수 열 누락: " + ", ".join(sorted(missing)))

                for row in reader:
                    # DictReader는 헤더보다 많은 칸이 있으면 남은 값을 None 키에 담는다.
                    if None in row:
                        raise UserError("열 개수가 헤더보다 많습니다.")
                    # CSV 문자열을 날짜·정수·태그 목록으로 변환한다. 객체 생성 시
                    # 모델 검증을 거치고, yield에서 다음 거래 요청까지 멈춘다.
                    yield Transaction(
                        id=row["id"],
                        date=date.fromisoformat(row["date"]),
                        type=row["type"],
                        amount=int(row["amount"]),
                        category=row["category"],
                        created_at=datetime.fromisoformat(row["created_at"]),
                        memo=row.get("memo", ""),
                        tags=row.get("tags", "").split(","),
                        recurring_rule_id=row.get("recurring_rule_id", ""),
                    )
            except (ValueError, csv.Error) as error:
                # 메모에 줄바꿈이 있으면 한 거래가 여러 줄에 걸친다. line_num은
                # 읽은 줄 수이므로, 변환 오류라면 해당 거래의 마지막 줄을 가리킨다.
                reason, _ = explain_error(error)
                raise UserError(f"{path}: {reader.line_num}행 - {reason}",
                                "파일을 직접 고쳤다면 이 행의 값과 열 개수를 확인하고 UTF-8로 저장하세요.") from error
