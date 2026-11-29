"""법제처 국가법령정보 공동활용 Open API 클라이언트 (https://open.law.go.kr).

- 인증: OC = 공동활용 사이트에 가입한 이메일의 @ 앞부분(ID). 사용할 서버 IP/도메인 등록 필요.
- 검색: https://www.law.go.kr/DRF/lawSearch.do?OC=..&target=..&type=JSON&query=..
- 본문: https://www.law.go.kr/DRF/lawService.do?OC=..&target=..&type=JSON&ID=.. (법령은 MST 또는 ID)
- target: law(현행법령) prec(판례) expc(법령해석례) decc(행정심판재결례) detc(헌재결정례) admrul(행정규칙)

응답 JSON 의 키 이름이 target 마다 다르고 결과가 1건이면 list 대신 dict 로 오는 경우가 있어
키 후보를 넓게 두고 방어적으로 파싱한다. ※ 인터넷 연결 PC(인터넷망)에서만 동작.
"""
import json
import re
import time
import urllib.parse
import urllib.request

from .textutil import strip_html

BASE = "https://www.law.go.kr/DRF/"
UA = "LawDeskLite/0.1"

KIND_BY_TARGET = {"prec": "판례", "expc": "법령해석례", "decc": "행정심판재결례", "detc": "헌재결정례"}


class LawApiError(Exception):
    pass


def norm_name(name):
    """법령명 비교용: 앞의 '(계약예규)' 같은 접두어, 공백, 가운뎃점(·ㆍ・) 제거."""
    name = re.sub(r"^\s*\([^)]*\)\s*", "", name or "")
    return re.sub(r"[\s·ㆍ・‧]", "", name)


def clean_link(link):
    """상세링크에서 OC(인증ID)를 제거하고 절대주소로."""
    if not link:
        return ""
    link = re.sub(r"(?<=[?&])OC=[^&]*&?", "", link).rstrip("&?")
    return ("https://www.law.go.kr" + link) if link.startswith("/") else link


def public_link(target, src_id="", name=""):
    """누구나 열 수 있는 국가법령정보센터 화면 주소. (DRF 주소는 OC 인증이 필요해 브라우저에서 '사용자 인증 실패')"""
    q = urllib.parse.quote
    if target == "law" and name:
        return "https://www.law.go.kr/" + q("법령/" + name.replace(" ", ""))  # 항상 현행 법령으로 연결
    pages = {"admrul": "admRulInfoP.do?admRulSeq=", "prec": "precInfoP.do?precSeq=", "expc": "expcInfoP.do?expcSeq="}
    if target in pages and src_id:
        return "https://www.law.go.kr/LSW/" + pages[target] + q(str(src_id))
    return ""


def pick(results, name):
    """정식 명칭 일치(접두어·공백·가운뎃점 무시). 같은 이름이 여럿이면 최신 시행일."""
    exact = [r for r in results if norm_name(r["name"]) == norm_name(name)]
    exact.sort(key=lambda r: r.get("effective") or "", reverse=True)
    return exact[0] if exact else None


