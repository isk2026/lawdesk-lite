# LawDesk Lite — Claude Code 작업 지침

공기업 계약부서용 건(case)별 법률 대응 경량 대시보드. 상위 버전은 `../Law-advice`(LawDesk). 외부망(인터넷) PC 전용. 실사용은 설치 불가한 회사 PC → GitHub Pages 웹앱(`web/`, 자료는 브라우저 IndexedDB 에만). 흐름: ① 사건자료 → ② 관련문서 → ③ 결과(대응방안·Gemini·엑셀 사례DB).

## 반드시 지킬 제약
- `lite/`, `tools/` 는 **Python 표준 라이브러리만**. 선택 기능은 `try: import` + 친절한 오류(parsers.py 의 pypdf/olefile, llm.py 의 anthropic).
- 화면(`lite/static/`)은 순수 HTML/CSS/JS. CDN·외부 폰트·외부 스크립트 금지.
- 외부 호출은 `config.is_online()` 확인 후 `LawClient`(법제처) 또는 `lawdata.pull_online`(피드)만. offline 모드에서는 어떤 외부 접속도 하지 않는다.
- 업무자료(`data/`)와 `config/settings.json` 은 절대 커밋 금지. `site/` 에는 공개 법령·판례 정보만.
- AI 는 회사 규정상 Chrome 의 Gemini 만: 앱은 API 호출 없이 짧은 프롬프트(`advise.simple_prompt`)와 첨부 자료 파일(`advise.materials`, 마스킹·가명처리)을 만들고, 사용자가 붙여넣은 질문·답변을 `cases.ai_log`(대화 기록), 고친 최종본을 `cases.response`(최종 대응방안, 검색 색인 `resp:`)에 저장한다. 외부 LLM API 연동을 새로 만들지 말 것.
- 엑셀 사례DB 형식(`advise.case_workbook`, 시트: 개요/1_사건자료/2_관련문서/3_대응방안/4_Gemini대화/_meta)을 바꾸면 재업로드 인식(`xlsx.is_case_db`)과 selftest 도 맞출 것.
- 법령 조문 번호·판례 사건번호를 근거 없이 코드·설정·시드에 넣지 말 것(playbook.json 은 조문 번호 없이 작성).
- 서버 POST/PUT 은 `X-Requested-With: lite` 헤더 필요(CSRF), Host 는 localhost 만(DNS 리바인딩).

- `web/` 는 서버 없이 브라우저에서만 동작: 회사 자료를 외부로 보내는 코드(fetch·외부 URL·분석 스크립트) 금지, CSP `connect-src 'self'` 유지, 인라인 onclick 금지(data-nav 사용).
- `lite/` 의 요약·검색·대응방안·엑셀 형식을 바꾸면 `web/engine.js` 도 같이 바꿀 것 (Pages 배포: `tools/build_web.py`).

## 구조
- 검색: `fts` 단일 FTS5 테이블(kind, ref, title, body). 한글은 `textutil.tokens()` 2글자 겹침 → 저장·검색 동일 함수. ref = `chunk:<id>` | `law:<id>` | `adv:<id>` | `resp:<case_id>`.
- 자료는 `summarize.chunk()` 로 조·항목·문단 단위 조각 → 근거 매칭 단위.
- 자문 조립: `advise.build()` — 판례·가처분 → 적격심사기준 → 법령(인용조문 → 캐시 → 법제처) → 과거 자문.

## 실행·검증
- `python -m lite.server` → http://localhost:8770
- `python tools/selftest.py` (임시 DB, 외부 접속 없음) — 변경 후 반드시 통과시킬 것
- 콘솔 한글: `PYTHONIOENCODING=utf-8`
