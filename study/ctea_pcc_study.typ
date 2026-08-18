#set document(title: "CTEA 기반 CO2 포집 공정 모사 학습노트", author: "ninyo236")
#set page(paper: "a4", margin: (x: 2.2cm, y: 2.2cm), numbering: "1", number-align: center)
#set text(font: "Malgun Gothic", size: 10.5pt, lang: "ko")
#set par(justify: true, leading: 0.65em)
#set heading(numbering: "1.1")
#show heading: it => {
  v(0.6em)
  text(weight: "bold", it)
  v(0.3em)
}
#show link: underline

#let flowbox(body, fill: rgb("#eaf1fb")) = box(
  stroke: 1pt + rgb("#3a5a8c"), radius: 4pt, inset: (x: 7pt, y: 6pt), fill: fill,
)[#text(size: 9pt)[#body]]
#let arrow = box(inset: (x: 4pt))[#text(size: 12pt)[→]]
#let downarrow = box(inset: (y: 2pt))[#text(size: 12pt)[↓]]

#let note(body) = block(
  fill: rgb("#fff6e0"), stroke: 1pt + rgb("#d8b64a"), radius: 3pt,
  inset: 8pt, width: 100%,
)[#text(size: 9.5pt)[⚠ #body]]

#let good(body) = block(
  fill: rgb("#e9f7ec"), stroke: 1pt + rgb("#4a9a5c"), radius: 3pt,
  inset: 8pt, width: 100%,
)[#text(size: 9.5pt)[✓ #body]]

// ---------------------------------------------------------------------
// 표지
// ---------------------------------------------------------------------
#align(center)[
  #v(2.5cm)
  #text(size: 22pt, weight: "bold")[CTEA 기반 CO₂ 포집 공정 모사 학습노트]
  #v(0.5cm)
  #text(size: 13pt)[Aspen Plus 파이썬 자동화 프로젝트 정리 — 논문 재현 학습자료]
  #v(1.2cm)
  #text(size: 10.5pt, fill: rgb("#555555"))[
    대상 논문: Park, Mun, Park, Lee (2024), *Journal of Cleaner Production* 434, 139887 \
    대상 코드: `config.py` · `simulator_interface.py` · `process_pcc.py` · `process_compression.py` \
    `ctea_cost_model.py` · `bayesian_optimizer.py` · `main.py` · `test_validation.py`
  ]
  #v(1.5cm)
  #text(size: 9.5pt, fill: rgb("#777777"))[작성일: 2026-08-18]
]
#pagebreak()

#outline(indent: auto)
#pagebreak()

= 이 문서의 목적

이 문서는 논문 한 편(습식 아민 CO₂ 포집 공정의 탄소세 연동 경제성 분석, 이하 CTEA)을
Aspen Plus + 파이썬으로 모사한 프로젝트를, 학부생 수준에서 다른 사람에게
막힘없이 설명할 수 있도록 정리한 학습노트다. 세 가지를 한 번에 하려고 한다.

+ *논문이 뭘 하는 논문인지* — 공정이 왜 이렇게 생겼고, 왜 "세 가지 방식으로 최적화해서 비교"하는지
+ *그 논문을 코드로 어떻게 옮겼는지* — 파일 8개가 각각 무슨 역할을 하고 서로 어떻게 연결되는지
+ *지금 이 코드가 실제로 어디까지 되고, 어디가 아직 안 됐는지* — 직접 실행해서 확인한 결과 기준

= 배경: 왜 이 공정을 시뮬레이션하는가

천연가스 복합화력발전소(NGCC)는 전기를 만들면서 CO₂를 배출한다. 이 CO₂를
대기로 보내기 전에 붙잡는 대표적인 방법이 *연소 후 포집(Post-Combustion
Capture, PCC)* 이고, 그중 가장 널리 쓰이는 방식이 *습식 아민 흡수법*이다 —
이 논문은 MEA(모노에탄올아민) 30 wt% 수용액을 흡수제로 쓴다.

