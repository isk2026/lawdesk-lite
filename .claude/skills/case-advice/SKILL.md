---
name: case-advice
description: LawDesk Lite 에 등록된 민원·피소·가처분 건에 대해 DB 근거(판례·가처분결정·적격심사기준·법령·과거 자문)로 대응방안·자문 초안을 작성하거나 다듬어 DB에 저장한다. "건 3 자문 써줘", "이 민원 대응방안", "가처분 대응 검토" 등에 사용.
---

# 건별 대응방안·자문 작성

외부망 PC 전용. 민원·소송 원문은 마스킹본이지만 성명·주소가 남아 있을 수 있으므로, 응답에 개인 식별정보를 옮겨 적지 않는다.

## 순서
1. 대상 건 확인: MCP `list_cases` → `get_case(case_id)` (없으면 `python tools/cli.py cases`).
2. 규칙기반 초안 생성: MCP `build_advice(case_id)` (또는 `python tools/cli.py advise <id>`).
3. 근거 보강
   - 내부: `search_local(query, kinds="판례,가처분결정,적격심사기준")` 으로 쟁점별 추가 검색, 필요한 원문은 `get_doc`.
   - 법령: 초안·자료에 인용된 조문은 `get_article(law, article)` 로 **현행 조문을 확인**한 뒤 인용.
   - 내부 근거가 없을 때만 `search_precedents` → `get_precedent` 로 법제처 판례 확인.
4. 검토의견 작성 규칙
   - 사실관계 / 쟁점별 판단(근거: 회사기준 조항, 법령 조문, 판례 사건번호) / 결론(수용·일부수용·불수용) / 리스크.
   - 도구로 확인한 조문·사건번호만 쓴다. 확인 못 한 것은 "(확인 필요)"로 표시.
   - 민원 회신이면 공손한 회신문 형식 + 불복 절차 안내.
5. 완성본을 `save_advice(case_id, title, body)` 로 저장 → 대시보드에서 Word로 내보낼 수 있다고 안내.
