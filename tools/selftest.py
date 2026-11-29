"""자체 점검 (외부 접속 없음, 임시 DB 사용): python tools/selftest.py
예시 문서는 모두 가상(테스트용)이며 실제 사건이 아니다.
"""
import os
import sys
import tempfile
import zipfile
from pathlib import Path

tmp = tempfile.mkdtemp(prefix="lite_test_")
os.environ["LITE_DATA_DIR"] = tmp
os.environ["LITE_MODE"] = "offline"
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from lite import advise, db, export, ingest, lawdata, summarize  # noqa: E402

DECISION = """서 울 중 앙 지 방 법 원
결 정
사 건 2099카합00001 입찰절차속행금지가처분
채 권 자 가상건설 주식회사
채 무 자 가상공사
주 문
1. 채권자의 신청을 기각한다.
2. 소송비용은 채권자가 부담한다.
이 유
채권자는 적격심사에서 시공실적 평점이 잘못 산정되었다고 주장한다. 그러나 이 사건 공고문과 적격심사 세부기준은
공동수급체 구성원의 실적을 지분율에 따라 인정하도록 정하고 있고, 채무자는 그 기준에 따라 평점을 산정하였다.
따라서 채무자의 낙찰자 결정이 재량권을 일탈·남용하였다고 볼 수 없고, 피보전권리에 대한 소명이 부족하다.
국가를 당사자로 하는 계약에 관한 법률 시행령 제42조의 취지에 비추어 보아도 같다.
"""
CRITERIA = """가상공사 공사 적격심사 세부기준
제1조(목적) 이 기준은 공사 입찰의 적격심사에 필요한 사항을 정한다.
제5조(심사항목 및 배점)
1. 당해 공사 수행능력 30점
 가. 시공경험 15점 — 공동수급체는 구성원별 출자지분율에 따라 실적을 인정한다.
 나. 기술능력 5점
 다. 경영상태 10점
2. 입찰가격 70점
제6조(서류 보완) 심사서류의 보완은 통지일부터 7일 이내로 한다.
"""
COMPLAINT = """민원 내용
저희 회사는 가상공사의 OO공사 입찰에 참가하였으나 적격심사에서 시공실적 점수가 낮게 산정되었습니다.
공동수급 실적을 전부 인정하지 않은 것은 부당하므로 재심사를 요청합니다. 연락처 010-1234-5678
요청사항
적격심사 재심사 및 심사표 공개
"""


def check(cond, msg):
    print(("OK  " if cond else "FAIL") + " " + msg)
    if not cond:
        check.failed = True


check.failed = False

r1 = ingest.ingest("가상결정.txt", DECISION.encode("utf-8"), "가처분결정")
s = r1["summary"]
check(r1["ok"] and "2099카합00001" in s["case_nos"], "결정문 사건번호 추출 %s" % s["case_nos"])
check(s["result"] == "기각", "결정 결과 = %s" % s["result"])
check([p["name"] for p in s["parties"]] == ["가상건설 주식회사", "가상공사"], "당사자 추출 %s" % s["parties"])
check("적격심사" in s["issues"], "쟁점 분류 %s" % s["issues"])
check(any("시행령" in a["law"] and a["article"] == "제42조" for a in s["articles"]), "인용조문 %s" % s["articles"])

r2 = ingest.ingest("세부기준.txt", CRITERIA.encode("utf-8"), "적격심사기준")
check(len(r2["summary"]["criteria_items"]) >= 4, "심사항목·배점 추출 %d건" % len(r2["summary"]["criteria_items"]))
check(ingest.ingest("세부기준.txt", CRITERIA.encode("utf-8"))["duplicate"], "중복 업로드 감지")

cid = db.save_case({"title": "가상건설 적격심사 이의 민원", "kind": "민원", "due_date": "2099-01-10"})
r3 = ingest.ingest("민원.txt", COMPLAINT.encode("utf-8"), "", cid)
check(r3["category"] == "민원", "민원 자동 분류 = %s" % r3["category"])
check("휴대전화" in r3["masked"] and "010-1234-5678" not in db.get_doc(r3["doc_id"])["text"], "개인정보 마스킹")

hits = db.search("공동수급 실적")
check(len(hits) >= 2, "통합검색 %d건" % len(hits))
check(db.search("적 격 심 사"), "띄어쓰기 무관 검색")

db.upsert_law_article("국가를 당사자로 하는 계약에 관한 법률 시행령", "42", "국고의 부담이 되는 경쟁입찰에서의 낙찰자 결정",
                      "(테스트용 가상 조문) 적격심사 관련 내용", source="test")
adv = advise.build(cid)
body = adv["body"]
check("세부기준" in body and "가상결정" in body, "자문 초안에 기준·판례 근거 매칭")
check("시행령" in body, "자문 초안에 법령 근거")
check("## 6. 대응방안" in body and "[ ]" in body, "대응방안 체크리스트")
check(db.get_case(cid)["status"] == "검토중", "건 상태 자동 변경")
check(any(h["type"] == "advice" for h in db.search("재심사", kinds=["자문"])), "자문 DB 축적·재검색")