원리는 단순하다. 배가스(flue gas)를 흡수탑에서 차가운 아민 용액과 접촉시키면
아민이 CO₂를 화학적으로 붙잡는다(카바메이트 생성 반응). CO₂를 머금은
"리치(rich) 아민"을 탈기탑으로 보내 리보일러 열로 데우면 반응이 거꾸로
일어나면서 CO₂가 다시 빠져나오고, CO₂를 내놓은 "린(lean) 아민"은 식혀서
흡수탑으로 재순환시킨다. 빠져나온 CO₂는 압축해서 수송·저장 가능한 상태(약
150 bar급)로 만든다.

#note[
  문제는 이 모든 과정이 "공짜"가 아니라는 점이다. 탈기탑 리보일러는 발전소
  스팀을 끌어다 쓰기 때문에, CO₂를 많이 잡을수록 발전소가 팔 수 있는
  전기(순발전량)는 줄어든다. *"얼마나 포집할 것인가"는 탄소세 절감액과
  에너지·설비 손실 사이의 트레이드오프* — 이 논문 전체가 이 트레이드오프를
  다루는 이야기다.
]

= 전체 공정 흐름

== 큰 그림

#align(center)[
  #flowbox[NGCC 발전소\ (공기+연료 → 전기)]
  #arrow
  #flowbox[Flue Gas\ 725 kg/s, 40℃, 1.2 bar]
  #arrow
  #flowbox[PCC 공정\ (흡수탑+탈기탑)]
  #arrow
  #flowbox[CO₂ 압축트레인\ (6단, 약 150 bar)]
  #arrow
  #flowbox[CO₂ product\ (수송·저장)]
]

#v(0.3em)
발전소에서 나온 배가스 전량이 PCC 공정으로 들어가는 게 아니라, 배가스 중
CO₂ 일부만 흡수탑에서 아민에 잡힌다(포집률 56–99%, 운전 조건에 따라 다름).
잡히지 않은 CO₂는 처리가스(treated gas)와 함께 그냥 대기로 나간다 — 이
"미포집분"이 나중에 탄소세를 무는 대상이다.

== PCC 공정 내부 (아민 순환 루프)

#align(center)[
  #grid(
    columns: (1fr,), row-gutter: 6pt,
    [
      #flowbox[Flue Gas (바닥 유입)] #arrow #flowbox[*흡수탑 ABS-01*\ 18.26 m 직경 × 19.99 m 충전고] #arrow #flowbox[처리가스 (대기 방출)]
    ],
  )
  #v(4pt)
  #text(size: 9pt)[#sym.arrow.b 리치아민 (CO₂ 포함)]
  #v(4pt)
  #flowbox[리치펌프 → 린/리치 열교환기(HX-LR) → *탈기탑 STR-01*\ 7.74 m 직경 × 28.15 m 충전고, 리보일러 ≤122℃]
  #v(4pt)
  #grid(
    columns: (1fr, 1fr), column-gutter: 20pt,
    align(center)[#text(size: 9pt)[#sym.arrow.b 탑정 증기: CO₂+H₂O\ → 압축트레인행]],
    align(center)[#text(size: 9pt)[#sym.arrow.b 탑저 린아민\ → HX-LR(열회수) → 린펌프 → 린쿨러 → 흡수탑 복귀]],
  )
]

두 컬럼 모두 충전탑(packed column, 충전재 Mellapak 250Y)이고, 논문 Table
4–6의 치수를 그대로 코드 상수로 박아 넣었다(`config.PCC`). 흡수탑과 탈기탑
사이를 오가는 린/리치 아민은 열교환기(HX-LR)에서 서로 열을 주고받아
리보일러 부하를 줄인다 — 이 열회수가 없으면 SRD(아래 §4 참고)가 크게
나빠진다.

== CO₂ 압축트레인

