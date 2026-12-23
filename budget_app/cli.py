"""
무엇 : 사용자가 친 명령을 읽고 알맞은 함수를 불러서 결과를 화면에 보여줌.
왜 따로? : 입출력만 맡기려고. 
명령 하나가 실행되는 흐름
1. __main__.py가 main()부름
2. main이 args.command와 args.limit을 만듬. 
3. 명령 실행 함수 부름.
4. 실행하고 0을 돌려줌.
5. 0이 프로그램의 종료 코드가 됨. 
"""

import argparse
import csv
import sys
from datetime import date
from functools import wraps
from itertools import islice
from pathlib import Path

from .service import BudgetService, CategoryStore, search_transactions, summarize_month
from .repository import TransactionRepository
from .budgets import BudgetStore, parse_month
from .errors import UserError, explain_error
from .transfer import export_csv, import_csv


def print_error(reason: str, hint: str) -> None:
    print(f"[오류] {reason}\n[힌트] {hint}", file=sys.stderr)


class KoreanParser(argparse.ArgumentParser):
    """옵션을 잘못 썼을 때도 같은 [오류]/[힌트] 형식으로 안내하고 종료 코드 2로 끝낸다."""

    def error(self, message: str) -> None:
        for english, korean in (
            ("the following arguments are required", "필요한 값이 빠졌습니다"),
            ("unrecognized arguments", "알 수 없는 옵션입니다"),
            ("expected one argument", "옵션 뒤에 값이 필요합니다"),
            ("invalid choice", "사용할 수 없는 값입니다"),
            ("choose from", "선택 가능:"),
            ("argument ", ""),
        ):
            message = message.replace(english, korean)
        print_error(message, f"{self.prog} --help로 사용법을 확인하세요.")
        raise SystemExit(2)


def handle_errors(command):
    @wraps(command)
    def wrapper(*args, **kwargs):
        try:
            return command(*args, **kwargs)
        except (EOFError, KeyboardInterrupt):
            print(file=sys.stderr)  # 입력을 기다리던 줄에 이어 붙지 않게 줄을 바꿈.
            print_error("입력이 중단되었습니다.", "list로 저장된 거래를 확인한 뒤 명령을 다시 실행하세요.")
        except (ValueError, OSError, csv.Error) as error:
            print_error(*explain_error(error))
        return 1
    return wrapper


def choose_category(store: CategoryStore) -> str | None:
    while True:
        print("등록된 카테고리:", ", ".join(store.names()))
        name = input("카테고리: ").strip()
        if not name:
            continue
        if name in store.names():
            return name
        choice = input(f"'{name}' 미등록 (등록 / 수정 / 취소): ").strip()
        if choice == "등록":
            store.add(name)
            return name
        if choice == "취소":
            return None
        if choice != "수정":
            print("등록, 수정, 취소 중 하나를 입력하세요. 카테고리를 다시 선택합니다.")


@handle_errors
def run_add(directory: Path) -> int:
    service = BudgetService(directory)
    raw_date = input("거래 날짜 (YYYY-MM-DD): ").strip()
    try:
        day = date.fromisoformat(raw_date)
        if day.isoformat() != raw_date:
            raise ValueError
    except ValueError:
        raise UserError("거래 날짜를 YYYY-MM-DD 형식으로 입력하세요. 예: 2026-12-14",
                        "2026-12-14처럼 연-월-일 순서로, 달력에 있는 날짜를 입력하세요.") from None
    kind = input("거래 유형 (income/expense): ").strip()
    if kind not in ("income", "expense"):
        raise UserError("거래 유형은 income 또는 expense여야 합니다.",
                        "수입은 income, 지출은 expense로 입력하세요.")
    category = choose_category(service.categories)
    if category is None:
        print("거래 입력을 취소했습니다.")
        return 0
    try:
        amount = int(input("금액 (원): "))
    except ValueError:
        raise UserError("금액은 원 단위 정수로 입력하세요. 예: 8000",
                        "쉼표와 단위 없이 숫자만 입력하세요.") from None
    memo = input("메모 (생략 가능): ").strip()
    tags = input("태그 (쉼표 구분, 생략 가능): ").split(",")
    # 파일 쓰기가 끝난 뒤 서비스가 반환한 ID를 보여 준다.
    tx_id = service.add(day, kind, category, amount, memo, tags)
    print(f"[저장 완료] id={tx_id}")
    return 0


@handle_errors
def run_list(directory: Path, limit: int) -> int:
    if limit < 1:
        raise UserError("--limit에는 1 이상의 정수를 입력하세요.",
                        "--limit 10처럼 입력하세요.")
    repo = TransactionRepository(directory)
    # islice는 지정한 건수에 도달하면 다음 거래를 요청하지 않는다.
    return print_transactions(islice(repo.iter_latest(), limit), "저장된 거래가 없습니다.")


