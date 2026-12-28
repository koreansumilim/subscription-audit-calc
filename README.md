# 구독다이어트 — 고정 구독료 절약 & 정리 리포트 계산기 (`subscription-audit-calc`)

- **Live**: https://koreansumilim.github.io/subscription-audit-calc/
- **Repo**: `koreansumilim/subscription-audit-calc` (GitHub Pages · main / root)
- **Built**: 2026-12-29 (한국어, 데스크톱 + 모바일)

## 기능

- **카테고리 6종 + 프리셋 27종**(예시 금액 · 추가 후 카드에서 수정): OTT(넷플릭스·디즈니+·티빙·웨이브·쿠팡플레이·왓챠) · 음악(스포티파이·멜론·유튜브 뮤직·지니) · 클라우드·AI(ChatGPT Plus·Claude Pro·iCloud+·Google One·Canva Pro·Notion Plus) · 쇼핑 멤버십(쿠팡 와우·네이버 플러스·컬리·무신사) · 뉴스·생산성(유튜브 프리미엄·Adobe CC·뉴스레터·Microsoft 365) · 기타(헬스장·정기배송·게임 패스)
- **구독 카드 인라인 편집**: 이름·금액·결제 주기(월/연)·인원 분할(1~8명)·사용 빈도(자주/가끔/안 씀) · 삭제
- **요약**: 내 몫 월 합계 · 1년 구독료 · 가끔·안 씀 해지 시 1년 절약
- **정리 리포트**: 카테고리 비중 막대 차트(금액·%), ‘가끔·안 씀’ 항목만 해지 시 월 절약액과 1년/3년/5년 절약액(단순 합계) + 연 3.5% 예금 월 복리 비교(토글), 정리 우선순위 TOP 3(내 몫 월 금액 × 가중치 안 씀 1.0·가끔 0.6·자주 0.2)
- 결과 텍스트 복사 · **JSON 백업 다운로드/불러오기** · `localStorage` 자동 저장(`sub_diet_v1`) · 예시 6개 구독 초기화
- 기본 회귀값: 구독 6개(넷플릭스 4명 분할 4,250 · 유튜브 프리미엄 14,900 · ChatGPT Plus 29,000 · 쿠팡 와우 7,890 · 스포티파이 10,900 · iCloud+ 200GB 11,100) → 월 **78,040원**, 연 936,480원, 가끔·안 씀 해지 월 **15,150원** → 1년 181,800 / 3년 545,400 / 5년 909,000원, 3.5% 복리 1년 184,745 / 3년 574,181 / 5년 991,812원, TOP 3 스포티파이(10,900) · ChatGPT Plus(5,800) · 유튜브 프리미엄(2,980)

## 수익화

- **AI 부수익 1분 진단기 배너** enabled: `https://koreansumilim.github.io/ai-income-finder/`
- **쿠팡 파트너스 슬롯 2종**(`coupangMidBanner`·`coupangBanner`) `enabled:false` 기본 숨김 — 대가성 문구 유지(05:30 이전 실행이라 쿠팡 파트너스 접속·링크 발급 없음)
- **GoatCounter** `koreansumilim` 표준 태그 1회 (`</body>` 직전)
- **a2hs** `a2hs.js`(projects/shared와 바이트 동일) · manifest · icons · `<div class="a2hs-slot" data-a2hs data-a2hs-lang="ko">`
- **SEO** title/description/canonical/OG(`previews/og.png` 1200×630)/Twitter, JSON-LD `WebApplication` + `FAQPage`(6문항), `robots.txt`, `sitemap.xml`(lastmod 2026-12-29), `google-site-verification`

## 디자인

파스텔 피치·버터크림·코랄 라벤더, 매거진 마스트헤드 + 체크리스트/구독 카드 + 정리 리포트 2컬럼 레이아웃.

## 검증

`python3 tests/verify_app.py` — 로컬 **78/78** (정적 검사 + 파이썬 독립 레퍼런스 교차검증 + Playwright 1280/390/320, 콘솔 오류 0, 외부 요청 GoatCounter 외 0).

## 면책

참고용 모의계산입니다. 구독 요금·할인·환율·프로모션은 시점과 요금제에 따라 달라지며, 실제 결제 금액은 각 서비스의 결제 내역에서 확인하세요. 복리 비교는 세전 단순 가정이에요.