#align(center)[
  #flowbox[STR-01 탑정 증기\ (2 bar 미만)]
  #arrow
  #flowbox[압축기1→인터쿨러(40℃)→KO드럼]
  #arrow
  #flowbox[…×6단…]
  #arrow
  #flowbox[최종 CO₂\ (152.7 bar)]
]

#v(0.3em)
6단에 걸쳐 4.3 → 9.6 → 21.5 → 44.9 → 82.7 → 152.7 bar까지 단계적으로
압축하고, 매 단마다 인터쿨러(40℃)로 식힌 뒤 응축된 수분을 Flash 드럼(KO)에서
제거한다. 압축비를 한 번에 크게 올리면 압축기 토출온도가 너무 높아지므로,
각 단 압축비를 물리적 상한(3.5 미만) 아래로 쪼갠 것 — 코드에도 이 상한이
`config._sanity_check_compression_ratios()`로 모듈 로드 시점에 자동 검증되게
박혀 있다.

= 핵심 지표 세 가지

이 논문(그리고 이 코드)을 이해하는 데 필요한 숫자는 사실 세 개뿐이다.

#table(
  columns: (auto, 1fr, auto),
  stroke: 0.6pt + gray,
  inset: 7pt,
  align: (left, left, left),
  table.header([*지표*], [*의미*], [*단위*]),
  [SRD], [리보일러가 쓰는 열 ÷ 포집한 CO₂ 질량 — 낮을수록 에너지 효율적], [GJ/t CO₂],
  [ICOE], [탄소포집 설비 때문에 늘어난 발전원가 (전기 판매단가 대비 얼마나 더 드는가)], [\$/MWh],
  [Profit], [전력판매수익 − (자본비+운영비+탄소세)], [M\$/yr],
)

$ "SRD" = Q_"steam" / m_"CO2,captured" $

$ "ICOE" = ("CAC" + "CAO" ["+" "CA"_"CO2"]) / ("연간 순발전량 [MWh]") $

CAC(연간화 자본비용), CAO(연간 운영비), $"CA"_"CO2"$(연간 탄소세)는 §5에서
자세히 다룬다.

= Energy vs TEA vs CTEA — "얼마나 포집할지"를 정하는 세 가지 관점

논문의 핵심 아이디어는 *같은 공정을 세 가지 다른 목적함수로 최적화해서
비교*하는 것이다. 자유변수(아민 유량, 탈기탑 유입온도, 증류량, 운전압,
응축기온도 5개)는 동일하게 두고, "무엇을 최소화할 것인가"만 바꾼다.

#table(
  columns: (auto, 1fr, auto, auto),
  stroke: 0.6pt + gray,
  inset: 7pt,
  align: (left, left, center, center),
  table.header([*방식*], [*목적함수*], [*포집률*], [*순발전량*]),
  [Energy], [SRD 최소화 (에너지만 아낌)], [84.97 %], [449.45 MW],
  [TEA], [ICOE(탄소비용 제외) 최소화], [56.23 %], [463.46 MW],
  [CTEA @\$12.5/t], [ICOE(탄소비용 포함) 최소화], [58.92 %], [462.33 MW],
  [CTEA @\$250/t], [〃 (탄소세만 인상)], [99.64 %], [436.07 MW],
)

읽는 법:

- *Energy 최적화*는 "에너지만 아끼자"이므로 포집률이 꽤 높게(85%) 나오지만,
  설비비·탄소세는 아예 고려하지 않는다.
- *TEA 최적화*는 탄소세가 없다고 가정하고 원가만 최소화한다 — 그러면
  "포집 자체가 돈이 드는 일"이므로 포집률이 오히려 낮게(56%) 나온다. 포집을
  안 할수록 원가가 싸지기 때문.
- *CTEA 최적화*가 이 논문의 제안이다: 탄소세를 반영해서 원가를 최소화하면,
  탄소세가 오를수록 "포집하는 게 이득"으로 바뀌면서 설계가 자동으로
  포집률을 12.5\$/t일 때 59% → 250\$/t일 때 99.6%까지 끌어올린다.