def print_transactions(transactions, empty_message: str) -> int:
    count = 0
    for tx in transactions:
        print(f"{tx.id} | {tx.date} | {tx.type} | {tx.category} | {tx.amount:,}원 | {tx.memo}")
        count += 1
    if count == 0:
        print(empty_message)
    return 0


def int_argument(value: str) -> int:
    try:
        return int(value)
    except ValueError:
        raise argparse.ArgumentTypeError(f"쉼표와 단위 없이 정수로 입력하세요: {value}") from None


def date_argument(value: str) -> date:
    try:
        day = date.fromisoformat(value)
        if day.isoformat() == value:
            return day
    except ValueError:
        pass
    raise argparse.ArgumentTypeError(f"날짜는 YYYY-MM-DD 형식으로 입력하세요: {value}")


@handle_errors
def run_search(args: argparse.Namespace) -> int:
    matches = search_transactions(TransactionRepository(args.data_dir), start=args.start,
                                  end=args.end, category=args.category, kind=args.type,
                                  keyword=args.q, tag=args.tag)
    return print_transactions(matches, "검색 조건에 맞는 거래가 없습니다.")


@handle_errors
def run_update(args: argparse.Namespace) -> int:
    BudgetService(args.data_dir).update(args.id, amount=args.amount, memo=args.memo, tags=args.tags,
                                        day=args.date, kind=args.type, category=args.category)
    print(f"[수정 완료] id={args.id}")
    return 0


@handle_errors
def run_delete(args: argparse.Namespace) -> int:
    TransactionRepository(args.data_dir).delete(args.id)
    print(f"[삭제 완료] id={args.id}")
    return 0


@handle_errors
def run_summary(args: argparse.Namespace) -> int:
    month = parse_month(args.month)
    result = summarize_month(TransactionRepository(args.data_dir), month, args.top)
    budget = BudgetStore(args.data_dir).read().get(args.month)
    if budget is not None:
        print(f"{args.month} 예산: {budget:,}원 (사용률 {result.expense / budget:.1%})")
        if result.expense > budget:
            print(f"[경고] 예산을 {result.expense - budget:,}원 초과했습니다.")
    if result.income == 0 and result.expense == 0:
        print(f"{args.month} 데이터 없음")
        return 0
    print(f"{args.month} 총수입: {result.income:,}원")
    print(f"총지출: {result.expense:,}원")
    print(f"잔액: {result.balance:,}원")
    print(f"카테고리별 지출 TOP {args.top}")
    if not result.top_categories:
        print("지출 없음")
    for rank, (category, amount) in enumerate(result.top_categories, 1):
        print(f"{rank}. {category} {amount:,}원")
    return 0


@handle_errors
def run_budget_set(args: argparse.Namespace) -> int:
    BudgetStore(args.data_dir).set(args.month, args.amount)
    print(f"[저장 완료] {args.month} 예산 {args.amount:,}원")
    return 0


@handle_errors
def run_category(args: argparse.Namespace) -> int:
    service = BudgetService(args.data_dir)
    if args.category_command == "list":
        names = service.categories.names()
        print("\n".join(names) or "등록된 카테고리가 없습니다.")
        return 0
    name = (input("카테고리 이름: ") if args.name is None else args.name).strip()
    if not name:
        raise UserError("카테고리 이름을 입력하세요.",
                        "--name 도서처럼 빈칸이 아닌 이름을 입력하세요.")
    if args.category_command == "add":
        service.categories.add(name)
        print(f"[등록 완료] {name}")
    else:
        service.remove_category(name)
        print(f"[삭제 완료] {name}")
    return 0


@handle_errors
def run_transfer(args: argparse.Namespace) -> int:
    if args.command == "import":
        count = import_csv(args.source, args.data_dir)
        print(f"[가져오기 완료] {count}건")
    else:
        count = export_csv(args.out, args.data_dir, args.month, args.start, args.end)
        print(f"[내보내기 완료] {args.out} ({count}건)")
    return 0


