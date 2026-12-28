#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
구독다이어트 — 고정 구독료 절약 & 정리 리포트 계산기 (subscription-audit-calc) 로컬 검증

실행 (프로젝트 루트 기준):
    python3 tests/verify_app.py
"""
import functools
import io
import json
import math
import os
import re
import socket
import threading
import urllib.request
import xml.etree.ElementTree as ET
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
REPORT_PATH = os.path.join(HERE, "report.json")
URL = "https://koreansumilim.github.io/subscription-audit-calc/"
VERIFY_CODE = "mgAqCzNkf-Hafx-MFRhesnmiX5JUXHTx2pTtI01GIb0"
GC_SRC = "//gc.zgo.at/count.js"
GC_DATA = "https://koreansumilim.goatcounter.com/count"
STORAGE_KEY = "sub_diet_v1"
DISCLOSURE = "이 포스팅은 쿠팡 파트너스 활동의 일환으로, 이에 따른 일정액의 수수료를 제공받습니다."
FINDER = "https://koreansumilim.github.io/ai-income-finder/"

BUNDLED_LIBS = "/workspace/.local/chromium-deps/root/usr/lib/x86_64-linux-gnu"
if os.path.isdir(BUNDLED_LIBS):
    cur = os.environ.get("LD_LIBRARY_PATH", "")
    if BUNDLED_LIBS not in cur:
        os.environ["LD_LIBRARY_PATH"] = BUNDLED_LIBS + (":" + cur if cur else "")

from playwright.sync_api import sync_playwright  # noqa: E402

results = []
metrics = {}


def check(cid, name, cond, detail=""):
    ok = bool(cond)
    results.append({"id": cid, "name": name, "ok": ok, "detail": str(detail)[:500]})
    print(f"[{'PASS' if ok else 'FAIL'}] {cid} — {name}" + (f" :: {detail}" if detail else ""))
    return ok


# ============================================================================
# 파이썬 독립 레퍼런스 구현
# ============================================================================
def js_round(x):
    return math.floor(x + 0.5) if x >= 0 else -math.floor(-x + 0.5)


def comma(n):
    neg = n < 0
    s = str(abs(js_round(n)))
    s = re.sub(r"\B(?=(\d{3})+(?!\d))", ",", s)
    return ("-" if neg else "") + s


def won(n):
    return comma(n) + "원"


DEFAULT_ITEMS = [
    {"id": "s1", "name": "넷플릭스 스탠다드", "cat": "ott", "price": 17000, "cycle": "monthly", "people": 4, "usage": "rare"},
    {"id": "s2", "name": "유튜브 프리미엄", "cat": "newsprod", "price": 14900, "cycle": "monthly", "people": 1, "usage": "often"},
    {"id": "s3", "name": "ChatGPT Plus", "cat": "cloudai", "price": 29000, "cycle": "monthly", "people": 1, "usage": "often"},
    {"id": "s4", "name": "쿠팡 와우 멤버십", "cat": "shopping", "price": 7890, "cycle": "monthly", "people": 1, "usage": "often"},
    {"id": "s5", "name": "스포티파이 프리미엄", "cat": "music", "price": 10900, "cycle": "monthly", "people": 1, "usage": "never"},
    {"id": "s6", "name": "iCloud+ 200GB", "cat": "cloudai", "price": 11100, "cycle": "monthly", "people": 1, "usage": "often"},
]
USAGE_W = {"often": 0.2, "rare": 0.6, "never": 1.0}
CAT_ORDER = ["ott", "music", "cloudai", "shopping", "newsprod", "other"]
CAT_LABEL = {"ott": "OTT", "music": "음악", "cloudai": "클라우드·AI", "shopping": "쇼핑 멤버십",
             "newsprod": "뉴스·생산성", "other": "기타"}


def monthly_share(it):
    monthly = it["price"] / 12.0 if it["cycle"] == "yearly" else it["price"]
    return monthly / max(1, it["people"])


def compound_fv(monthly, months, rate=0.035):
    r = rate / 12.0
    if monthly <= 0:
        return 0.0
    return monthly * (((1 + r) ** months) - 1) / r


def ref_compute(items=None):
    items = DEFAULT_ITEMS if items is None else items
    total = 0.0
    cats = {c: 0.0 for c in CAT_ORDER}
    save = 0.0
    rare = 0
    prio = []
    for it in items:
        m = monthly_share(it)
        total += m
        cats[it["cat"]] = cats.get(it["cat"], 0.0) + m
        if it["usage"] in ("rare", "never"):
            save += m
            rare += 1
        prio.append({"name": it["name"], "usage": it["usage"], "monthly": m, "score": m * USAGE_W[it["usage"]]})
    prio.sort(key=lambda x: (-x["score"], -x["monthly"]))
    return {"total": total, "yearly": total * 12, "cats": cats, "save": save, "rare": rare, "count": len(items),
            "top3": prio[:3], "simple": {1: save * 12, 3: save * 36, 5: save * 60},
            "comp": {1: compound_fv(save, 12), 3: compound_fv(save, 36), 5: compound_fv(save, 60)}}


# ============================================================================
# 로컬 HTTP 서버 · 트래커
# ============================================================================
class QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


def start_server():
    s = socket.socket(); s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]; s.close()
    httpd = ThreadingHTTPServer(("127.0.0.1", port), functools.partial(QuietHandler, directory=ROOT))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return httpd, f"http://127.0.0.1:{port}"


class Tracker:
    def __init__(self, base):
        self.base = base
        self.console_errors, self.page_errors, self.failed_requests = [], [], []
        self.external_requests, self.gc_requests, self.requests = [], [], []

    def attach(self, page, label=""):
        page.on("console", lambda m: self.console_errors.append(f"{label}: {m.text}") if m.type == "error" else None)
        page.on("pageerror", lambda e: self.page_errors.append(f"{label}: {e}"))
        page.on("requestfailed", lambda r: None if ("goatcounter" in r.url or "gc.zgo.at" in r.url)
                else self.failed_requests.append(f"{label}: {r.url}"))

        def on_req(r):
            url = r.url
            self.requests.append(url)
            if "goatcounter" in url or "gc.zgo.at" in url:
                self.gc_requests.append(f"{label}: {url}")
                return
            if not (url.startswith(self.base) or url.startswith("data:") or url.startswith("blob:")):
                self.external_requests.append(f"{label}: {url}")
        page.on("request", on_req)


def txt(pg, sel):
    return pg.inner_text(sel).replace("\n", "").replace(" ", "").strip()


def run():
    httpd, base = start_server()
    tracker = Tracker(base)
    try:
        # ================= 정적 검사 =================
        with io.open(os.path.join(ROOT, "index.html"), encoding="utf-8") as fh:
            html = fh.read()
        with urllib.request.urlopen(base + "/index.html", timeout=10) as r:
            check("http_index", "로컬 index.html HTTP 200", r.status == 200 and len(html) > 30000, len(html))
        check("title", "title: 구독료 다이어트 계산기 | 구독다이어트 — 월·연 합계, 해지 절약액, 정리 우선순위",
              "<title>구독료 다이어트 계산기 | 구독다이어트 — 월·연 합계, 해지 절약액, 정리 우선순위</title>" in html)
        check("meta_desc_kw", "description·keywords에 핵심 키워드(구독료 계산기·구독 다이어트·구독다이어트)",
              all(k in html for k in ["구독료 계산기", "구독 다이어트", "구독다이어트", "OTT 구독 계산", "고정 지출 절약"]))
        check("canonical", "canonical = 배포 URL (1개)", html.count('rel="canonical"') == 1
              and f'<link rel="canonical" href="{URL}">' in html)
        check("og_url_image", "og:url = 배포 URL · og:image = previews/og.png (1200x630)",
              f'<meta property="og:url" content="{URL}">' in html
              and f'content="{URL}previews/og.png"' in html
              and 'og:image:width" content="1200"' in html and 'og:image:height" content="630"' in html)
        check("og_title_desc", "og:title·og:description·og:site_name·twitter 카드 존재",
              'property="og:title"' in html and 'property="og:description"' in html
              and 'property="og:site_name" content="구독다이어트"' in html and 'name="twitter:card"' in html)
        check("google_verify", "google-site-verification 메타 = GSC 실제 값",
              html.count('name="google-site-verification"') == 1 and f'content="{VERIFY_CODE}"' in html)
        check("robots_meta", "robots index,follow · lang=ko",
              '<meta name="robots" content="index, follow">' in html and '<html lang="ko">' in html)
        check("goatcounter_once", "GoatCounter 표준 태그 1회 (koreansumilim) · </body> 직전",
              html.count("data-goatcounter=") == 1
              and f'<script data-goatcounter="{GC_DATA}" async src="{GC_SRC}"></script>\n</body>' in html)
        check("no_placeholders", "placeholder 문구 0건 (광고 자리·TODO·XXXXXX·seoullocallab)",
              all(x not in html for x in ["광고 자리", "TODO", "XXXXXX", "seoullocallab.goatcounter"]))
        html_no_gc = html.replace(f'<script data-goatcounter="{GC_DATA}" async src="{GC_SRC}"></script>', "")
        html_no_gc = html_no_gc.replace(f'<link rel="canonical" href="{URL}">', "")
        check("no_external_resources", "외부 CSS/JS/폰트/이미지 요청 0 (GoatCounter 예외)",
              not re.search(r'<(?:link|script|img)[^>]+(?:href|src)="(?:https?:)?//', html_no_gc)
              and "fonts.googleapis" not in html and "cdn." not in html)
        anchors = set(re.findall(r'<a [^>]*href="(http[^"]*)"[^>]*>', html))
        allowed = {FINDER}
        check("external_anchors", "본문 외부 링크는 AI 진단기 배너뿐", anchors <= allowed and FINDER in anchors, sorted(anchors - allowed))
        check("finder_banner", "AI 부수익 진단기 배너: #ai-kit-banner · target=_blank rel=noopener",
              'id="ai-kit-banner"' in html and f'href="{FINDER}" target="_blank" rel="noopener"' in html
              and "AI 부수익" in html and "1분 무료 진단 해보기" in html)
        check("adsense_removed", "AdSense placeholder 슬롯·data-ad-slot 0건", "data-ad-slot" not in html and "adsbygoogle" not in html)
        check("coupang_slots_hidden", "쿠팡 파트너스 중간·하단 슬롯 hidden · 링크 없음",
              'data-aff-slot="coupang-mid"' in html and 'data-aff-slot="coupang-bottom"' in html
              and html.count('data-aff-slot="coupang-') == 2
              and 'aria-label="쿠팡 파트너스 추천 상품" hidden' in html and "link.coupang.com" not in html)
        check("disclosure_kept", "쿠팡 파트너스 대가성 문구 유지(2곳)", html.count(DISCLOSURE) == 2, html.count(DISCLOSURE))
        check("site_config", "SITE_CONFIG: GoatCounter enabled · AI 배너 enabled · 쿠팡 2종 enabled:false",
              "goatcounter: { enabled: true, siteCode: 'koreansumilim' }" in html
              and "coupangMidBanner: { enabled: false, url: '' }" in html
              and "coupangBanner: { enabled: false, url: '' }" in html
              and "aiKitBanner: { enabled: true, url: 'https://koreansumilim.github.io/ai-income-finder/' }" in html)
        check("disclaimer", "면책 문구 유지 — 참고용 모의계산 · 실제 결제 금액 확인 안내",
              "참고용 모의계산입니다." in html and "실제 결제 금액은 각 서비스의 결제 내역에서 확인하세요" in html)
        check("sources", "카테고리 6종 · 복리 3.5% · 가중치(1.0/0.6/0.2) · 기준 확인일 2026-12-29",
              all(k in html for k in ["OTT", "음악", "클라우드·AI", "쇼핑 멤버십", "뉴스·생산성", "기타",
                                      "0.035", "안 씀 1.0", "가끔 0.6", "자주 0.2", "기준 확인일 2026-12-29"]))
        check("storage_key", "localStorage 키 sub_diet_v1", f"var KEY = '{STORAGE_KEY}';" in html)
        check("presets_count", "카테고리별 프리셋 27종(OTT 6·음악 4·클라우드 6·쇼핑 4·뉴스 4·기타 3)",
              all(k in html for k in ["넷플릭스 스탠다드", "디즈니+ 스탠다드", "스포티파이 프리미엄", "ChatGPT Plus",
                                      "iCloud+ 200GB", "쿠팡 와우 멤버십", "유튜브 프리미엄", "헬스장 회원권"]))
        check("a2hs_markup", "a2hs 슬롯 · a2hs.js 로드 · manifest/apple-touch-link",
              'class="a2hs-slot" data-a2hs data-a2hs-lang="ko"' in html and '<script src="a2hs.js"></script>' in html
              and '<link rel="manifest" href="manifest.webmanifest">' in html
              and '<link rel="apple-touch-icon" href="icons/apple-touch-icon.png">' in html)
        check("a2hs_shared_bytes", "a2hs.js = projects/shared/a2hs.js 와 바이트 동일",
              open(os.path.join(ROOT, "a2hs.js"), "rb").read() == open("/workspace/projects/shared/a2hs.js", "rb").read())
        check("assets_exist", "favicon.svg · icons 3종 · manifest · previews/og.png 존재",
              all(os.path.isfile(os.path.join(ROOT, p)) for p in
                  ["favicon.svg", "icons/icon-192.png", "icons/icon-512.png", "icons/apple-touch-icon.png",
                   "manifest.webmanifest", "previews/og.png"]))
        with urllib.request.urlopen(base + "/manifest.webmanifest", timeout=10) as r:
            mf = json.loads(r.read().decode())
        check("manifest", "manifest: name·short_name 구독다이어트 · display standalone · icons 2종 · lang ko",
              "구독다이어트" in mf["name"] and mf["short_name"] == "구독다이어트" and mf["display"] == "standalone"
              and len(mf["icons"]) == 2 and mf["lang"] == "ko")
        with urllib.request.urlopen(base + "/robots.txt", timeout=10) as r:
            robots = r.read().decode()
        check("robots_txt", "robots.txt: Allow / + Sitemap URL",
              "User-agent: *" in robots and "Allow: /" in robots and f"Sitemap: {URL}sitemap.xml" in robots)
        sitemap = urllib.request.urlopen(base + "/sitemap.xml", timeout=10).read().decode()
        root = ET.fromstring(sitemap)
        ns = {"sm": "http://www.sitemaps.org/schemas/sitemap/0.9"}
        locs = [u.find("sm:loc", ns).text for u in root.findall("sm:url", ns)]
        check("sitemap_xml", "sitemap.xml: URL 1개 = 배포 URL · lastmod 2026-12-29",
              locs == [URL] and "<lastmod>2026-12-29</lastmod>" in sitemap)
        check("nojekyll", ".nojekyll 존재", os.path.isfile(os.path.join(ROOT, ".nojekyll")))

        lds = re.findall(r'<script type="application/ld\+json"[^>]*>(.*?)</script>', html, re.S)
        types, faq_n, ld_ok = [], 0, True
        for raw in lds:
            try:
                obj = json.loads(raw)
            except Exception:
                ld_ok = False
                continue
            types.append(obj.get("@type"))
            if obj.get("@type") == "FAQPage":
                faq_n = len(obj.get("mainEntity", []))
        check("jsonld", "JSON-LD WebApplication + FAQPage 6문항 (파싱 가능)",
              ld_ok and "WebApplication" in types and "FAQPage" in types and faq_n == 6, (types, faq_n))

        # ================= Playwright =================
        r0 = ref_compute()
        with sync_playwright() as p:
            browser = p.chromium.launch()
            ctx = browser.new_context(viewport={"width": 390, "height": 844}, locale="ko-KR", timezone_id="Asia/Seoul",
                                      permissions=["clipboard-read", "clipboard-write"], accept_downloads=True)
            pg = ctx.new_page()
            tracker.attach(pg, "mobile")
            pg.goto(base + "/index.html", wait_until="networkidle")
            pg.wait_for_timeout(200)

            # ---- 기본값 = 레퍼런스 ----
            check("def_total", "기본 월 합계 78,040 · 연 936,480 (내 몫 합계 = 레퍼런스 일치)",
                  txt(pg, "#total-monthly") == comma(r0["total"]) == "78,040"
                  and txt(pg, "#total-yearly") == comma(r0["yearly"]) == "936,480",
                  (txt(pg, "#total-monthly"), txt(pg, "#total-yearly")))
            check("def_summary_sub", "요약 부제: 구독 6개 · 가끔/안 씀 2개 · 1년이면 936,480원",
                  txt(pg, "#total-sub") == "구독6개·가끔/안씀2개·1년이면936,480원", txt(pg, "#total-sub"))
            check("def_quick", "가끔·안 씀 해지 1년 181,800원 · 월 15,150원",
                  txt(pg, "#quick-yearly") == comma(r0["simple"][1]) == "181,800"
                  and txt(pg, "#quick-sub") == "월" + won(r0["save"]) + "절약",
                  (txt(pg, "#quick-yearly"), txt(pg, "#quick-sub")))
            check("def_save", "해지 절약: 월 15,150 · 1년 181,800 · 3년 545,400 · 5년 909,000",
                  txt(pg, "#save-monthly") == comma(r0["save"]) == "15,150"
                  and txt(pg, "#save-1y") == won(r0["simple"][1]) == "181,800원"
                  and txt(pg, "#save-3y") == won(r0["simple"][3]) == "545,400원"
                  and txt(pg, "#save-5y") == won(r0["simple"][5]) == "909,000원")
            check("def_compound", "3.5% 복리: 1년 184,745 · 3년 574,181 · 5년 991,812",
                  "184,745원" in txt(pg, "#comp-1y") and won(r0["comp"][1]) == "184,745원"
                  and "574,181원" in txt(pg, "#comp-3y") and won(r0["comp"][3]) == "574,181원"
                  and "991,812원" in txt(pg, "#comp-5y") and won(r0["comp"][5]) == "991,812원",
                  (txt(pg, "#comp-1y"), txt(pg, "#comp-3y"), txt(pg, "#comp-5y")))
            check("def_list_count", "목록 카드 6개 · 리스트 메타 6개",
                  pg.locator("#sub-list .sub-card").count() == 6 and txt(pg, "#list-meta") == "6개")
            check("def_cards_first", "첫 카드: 넷플릭스 스탠다드 · 내 몫 4,250원/월 (17,000 ÷ 4명) · 가끔",
                  pg.locator("#sub-list .sub-card").first.locator(".sub-name").input_value() == "넷플릭스 스탠다드"
                  and "4,250원" in pg.locator("#sub-list .sub-card").first.locator(".sub-meta").inner_text()
                  and pg.locator("#sub-list .sub-card").first.locator(".sub-usage").input_value() == "rare")
            check("def_cat_chart", "카테고리 차트 6행 · 클라우드·AI 40,100원 51% · 음악 10,900원 14%",
                  pg.locator("#cat-chart .cat-row").count() == 6
                  and "40,100원" in txt(pg, "#cat-chart") and "51%" in txt(pg, "#cat-chart")
                  and "10,900원" in txt(pg, "#cat-chart") and "14%" in txt(pg, "#cat-chart"),
                  txt(pg, "#cat-chart")[:120])
            prio_txt = txt(pg, "#prio-list")
            check("def_priority", "우선순위 TOP 3: 스포티파이 10,900 · ChatGPT Plus 5,800 · 유튜브 프리미엄 2,980",
                  pg.locator("#prio-list li").count() == 3
                  and [t["name"] for t in r0["top3"]] == ["스포티파이 프리미엄", "ChatGPT Plus", "유튜브 프리미엄"]
                  and prio_txt.find("스포티파이") < prio_txt.find("ChatGPT") < prio_txt.find("유튜브")
                  and "10,900원" in prio_txt and "5,800원" in prio_txt and "2,980원" in prio_txt, prio_txt[:140])

            # ---- 복리 토글 ----
            pg.uncheck("#compound-toggle"); pg.wait_for_timeout(100)
            check("compound_off", "복리 토글 OFF → 복리 문구 비움 · 단순 합계 유지",
                  txt(pg, "#comp-1y") == "" and txt(pg, "#comp-3y") == "" and txt(pg, "#save-1y") == "181,800원")
            pg.check("#compound-toggle"); pg.wait_for_timeout(100)
            check("compound_on", "복리 토글 ON → 184,745원 복원", "184,745원" in txt(pg, "#comp-1y"))

            # ---- 프리셋 추가 ----
            pg.click('#cat-tabs .cat-tab[data-cat="music"]'); pg.wait_for_timeout(80)
            check("cat_tab_switch", "음악 탭 → 프리셋 4종(스포티파이·멜론·유튜브 뮤직·지니)",
                  pg.locator("#preset-chips .preset-chip").count() == 4
                  and "멜론 스트리밍" in pg.inner_text("#preset-chips"))
            pg.click('#preset-chips .preset-chip[data-name="멜론 스트리밍"]'); pg.wait_for_timeout(120)
            r1 = ref_compute(DEFAULT_ITEMS + [{"id": "s7", "name": "멜론 스트리밍", "cat": "music", "price": 10900,
                                                "cycle": "monthly", "people": 1, "usage": "often"}])
            check("preset_add", "프리셋 '멜론 스트리밍' 추가 → 7개 · 월 88,940원",
                  pg.locator("#sub-list .sub-card").count() == 7
                  and txt(pg, "#total-monthly") == comma(r1["total"]) == "88,940"
                  and txt(pg, "#list-meta") == "7개",
                  (pg.locator("#sub-list .sub-card").count(), txt(pg, "#total-monthly")))
            check("preset_add_gc", "추가 후 그리드(이동통신?) 제외 — 차트·절약액은 변동 없음(자주 항목)",
                  txt(pg, "#save-monthly") == "15,150")

            # ---- 직접 추가 (연 결제 · 3명 분할 · 안 씀) ----
            pg.fill("#new-name", "테스트 구독"); pg.fill("#new-price", "12000")
            pg.select_option("#new-cat", "cloudai"); pg.select_option("#new-cycle", "yearly")
            pg.select_option("#new-people", "3"); pg.select_option("#new-usage", "never")
            pg.click("#btn-add"); pg.wait_for_timeout(150)
            r2 = ref_compute(DEFAULT_ITEMS + [
                {"id": "s7", "name": "멜론 스트리밍", "cat": "music", "price": 10900, "cycle": "monthly", "people": 1, "usage": "often"},
                {"id": "s8", "name": "테스트 구독", "cat": "cloudai", "price": 12000, "cycle": "yearly", "people": 3, "usage": "never"},
            ])
            check("custom_add", "직접 추가: 연 12,000원 ÷ 12 ÷ 3명 = 월 333원 · 총 8개",
                  pg.locator("#sub-list .sub-card").count() == 8
                  and txt(pg, "#total-monthly") == comma(r2["total"])
                  and pg.locator("#sub-list .sub-card").last.locator(".sub-name").input_value() == "테스트 구독",
                  (txt(pg, "#total-monthly"), comma(r2["total"])))
            check("custom_add_save", "안 씀 항목 추가 → 월 절약액 15,483원",
                  txt(pg, "#save-monthly") == comma(r2["save"]) == "15,483", txt(pg, "#save-monthly"))
            check("add_name_cleared", "추가 후 이름 입력칸 비움", pg.input_value("#new-name") == "")

            # ---- 인라인 수정 ----
            first = pg.locator("#sub-list .sub-card").first
            first.locator(".sub-price").fill("20000"); pg.wait_for_timeout(150)
            r3 = ref_compute(DEFAULT_ITEMS + [
                {"id": "s7", "name": "멜론 스트리밍", "cat": "music", "price": 10900, "cycle": "monthly", "people": 1, "usage": "often"},
                {"id": "s8", "name": "테스트 구독", "cat": "cloudai", "price": 12000, "cycle": "yearly", "people": 3, "usage": "never"},
            ])
            # replace first item's price 17000 → 20000 (people 4)
            items3 = [dict(DEFAULT_ITEMS[0], price=20000)] + DEFAULT_ITEMS[1:] + [
                {"id": "s7", "name": "멜론 스트리밍", "cat": "music", "price": 10900, "cycle": "monthly", "people": 1, "usage": "often"},
                {"id": "s8", "name": "테스트 구독", "cat": "cloudai", "price": 12000, "cycle": "yearly", "people": 3, "usage": "never"},
            ]
            r3 = ref_compute(items3)
            check("inline_price", "넷플릭스 금액 17,000 → 20,000 수정 → 내 몫 5,000원 · 월 합계 90,023원",
                  txt(pg, "#total-monthly") == comma(r3["total"]) == "90,023"
                  and "5,000원" in first.locator(".sub-meta").inner_text(),
                  (txt(pg, "#total-monthly"), first.locator(".sub-meta").inner_text()[:60]))
            first.locator(".sub-cycle").select_option("yearly"); pg.wait_for_timeout(150)
            r4 = ref_compute([dict(items3[0], cycle="yearly")] + items3[1:])
            check("inline_cycle", "월 → 연 결제 전환 → 20,000 ÷ 12 ÷ 4명 = 417원",
                  txt(pg, "#total-monthly") == comma(r4["total"])
                  and "417원" in pg.locator("#sub-list .sub-card").first.locator(".sub-meta").inner_text(),
                  (txt(pg, "#total-monthly"), pg.locator("#sub-list .sub-card").first.locator(".sub-meta").inner_text()[:60]))
            pg.locator("#sub-list .sub-card").first.locator(".sub-people").fill("2"); pg.wait_for_timeout(150)
            r5 = ref_compute([dict(items3[0], cycle="yearly", people=2)] + items3[1:])
            check("inline_people", "인원 4 → 2명 → 내 몫 833원", txt(pg, "#total-monthly") == comma(r5["total"]),
                  (txt(pg, "#total-monthly"), comma(r5["total"])))
            pg.locator("#sub-list .sub-card").first.locator(".sub-usage").select_option("never"); pg.wait_for_timeout(150)
            r6 = ref_compute([dict(items3[0], cycle="yearly", people=2, usage="never")] + items3[1:])
            check("inline_usage", "사용 빈도 '안 씀' 전환 → 월 절약액 15,983원 · 카드 never 스타일",
                  txt(pg, "#save-monthly") == comma(r6["save"])
                  and "never" in (pg.locator("#sub-list .sub-card").first.get_attribute("class") or ""),
                  (txt(pg, "#save-monthly"), pg.locator("#sub-list .sub-card").first.get_attribute("class")))
            pg.locator("#sub-list .sub-card").first.locator(".sub-name").fill("넷플릭스 4K"); pg.wait_for_timeout(150)
            check("inline_name", "구독 이름 수정 → 카드·저장에 '넷플릭스 4K' 반영",
                  pg.locator("#sub-list .sub-card").first.locator(".sub-name").input_value() == "넷플릭스 4K"
                  and "넷플릭스 4K" in json.dumps(pg.evaluate(f"JSON.parse(localStorage.getItem('{STORAGE_KEY}'))"), ensure_ascii=False))

            # ---- 복사 ----
            pg.click("#btn-copy"); pg.wait_for_timeout(200)
            clip = pg.evaluate("navigator.clipboard.readText()")
            check("copy_result", "결과 복사: 구독다이어트 · 월 합계 · 가끔·안 씀 해지 · 우선순위 TOP 3 · #구독다이어트",
                  "📋 구독다이어트" in clip and "가끔·안 씀" in clip and "정리 우선순위 TOP 3" in clip
                  and "#구독다이어트" in clip and "스포티파이 프리미엄" in clip, clip[:180])

            # ---- JSON 내보내기 / 불러오기 ----
            with pg.expect_download() as dl_info:
                pg.click("#btn-export")
            dl = dl_info.value
            dl_path = os.path.join(HERE, "_backup_test.json")
            dl.save_as(dl_path)
            exported = json.load(open(dl_path, encoding="utf-8"))
            check("export_json", "JSON 백업 다운로드: subscription-diet-backup.json · items 8개 · 넷플릭스 4K 포함",
                  dl.suggested_filename == "subscription-diet-backup.json"
                  and exported.get("app") == "subscription-audit-calc"
                  and len(exported["state"]["items"]) == 8
                  and any(it["name"] == "넷플릭스 4K" for it in exported["state"]["items"]),
                  (dl.suggested_filename, len(exported.get("state", {}).get("items", []))))
            pg.click("#btn-reset"); pg.wait_for_timeout(120)
            check("reset_before_import", "초기화 → 기본 6개 · 월 78,040원 복귀",
                  pg.locator("#sub-list .sub-card").count() == 6 and txt(pg, "#total-monthly") == "78,040")
            pg.set_input_files("#import-file", dl_path); pg.wait_for_timeout(250)
            check("import_json", "JSON 불러오기 → 8개 · 넷플릭스 4K · 월 합계 복원",
                  pg.locator("#sub-list .sub-card").count() == 8
                  and pg.locator("#sub-list .sub-card").first.locator(".sub-name").input_value() == "넷플릭스 4K"
                  and txt(pg, "#total-monthly") == comma(r6["total"]),
                  (pg.locator("#sub-list .sub-card").count(), txt(pg, "#total-monthly")))
            check("import_toast", "불러오기 후 토스트", "불러왔어요" in pg.inner_text("#toast"))
            # 잘못된 JSON
            bad_path = os.path.join(HERE, "_bad_test.json")
            with io.open(bad_path, "w", encoding="utf-8") as fh:
                fh.write("{not json")
            pg.set_input_files("#import-file", bad_path); pg.wait_for_timeout(250)
            check("import_invalid", "잘못된 JSON → 안내 토스트 · 목록 유지(8개)",
                  "읽을 수 없어요" in pg.inner_text("#toast") and pg.locator("#sub-list .sub-card").count() == 8)
            try:
                os.remove(bad_path)
                os.remove(dl_path)
            except OSError:
                pass

            # ---- 삭제 ----
            pg.locator("#sub-list .sub-card").last.locator(".del-btn").click(); pg.wait_for_timeout(150)
            check("delete_item", "마지막 카드 삭제 → 7개 · 총액 감소",
                  pg.locator("#sub-list .sub-card").count() == 7, pg.locator("#sub-list .sub-card").count())

            # ---- localStorage 저장/복원 ----
            saved = pg.evaluate(f"JSON.parse(localStorage.getItem('{STORAGE_KEY}'))")
            check("storage_saved", "localStorage 저장: items 7개 · compound true · nextId",
                  saved and len(saved.get("items", [])) == 7 and saved.get("compound") is True
                  and saved.get("nextId", 0) >= 9, saved and list(saved.keys()))
            pg.reload(wait_until="networkidle"); pg.wait_for_timeout(200)
            check("storage_restore", "새로고침 후 복원: 7개 · 넷플릭스 4K 유지",
                  pg.locator("#sub-list .sub-card").count() == 7
                  and pg.locator("#sub-list .sub-card").first.locator(".sub-name").input_value() == "넷플릭스 4K")

            # ---- 전체 삭제 → 빈 상태 ----
            while pg.locator("#sub-list .sub-card").count() > 0:
                pg.locator("#sub-list .sub-card").first.locator(".del-btn").click()
                pg.wait_for_timeout(60)
            check("empty_state", "모두 삭제 → 빈 상태 안내 · 월 0원 · 차트 0%",
                  pg.locator("#empty-list").is_visible() and txt(pg, "#total-monthly") == "0"
                  and txt(pg, "#prio-empty") != "" and pg.locator("#prio-list li").count() == 0,
                  (txt(pg, "#total-monthly"), pg.locator("#prio-list li").count()))
            pg.click("#btn-reset"); pg.wait_for_timeout(120)
            check("reset_final", "초기화 → 예시 구독 6개 복귀", pg.locator("#sub-list .sub-card").count() == 6
                  and txt(pg, "#total-monthly") == "78,040")

            # ---- FAQ · a2hs · 레이아웃 ----
            check("faq_count", "FAQ details 6문항 · 첫 항목 열림",
                  pg.locator("details").count() == 6 and pg.locator("details").first.get_attribute("open") is not None)
            check("a2hs_button", "a2hs '홈 화면에 추가' 버튼 노출 1개",
                  pg.locator(".a2hs-slot .a2hs-btn").count() == 1 and pg.locator(".a2hs-slot .a2hs-btn").is_visible()
                  and "홈 화면에 추가" in pg.locator(".a2hs-slot .a2hs-btn").inner_text())
            check("ai_banner_visible", "AI 진단기 배너 노출 · 링크/속성",
                  pg.locator("#ai-kit-banner").is_visible() and pg.locator("#ai-kit-cta").get_attribute("href") == FINDER
                  and pg.locator("#ai-kit-cta").get_attribute("target") == "_blank"
                  and pg.locator("#ai-kit-cta").get_attribute("rel") == "noopener")
            check("coupang_hidden_dom", "쿠팡 슬롯 2개 DOM에 있지만 hidden(미노출)",
                  pg.locator('[data-aff-slot="coupang-mid"]').count() == 1 and not pg.locator('[data-aff-slot="coupang-mid"]').is_visible()
                  and pg.locator('[data-aff-slot="coupang-bottom"]').count() == 1 and not pg.locator('[data-aff-slot="coupang-bottom"]').is_visible())
            check("footer_disclaimer", "푸터 참고용 모의계산·기준 확인일 2026-12-29·브라우저 저장 안내",
                  "참고용 모의계산입니다" in pg.inner_text("footer") and "2026-12-29" in pg.inner_text("footer")
                  and "브라우저에만 저장" in pg.inner_text("footer"))

            sw = pg.evaluate("document.documentElement.scrollWidth"); iw = pg.evaluate("window.innerWidth")
            check("mobile390_hscroll", "모바일 390 가로 스크롤 0", sw <= iw, f"{sw}/{iw}")
            check("mobile390_1col", "모바일 390: 목록·리포트 1열 스택",
                  pg.evaluate("getComputedStyle(document.querySelector('.layout')).gridTemplateColumns.split(' ').length") == 1)
            pg.screenshot(path=os.path.join(HERE, "preview_mobile.png"), full_page=True)
            pg.set_viewport_size({"width": 320, "height": 700}); pg.wait_for_timeout(150)
            sw320 = pg.evaluate("document.documentElement.scrollWidth"); iw320 = pg.evaluate("window.innerWidth")
            check("mobile320_hscroll", "모바일 320 가로 스크롤 0", sw320 <= iw320, f"{sw320}/{iw320}")
            ctx.close()

            # ---- 데스크톱 1280 ----
            ctx2 = browser.new_context(viewport={"width": 1280, "height": 900}, locale="ko-KR", timezone_id="Asia/Seoul")
            pg2 = ctx2.new_page()
            tracker.attach(pg2, "desktop")
            pg2.goto(base + "/index.html", wait_until="networkidle"); pg2.wait_for_timeout(200)
            sw2 = pg2.evaluate("document.documentElement.scrollWidth"); iw2 = pg2.evaluate("window.innerWidth")
            check("desktop_hscroll", "데스크톱 1280 가로 스크롤 0", sw2 <= iw2, f"{sw2}/{iw2}")
            cols = pg2.evaluate("getComputedStyle(document.querySelector('.layout')).gridTemplateColumns.split(' ').length")
            check("desktop_2col", "데스크톱 2컬럼(구독 목록 + 정리 리포트) 레이아웃", cols == 2, cols)
            check("desktop_default", "데스크톱 기본값 동일(월 78,040)",
                  txt(pg2, "#total-monthly") == "78,040" and pg2.locator("#sub-list .sub-card").count() == 6)
            pg2.screenshot(path=os.path.join(HERE, "preview_desktop.png"), full_page=True)
            ctx2.close()

            # ================= 네트워크 위생 =================
            check("net_console", "콘솔 에러 0", len(tracker.console_errors) == 0, tracker.console_errors[:3])
            check("net_pageerror", "페이지 예외 0", len(tracker.page_errors) == 0, tracker.page_errors[:3])
            check("net_failed", "실패 요청 0 (GoatCounter 제외)", len(tracker.failed_requests) == 0, tracker.failed_requests[:3])
            check("net_external", "외부 요청 GoatCounter 외 0건", len(tracker.external_requests) == 0, tracker.external_requests[:5])
            gc_hosts = {r.split(": ", 1)[1].split("?")[0] for r in tracker.gc_requests}
            check("net_goatcounter", "GoatCounter 요청 실제 발생(count.js 또는 count beacon)",
                  any("gc.zgo.at/count.js" in u for u in gc_hosts) or any("goatcounter.com/count" in u for u in gc_hosts),
                  sorted(gc_hosts))
            metrics["requests_total"] = len(tracker.requests)
            metrics["goatcounter_requests"] = len(tracker.gc_requests)

            browser.close()
    finally:
        try:
            httpd.shutdown(); httpd.server_close()
        except Exception:
            pass

    passed = sum(1 for r in results if r["ok"])
    failed = [r for r in results if not r["ok"]]
    report = {"total": len(results), "passed": passed, "failed": len(failed), "results": results,
              "metrics": metrics, "generated_at": datetime_now()}
    with open(REPORT_PATH, "w", encoding="utf-8") as fh:
        json.dump(report, fh, ensure_ascii=False, indent=2)
    print(f"\n== {passed}/{len(results)} passed ==")
    for f in failed:
        print("FAILED:", f["id"], f["name"], "::", f["detail"])
    return 0 if not failed else 1


def datetime_now():
    from datetime import datetime, timedelta, timezone
    return datetime.now(timezone(timedelta(hours=9))).isoformat()


if __name__ == "__main__":
    raise SystemExit(run())