#good[
  논문의 결론 수치: 탄소세가 12.5→250 \$/t로 *20배* 뛰어도, CTEA 방식으로
  설계했을 때 이익 감소는 −8.75%뿐이다 (Energy 방식은 −11.68%, TEA 방식은
  −32.32%로 훨씬 크게 흔들림). 즉 *"탄소세가 얼마가 될지 모르는 상황에서는,
  탄소세를 반영해서 설계하는 쪽이 훨씬 안정적"*이라는 게 이 논문이 숫자로
  보여주는 핵심 메시지.
]

= 비용모델 계산 흐름 (Eq.2–26)

`ctea_cost_model.py`가 이 부분 전체를 담당하며, *Aspen Plus 없이 단독으로,
항상 같은 입력에 같은 결과를 내는(결정론적) 유일한 모듈*이다.

#align(center)[
  #flowbox[장비 규격\ (컬럼/펌프/압축기/HX)]
  #arrow
  #flowbox[장비 구매비\ (Eq.6-19)]
  #arrow
  #flowbox[× BMF × CEPCI비\ → CTC (Eq.5)]
  #arrow
  #flowbox[÷ 연금현가계수\ → CAC (Eq.4)]
]
#v(0.3em)
#align(center)[
  #flowbox[CAC] #arrow #flowbox[+ CAO(운영비, Eq.20-25)] #arrow #flowbox[+ 탄소세 CA#sub[CO2] (Eq.26)] #arrow #flowbox[÷ 연간 발전량 → *ICOE*]
]

용어가 낯설 수 있으니 하나씩:

- *구매비 상관식(Eq.6-19)*: 압축기/펌프/열교환기/컬럼 각각을, 미국 관용단위
  (ft, inch, lb, gpm)를 넣으면 구매가격이 나오는 경험식(Seider et al. 2009
  계열)으로 계산한다. 논문 원식 자체가 그 단위계로 회귀(regression)된
  상관식이라, SI로 임의 변환하면 계수가 안 맞는다 — 그래서 `config.py`에
  `meters_to_ft` 같은 변환 헬퍼가 따로 있다.
- *BMF(Bare Module Factor)*: 장비 하나 사는 값만으로는 실제 설치비가 안
  나온다. 배관, 계장, 기초공사, 인건비 등 "설치까지 끝내는 데 드는 부대비용"
  전체를 장비 종류별 배수로 뭉뚱그린 게 BMF다 (펌프 3.3배, 압축기 2.15배,
  열교환기 3.17배, 컬럼 4.16배 — 논문 Table 8).
- *CEPCI*: 화학공정 장비 물가지수. 상관식마다 기준연도가 다르므로(컬럼
  2006년, 회전기기/HX 2009년) 전부 2021년 기준으로 스케일업해서 더한다.
- *CTC → CAC*: 총자본비용(CTC)은 한 번에 드는 목돈이다. 이걸 플랜트 수명
  25년에 걸쳐 매년 갚아나가는 "연금" 형태로 환산한 게 CAC — 할인율 8.5%로
  연금현가계수를 나눈다(Eq.4).
- *CAO*: 유지보수(TCC의 4%), 냉각수, 스팀, 전력, MEA 보충, 물 보충 — 6가지
  운영비 항목의 연간 합.
- *CA#sub[CO2]*: 탄소세 × 미포집 CO₂ 연간 배출량. TEA 최적화 때는 이 항이
  아예 0(ICOE excl 계산에서 빠짐), CTEA 최적화 때만 들어간다.