class LawClient:
    def __init__(self, oc=None, timeout=20, delay=0.3):
        from . import config
        s = config.settings()
        if not config.is_online(s):
            # 망분리 원칙: 오프라인 모드에서는 외부 접속 시도 자체를 하지 않는다
            raise LawApiError("오프라인(내부망) 모드라 법제처에 접속하지 않습니다. 외부망 PC라면 '설정'에서 온라인 모드로 바꾸세요.")
        oc = oc or s.get("law_oc")
        if not oc:
            raise LawApiError("법제처 OC(인증ID)가 없습니다. '설정' 화면 또는 config/settings.json 의 law_oc 를 설정하세요.")
        self.oc, self.timeout, self.delay = oc, timeout, delay

    def find_law(self, name):
        """정식 명칭으로 법령 → 없으면 행정규칙에서 찾는다. 반환 (hit, target) 또는 (None, None)"""
        for target in ("law", "admrul"):
            hit = pick(self.search_law(name, target=target, display=20), name)
            if hit:
                return hit, target
        return None, None

    def fetch_article(self, name, article_no):
        hit, target = self.find_law(name)
        if not hit:
            return {"found": False, "law": name, "reason": "법제처에서 정식 명칭을 찾지 못함"}
        law, arts = self.get_law(mst=hit["mst"], law_id=hit["law_id"], target=target)
        no = str(article_no).replace("제", "").replace("조", "").strip()
        a = next((x for x in arts if x["article_no"] == no), None)
        if not a:
            return {"found": False, "law": law["name"] or hit["name"], "article_no": no, "reason": "조문 번호 없음"}
        return {"found": True, "source": "법제처(실시간)", "law": law["name"] or hit["name"],
                "effective": norm_date(law["effective"]), "article_no": no, "title": a["title"], "content": a["content"]}

    # ------------------------------------------------------------ http
    def _get(self, endpoint, **params):
        params.update(OC=self.oc, type="JSON")
        url = BASE + endpoint + "?" + urllib.parse.urlencode({k: v for k, v in params.items() if v not in (None, "")})
        req = urllib.request.Request(url, headers={"User-Agent": UA})
        for attempt in range(3):
            try:
                with urllib.request.urlopen(req, timeout=self.timeout) as r:
                    raw = r.read().decode("utf-8", errors="replace")
                break
            except Exception as e:  # noqa
                if attempt == 2:
                    raise LawApiError("법제처 API 호출 실패: %s" % e)
                time.sleep(1.5 * (attempt + 1))
        time.sleep(self.delay)
        raw = raw.strip()
        if not raw.startswith("{") and not raw.startswith("["):
            msg = strip_html(raw)[:200]
            raise LawApiError("JSON 이 아닌 응답(인증ID·등록IP 확인 필요): %s" % msg)
        data = json.loads(raw)
        if isinstance(data, dict) and "msg" in data and "result" in data and len(data) <= 3:
            raise LawApiError("법제처 API 거부: %s / %s" % (data.get("result"), data.get("msg")))
        return data

    # ------------------------------------------------------------ helpers
    @staticmethod
    def _find_list(obj, prefer=None):
        """응답에서 결과 목록(list[dict])을 찾는다."""
        if isinstance(obj, dict):
            if prefer and prefer in obj:
                v = obj[prefer]
                return v if isinstance(v, list) else [v] if isinstance(v, dict) else []
            for v in obj.values():
                if isinstance(v, list) and v and isinstance(v[0], dict):
                    return v
            for v in obj.values():
                if isinstance(v, dict):
                    found = LawClient._find_list(v, prefer)
                    if found:
                        return found
        return []

    @staticmethod
    def _g(d, *keys):
        for k in keys:
            if isinstance(d, dict) and d.get(k) not in (None, ""):
                v = d[k]
                if isinstance(v, list):
                    v = "\n".join(str(x) for x in v)
                return strip_html(str(v)).strip()
        return ""

    @staticmethod
    def _unwrap(obj):
        if isinstance(obj, dict) and len(obj) == 1:
            v = next(iter(obj.values()))
            if isinstance(v, dict):
                return v
        return obj

    # ------------------------------------------------------------ 법령
    def search_law(self, query, target="law", display=20, page=1):
        data = self._get("lawSearch.do", target=target, query=query, display=display, page=page)
        out = []
        for it in self._find_list(data, target):
            out.append({
                "name": self._g(it, "법령명한글", "법령명", "행정규칙명", "자치법규명"),
                "mst": self._g(it, "법령일련번호", "행정규칙일련번호", "자치법규일련번호"),
                "law_id": self._g(it, "법령ID", "행정규칙ID", "자치법규ID"),
                "kind": self._g(it, "법령구분명", "행정규칙종류", "자치법규종류"),
                "ministry": self._g(it, "소관부처명", "소관부처"),
                "promulgated": self._g(it, "공포일자", "발령일자"),
                "effective": self._g(it, "시행일자"),
                "target": target,
            })
            out[-1]["link"] = public_link(target, out[-1]["mst"], out[-1]["name"])
        return out

    def get_law(self, mst=None, law_id=None, target="law"):
        params = {"target": target}
        if target == "admrul":
            params["ID"] = mst or law_id
        elif mst:
            params["MST"] = mst
        else:
            params["ID"] = law_id
        data = self._get("lawService.do", **params)
        root = self._unwrap(data)
        info = root.get("기본정보") or root.get("행정규칙기본정보") or root
        law = {
            "name": self._g(info, "법령명_한글", "법령명한글", "법령명", "행정규칙명"),
            "kind": self._g(info, "법종구분", "법령구분명", "행정규칙종류") if not isinstance(info.get("법종구분"), dict)
            else self._g(info["법종구분"], "content"),
            "ministry": self._g(info, "소관부처", "소관부처명") if not isinstance(info.get("소관부처"), dict)
            else self._g(info["소관부처"], "content"),
            "promulgated": self._g(info, "공포일자", "발령일자"),
            "effective": self._g(info, "시행일자"),
            "mst": mst or self._g(info, "법령일련번호", "행정규칙일련번호"),
            "law_id": law_id or self._g(info, "법령ID", "행정규칙ID"),
        }
        articles = []
        jo = root.get("조문")
        if isinstance(jo, dict):
            units = jo.get("조문단위", [])
            units = units if isinstance(units, list) else [units]
            for u in units:
                if self._g(u, "조문여부") == "전문":  # 장·절 제목
                    continue
                no = self._g(u, "조문번호")
                br = self._g(u, "조문가지번호")
                if br and br != "0":
                    no = "%s의%s" % (no, br)
                articles.append({"article_no": no, "title": self._g(u, "조문제목"),
                                 "content": self._flatten(u).strip()})
        elif "조문내용" in root:  # 행정규칙
            body = root["조문내용"]
            body = body if isinstance(body, list) else [body]
            for i, txt in enumerate(body):
                txt = strip_html(str(txt))
                m = re.match(r"\s*제(\d+)조(?:의(\d+))?\s*(?:\(([^)]*)\))?", txt)
                if m:
                    no = m.group(1) + ("의" + m.group(2) if m.group(2) else "")
                    articles.append({"article_no": no, "title": m.group(3) or "", "content": txt})
                elif txt.strip():
                    articles.append({"article_no": "본문%d" % (i + 1), "title": "", "content": txt})
        articles += self._annexes(root.get("별표"))
        return law, articles

    def _annexes(self, node):
        """별표(제재기준·심사항목 배점표 등)를 '별표N' 조문으로 변환."""
        if not isinstance(node, dict):
            return []
        units = node.get("별표단위", [])
        units = units if isinstance(units, list) else [units]
        out = []
        for i, u in enumerate(units):
            if not isinstance(u, dict):
                continue
            no = self._g(u, "별표번호").lstrip("0") or str(i + 1)  # 번호 없는 [별표]는 순번
            br = self._g(u, "별표가지번호").lstrip("0")
            kind = self._g(u, "별표구분") or "별표"
            body = u.get("별표내용")
            text = self._flatten_any(body)
            if not text.strip():
                continue
            out.append({"article_no": "%s%s%s" % (kind, no, ("의" + br) if br else ""),
                        "title": self._g(u, "별표제목"), "content": text.strip()})
        return out

    def _flatten_any(self, v):
        if isinstance(v, list):
            return "\n".join(self._flatten_any(x) for x in v)
        if isinstance(v, dict):
            return "\n".join(self._flatten_any(x) for x in v.values())
        return strip_html(str(v)) if v is not None else ""

    def _flatten(self, node):
        """조문 > 항 > 호 > 목 구조의 '...내용' 값을 순서대로 이어붙인다."""
        parts = []
        if isinstance(node, dict):
            for k, v in node.items():
                if isinstance(v, (dict, list)):
                    parts.append(self._flatten(v))
                elif k.endswith("내용") and v:
                    parts.append(strip_html(str(v)))
        elif isinstance(node, list):
            for v in node:
                parts.append(self._flatten(v))
        return "\n".join(p for p in parts if p and p.strip())

    # ------------------------------------------------------------ 판례·해석례·재결례
    def search_cases(self, query, target="prec", display=20, page=1, search=2):
        """search=1 제목검색, 2 본문검색(판례). 다른 target 은 무시될 수 있음."""
        data = self._get("lawSearch.do", target=target, query=query, display=display, page=page,
                         search=search if target == "prec" else None)
        out = []
        for it in self._find_list(data, target):
            out.append({
                "src_id": self._g(it, "판례일련번호", "법령해석례일련번호", "행정심판재결례일련번호", "헌재결정례일련번호", "id"),
                "case_no": self._g(it, "사건번호", "안건번호"),
                "title": self._g(it, "사건명", "안건명"),
                "court": self._g(it, "법원명", "회신기관명", "재결청", "재결기관"),
                "decided": self._g(it, "선고일자", "회신일자", "의결일자", "종국일자"),
                "case_type": self._g(it, "사건종류명", "판결유형"),
                "target": target, "kind": KIND_BY_TARGET.get(target, target),
            })
            out[-1]["link"] = public_link(target, out[-1]["src_id"]) or clean_link(
                self._g(it, "판례상세링크", "법령해석례상세링크", "행정심판례상세링크", "행정심판재결례상세링크"))
        return out

    def search_case_no(self, case_no):
        """사건번호로 판례 정확 조회(nb 파라미터). 하급심 가처분 결정 등 미공개 판결은 결과 없음."""
        data = self._get("lawSearch.do", target="prec", nb=case_no, display=10)
        return [{"src_id": self._g(it, "판례일련번호"), "case_no": self._g(it, "사건번호"), "title": self._g(it, "사건명"),
                 "court": self._g(it, "법원명"), "decided": self._g(it, "선고일자"), "target": "prec", "kind": "판례"}
                for it in self._find_list(data, "prec")]

    def get_case(self, src_id, target="prec"):
        data = self._get("lawService.do", target=target, ID=src_id)
        d = self._unwrap(data)
        return {
            "case_key": "%s:%s" % (target, src_id),
            "kind": KIND_BY_TARGET.get(target, target),
            "case_no": self._g(d, "사건번호", "안건번호"),
            "title": self._g(d, "사건명", "안건명"),
            "court": self._g(d, "법원명", "회신기관명", "재결청"),
            "decided": self._g(d, "선고일자", "회신일자", "의결일자", "종국일자"),
            "summary": self._g(d, "판시사항", "질의요지", "청구취지"),
            "holding": self._g(d, "판결요지", "회답", "재결요지", "결정요지", "주문"),
            "ref_articles": self._g(d, "참조조문"),
            "full_text": self._g(d, "판례내용", "이유", "전문"),
            "source": "법제처",
            "link": public_link(target, src_id),
        }


def norm_date(s):
    s = re.sub(r"\D", "", s or "")
    return "%s-%s-%s" % (s[:4], s[4:6], s[6:8]) if len(s) == 8 else (s or "")
