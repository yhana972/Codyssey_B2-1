# CSV 용돈 기입장

터미널에서 거래를 입력하고 날짜·카테고리·태그로 검색하거나 월별 지출을 정산하는 Python 프로그램이다. Python 3.10 이상과 표준 라이브러리를 사용한다.

## 시작하기

`budget_app` 폴더가 있는 프로젝트 루트에서 실행한다. 예시는 PowerShell 기준이다.

```powershell
python -m budget_app --help
python -m budget_app add --data-dir practice-data
python -m budget_app list --limit 3 --data-dir practice-data
```

`add`는 거래 날짜(YYYY-MM-DD), 유형(income 또는 expense), 카테고리, 금액, 메모, 태그를 차례로 묻는다. 금액은 수입·지출 모두 양의 정수(원)다. 메모와 태그는 엔터로 생략할 수 있다. 태그는 쉼표로 나누며 앞뒤 공백과 중복을 정리한다. 저장이 끝나면 수정·삭제에 사용할 고유 ID가 출력된다.

처음 카테고리가 필요해지면 식비·교통·주거·급여·기타를 생성한다. 거래 입력 중 모르는 카테고리를 입력하면 등록, 수정, 취소를 선택할 수 있다.

## 명령 예시

아래 예시는 기본 저장 폴더인 `./data`를 사용한다. 위에서 입력한 연습 거래를 다루려면 각 명령 **끝에** `--data-dir practice-data`를 붙인다. 각 명령과 하위 명령은 `--help`를 지원한다.

| 작업 | 명령 |
|---|---|
| 거래 입력 | `python -m budget_app add` |
| 최신 거래 조회 (기본 10건) | `python -m budget_app list --limit 3` |
| 여러 조건으로 검색 | `python -m budget_app search --from 2026-12-01 --to 2026-12-31 --category 식비 --type expense --q 점심 --tag 회사` |
| 거래 수정 (옵션 방식) | `python -m budget_app update --id 거래ID --amount 8500 --memo "팀 점심"` |
| 거래 삭제 | `python -m budget_app delete --id 거래ID` |
| 월 예산 설정 또는 변경 | `python -m budget_app budget set --month 2026-12 --amount 300000` |
| 월별 정산과 예산 확인 | `python -m budget_app summary --month 2026-12 --top 3` |
| 카테고리 등록·조회·삭제 | `python -m budget_app category add --name 도서`, `python -m budget_app category list`, `python -m budget_app category remove --name 도서` |
| CSV 가져오기 | `python -m budget_app import --from input.csv` |
| 한 달 내보내기 | `python -m budget_app export --month 2026-12 --out december.csv` |
| 기간 내보내기 | `python -m budget_app export --from 2026-11-15 --to 2026-12-15 --out period.csv` |

- 목록·검색 결과는 거래일 내림차순이며 같은 날은 등록 시각이 늦은 거래부터 표시한다. 검색은 입력한 조건을 모두 적용한다. 날짜 양 끝은 포함하며 메모는 부분 일치, 태그는 전체 일치로 비교한다.
- 수정·삭제에는 목록에서 복사한 전체 ID가 필요하다. 수정할 필드는 `--date`, `--type`, `--category`, `--amount`, `--memo`, `--tags` 중 하나 이상 지정한다. ID와 등록 시각은 유지된다. 어느 연도에서든 사용 중인 카테고리는 삭제할 수 없다.
- 요약에는 총수입·총지출·잔액(수입−지출)과 카테고리별 지출 합계 상위 N개(기본 3)가 나온다. 예산이 있으면 월 전체 지출의 사용률을 표시하고, 지출이 예산보다 크면 초과 금액을 알려 준다.

## 저장 위치와 형식

파일은 필요할 때 생성한다. 텍스트 인코딩은 UTF-8이며 프로그램이 작성하는 CSV에는 BOM과 헤더가 있다.

```text
data/
├── transactions/
│   ├── 2025.csv
│   └── 2026.csv
├── categories.csv
└── budgets.csv
```

거래 발생 연도로 파일을 나누고 날짜 열로 월을 구분한다. 거래 파일에는 `id,date,type,amount,category,created_at,memo,tags,recurring_rule_id`를 저장한다. 마지막 열은 기존 모델과 호환되는 선택 필드다. 카테고리 파일은 `name`, 예산 파일은 `month,amount`를 사용한다. 연도 파일은 프로그램이 최신순으로 유지하므로 변경할 때는 CLI를 사용한다.

## 가져오기·내보내기 CSV

교환 파일은 UTF-8(입력 BOM 선택)과 헤더를 사용한다. 필수 열은 `date,type,category,amount`이고 선택 열은 `memo,tags`다. 내보내기는 항상 여섯 열을 쓴다.

```csv
date,type,category,amount,memo,tags
2026-12-14,expense,식비,8000,"점심, 커피","식사,회사"
2026-12-15,income,급여,100000,,
```

카테고리는 대상 가계부에 미리 등록한다. 날짜는 YYYY-MM-DD, 금액은 천 단위 구분 기호 없는 양의 정수다. 여러 태그는 한 셀 안에서 쉼표로 구분한다. 거래마다 새 ID와 등록 시각을 발급하므로 같은 파일을 두 번 가져오면 거래도 두 번 등록된다. 중간에 잘못된 행이 나오면 멈추고 이미 등록한 건수를 알려 준다. 수정 후 실패한 행부터 다시 가져온다.

내보내기는 월 하나 또는 시작·종료일 한 쌍을 지정한다. 결과가 없으면 헤더만 저장한다. 출력 경로의 부모 폴더는 미리 만들어 둔다. 기존 출력 파일은 내보내기가 끝나면 교체된다.

## 구현과 검증

`models.py`는 거래 값 검증, `repository.py`는 연도별 저장과 제너레이터 조회, `service.py`는 검색·집계·업무 규칙을 담당한다. `cli.py`의 데코레이터가 명령 실행 중 예상되는 오류를 받아 안내하고 실패 종료 코드를 반환한다. 정상 종료 코드는 0이다. 예산 저장과 외부 CSV 교환은 각각 `budgets.py`, `transfer.py`에서 처리한다.

```powershell
python -m unittest discover -s tests -v
```

테스트는 임시 폴더를 만들고 실제 CLI를 별도 프로세스로 실행해 파일 재사용, 연도 경계, 입력 오류와 CSV 왕복을 확인한다. 한 번에 한 프로세스에서 데이터를 변경하는 사용을 전제로 한다. 날짜 수정으로 연도가 바뀌면 두 파일을 순서대로 변경하므로 그 사이에 프로세스를 강제 종료할 경우 양쪽 파일에 같은 ID가 남을 수 있다.