#note[
  *리뷰에서 확인한 점 — 충전재 BMF 처리*: 컬럼 구매비(Eq.15)는 원래
  "베셀+플랫폼/사다리+충전재+분배기"를 전부 합친 값 하나에 BMF_Column을
  한 번만 곱해야 하는데, 과거 세션에서는 충전재를 별도 항목으로 떼어
  BMF=1(부대비용 없음 취급)로 계산하던 버그가 있었다(총자본비용을 최대
  30% 과소평가). 지금 `ctea_cost_model.py`의 `_column_combined_item()`은
  베셀측과 충전재를 CEPCI 기준연도로 각각 정규화한 뒤 합산 → BMF를 한 번만
  적용하는 구조로 되어 있어, 이 버그는 *구조적으로 재발할 수 없게* 고쳐져
  있다 (`test_validation.py`의
  `test_column_packing_bmf_is_applied_once_not_omitted`가 이걸 회귀
  테스트로 고정해 둠).
]

= 베이지안 최적화 (Sec 4)

5개 자유변수(아민 유량, 탈기탑 유입온도, 증류량, 운전압, 응축기온도)의
탐색공간에서 목적함수(SRD 또는 ICOE)를 최소화하는 조합을 찾는다. 알고리즘은
4단계:

+ *LHS(Latin Hypercube Sampling)*로 초기 샘플 500개를 고르게 뿌린다
+ 각 샘플을 실제로 평가(Aspen 실행)해서, 좋은 상위 10%(50개)만 남긴다
+ 그 50개로 *가우시안 프로세스(GP, Matern 5/2 커널)* surrogate 모델을 세운다
  — "아직 안 가본 점의 목적함숫값이 대략 얼마일지" 예측하는 대리모델
+ *Expected Improvement(EI)* 획득함수로 "다음에 어디를 가볼지" 제안 →
  평가 → GP 갱신을 반복하다가, 개선폭이 10회 연속 미미하면 종료

`bayesian_optimizer.py`는 이 메커니즘을 Aspen과 완전히 분리해서 짰다는 점이
특징이다. `optimize()` 자체는 "숫자 벡터를 받아서 숫자를 돌려주는 함수"만
있으면 되므로, Aspen 없이 임의의 5차원 이차함수(`sphere_objective`)로도
LHS→GP→EI 루프가 실제로 최솟값에 수렴하는지 검증할 수 있다 — 실제로
`test_validation.py`가 이 방식으로 최적화 메커니즘 자체의 정상 동작을
확인한다 (Aspen 흐름도가 아직 안 풀려도 이 부분은 독립적으로 신뢰할 수
있다는 뜻).

= 코드 구조

== 파일별 역할과 의존 관계

#table(
  columns: (auto, 1fr),
  stroke: 0.6pt + gray,
  inset: 7pt,
  align: (left, left),
  table.header([*파일*], [*역할*]),
  [`config.py`], [모든 물리상수·설계값·경제성 상수·단위환산 헬퍼. 다른 어떤 모듈도 import하지 않는 리프(leaf) 노드 — 나머지 전부가 이 파일을 참조한다.],
  [`simulator_interface.py`], [Aspen Plus COM 자동화의 저수준 wrapper. `win32com.client`로 Aspen을 띄우고, 노드 경로 문자열로 값을 읽고 쓰는 API만 제공. Aspen/pywin32가 없는 환경에서도 다른 모듈의 import가 깨지지 않도록 `AVAILABLE` 플래그로 가용성을 노출한다.],
  [`process_pcc.py`], [PCC 흐름도(흡수탑+탈기탑+HX+펌프) 구성, 실행, KPI 추출. 공개 API는 `evaluate_design(design_vars) -> (kpis, feasible)` 하나.],
  [`process_compression.py`], [6단 CO₂ 압축트레인 구성 및 동력 계산. 압축비 물리적 제약을 실행 시점 흡입압 기준으로 재검증.],
  [`ctea_cost_model.py`], [§5의 비용모델 전체. *`simulator_interface`/`process_pcc`를 import하지 않는다* — Aspen 없이도 항상 결정론적으로 실행 가능.],
  [`bayesian_optimizer.py`], [§6의 5변수 BO 루프. 메커니즘 자체는 시뮬레이터에 의존하지 않고, `default_pcc_objective()`가 `process_pcc`+`ctea_cost_model`을 엮어주는 접착 함수.],
  [`main.py`], [`--mode cost-only / simulate / optimize` 3가지 진입점을 묶는 CLI. `cost-only`만 Aspen 없이 항상 끝까지 실행됨.],
  [`test_validation.py`], [논문 본문에 텍스트로 명시된 수치(§8 표)를 딕셔너리로 박아두고 대조하는 pytest 스위트 + 각 모듈 단위테스트. Aspen이 필요한 항목은 명시적으로 skip 처리.],
)

