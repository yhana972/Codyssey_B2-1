"""거래의 데이터 구조와 기본 검증 규칙."""

from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Literal

from .errors import UserError


@dataclass
class Transaction:
    """수입이나 지출 한 건을 나타낸다. 생성할 때 금액, 거래 유형 등을 검증한다.

    사용 예:
        >>> lunch = Transaction(id="TX-001", date=date(2026, 11, 10),
        ...                     type="expense", amount=8000, category="식비",
        ...                     created_at=datetime(2026, 11, 11, 9),
        ...                     tags=[" 점심 ", "점심"])
        >>> lunch.amount, lunch.tags
        (8000, ['점심'])
    """

    id: str
    date: date  # 실제 거래가 발생한 날. 저장할 연도와 정산할 월의 기준이다.
    type: Literal["income", "expense"]
    amount: int
    category: str
    created_at: datetime  # 프로그램에 등록한 시각. 같은 날짜의 거래를 정렬할 때 쓴다.
    memo: str = ""
    tags: list[str] = field(default_factory=list)  # 거래마다 별도의 빈 리스트로 시작한다.
    recurring_rule_id: str = ""

    def __post_init__(self) -> None:
        """dataclass가 필드를 채운 직후 자동으로 호출해 값을 검사하고 태그를 정리한다."""
        # 타입 힌트만으로는 실행 중 값이 검증되지 않는다. 금액은 원 단위 양의 정수다.
        if type(self.amount) is not int or self.amount <= 0:
            raise UserError("금액은 0보다 큰 정수여야 합니다.",
                            "쉼표와 단위 없이 1 이상의 숫자를 입력하세요. 예: 8000")

        if self.type not in ("income", "expense"):
            raise UserError("거래 타입은 income 또는 expense여야 합니다.",
                            "수입은 income, 지출은 expense로 입력하세요.")

        if not self.id.strip():
            raise UserError("거래 ID가 필요합니다.",
                            "list 또는 search로 거래 ID를 확인한 뒤 전체를 복사해 입력하세요.")

        if not self.category.strip():
            raise UserError("카테고리가 필요합니다.",
                            "category list로 등록된 이름을 확인하거나 category add로 먼저 등록하세요.")

        # 입력 순서를 유지하면서 공백·중복을 정리한다. 쉼표는 CSV의 태그 구분자로 쓴다.
        normalized_tags = []
        for tag in self.tags:
            cleaned = tag.strip()
            if "," in cleaned:
                raise UserError("태그 이름에는 쉼표를 사용할 수 없습니다.",
                                "쉼표를 빼고 태그를 나누어 입력하세요.")
            if cleaned and cleaned not in normalized_tags:
                normalized_tags.append(cleaned)
        self.tags = normalized_tags
