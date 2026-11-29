# LawDesk Lite — Claude Code 작업 지침

공기업 계약부서용 건(case)별 법률 대응 경량 대시보드. 상위 버전은 `../Law-advice`(LawDesk). **망분리 내부망에서 동작**해야 한다.

## 반드시 지킬 제약
- `lite/`, `tools/` 는 **Python 표준 라이브러리만**. 선택 기능은 `try: import` + 친절한 오류(parsers.py 의 pypdf/olefile, llm.py 의 anthropic).
- 화면(`lite/static/`)은 순수 HTML/CSS/JS. CDN·외부 폰트·외부 스크립트 금지.
- 외부 호출은 `config.is_online()` 확인 후 `LawClient`(법제처) 또는 `lawdata.pull_online`(피드)만. offline 모드에서는 어떤 외부 접속도 하지 않는다.
- 업무자료(`data/`)와 `config/settings.json` 은 절대 커밋 금지. `site/` 에는 공개 법령·판례 정보만.
- LLM 전송 전 `privacy.mask()` 필수. 외부 LLM(claude)은 online + `allow_external` 일 때만.
- 법령 조문 번호·판례 사건번호를 근거 없이 코드·설정·시드에 넣지 말 것(playbook.json 은 조문 번호 없이 작성).
- 서버 POST/PUT 은 `X-Requested-With: lite` 헤더 필요(CSRF), Host 는 localhost 만(DNS 리바인딩).

## 구조
- 검색: `fts` 단일 FTS5 테이블(kind, ref, title, body). 한글은 `textutil.tokens()` 2글자 겹침 → 저장·검색 동일 함수. ref = `chunk:<id>` | `law:<id>` | `adv:<id>`.
- 자료는 `summarize.chunk()` 로 조·항목·문단 단위 조각 → 근거 매칭 단위.
- 자문 조립: `advise.build()` — 판례·가처분 → 적격심사기준 → 법령(인용조문 → 캐시 → 법제처) → 과거 자문.

## 실행·검증
- `python -m lite.server` → http://localhost:8770
- `python tools/selftest.py` (임시 DB, 외부 접속 없음) — 변경 후 반드시 통과시킬 것
- 콘솔 한글: `PYTHONIOENCODING=utf-8`
