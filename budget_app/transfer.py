"""거래를 외부 CSV와 교환한다. 내부 ID와 등록 시각은 가져올 때 새로 만든다."""

import csv
from calendar import monthrange
from datetime import date
from pathlib import Path
from tempfile import NamedTemporaryFile

from .budgets import parse_month
from .repository import TransactionRepository
from .service import BudgetService, search_transactions


COLUMNS = ("date", "type", "category", "amount", "memo", "tags")


def check_external_path(path: Path, directory: Path) -> None:
    root = directory.resolve()
    target = path.resolve()
    if target.is_relative_to(root / "transactions") or target in (
        root / "categories.csv", root / "budgets.csv"
    ):
        raise ValueError("거래 교환용 CSV는 내부 저장 파일과 다른 경로를 사용하세요.")


def import_csv(path: Path, directory: Path) -> int:
    check_external_path(path, directory)
    imported = 0
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream, strict=True)
        names = reader.fieldnames or []
        if not set(COLUMNS[:4]).issubset(names) or len(set(names)) != len(names):
            raise ValueError("CSV 헤더에 date,type,category,amount가 필요하며 열 이름은 고유해야 합니다.")
        service = BudgetService(directory)
        try:
            for row in reader:
                if None in row or any(not row[key] for key in COLUMNS[:4]):
                    raise ValueError("필수 값 또는 열 개수를 확인하세요.")
                day = date.fromisoformat(row["date"])
                if day.isoformat() != row["date"]:
                    raise ValueError("날짜는 YYYY-MM-DD 형식이어야 합니다.")
                service.add(day, row["type"], row["category"], int(row["amount"]),
                            row.get("memo") or "", (row.get("tags") or "").split(","))
                imported += 1
        except (ValueError, csv.Error, OSError) as error:
            raise ValueError(f"{path} ({reader.line_num}행까지 읽음): {error}. "
                             f"이미 등록된 거래: {imported}건") from error
    return imported


def export_csv(path: Path, directory: Path, month: str | None,
               start: date | None, end: date | None) -> int:
    check_external_path(path, directory)
    if month is not None and start is None and end is None:
        start = parse_month(month)
        end = start.replace(day=monthrange(start.year, start.month)[1])
    elif month is not None or start is None or end is None:
        raise ValueError("--month 또는 --from과 --to 한 쌍을 지정하세요.")
    transactions = search_transactions(TransactionRepository(directory), start=start, end=end)
    # 검색 도중 오류가 나도 기존 출력 파일을 보존하도록 완성한 뒤 교체한다.
    temp = NamedTemporaryFile(mode="w", dir=path.parent, delete=False,
                              encoding="utf-8-sig", newline="")
    temporary = Path(temp.name)
    count = 0
    try:
        with temp:
            writer = csv.writer(temp)
            writer.writerow(COLUMNS)
            for tx in transactions:
                writer.writerow((tx.date, tx.type, tx.category, tx.amount, tx.memo, ",".join(tx.tags)))
                count += 1
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)
    return count