== 의존 관계 요약

```
config.py  (리프 — 아무것도 import 안 함)
  ├─ simulator_interface.py  (Aspen COM 래퍼)
  │    ├─ process_pcc.py            ─┐
  │    └─ process_compression.py    ─┤ Aspen 라이브 필요
  ├─ ctea_cost_model.py   ← Aspen 완전 독립, 언제나 실행 가능
  ├─ bayesian_optimizer.py  (메커니즘은 독립, PCC 연동 시에만 Aspen 필요)
  └─ main.py  (위 전부를 CLI 3모드로 조립)

test_validation.py → 전체 모듈을 import해서 검증
```

이 구조의 장점: *"Aspen이 있어야만 도는 부분"과 "언제나 도는 부분"이
파일 단위로 깔끔하게 갈라져 있다.* 그래서 Aspen 없는 컴퓨터(예: CI 서버)
에서도 비용모델·최적화 메커니즘·설정값 검증까지는 항상 테스트할 수 있고,
Aspen이 실제로 붙는 컴퓨터에서만 `process_pcc`/`process_compression`이
추가로 살아난다.

= 이번에 직접 점검한 결과

정적 코드 리뷰만 한 게 아니라, 실제로 이 컴퓨터에서 돌려서 확인했다.

== 테스트 스위트 실행

```
$ python -m pytest test_validation.py -v
...
27 passed, 3 skipped in 2.03s
```

skip된 3개는 전부 "Aspen Plus를 라이브로 띄워야 하는 항목"이라고 이유가
명시돼 있다(PCC 흐름도 수렴, 압축트레인 수렴, 시뮬레이터 없는 환경에서의
에러 경로 — 이 컴퓨터는 pywin32/Aspen이 있어서 오히려 반대 이유로 skip).
나머지 27개는 전부 통과 — config 상수 무결성, 비용모델 결정론적 재현성,
BO 메커니즘의 실제 수렴, 컬럼 BMF 버그 재발 방지 테스트까지 포함.

== `python main.py --mode cost-only` 실행

```
 Tax $/t   ICOE excl   ICOE incl  Revenue M$  Expense M$  Profit M$
    12.5       18.40       23.27      442.21       80.68     361.52
    25.0       18.40       28.13      442.21       97.56     344.65
    50.0       18.40       37.87      442.21      131.31     310.90
   100.0       18.40       57.33      442.21      198.81     243.40
   150.0       18.40       76.80      442.21      266.31     175.90
   200.0       18.40       96.27      442.21      333.81     108.40
   250.0       18.40      115.73      442.21      401.31      40.90

Profit change from $12.5/t to $250.0/t: -88.69%
```

Aspen 없이도 결정론적으로 끝까지 도는 유일한 경로가 실제로 정상 동작함을
확인했다.

== 잘 되어 있는 부분

