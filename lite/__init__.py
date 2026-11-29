"""LawDesk Lite - 건(case)별 법률 대응 경량 대시보드 (표준 라이브러리 전용, 망분리 환경용)."""
import sys

__version__ = "0.1.0"

for _s in (sys.stdout, sys.stderr):  # 한글 Windows 콘솔(cp949) 출력 오류 방지
    try:
        _s.reconfigure(errors="replace")
    except (AttributeError, ValueError):
        pass
