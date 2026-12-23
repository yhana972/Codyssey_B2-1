"""거래를 외부 CSV와 교환한다. 내부 ID와 등록 시각은 가져올 때 새로 만든다."""

import csv
from calendar import monthrange
from datetime import date
from pathlib import Path
from tempfile import NamedTemporaryFile

from .budgets import parse_month
from .errors import UserError, explain_error
from .repository import TransactionRepository
from .service import BudgetService, search_transactions


COLUMNS = ("date", "type", "category", "amount", "memo", "tags")


def check_external_path(path: Path, directory: Path) -> None:
    root = directory.resolve()
    target = path.resolve()
    if target.is_relative_to(root / "transactions") or target in (
        root / "categories.csv", root / "budgets.csv"
    ):
        raise UserError("거래 교환용 CSV는 내부 저장 파일과 다른 경로를 사용하세요.",
                        "저장 폴더 밖의 다른 파일 이름을 지정하세요.")


def import_csv(path: Path, directory: Path) -> int:
    """
    외부 CSV를 읽어 거래로 등록하기 
    무엇 : CSV를 한 행씩 읽어 거래로 저장하고, 등록한 건수(imported)를 돌려줌. 
    """
    check_external_path(path, directory) # 프로그램이 쓰는 내부 저장 파일을 지정하면 막음. 읽으면서 동시에 고치는 일을 피하려고 하는 것. 
    imported = 0 # 결과로 돌려줄 건수. 실패했을때 어디까지 등록됐는지 알려줌. 
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream, strict=True)
        names = reader.fieldnames or [] # CSV의 열 이름. 필요한 열이 있는지 확인용. 
        if not set(COLUMNS[:4]).issubset(names) or len(set(names)) != len(names): # COLUMNS[:4] = 필수열 date, type, category, amount임. issubset(names)는 이 열들이 모두 있는가를 확인. 열 이름이 중복되도 오류를 냄. 
            raise UserError("CSV 헤더에 date,type,category,amount가 필요하며 열 이름은 고유해야 합니다.",
                            "CSV의 첫 줄을 date,type,category,amount,memo,tags로 고치세요.")
        service = BudgetService(directory) #거래 등록을 맡길 BudgetService
        try:
            for row in reader: 
                """
                한 행씩 등록. 
                1. 칸이 너무 많거나 필수 값이 비어있으면 오류냄.
                2. 날짜와 금액을 글자에서 날짜, 정수로 바꿈.
                3. service.add로 저장. 그래서 직접 입력할 때 처럼 카테고리와 금액이 검사됨.
                4. 저장에 성공한 뒤에만 건수를 1 늘림. 
                """
                if None in row or any(not row[key] for key in COLUMNS[:4]):
                    raise UserError("필수 값이 비었거나 열 개수가 맞지 않습니다.",
                                    "이 행의 date,type,category,amount를 채우세요. 쉼표가 든 값은 큰따옴표로 감싸세요.")
                try:
                    day = date.fromisoformat(row["date"])
                    if day.isoformat() != row["date"]:
                        raise ValueError
                except ValueError:
                    raise UserError(f"날짜는 YYYY-MM-DD 형식이어야 합니다: {row['date']}",
                                    "이 행의 날짜를 2026-12-14처럼 고치세요.") from None
                try:
                    amount = int(row["amount"])
                except ValueError:
                    raise UserError(f"금액은 정수여야 합니다: {row['amount']}",
                                    "이 행의 금액을 쉼표와 단위 없이 8000처럼 고치세요.") from None
                service.add(day, row["type"], row["category"], amount,
                            row.get("memo") or "", (row.get("tags") or "").split(","))
                imported += 1
        except (ValueError, csv.Error, OSError) as error:
            # 오류를 잡아 파일이름, 읽은 위치, 원인, 이미 등록된 건수를 붙여 다시 던짐. 
            reason, hint = explain_error(error)
            if imported: # 그대로 다시 가져오면 중복되므로 다시 가져오는 방법까지 알려줌.
                hint += f" 이미 등록된 {imported}건은 CSV에서 지우고(첫 줄은 유지) 다시 가져오세요."
            raise UserError(f"{path} ({reader.line_num}행까지 읽음): {reason} "
                            f"(이미 등록된 거래: {imported}건)", hint) from error
    return imported


def export_csv(path: Path, directory: Path, month: str | None,
               start: date | None, end: date | None) -> int:
    """
    기간에 맞는 거래를 찾아 임시 파일에 쓰고, 다 쓰면 바꿈. 
    """
    check_external_path(path, directory)
    if month is not None and start is None and end is None:
        start = parse_month(month)
        end = start.replace(day=monthrange(start.year, start.month)[1])
    elif month is not None or start is None or end is None:
        raise UserError("내보낼 기간이 필요합니다. --month 또는 --from과 --to 한 쌍을 지정하세요.",
                        "--month 2026-12 또는 --from 2026-12-01 --to 2026-12-31처럼 입력하세요.")
    if not path.parent.is_dir():
        raise UserError(f"출력 폴더가 없습니다: {path.parent}", "폴더를 먼저 만들거나 --out 경로를 바꾸세요.")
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