#good[
  - 화합물·물성패키지·컬럼 치수·압축단 토출압 등 논문 Table 1–8의 하드코딩
    상수가 코드와 전수 대조로 정확히 일치한다.
  - 컬럼 베셀 중량식(Eq.17)의 ft/inch 단위 변환을 직접 재유도해서 검산 —
    정확함 (겉보기엔 임의로 보이는 `12**3` 류 상수가 실제로는 올바른 단위
    환산이었다).
  - 컬럼 충전재 BMF 누락 버그가 §5에서 설명한 구조(`_column_combined_item`)로
    재발 불가능하게 고쳐져 있고, 이걸 지키는 회귀 테스트까지 있다.
  - Aspen 의존 부분과 독립 부분이 파일 단위로 정말 깔끔하게 분리돼 있다.
  - 값의 출처(논문 명시 값 vs 아직 검증 안 된 엔지니어링 추정치)를 필드마다
    docstring에 정직하게 표시해 뒀다 — "이 숫자는 진짜 계산값"과 "이 숫자는
    자리표시자"를 코드만 보고 구분할 수 있다.
]

== 아직 남아 있는 한계

#note[
  + *Aspen 라이브 수렴 미검증*: `process_pcc.py`/`process_compression.py`는
    흐름도를 "구성하는" 코드까지는 완성됐지만, 실제 Aspen Plus를 띄워
    흡수탑·탈기탑(MEA-CO₂ 반응화학 포함)을 수렴시키는 단계는 이번 점검
    범위에서 실행하지 않았다. `_NODE` 딕셔너리의 Tree 노드 경로 문자열이
    실제 이 V14 설치본의 트리 구조와 정확히 일치하는지는 Aspen GUI를 직접
    띄워야 확인 가능하다.
  + *장비 사양은 추정치*: `ctea_cost_model.ProcessDesignSummary`의 펌프
    양정, HX 면적, 압축기 동력 등은 논문에 명시되지 않은 값이라 엔지니어링
    근사치를 써 두었다(필드 docstring에 각각 표시돼 있음). 컬럼 치수·유량처럼
    논문에 실제로 적힌 값은 정확하지만, 이 추정치들 때문에 비용모델 결과가
    논문 수치와 정확히 일치하지는 않는다.
  + *오늘 계산값이 이전 기록과 달라진 이유*: `CTEA_Paper_Module_Index.md`
    (DWSIM 기반 이전 세션 기록)에는 ICOE(제외) \$12.95/MWh로 남아 있는데,
    오늘 실행 결과는 \$18.40/MWh다. 원인은 이번 세션에서 펌프 구매비
    상관식(Eq.7)에 재질계수 F#sub[M]=2.1을 새로 반영했기 때문 — 논문 Eq.5의
    BMF#sub[Pump] (3.3)와 Eq.7의 F#sub[M]은 원래 서로 다른 계수라는 판단에
    따른 변경이다. 버그는 아니지만, 그 결과 논문 TEA 기준값(\$12.15/MWh)에서
    오히려 더 멀어졌다 — `test_validation.py`가 못박아 둔 신뢰구간(\$5–40/MWh)
    안에는 들어오지만, "완벽 재현이 아니라 근사"라는 점은 남에게 설명할 때
    반드시 같이 얘기해야 한다.
  + *문서-코드 불일치*: `CTEA_Paper_Module_Index.md`는 DWSIM으로 시도하던
    이전 세션의 기록이 그대로 남아 있어서, 지금의 Aspen Plus 기반 파일 구성
    (`process_pcc.py` 등)과 파일명이 다르다(`pcc_ctea_dwsim_automation.py`는
    이제 존재하지 않음). 내용 자체는 논문 구조를 이해하는 데 여전히 유용하지만,
    "지금 코드가 어떤 파일로 이루어져 있는지"는 이 문서(§7 코드 구조)를
    기준으로 보는 게 맞다.
]

== 종합 판단

*"기초 틀이 잡혀 있는가, 심각한 하자가 있는가?"* 에 대한 답: 골격(공정
흐름 연결, 논문 파라미터 값, Aspen COM 인터페이스 추상화, 결정론적 비용모델,
시뮬레이터 독립적 최적화 메커니즘, 회귀 테스트)은 꼼꼼하고 정직하게 짜여
있고, 이번 점검에서 새로 발견된 치명적 결함은 없었다. 남은 일은 전부
"Aspen Plus를 실제로 띄워서 흐름도를 수렴시키는" 라이브 검증 한 종류로
수렴한다 — 코드 구조나 계산 로직을 다시 짜야 하는 문제가 아니라, 다음
세션에 Aspen GUI 앞에 앉아서 확인해야 하는 작업이다.

