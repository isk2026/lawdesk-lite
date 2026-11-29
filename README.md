# LawDesk Lite — 건별 법률 대응 경량 대시보드

공기업 계약부서용 **Law-advice(LawDesk)의 경량판**. 민원·피소·가처분을 **한 건씩 3단계로** 처리하고, 결과를 **엑셀 사례DB**로 쌓아 다음 건에 다시 씁니다.

> ① 사건자료 올리기 → ② 공고문·기준·판례 올리기 → ③ 대응방안 + Gemini 검토 → 엑셀 사례DB로 저장 → 다음 건 ②단계에 다시 활용

- **설치 없음**: Python 3.10+ 표준 라이브러리만 사용(외부 패키지·CDN 없음).
- **보안**: 회사 자료는 **이 PC의 `data/` 폴더와 내가 저장한 엑셀에만** 남고 GitHub 에 올라가지 않습니다.
  온라인으로 도는 것은 **공개 법령·판례 링크 피드**뿐(GitHub Actions + Pages). AI 는 Chrome 의 **Gemini 에 가명처리된 프롬프트를 직접 붙여넣는 방식**만 씁니다.

## 바로 쓰기 — 웹앱 (설치 없음)

**https://isk2026.github.io/lawdesk-lite/app/** 를 Chrome 에서 열면 됩니다(회사 인터넷 PC 등 프로그램 설치가 안 되는 PC용).

- 민원·소송 자료는 **서버로 보내지지 않고 그 PC Chrome 의 브라우저 저장소(IndexedDB)에만** 저장됩니다. 페이지는 같은 사이트 외 접속이 막혀 있습니다(CSP).
- 법령 링크·최신 판례·국가계약법령 조문은 GitHub 이 매일 만드는 공개 파일(`feed.json`, `laws.json`)에서 받습니다.
- **백업 필수**: Chrome 에서 '인터넷 사용 기록 삭제 → 쿠키 및 사이트 데이터'를 하면 자료도 지워집니다. 설정·데이터 → [전체 백업 파일로 저장], 건마다 [엑셀 사례DB로 저장].
- 웹앱이 못 읽는 형식: PDF·HWP → 한글에서 HWPX/DOCX 로 저장하거나 내용을 복사해 '텍스트 직접 붙여넣기'.
- 아래 PC 설치판(`run.bat`)과 화면·기능은 같고, 자료는 서로 별개입니다.

## 건별 대응 3단계

| 단계 | 하는 일 | 결과 |
|---|---|---|
| **① 사건자료** | 민원서·소장·가처분 신청서 업로드(또는 붙여넣기) | 사건번호·당사자·청구/신청취지·쟁점·인용조문 자동 요약, 개인정보 마스킹 |
| **② 관련문서** | 입찰공고문·적격심사기준·판례·가처분결정·**사례DB 엑셀** 업로드, 또는 자료실 문서 연결 | 조·항목 단위로 색인되어 이 건의 근거로 가장 먼저 사용 |
| **③ 결과** | 자료 파일·프롬프트로 Gemini 에 질문 → 답변을 **대화 기록**으로 쌓기 → **최종 대응방안**으로 고쳐 저장 → [엑셀 사례DB로 저장하기] | Gemini 대화 이력, 최종 대응방안, 엑셀·Word 파일 |

자동 근거 검색 초안(③단계 '참고')의 근거 우선순위: 이 건의 관련문서 → 자료실 전체 → 법령 캐시 → (근거가 없고 법제처 OC가 있으면) 국가계약법령 조문·판례 자동 검색 → 과거 사례DB·자문.

### Gemini 사용 (회사 규정: Chrome 의 Gemini 만 허용) — 대화 이력을 건별로 DB화
1. ③단계 **[📎 Gemini에 올릴 자료 파일 저장]** — ①·② 자료 본문을 파일 1개(.txt)로 저장. 개인정보 마스킹, 당사자명은 `민원인A`·`채권자A`로 가명처리.
2. **[📋 프롬프트 복사 + Gemini 열기]** — 자료 목록과 요청사항만 담은 짧은 프롬프트가 복사됨 → Gemini 에서 ＋로 자료 파일 첨부 → Ctrl+V → 보내기.
3. 답변을 **대화 기록**에 붙여넣어 저장(추가 질문도 계속 기록 — 일시·질문·답변). 첫 답변은 최종 대응방안에 자동으로 들어갑니다.
4. **최종 대응방안**을 직접 고쳐 [대응방안 저장] — 다음 건에서 과거 사례로 검색됩니다. 다른 회차 답변은 [대응방안에 넣기].
   API 키·외부 연동 없이 사용자가 직접 복사·붙여넣기하므로 회사 규정 범위 안에서 동작합니다.

