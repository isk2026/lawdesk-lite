# LawDesk Lite — 건별 법률 대응 경량 대시보드

공기업 계약부서용 **Law-advice(LawDesk)의 경량판**입니다. 민원·피소·가처분이 들어오면 **한 건씩 빠르게** 처리합니다.

> 자료를 올리면 → 자동 요약 → 판례·적격심사기준·법령 근거를 찾아 맞춤 → 대응방안·자문 초안 작성 → Word로 받기 → 이 PC의 DB에 쌓임

- **설치 없음**: Python 3.10+ 표준 라이브러리만 씁니다. 외부 패키지·CDN·외부 폰트가 없습니다. 폴더만 복사하면 내부망에서 동작합니다.
- **보안 분리**: 회사 자료(민원·소송·적격심사기준)는 **이 PC의 `data/` 폴더에만** 저장되고 GitHub에 올라가지 않습니다(`.gitignore`).
  온라인으로 돌아가는 것은 **공개된 법령·판례 링크 피드뿐**입니다(GitHub Actions + Pages).

## 구조 한눈에 보기

```
 [GitHub — 공개정보만]                              [각 PC — 업무자료]
 Actions(매일 07시) ─ 법제처 API ─┐                 ┌─ 외부망 PC: 피드 URL로 자동 받기
   site/feed.json  (최신 법령·판례 링크)  ──Pages──►├─ 내부망 PC: feed.json / laws.json 파일 반입(망연계)
   site/laws.json  (국가계약법령 전 조문)           └─ data/lite.sqlite3 에 자료·요약·자문 축적
```

## 요구사항 ↔ 기능

| # | 요구사항 | 화면 / 기능 |
|---|---|---|
| 1 | 최신 법령·판례 링크 업데이트 | **대시보드**: 법령 바로가기(현행 링크·시행일), 최신 판례·해석례 피드. GitHub Actions가 매일 갱신 |
| 2 | 판례·가처분 결정 업로드 → 요약 | **자료실**: 사건번호·법원·당사자·주문·결과(인용/기각)·쟁점·인용조문·핵심문장 자동 추출 |
| 3 | 회사 입찰공고문·적격심사기준 업로드 | **자료실 › 적격심사기준**: 조·항목 단위로 나눠 색인, 심사항목·배점표 자동 추출 |
| 4 | 민원·피소 자료 → 요약 | **건별 대응 ①**: 건을 만들고 민원서·소장·신청서 업로드(개인정보 자동 마스킹) |
| 5 | 1~3 근거로 4에 대한 대응방안·자문 (없으면 국가계약법령 검색) | **건별 대응 ②**: 판례 → 적격심사기준 → 법령 캐시 → *(근거가 없고 온라인이면)* 법제처에서 국가계약법령 조문·판례 검색 후 반영 → 과거 자문 재활용. 쟁점별 검토 포인트와 대응 체크리스트 포함 |
| 6 | DB로 PC에 축적 | `data/lite.sqlite3` 하나에 전부 저장. 생성한 자문도 다음 건의 검색 근거가 됨. **설정 › DB 백업** |

## 빠른 시작

```bat
:: 1) 받기 — 외부망: git clone / 내부망: GitHub "Download ZIP"을 망연계로 반입 후 압축 해제
:: 2) PC별 1회 설정
python tools\setup.py offline                                   :: 내부망 PC
python tools\setup.py online --oc 내인증ID --feed https://<계정>.github.io/<저장소>   :: 외부망 PC
:: 3) 실행 (브라우저 자동 열림)
run.bat            :: → http://localhost:8770
```

**사용 순서 (건 하나 처리)**
1. 자료실에 판례·가처분 결정문, 회사 적격심사 세부기준·입찰공고문을 한 번 올려 둡니다(계속 쌓임).
2. 건별 대응 → **+ 새 건** → 구분(민원/소송(피소)/가처분/자문요청)·기한 입력.
3. 민원서·소장을 끌어 놓기 → 자동 요약·쟁점 분류.
4. **대응방안 생성** → 초안을 화면에서 고치고 저장 → **Word(.docx) 받기**.
5. 회신·제출이 끝나면 상태를 `대응완료`로 바꿉니다.