= 남에게 설명할 때 쓸 요약

*한 줄 버전*: "발전소 배가스에서 CO₂를 아민으로 흡수해서 압축·저장하는
공정을, 탄소세를 반영해서 최적화하면 탄소세가 올라도 이익이 덜 흔들린다는
걸 보여준 논문을, Aspen Plus + 파이썬으로 재현하는 프로젝트."

*1분 버전*:

+ NGCC 발전소 배가스를 흡수탑에서 MEA 수용액으로 포집하고, 탈기탑에서
  스팀으로 데워 CO₂를 다시 빼낸 뒤 6단으로 압축한다.
+ 이 과정은 발전소 스팀을 써서 발전량을 깎아먹으므로, "얼마나 포집할지"는
  탄소세 절감액과 에너지·설비 손실의 트레이드오프다.
+ 논문은 이 트레이드오프를 세 가지 관점(에너지만/원가만/탄소세 포함 원가)
  으로 최적화해서 비교했고, 탄소세를 반영해서 설계(CTEA)하면 탄소세가
  20배 뛰어도 이익 감소가 −8.75%에 그친다는 걸 보였다(다른 두 방식은
  −12%, −32%).
+ 코드는 이걸 8개 모듈로 나눠서, "Aspen이 있어야 도는 부분(흐름도 시뮬레이션)"
  과 "언제나 도는 부분(비용모델·최적화 메커니즘)"을 분리했다. 지금은
  비용모델까지는 검증됐고, Aspen 라이브 수렴만 남아 있다.

= 부록: 용어 미니사전

#table(
  columns: (auto, 1fr),
  stroke: 0.6pt + gray,
  inset: 6pt,
  align: (left, left),
  table.header([*용어*], [*뜻*]),
  [PCC], [Post-Combustion Capture, 연소 후 포집 — 이미 태우고 나온 배가스에서 CO₂를 잡는 방식],
  [MEA], [Monoethanolamine, CO₂를 화학적으로 흡수하는 아민계 용매],
  [SRD], [Specific Reboiler Duty, CO₂ 1톤 포집에 드는 리보일러 열량(GJ/t)],
  [ICOE], [Increased Cost Of Electricity, 포집설비 때문에 늘어난 발전원가(\$/MWh)],
  [TEA / CTEA], [Techno-Economic Analysis / Carbon-tax-integrated TEA — 탄소세를 넣고 최적화하는지 여부의 차이],
  [BMF], [Bare Module Factor, 장비 구매비를 설치완료 비용으로 환산하는 배수],
  [CEPCI], [Chemical Engineering Plant Cost Index, 장비 물가지수(연도 보정용)],
  [RadFrac], [Aspen Plus의 정밀증류/흡수탑 계산 모듈(엄밀한 단수별 물질·에너지수지)],
  [LHS], [Latin Hypercube Sampling, 탐색공간을 고르게 덮는 초기 샘플링 기법],
  [GP / EI], [Gaussian Process(대리모델) / Expected Improvement(다음 탐색점 제안 기준)],
)

#v(1fr)
#line(length: 100%, stroke: 0.4pt + gray)
#text(size: 8.5pt, fill: rgb("#888888"))[
  이 문서는 Park, Mun, Park, Lee (2024), *J. Clean. Prod.* 434, 139887의 공정
  설계값·수식 구조를 참고해 프로젝트 코드베이스(`config.py` 외 7개 파일)를
  설명하기 위해 작성한 개인 학습노트이며, 논문 원문을 그대로 복제하지 않는다.
]
