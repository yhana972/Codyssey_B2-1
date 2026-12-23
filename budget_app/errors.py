"""오류의 원인과 해결 힌트를 정한다. 화면 출력은 cli.py가 맡는다."""

import csv


class UserError(ValueError):
    """사용자가 고칠 수 있는 오류. 원인과 함께 해결 힌트를 가지고 다닌다."""

    def __init__(self, message: str, hint: str = "입력값과 데이터 폴더를 확인하세요."):
        super().__init__(message)
        self.hint = hint


def explain_error(error: Exception) -> tuple[str, str]:
    """오류를 (원인, 해결 힌트)로 바꾼다. 파이썬이 낸 영어 오류는 한국어로 설명한다."""
    if isinstance(error, UserError):
        return str(error), error.hint
    # UnicodeDecodeError는 ValueError의 자식이므로 ValueError보다 먼저 확인한다.
    if isinstance(error, UnicodeDecodeError):
        return "파일이 UTF-8 형식이 아닙니다.", "엑셀에서 'CSV UTF-8(쉼표로 분리)' 형식으로 다시 저장하세요."
    if isinstance(error, FileNotFoundError):
        return f"파일이나 폴더를 찾을 수 없습니다: {error.filename}", "경로와 파일 이름을 확인하세요."
    if isinstance(error, PermissionError):
        return (f"파일을 읽거나 바꿀 수 없습니다: {error.filename}",
                "엑셀 등 다른 프로그램에서 열려 있으면 닫고, 폴더가 아닌 파일을 지정했는지 확인하세요.")
    if isinstance(error, (FileExistsError, NotADirectoryError)):
        return (f"폴더가 있어야 할 자리에 파일이 있습니다: {error.filename}",
                "--data-dir에 파일이 아닌 폴더 경로를 지정하세요.")
    if isinstance(error, csv.Error):
        return f"CSV 형식이 잘못되었습니다: {error}", "큰따옴표가 짝이 맞는지 확인하세요."
    if isinstance(error, ValueError):
        return f"값의 형식이 잘못되었습니다: {error}", "숫자와 날짜 형식을 확인하세요."
    return str(error), "파일 경로와 디스크 상태를 확인하세요."