## 폴더 구조

```
legal search/
├─ run.bat                      실행 (더블클릭)
├─ lite/                        앱 본체 — 표준 라이브러리만
│  ├─ server.py                 웹서버 + REST API (127.0.0.1 전용, Host·CSRF 검사)
│  ├─ db.py                     SQLite + FTS5 (한글 2글자 색인) — 건·자료·조각·법령·자문·피드
│  ├─ ingest.py                 업로드: 텍스트 추출 → 마스킹 → 요약 → 조각 → 저장
│  ├─ summarize.py              규칙 기반 요약·사건번호/당사자/주문/조문 추출·쟁점 분류·배점 추출
│  ├─ advise.py                 근거 매칭 + 대응방안·자문 초안 조립
│  ├─ lawdata.py                피드·법령 번들 생성/반입, "없으면 법제처 검색"
│  ├─ lawapi.py                 법제처 Open API (오프라인 모드면 접속 자체를 차단)
│  ├─ llm.py                    (선택) 사내 LLM / Claude API — 기본 꺼짐, 전송 전 마스킹
│  ├─ export.py                 .docx/.md 내보내기, DB 백업
│  ├─ parsers.py · privacy.py   HWPX/DOCX/XLSX/TXT(+PDF/HWP 선택) 추출 · 개인정보 마스킹
│  └─ static/                   화면 (HTML/CSS/JS, 외부 리소스 없음)
├─ config/
│  ├─ settings.example.json     → settings.json (PC별, git 제외): 모드·OC·피드 주소·LLM
│  ├─ watch.json                감시 법령·핵심 법령·판례 키워드·쟁점 키워드·약칭
│  └─ playbook.json             건 유형별 대응 체크리스트, 쟁점별 검토 포인트 (자유롭게 수정)
├─ tools/
│  ├─ setup.py                  PC별 설정
│  ├─ cli.py                    CLI (검색·일괄 업로드·자문 생성·반입·백업)
│  ├─ update_feed.py            [Actions/외부망] site/feed.json·laws.json·index.html 생성
│  ├─ mcp_server.py             Claude Code 용 MCP 서버
│  └─ selftest.py               자체 점검 (CI에서도 실행)
├─ site/                        GitHub Pages 배포물 (공개 피드, 로컬 생성물은 git 제외)
├─ .github/workflows/           feed.yml(매일 피드 배포), check.yml(자체 점검)
├─ .claude/skills/case-advice/  Claude Code 스킬
├─ .mcp.json                    MCP 서버 등록
├─ docs/운영가이드.md            망분리 운영·GitHub 설정·보안 수칙
└─ data/  (git 제외)            lite.sqlite3, files/(원본), exports/, backup/, transfer/
```

## CLI 예시

```bat
python tools\cli.py add-dir D:\판례모음 --category 판례
python tools\cli.py new-case "OO건설 적격심사 이의" --kind 민원 --due 2026-12-10 --file 민원.hwpx
python tools\cli.py advise 1 --export docx
python tools\cli.py search "공동수급 실적" --kinds 판례,적격심사기준
python tools\cli.py import data\transfer\laws.json
```

## 선택 기능
- **PDF/HWP(5.0)**: `pip install pypdf olefile` (내부망은 외부망에서 `pip download` 후 반입). 없으면 HWPX/DOCX/TXT로 저장해 업로드.
- **LLM**: 기본은 규칙 기반. 사내 LLM(`provider: internal`) 또는 외부망 PC에서 Claude(`provider: claude`, `allow_external: true`, `pip install anthropic`, `ANTHROPIC_API_KEY`). 자세한 내용은 `docs/운영가이드.md`.

> ⚠️ 자동 요약·근거 매칭은 **초안**입니다. 조문·판례는 국가법령정보센터 원문과 회사 규정으로 반드시 확인하세요.