### 엑셀 사례DB (1건 = 1파일)
- [💾 엑셀 사례DB로 저장하기] → Chrome 저장 창에서 **위치를 직접 선택**.
- 시트: `개요` · `1_사건자료` · `2_관련문서` · `3_대응방안`(최종 대응방안 + 참고 초안) · `4_Gemini대화`(회차·일시·질문·답변).
- 다음 건 ②단계에 이 엑셀을 올리면 **사례DB**로 자동 인식되어 과거 사례 근거로 쓰입니다.

### 그 밖의 화면
- **대시보드**: 진행 중인 건(기한순), 법령 바로가기(현행 링크·시행일), 최신 판례 피드(매일 갱신).
- **자료실**: 공고문·기준·판례·사례DB 모아보기, 심사항목·배점표 자동 추출.
- **검색**: 띄어쓰기 무관 통합검색. **설정**: 법제처 OC, 피드 주소, Gemini 주소, 법령 받기, DB 백업.

## PC 설치판 (Python 이 있는 PC)
```bat
git clone https://github.com/isk2026/lawdesk-lite.git
cd lawdesk-lite
python tools\setup.py online --oc 법제처인증ID --feed https://isk2026.github.io/lawdesk-lite
run.bat            :: → http://localhost:8770 (검은 창은 닫지 마세요)
```
법제처 인증ID(OC): https://open.law.go.kr 에서 Open API 신청 — 가입 이메일의 @ 앞부분. 없어도 동작하지만 법령·판례 자동 검색이 빠집니다.

## 폴더 구조
```
web/                         웹앱 (engine.js = lite/ 의 요약·검색·대응방안·엑셀 로직을 브라우저용으로 옮긴 것)
run.bat                      PC 설치판 실행 (더블클릭)
lite/                        앱 본체 — 표준 라이브러리만
  server.py                  웹서버 + API (127.0.0.1 전용, Host·CSRF 검사)
  db.py                      SQLite + FTS5 (한글 2글자 색인): 건·자료·건-관련문서 연결·법령·자문·피드
  ingest.py                  업로드: 텍스트 추출 → 마스킹 → 요약 → 조각 → 저장 (사례DB 엑셀 자동 인식)
  summarize.py               규칙 기반 요약·사건번호/당사자/주문/조문 추출·쟁점 분류·배점 추출
  advise.py                  근거 매칭 + 대응방안 초안 + Gemini 프롬프트(가명처리) + 엑셀 사례DB
  xlsx.py                    엑셀 쓰기/읽기
  export.py                  Word(.docx) 내보내기, DB 백업
  lawdata.py / lawapi.py     법령·판례 피드, 법제처 Open API
  parsers.py / privacy.py    HWPX·DOCX·XLSX·TXT(+PDF·HWP 선택) 추출 / 개인정보 마스킹
  static/                    화면 (HTML/CSS/JS)
config/
  settings.example.json      → settings.json (PC별, git 제외): OC·피드·Gemini 주소
  watch.json                 감시 법령·핵심 법령·판례 키워드·쟁점 키워드·약칭
  playbook.json              건 유형별 대응 체크리스트·쟁점별 검토 포인트 (자유롭게 수정)
tools/                       setup · cli · update_feed(Actions) · mcp_server · selftest
.github/workflows/           feed.yml(매일 피드 → Pages), check.yml(자체 점검)
data/ (git 제외)             lite.sqlite3, files/, exports/, backup/
```

## 선택 기능
- **PDF/HWP(5.0)**: `pip install pypdf olefile`. 없으면 HWPX/DOCX/TXT 로 저장해 업로드.
- **CLI**: `python tools\cli.py add-dir D:\판례모음 --category 판례`, `python tools\cli.py cases` 등.

> ⚠️ 자동 요약·근거 매칭·Gemini 답변은 **초안**입니다. 조문·판례는 국가법령정보센터 원문과 회사 규정으로 확인하세요.