def main() -> int:
    """
    argparse : 터미널에 친 글자를 해석해주는 파이썬 기본 도구. --help 화면도 자동으로 만들어줌. 
    add_parser("") : 명령 등록
    add_argument("",...) : 그 명령의 옵션 등록 
    """
    parser = KoreanParser(prog="python -m budget_app", description="용돈 기입장")
    commands = parser.add_subparsers(dest="command", required=True)
    add = commands.add_parser("add", help="거래를 입력하고 저장합니다.")
    add.add_argument("--data-dir", type=Path, default=Path("data"), help="저장 폴더 (기본: data)")
    listing = commands.add_parser("list", help="거래를 최신순으로 조회합니다.")
    listing.add_argument("--limit", type=int_argument, default=10, help="최대 출력 건수 (기본: 10)")
    listing.add_argument("--data-dir", type=Path, default=Path("data"), help="저장 폴더 (기본: data)")
    search = commands.add_parser("search", help="조건에 맞는 거래를 최신순으로 검색합니다.")
    search.add_argument("--from", dest="start", type=date_argument, help="시작일 (포함)")
    search.add_argument("--to", dest="end", type=date_argument, help="종료일 (포함)")
    search.add_argument("--category", help="카테고리 이름")
    search.add_argument("--type", choices=("income", "expense"), help="거래 유형")
    search.add_argument("--q", help="메모에 포함된 검색어")
    search.add_argument("--tag", help="정확히 일치하는 태그")
    search.add_argument("--data-dir", type=Path, default=Path("data"), help="저장 폴더 (기본: data)")
    update = commands.add_parser("update", help="ID로 지정한 거래의 필드를 수정합니다.")
    update.add_argument("--date", type=date_argument, help="새 거래일 (YYYY-MM-DD)")
    update.add_argument("--type", choices=("income", "expense"), help="새 거래 유형")
    update.add_argument("--category", help="등록된 카테고리 이름")
    update.add_argument("--id", required=True, help="list 또는 search에 표시된 거래 ID")
    update.add_argument("--amount", type=int_argument, help="새 금액 (원)")
    update.add_argument("--memo", help="새 메모")
    update.add_argument("--tags", help="새 태그 목록 (쉼표 구분)")
    update.add_argument("--data-dir", type=Path, default=Path("data"), help="저장 폴더 (기본: data)")
    delete = commands.add_parser("delete", help="ID가 일치하는 거래 한 건을 삭제합니다.")
    delete.add_argument("--id", required=True, help="목록 또는 검색 결과의 전체 ID")
    delete.add_argument("--data-dir", type=Path, default=Path("data"), help="저장 폴더 (기본: data)")
    summary = commands.add_parser("summary", help="월별 합계와 카테고리별 지출 순위를 봅니다.")
    summary.add_argument("--month", required=True, help="정산할 월 (YYYY-MM)")
    summary.add_argument("--top", type=int_argument, default=3, help="표시할 지출 카테고리 수 (기본: 3)")
    summary.add_argument("--data-dir", type=Path, default=Path("data"), help="저장 폴더 (기본: data)")
    budget = commands.add_parser("budget", help="월별 예산을 관리합니다.")
    budget_commands = budget.add_subparsers(dest="budget_command", required=True)
    setting = budget_commands.add_parser("set", help="월 예산을 설정하거나 변경합니다.")
    setting.add_argument("--month", required=True, help="예산을 적용할 월 (YYYY-MM)")
    setting.add_argument("--amount", required=True, type=int_argument, help="월 예산 (양의 정수, 원)")
    setting.add_argument("--data-dir", type=Path, default=Path("data"), help="저장 폴더 (기본: data)")
    category = commands.add_parser("category", help="카테고리를 관리합니다.")
    actions = category.add_subparsers(dest="category_command", required=True)
    for action, description in (("add", "등록"), ("list", "목록 조회"), ("remove", "삭제")):
        command = actions.add_parser(action, help=description)
        command.add_argument("--data-dir", type=Path, default=Path("data"), help="저장 폴더 (기본: data)")
        if action != "list":
            command.add_argument("--name", help="카테고리 이름 (생략하면 대화형 입력)")
    importing = commands.add_parser("import", help="CSV의 거래를 새 거래로 등록합니다.")
    importing.add_argument("--from", dest="source", required=True, type=Path, help="입력 CSV")
    exporting = commands.add_parser("export", help="지정 기간의 거래를 CSV로 저장합니다.")
    exporting.add_argument("--out", required=True, type=Path, help="출력 CSV")
    exporting.add_argument("--month", help="조회 월 (YYYY-MM)")
    exporting.add_argument("--from", dest="start", type=date_argument, help="시작일 (포함)")
    exporting.add_argument("--to", dest="end", type=date_argument, help="종료일 (포함)")
    for command in (importing, exporting):
        command.add_argument("--data-dir", type=Path, default=Path("data"), help="저장 폴더 (기본: data)")
    args = parser.parse_args()

    #run_... : 같은 모양. 일 맡기고 출력하고 0을 돌려줌. 
    if args.command in ("import", "export"):
        return run_transfer(args)
    if args.command == "category":
        return run_category(args)
    if args.command == "budget":
        return run_budget_set(args)
    if args.command == "summary":
        return run_summary(args) #예산이 있으면 사용률을 보여주고 지출이 예산보다 크면 경고함. 
    if args.command == "delete":
        return run_delete(args)
    if args.command == "update":
        return run_update(args)
    if args.command == "search":
        return run_search(args)
    if args.command == "list":
        return run_list(args.data_dir, args.limit) #islice(...,limit)으로 필요한 건수만 꺼냄. 제너레이터라 10건이 차면 뒤에 거래는 읽지 않음. 
    return run_add(args.data_dir) # input()으로 하나씩 물어봄. 등록되지 않은 카테고리를 쓰면 choose_category가 등록, 수정, 취소 중 고르게 함. 
