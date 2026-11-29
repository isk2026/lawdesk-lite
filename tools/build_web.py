"""웹앱(web/) + 공개 설정(config/watch.json, playbook.json)을 site/app/ 으로 모은다 (GitHub Pages 배포용).

  python tools/build_web.py [출력폴더]     기본: site
회사 자료는 포함되지 않는다 — 웹앱은 자료를 각 PC 의 브라우저 저장소에만 둔다.
"""
import shutil
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def main():
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "site"
    app = out / "app"
    if app.exists():
        shutil.rmtree(app)
    shutil.copytree(ROOT / "web", app)
    for name in ("watch.json", "playbook.json"):
        shutil.copy(ROOT / "config" / name, app / name)
    # 브라우저가 옛 app.js 와 새 engine.js 를 섞어 쓰지 않도록 배포마다 버전 쿼리를 붙인다
    ver = time.strftime("%Y%m%d%H%M%S")
    idx = app / "index.html"
    html = idx.read_text(encoding="utf-8")
    for f in ("style.css", "engine.js", "app.js"):
        html = html.replace('"%s"' % f, '"%s?v=%s"' % (f, ver))
    idx.write_text(html, encoding="utf-8")
    eng = app / "engine.js"
    eng.write_text(eng.read_text(encoding="utf-8").replace('const VERSION = "web-0.1";', 'const VERSION = "web-%s";' % ver),
                   encoding="utf-8")
    print("웹앱 →", app)


if __name__ == "__main__":
    main()