p = export.export_advice(adv["advice_id"], "docx")
check(zipfile.is_zipfile(p) and "word/document.xml" in zipfile.ZipFile(p).namelist(), "Word 내보내기 %s" % p.name)
check(export.backup().exists(), "DB 백업")

# ---- 3단계 흐름: 관련문서 연결 → Gemini 프롬프트 → 엑셀 사례DB → 재업로드
from lite import xlsx  # noqa: E402
NOTICE = "입찰공고\n공고번호 2099-001\n입찰참가자격: 공고일 기준 시공실적 보유업체\n낙찰자 결정방법: 적격심사\n"
cid2 = db.save_case({"title": "가처분 대응 테스트", "kind": "가처분", "party": "가상건설 주식회사"})
ingest.ingest("신청서.txt", ("가처분 신청서\n신청취지\n입찰절차를 속행하여서는 아니 된다.\n채권자 가상건설 주식회사\n"
                          "채무자 가상공사\n적격심사 시공실적 평점 산정이 위법하다.").encode("utf-8"), "", cid2)
rn = ingest.ingest("공고문.txt", NOTICE.encode("utf-8"), "", cid2, role="관련")
check(rn["category"] == "입찰공고문", "관련문서 자동 분류 = %s" % rn["category"])
ingest.ingest("세부기준.txt", CRITERIA.encode("utf-8"), "", cid2, role="관련")  # 기존 문서 → 연결만
c2 = db.get_case(cid2)
check(len(c2["related"]) == 2 and len(c2["docs"]) == 1, "관련문서 2건 연결, 사건자료 1건")
adv2 = advise.build(cid2)
check("공고문" in adv2["body"], "이 건의 관련문서를 근거로 우선 사용")
prompt = advise.simple_prompt(cid2)
check("가상건설 주식회사" not in prompt and "공고문" in prompt and "세부기준" in prompt and len(prompt) < 1500,
      "간단 프롬프트(가명처리·자료 목록) %d자" % len(prompt))
mname, mdata = advise.materials(cid2)
mtext = mdata.decode("utf-8-sig")
check(mname.endswith(".txt") and "[자료 3]" in mtext and "가상건설 주식회사" not in mtext and "채권자A" in mtext and "시공경험" in mtext,
      "Gemini 첨부 자료 파일(마스킹·가명처리) %s" % mname)
db.save_case({"ai_log": [{"at": "2099-01-01 10:00", "q": prompt, "a": "1차 답변: 신청은 이유 없음(테스트)"},
                         {"at": "2099-01-01 10:05", "q": "추가 질문", "a": "2차 답변: 불수용 권고(테스트)"}],
              "response": "최종 대응방안: 공동수급 실적 지분율 인정은 세부기준에 따른 것으로 불수용 회신(테스트)"}, cid2)
check(db.get_case(cid2)["ai_answer"].startswith("2차"), "마지막 Gemini 답변 = 대표 검토의견")
check(any(h.get("case_id") == cid2 for h in db.search("지분율 인정 불수용", kinds=["자문"])), "최종 대응방안 검색 색인")
name, data = advise.case_workbook(cid2)
sheets = dict(xlsx.read(data))
check(name.endswith(".xlsx") and list(sheets)[:5] == ["개요", "1_사건자료", "2_관련문서", "3_대응방안", "4_Gemini대화"],
      "엑셀 시트 구성 %s" % list(sheets))
check(sheets["3_대응방안"][1][0] == "최종 대응방안" and "불수용 회신" in sheets["3_대응방안"][1][1], "엑셀에 최종 대응방안")
check(len(sheets["4_Gemini대화"]) == 3 and "2차 답변" in str(sheets["4_Gemini대화"]), "엑셀에 Gemini 대화 2회")
cid3 = db.save_case({"title": "다음 건"})
r4 = ingest.ingest(name, data, "", cid3, role="관련")
check(r4["category"] == "사례DB", "사례DB 엑셀 재업로드 인식 = %s" % r4["category"])
check(db.search("불수용 회신", kinds=["사례DB"]), "사례DB 내용 검색")
rep = export.case_report(cid2)
check("2차 답변" in zipfile.ZipFile(rep).read("word/document.xml").decode("utf-8"), "Word 검토기록에 대화 포함")

feed = lawdata.build_feed(None)
check(len(feed["items"]) >= 10 and feed["items"][0]["link"].startswith("https://www.law.go.kr/"), "링크 피드 생성(오프라인)")
check(lawdata.import_feed(feed) >= 10, "피드 반입")
check(any(h.startswith("제5조") for h, _ in summarize.chunk(CRITERIA, "적격심사기준")), "조 단위 분할")

print("\n결과:", "실패 있음" if check.failed else "모두 통과", "(임시 DB: %s)" % tmp)
sys.exit(1 if check.failed else 0)
