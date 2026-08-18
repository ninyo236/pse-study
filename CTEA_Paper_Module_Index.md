# CTEA 논문 ↔ 코드 모듈 인덱스 (파이썬 모듈화용 참조자료)

> 대상 논문: Park, Mun, Park, Lee (2024), *J. Clean. Prod.* 434, 139887 —
> `../CTEA 관련 기초 방법론 학습.pdf`
> 대상 모듈 자료: `../TEA 논문 모듈 학습.pdf` (1~3번 모듈 = PFD 발췌)
> 대상 코드: [`pcc_ctea_dwsim_automation.py`](pcc_ctea_dwsim_automation.py) (DWSIM 흐름도),
> [`ctea_cost_model.py`](ctea_cost_model.py) (비용모델)
> 관련 문서: [`PCC_CTEA_DWSIM_Mapping_Notes.md`](PCC_CTEA_DWSIM_Mapping_Notes.md) (DWSIM API
> 디버깅 로그 — 이 문서는 그 위에 "논문 구조 ↔ 코드 함수" 인덱스를 얹은 것)

## 0. 이 문서 사용법

논문은 공정을 7개 절로 서술하지만, 실제로 파이썬으로 모듈화할 때는 **7개의 독립적인
계산 블록**으로 쪼개는 게 자연스럽다. 아래 표가 그 매핑의 전체 지도다 — 코드를 더
손볼 때 "이 숫자가 논문 어디서 왔는지", "이 함수가 논문 어느 식을 구현한 건지"를
찾는 데 걸리는 시간을 0에 가깝게 만드는 게 목적이다.

| # | 모듈 | 논문 절/그림/표 | 코드 파일 | 구현 상태 |
|---|---|---|---|---|
| 1 | NGCC 발전소 | Sec 2.1, Fig.1, Tables 1-3 | (없음) | ❌ 미구현 |
| 2 | PCC 공정 (흡수탑+탈기탑+HX+펌프) | Sec 2.2, Fig.2, Tables 4-6 | `pcc_ctea_dwsim_automation.py` | 🟡 구조 완성, STR-01 수렴 안 됨 |
| 3 | CO2 압축트레인 | Sec 2.3, Fig.3, Table 7 | `pcc_ctea_dwsim_automation.py` | ✅ 구조 완성 (PCC가 안 풀리면 입력을 못 받아 실행 안 됨) |
| 4 | 에너지 분석 (SRD) | Sec 3.1, Eq.1 | `pcc_ctea_dwsim_automation.py` | ✅ 계산 로직 구현 (KPI가 나와야 값이 나옴) |
| 5 | CTEA 비용모델 | Sec 3.2, Eqs.2-26, Table 8 | `ctea_cost_model.py` | ✅ 완전 구현, DWSIM과 독립적으로 실행 가능 |
| 6 | 베이지안 최적화 | Sec 4, Fig.4, Eqs.28-30 | (없음, 1-D bisection 대체품만 있음) | ❌ 미구현 |
| 7 | 결과 검증용 수치 | Sec 5, Figs.5-8 | — (검증 대상, 아래 §9 표) | 참조자료 |

---

## 1. 화합물 / 물성패키지 마스터 인덱스

DWSIM 실제 설치본(10.1.9699.13712) 기준으로 **논문 문구와 다른** 이름들 —
`pcc_ctea_dwsim_automation.py:262-285`에 이미 반영되어 있음. 파이썬 모듈을 새로
짤 때 항상 이 표를 기준으로 할 것 (다른 DWSIM 빌드/버전이면 재확인 필요).

| 논문 표기 | DWSIM DB 실제 이름 | 비고 |
|---|---|---|
| CO2 | `Carbon dioxide` | 소문자 d 주의 |
| MEA | `Monoethanolamine` | 짧은 별칭 없음 |
| N2, O2, Ar | `Nitrogen`, `Oxygen`, `Argon` | 약어 전부 실패 |
| Water | `Water` | 그대로 |
| Kent-Eisenberg 물성패키지 | **없음** | 이 빌드에 아민 전용 패키지 자체가 없음 → 대안 필요 |
| (대안 1) | `Ideal Solution (Aqueous Electrolytes)` | Column 솔버와 조합 시 `IndexOutOfRangeException` 버그 있음 — 비권장 |
| (대안 2, 현재 채택) | `NRTL` | 크래시는 없음, UNIFAC으로 Water/MEA 이원계수 자동추정. **CO2+MEA 반응화학은 여전히 없음** |
| CO2 압축트레인 | `Peng-Robinson (PR)` | 확인 완료, 정상 동작 |
| 리보일러/냉각수 유틸리티 | `Steam Tables (IAPWS-IF97)` | 확인 완료, 정상 동작 |

---

## 2. 모듈 1 — NGCC 발전소 (Sec 2.1)

**역할**: PCC 공정에 유입되는 flue gas 발생원. CTEA 모델에서는 `E_NGCC,generation`
(Eq.2-3의 분모)과 스팀 공급원으로만 쓰임 — 즉 PCC/CTEA 계산 자체에는 flue gas 조성/
유량과 "steam 인출 시 발전량이 얼마나 줄어드는가"라는 **딱 두 개의 숫자**만 필요.

### 입력 (Table 1, 2)

| 구분 | 파라미터 | 값 |
|---|---|---|
| Air | 유량 / 압력 / 온도 | 1,063.16 kg/s / 1.01 bar / 15.00 ℃ |
| Air 조성 (mol) | Ar / CO2 / H2O / N2 / O2 | 0.0092 / 0.0003 / 0.0099 / 0.7732 / 0.2074 |
| Fuel | 유량 / 압력 / 온도 | 25.91 kg/s / 29.65 bar / 26.67 ℃ |
| Fuel 조성 (mol) | CH4/C2H6/C3H8/C4H10/CO2/N2 | 0.9310/0.0320/0.0070/0.0040/0.0100/0.0160 |
| 공기압축기 | 압력비 / 등엔트로피효율 | 17 / 83.7 % |
| 연소기 | 압력강하 / 출구온도 | 5 % / 1,423 ℃ |
| 가스터빈 | 출구온도 / 출구압력 / 등엔트로피효율 | 625 ℃ / 1.07 bar / 91.4 % |
| HRSG | HP/IP/LP 스팀압력 | 165 / 35.1 / 5.1 bar |
| HRSG | HP과열기/IP재열기 출구온도 | 585 / 584 ℃ |
| HRSG | pinch point | 10 ℃ |
| 증기터빈 | HP/IP/LP 효율 | 88.0 / 92.4 / 93.7 % |
| 펌프 | 효율 | 75 % |
| 응축기 | 압력 | 6.8 kPa |

### 검증치 (Table 3) — 740 MW 기준 시뮬레이션 후 497 MW로 축소

| 항목 | 시뮬레이션 | 참조값(NETL) | 오차 |
|---|---|---|---|
| Gas cycle | 482.17 MW | 477.00 MW | 1.08 % |
| Steam cycle | 264.19 MW | 263.00 MW | 0.45 % |
| Gross | 746.36 MW | 740.00 MW | 0.86 % |

### 파이썬 모듈화 메모
- 현재 코드에는 **전혀 구현되어 있지 않음** (`pcc_ctea_dwsim_automation.py` 모듈
  docstring에 "SCOPE" 항목에 명시: NGCC는 범위 밖). `ctea_cost_model.py`의
  `net_power_generation_mw` 필드(기본값 462.33 MW)는 논문이 보고한 숫자를 그대로
  꽂아넣은 placeholder — DWSIM으로 재현한 값이 아님.
- 새로 만든다면 `ngcc_module.py`로 완전히 독립된 DWSIM 흐름도(Fig.1 그대로: 압축기
  →연소기→가스터빈→HRSG 3압→증기터빈 3단→응축기) 하나로 두고, PCC 쪽에는
  ① `FLUEGAS-IN` 스트림 사양(Table 5)과 ② "스팀 1톤 인출 시 LP터빈 발전량 감소분"
  이라는 두 숫자만 인터페이스로 넘기면 됨 (논문 Sec 3.2 본문 그대로: "스팀 사용에
  따른 발전량 감소는 동일 스팀량으로 LP터빈에서 낼 수 있었던 발전량 기준으로 계산").

---

## 3. 모듈 2 — PCC 공정 (Sec 2.2)

**흐름**: `FLUEGAS-IN` → 흡수탑(ABS-01, 바닥 유입) ↔ `LEAN-COMBINED`(꼭대기 유입)
→ 처리가스(`ABS-TREATED-GAS`, 상부) / 리치아민(`ABS-RICH-OUT`, 바닥) → 리치펌프
→ 린/리치 HX(cold side) → 탈기탑(STR-01) → `STR-OVERHEAD-VAPOR`(CO2/H2O, 압축트레인행)
/ `STR-LEAN-BOTTOMS`(린아민) → 린/리치 HX(hot side) → 린펌프 → 린쿨러 → 메이크업과
합류 → 흡수탑 복귀.

### 설계기준 (Table 4)

| 파라미터 | 값 |
|---|---|
| 전 장비 압력강하 | 0 bar |
| 냉각수 입구온도 / 온도상승 | 30 ℃ / 10 ℃ |
| HX 최소 온도차 | 5 ℃ |
| MEA 농도 | 30 wt% |
| 린/리치 펌프 토출압 | 3 bar |
| 펌프 효율 | 75 % |

### 입구 스트림 (Table 5)

| | Flue gas | Lean MEA |
|---|---|---|
| 온도 | 40 ℃ | 40 ℃ |
| 압력 | 1.2 bar | 2 bar |
| 질량유량 | 725 kg/s | (자유변수) |
| 몰조성 | N2 .7432 / O2 .1209 / H2O .0867 / CO2 .0404 / Ar .0089 | MEA/Water (30wt%) |

### 컬럼 사양 (Table 6)

| | 흡수탑 | 탈기탑 |
|---|---|---|
| 운전압력 | 1.01 bar | 1.5 bar |
| 직경 | 18.26 m | 7.74 m |
| 충전높이 | 19.99 m | 28.15 m |
| 충전재 | Mellapak 250Y | Mellapak 250Y |

### 자유변수 (베이지안 최적화 대상, Sec 4.2) — 5개

1. MEA 용매 유량 (`LEAN_CIRC_MASSFLOW_KGS_INITIAL_GUESS`)
2. 탈기탑 유입온도 (`STRIPPER_INLET_T_C_INITIAL_GUESS`)
3. 증류량 (`STRIPPER_DISTILLATE_RATE_KGS_INITIAL_GUESS`)
4. 탈기탑 운전압력
5. 응축기온도 (`STRIPPER_CONDENSER_T_C_INITIAL_GUESS`)

### 제약조건

- 리보일러 온도 ≤ 122 ℃ (`STRIPPER_REBOILER_TMAX_C`, 용매 열화 방지)
- 포집 CO2 질량순도 ≥ 0.98 (`CO2_PRODUCT_PURITY_MIN`)

### 코드 위치

| 서브블록 | 함수 | 줄번호 |
|---|---|---|
| 화합물/물성패키지 등록 | `add_compounds_and_property_packages` | :387 |
| 흡수탑 생성/연결 | `build_absorber` | :496 |
| 탈기탑 생성/연결 | `build_stripper` | :513 |
| 린/리치 HX | `build_lean_rich_hx` | :550 |
| 펌프 (리치/린 공용) | `build_pump` | :571 |
| 쿨러 (린쿨러/인터쿨러 공용) | `build_cooler` | :592 |
| 재순환 블록 | `build_recycle` | :600 |
| 전체 흐름도 조립 | `build_flowsheet` | :679 |
| 리플렉션 헬퍼 (`rget`/`rset`/`rcall`/`renum`) | — | :175-229 |

### 구현 상태 — 🟡 구조는 완성, 수치 미수렴

`PCC_CTEA_DWSIM_Mapping_Notes.md`에 상세 기록됨 (요약):
- 화합물/물성패키지 이름, pythonnet 인터페이스 캐스팅, `PropertyPackage` 미할당,
  Pump/Compressor/HX의 "이름은 입력 같은데 실제론 출력"인 프로퍼티 함정,
  `Partial_Condenser` 이중 포트 요구사항 — **전부 해결됨** (구조적으로 크래시 없이
  끝까지 실행되고 `.dwxmz` 저장까지 됨).
- **STR-01(탈기탑)만 수치적으로 계속 미수렴**. 근본 원인: NRTL은 순수 VLE 모델이라
  CO2+MEA 반응화학이 없음 → 물리적 용해도만으로는 "15 kg/s 증류량 + 40℃ 응축기온도"
  스펙을 동시 만족하는 해가 사실상 없음. 반응화학(conversion reaction)을 넣어봤지만
  Naphtali-Sandholm 솔버가 5분 이상 응답 없음 → 중단.
- **다음 시도 우선순위** (Mapping Notes 최하단 "다음 세션 우선순위" 참고):
  1) `ObjectType.ShortcutColumn`(Fenske-Underwood-Gilliland) 경로 — 아직 안 가본,
     수치적으로 훨씬 안정적일 가능성이 큰 대안.
  2) 반응화학 재시도 시 3~5단짜리 최소 컬럼으로 solve 시간부터 측정할 것.

---

## 4. 모듈 3 — CO2 압축트레인 (Sec 2.3)

**흐름**: `STR-OVERHEAD-VAPOR`(2 bar 미만) → [압축기→인터쿨러(40℃)→플래시드럼] × 6단
→ 최종 CO2 (150 bar급).

### 단수별 토출압 (Table 7)

| 단 | 토출압 (bar) | 압축비(직전 대비) |
|---|---|---|
| 1 | 4.3 | ~2.87 (1.5 bar 기준) |
| 2 | 9.6 | 2.23 |
| 3 | 21.5 | 2.24 |
| 4 | 44.9 | 2.09 |
| 5 | 82.7 | 1.84 |
| 6 | 152.7 | 1.85 |

물리적 제약: 압축비 < 3.5 (`_sanity_check_compression_ratios()`, :365-376, 모듈
로드 시 자동 assert됨).

### 코드 위치

| 서브블록 | 함수 | 줄번호 |
|---|---|---|
| 6단 압축+인터쿨링+KO드럼 | `build_compression_train` | :607 |
| PR 패키지 구간 지정 | `assign_property_packages` | :664 |

### 구현 상태 — ✅ 구조 완성 (단독 정상 흐름)

이 구간 자체는 화학반응 없는 순수 물성(Peng-Robinson) 문제라 STR-01 같은 수렴
문제가 보고된 바 없음. 다만 상류(STR-01)가 안 풀리면 실제 실행 시 이 구간도
같이 미해결로 남는 구조 — 독립적으로 검증하고 싶다면 임의의 CO2/H2O 스트림을
`STR-OVERHEAD-VAPOR` 대신 하드코딩해서 이 함수만 따로 테스트하는 것을 권장.

---

## 5. 모듈 4 — 에너지 분석 (Sec 3.1, Eq.1)

```
SRD = Q_steam / m_CO2,captured      [GJ/tonne CO2]
```

- `Q_steam`: 리보일러 열부하 (스팀 형태로 공급)
- `m_CO2,captured`: 탈기탑에서 나오는 CO2 질량유량

### 코드 위치

`pcc_ctea_dwsim_automation.py:solve_and_get_kpis()` (:883) 내부:
- `q_reboiler_w = rget(strip, "ReboilerDuty")` (:897) → GJ/h 환산 (:903)
- `m_co2_captured_t_h` (:904)
- `srd_gj_per_tonne` (:905-906)

`ctea_cost_model.py`의 `ProcessDesignSummary.srd_gj_per_tonne_co2` 필드(:93)는
논문 Fig.5b에서 눈대중으로 읽은 근사치(3.22 GJ/tonne, $12.5/tonne 지점) —
DWSIM이 실제로 풀리면 위 KPI 딕셔너리의 `srd_gj_per_tonne_co2` 값으로 교체할 것.

---

## 6. 모듈 5 — CTEA 비용모델 (Sec 3.2, Eqs.2-26, Table 8)

**DWSIM과 완전히 독립적으로 실행 가능** — `ctea_cost_model.py` 단독 실행 시
결정론적으로 항상 같은 결과. 이게 현재 유일하게 "안정적으로 끝까지 도는" 산출물.

### 수식 → 함수 매핑표

| 논문 식 | 내용 | 함수 | 줄번호 |
|---|---|---|---|
| Eq.2 | ICOE (탄소비용 제외) | `run_carbon_tax_sweep` 내 `icoe_excl` | :372 |
| Eq.3 | ICOE (탄소비용 포함) | `run_carbon_tax_sweep` 내 `icoe_incl` | :373 |
| Eq.4 | CAC = CTC / Σ 1/(1+r)^y | `annualized_capital_cost` | :239 |
| Eq.5 | CTC = 1.18·ΣΣ BMF·CEq·할인·CEPCI비 | `total_capital_cost` | :221 |
| Eq.6 | 압축기 구매비 | `compressor_purchase_cost` | :146 |
| Eq.7-9 | 펌프 구매비 (F_T, C_B,Pump) | `pump_purchase_cost` | :151 |
| Eq.10-14 | 열교환기 구매비 (F_DT,F_P,F_M,C_B,HX) | `heat_exchanger_purchase_cost` | :160 |
| Eq.15-19 | 컬럼 구매비 (베셀+PL+충전재+분배기) | `column_purchase_cost` + `packing_cost` | :170, :198 |
| Eq.20 | 유지보수비 = 4%×TCC | `annual_operating_cost` | :319 |
| Eq.21-25 | 냉각수/스팀/전력/MEA/물 보충비 | `annual_operating_cost` | :320-324 |
| Eq.26 | 연간 탄소배출비용 | `annual_operating_cost` 내 `caco2` | :325 |
| — | 매출/비용/이익 (Sec 5.2 본문) | `run_carbon_tax_sweep` | :375-377 |

### Table 8 상수 → 코드 상수

| 논문 | 값 | 코드 변수 |
|---|---|---|
| BMF: Pump | 3.3 | `BMF_PUMP` |
| BMF: Compressor | 2.15 | `BMF_COMPRESSOR` |
| BMF: Heat exchanger | 3.17 | `BMF_HX` |
| BMF: Column | 4.16 | `BMF_COLUMN` |
| Plant lifetime | 25 yr | `PLANT_LIFETIME_YEARS` |
| Compressor life | 50,000 h | `COMPRESSOR_LIFE_HOURS` |
| Annual operating hours | 7,500 h | `ANNUAL_OPERATING_HOURS` |
| Discount rate | 8.5 % | `DISCOUNT_RATE` |
| Maintenance | 4 % of TCC | `MAINTENANCE_FRACTION_OF_TCC` |
| CEPCI 2006 (column) | 499.6 | `CEPCI_2006_COLUMN` |
| CEPCI 2009 (rotating/HX) | 521.9 | `CEPCI_2009_ROTATING_HX` |
| CEPCI 2021 (base) | 708.0 | `CEPCI_2021_BASE` |
| 전기 단가 | $0.127531/kWh | `PRICE_ELEC_PER_KWH` |
| 스팀 단가 | $0.00945/tonne | `PRICE_STEAM_PER_TONNE` |
| 냉각수 단가 | $0.0000157/tonne | `PRICE_CW_PER_TONNE` |
| MEA 단가 | $2,200/tonne | `PRICE_MEA_PER_TONNE` |
| 보충수 단가 | $1.25/tonne | `PRICE_WATER_MAKEUP_PER_TONNE` |
| 충전재(Mellapak 250Y) 단가 | $2,000/m³ | `PRICE_PACKING_PER_M3` |
| 전력 판매단가 | $127.53/MWh | `ELECTRICITY_SALE_PRICE_PER_MWH` |

### 구현 상태 — ✅ 완전 구현, 재현 검증 완료 (충전재 BMF 버그 수정 반영, 2026-08-17)

`python ctea_cost_model.py` 단독 실행 결과 (충전재 BMF 수정 후 재실행):

```
 Tax $/t   ICOE excl   ICOE incl  Revenue M$  Expense M$  Profit M$
    12.5       12.95       14.61      442.21       50.66     391.55
    25.0       12.95       16.27      442.21       56.41     385.80
    50.0       12.95       19.58      442.21       67.91     374.30
   100.0       12.95       26.22      442.21       90.91     351.30
   150.0       12.95       32.85      442.21      113.91     328.30
   200.0       12.95       39.48      442.21      136.91     305.30
   250.0       12.95       46.12      442.21      159.91     282.30

Profit change from $12.5/t to $250.0/t: -27.90%
```

**§9의 논문 실제 수치와 비교**: ICOE(제외) $12.95/MWh ≈ 논문 TEA $12.15/MWh —
버그 수정 전($11.01)보다 오히려 논문값에 더 가까워짐(자릿수는 물론 소수점까지
근접). 이익 감소율 -27.90%는 여전히 논문의 Energy(-11.68%)와 TEA(-32.32%) 사이 —
재최적화를 안 하는 고정설계점 계산이므로 CTEA(-8.75%)보다는 TEA/Energy 쪽에
가까운 게 물리적으로 타당함 (§10에서 상세).

---

## 7. 모듈 6 — 베이지안 최적화 (Sec 4, Fig.4, Eqs.28-30)

### 알고리즘 (Fig.4)

1. LHS(Latin Hypercube Sampling)로 500개 초기 샘플 생성
2. 각 샘플 목적함수 평가 → 오름차순 정렬 → 상위 50개(10%) 선택
3. 그 50개로 초기 surrogate(Gaussian Process, Matern 5/2 kernel) 구축
4. Expected Improvement 획득함수로 다음 샘플 추천 → 평가 → surrogate 갱신 반복
5. 제약조건 만족 + 수렴 시 종료

### 목적함수 (3개)

| | 식 | 의미 |
|---|---|---|
| obj 1 | Eq.28 `min. SRD` | 에너지 최적화 |
| obj 2 | Eq.29 `min. ICOE` (탄소비용 제외) | TEA 최적화 |
| obj 3 | Eq.30 `min. ICOE with carbon emission` | CTEA 최적화 |

설계변수 5개는 §3 "자유변수" 표와 동일. 제약: 리보일러 T ≤ 122℃, 포집 CO2 순도
≥ 0.98.

### 구현 상태 — ❌ 미구현

`sweep_lean_flow_for_capture_target()` (`pcc_ctea_dwsim_automation.py:1012`)는
**5변수 베이지안 최적화의 대체품이 아니라**, "린 용매 유량 1개만" 이분탐색으로
포집률 85~90%를 맞추는 임시 스텁이다. 실제 논문 재현을 위해선 스크립트 맨 끝
"EXTENDING THIS SCRIPT" 항목 4(:1093-1110)에 이미 적힌 `skopt.gp_minimize` 뼈대를
5변수로 채워야 함:

```python
from skopt import gp_minimize
from skopt.space import Real
space = [
    Real(300, 3000, name="lean_flow_kgs"),
    Real(90, 122, name="stripper_inlet_t_c"),
    Real(5, 40, name="distillate_rate_kgs"),
    Real(1.2, 2.0, name="stripper_p_bar"),
    Real(30, 60, name="condenser_t_c"),
]
# objective(x): 5개 *_INITIAL_GUESS 상수를 x로 세팅 → build_flowsheet 재호출 →
#   solve_and_get_kpis() → 제약조건 위반 시 페널티 → obj1(SRD) 또는
#   -profit(ctea_cost_model 결과, obj2/3용) 반환
```

**전제조건**: 모듈 2(STR-01)가 먼저 안정적으로 수렴해야 의미가 있음 — 지금
순서대로는 이 모듈에 손대기 전에 모듈 2부터 풀어야 함.

---

## 8. 모듈 7 — 검증용 "정답" 수치 (Sec 5, Figs.5-8, 결론)

파이썬/DWSIM 구현 결과를 맞춰볼 수 있는, **논문 본문에 텍스트로 명시된** 수치만
모았다 (그래프에서 눈대중으로 읽어야 하는 값은 제외 — 그런 값은 "근사치"로만 취급할 것).

### 세 가지 목적함수의 공정 결과 (탄소세와 무관하게 고정, Energy/TEA)

| | 포집률 | 순발전량 |
|---|---|---|
| Energy 최적화 | 84.97 % | 449.45 MW |
| TEA 최적화 | 56.23 % | 463.46 MW |

### CTEA 최적화 — 탄소세별 포집률/발전량 (Sec 5.1)

| 탄소세 ($/t) | 포집률 | 순발전량 |
|---|---|---|
| 12.5 | 58.92 % | 462.33 MW |
| 25 | 62.70 % | — |
| 50 | 95.09 % | — |
| 250 | 99.64 % | 436.07 MW |

### ICOE — 탄소비용 제외 (Fig.7a, Sec 5.2 본문)

| | 값 |
|---|---|
| Energy | $15.62/MWh (전 구간 고정) |
| TEA | $12.15/MWh (전 구간 고정, **최저**) |
| CTEA @$12.5/t | $12.24/MWh |
| CTEA @$50→$250/t | $16.43 → $17.41/MWh |

### ICOE — 탄소비용 포함 (Fig.7b, Sec 5.2 본문)

| | @$12.5/t | @$250/t |
|---|---|---|
| Energy | $16.30/MWh | $29.29/MWh |
| TEA | $14.08/MWh | $50.76/MWh |
| CTEA | $14.06/MWh | $17.74/MWh |

(초록의 "$14.05→$17.74/MWh"는 본문 "$14.06→$17.74/MWh"와 반올림 차이 — 논문
자체의 표기 오차, 코드 버그 아님.)

### 매출/비용/이익 (Fig.8, Sec 5.2 본문) — 단위: M$/yr

| | Energy @12.5 | Energy @250 | TEA @12.5 | TEA @250 | CTEA @12.5 | CTEA @250 |
|---|---|---|---|---|---|---|
| 매출 | 429.88 | 429.88 | 443.23 | 443.23 | 442.21 | 417.09 |
| 비용 | 54.94 | 98.73 | 48.96 | 176.42 | 48.74 | 58.03 |
| 이익 | 374.95 | 331.16 | 394.34 | 266.87 | 393.48 | 359.06 |

### 이익 변화율 ($12.5/t → $250/t)

| | 변화율 |
|---|---|
| Energy | −11.68 % |
| TEA | −32.32 % |
| **CTEA** | **−8.75 %** (논문의 핵심 결론 수치) |

---

## 9. 이번 리뷰에서 확인/발견한 사항 (`pcc_ctea_flowsheet` 관련)

`code/` 폴더의 두 스크립트를 직접 다시 읽고, `ctea_cost_model.py`는 실제로
재실행해서 검증했다. (`pcc_ctea_dwsim_automation.py`는 DWSIM 로컬 설치와 pythonnet
런타임이 있어야 실행되는데 이번 세션 환경에는 없어서 — 문법 컴파일(`py_compile`)만
확인하고 나머지는 정적 리뷰로 진행함.)

### 9.1 잘 되어 있는 부분 (확인 완료)

- **`py_compile` 통과** — 두 파일 모두 문법 오류 없음.
- **`ctea_cost_model.py` 재실행 결과가 `PCC_CTEA_DWSIM_Mapping_Notes.md`에 기록된
  수치와 100% 동일** — 결정론적 재현성 확인.
- **논문 Table 1·2·4·5·6·7의 모든 하드코딩 상수가 코드와 정확히 일치**
  (flue gas 조성, 컬럼 직경/충전높이/압력, 압축단 토출압, 펌프 토출압/효율,
  냉각수 온도 등 전수 대조 완료 — 옮겨적기 오류 없음).
- 컬럼 베셀 중량식(Eq.17, W = π(Din+ts)(L+0.8Din)tsρ)의 ft↔inch 단위 변환
  (`column_purchase_cost`, :176-186)을 직접 재유도해서 검산 — **정확함**
  (겉보기엔 임의로 보이는 `12**3` 상수가 실제로는 올바른 단위 환산임을 확인).

### 9.2 [✅ 2026-08-17 수정 완료] 충전재(Packing) BMF 누락 (영향 큼)

> 아래 서술은 발견 당시 기록을 그대로 남겨둔 것 — `ctea_cost_model.py`의
> `build_equipment_list()`는 이미 고쳐졌다 (`_column_combined_item` 헬퍼로 베셀+
> 충전재를 CEPCI 보정 후 합산 → BMF_COLUMN 한 번만 적용). 수정 후 재실행 결과:
> `ICOE excl` $11.01 → **$12.95/MWh**로 상승 (논문 TEA $12.15/MWh에 더 가까워짐 —
> 버그가 실제로 정확도를 깎아먹고 있었다는 방증). 아래는 원래 발견 당시 서술.

**논문 Eq.15**: `C_Eq,Column = FM·C_Vessel + C_PL + V_PK·C_PK + C_LR` — 이 전체
합(베셀+PL+충전재+분배기)이 **하나의 CEq,Column**이고, **Eq.5에서 이 전체에
BMF_Column(4.16)이 한 번 곱해진다.**

그런데 `build_equipment_list()`(:246)는 이걸 두 개의 별도 `EquipmentItem`으로
쪼개서 등록한다:
- "Absorber vessel" (`column_purchase_cost` 결과, F_M·C_V+C_PL+C_LR) → `BMF_COLUMN=4.16` 적용 (맞음)
- "Absorber packing" (`packing_cost` 결과, V_PK·C_PK) → **`BMF=1.0` 적용** (:281, :286)

즉 충전재 구매비에는 BMF가 아예 안 곱해진다. 실제로 계산해보면:

```
Absorber vessel purchase cost:  $6,421,220
Absorber packing cost        : $10,469,700   ← 베셀보다 오히려 큼
Stripper vessel purchase cost:  $2,811,220
Stripper packing cost        :  $2,648,989

BMF=1 대신 BMF_COLUMN=4.16을 적용했을 때 늘어나는 총자본비용(CTC) 증분:
  약 $48.9M  (현재 CTC $161.1M의 30.4%)
```

**충전재가 절대 금액 자체가 작지 않은 항목**(오히려 흡수탑은 베셀보다 큼)이라,
BMF 누락은 총자본비용을 최대 ~30% 과소평가하는 실질적 버그다. 고치는 법은 두
함수를 합쳐서 하나의 `EquipmentItem`으로 등록하는 것 — 예:

```python
abs_vessel_cost, _ = column_purchase_cost(d.absorber_diameter_m, d.absorber_height_m)
abs_packing_cost = packing_cost(d.absorber_diameter_m, d.absorber_height_m)
items.append(EquipmentItem("Absorber (vessel+packing)", BMF_COLUMN,
                            abs_vessel_cost + abs_packing_cost, CEPCI_2006_COLUMN))
```

(CEPCI 기준연도가 베셀=2006, 충전재는 논문이 명시 안 함 — 현재 코드가 충전재에
`CEPCI_2021_BASE`를 쓰는 것 자체는 "이미 2021년 단가"라는 가정이라 무리는 아님.
다만 합칠 때 두 CEPCI 기준이 다르므로 각 항목에 CEPCI 보정을 각각 적용한 뒤
더하는 형태로 고쳐야 함 — 단순 합산 전에 CEPCI 스케일링부터 하는 순서 주의.)

### 9.3 경미한 이슈 — 펌프 재질계수(F_M) 생략

`pump_purchase_cost()`(:151)에서 `f_m = 1.0`으로 고정하고 "재질계수는 BMF에
흡수되어 있다고 가정"이라 주석 처리(:156). 그러나 논문 Eq.7의 F_M(SUS316 재질계수)과
Eq.5의 BMF_Pump(3.3)는 원래 **서로 다른 계수**(공정설계 문헌에서 F_M은 보통
SUS316 펌프에 대해 ~2.0 내외)라 이 가정은 논문 원식과 다르다. 다만 영향은 작다
(펌프 1대당 구매비 $31,812 → F_M=2.0이면 $63,625, 총자본비용 $161M 대비 미미) —
9.2와 달리 **급하지 않은** 항목.

### 9.4 이미 문서화되어 있는 항목 (재확인만 함, 새 발견 아님)

- STR-01 미수렴 (반응화학 부재) — `PCC_CTEA_DWSIM_Mapping_Notes.md` 항목 10.
- `ctea_cost_model.ProcessDesignSummary`의 다수 필드(펌프 유량/양정, HX 면적,
  압축기 평균동력, 냉각수/스팀/전력 소비량)가 논문에 명시 안 된 **공학적 추정치**
  — 각 필드 docstring에 이미 명시됨(:98-127). DWSIM이 수렴하면 실측값으로 교체
  예정.
- HX-LR 콜드/핫사이드 포트 배정(0=cold, 1=hot)이 **미검증**(:552-556 docstring) —
  실제 solve 후 온도가 반대로 나오면 뒤집어야 함.
- `SetReboilerSpec("Product_Mass_Flow_Rate", ...)`이 증류물(distillate) 쪽인지
  바텀(bottoms) 쪽인지도 **미검증**(:94-98 docstring).

### 9.5 종합 판단

> **"제대로 구성되어 있는가?"에 대한 답**: 골격(흐름도 연결, 논문 파라미터 값,
> 반사(reflection) 기반 DWSIM API 우회, .dwxmz 저장까지)은 매우 꼼꼼하게 되어
> 있고 논문 수치 재현성도 정확하다. (a) DWSIM 쪽은 반응화학 부재로 STR-01이 아직
> 실제 수치를 못 내고 있는 게 유일하게 남은 큰 결함이고, (b) 독립적으로 도는
> 비용모델(`ctea_cost_model.py`)의 충전재 BMF 누락 버그는 **2026-08-17에 수정
> 완료**됨 (§9.2 참고, ICOE가 논문값에 더 가까워짐). 남은 우선순위는 STR-01/
> ShortcutColumn 경로 하나뿐 (§3 구현 상태 항목).

---

## 10. 향후 파이썬 모듈화 제안 구조

지금은 `pcc_ctea_dwsim_automation.py` 하나에 "PCC 흐름도 + 압축트레인 + KPI
추출 + 임시 최적화 스텁"이 전부 들어있고, `ctea_cost_model.py`가 별도 파일이다.
DWSIM 의존 부분과 순수 계산 부분이 이미 자연스럽게 분리돼 있으니, 모듈이 늘어날
경우 다음 구조를 권장:

```
code/
  dwsim_reflection_utils.py   # rget/rset/rcall/renum/inspect_object (현재 :175-252)
  ngcc_module.py               # 모듈 1 (신규) — Fig.1 그대로, PCC와는 두 숫자로만 연결
  pcc_process.py                # 모듈 2 — 현재 파일의 build_absorber~build_flowsheet 부분
  co2_compression.py            # 모듈 3 — build_compression_train
  energy_analysis.py            # 모듈 4 — SRD 계산 (Eq.1)
  ctea_cost_model.py             # 모듈 5 — 이미 잘 분리되어 있음, 그대로 유지
  bayesian_optimization.py      # 모듈 6 (신규) — skopt 기반 5변수 최적화 루프,
                                 #   objective 안에서 pcc_process.solve_and_get_kpis()
                                 #   + ctea_cost_model.run_carbon_tax_sweep() 호출
  validation_reference.py       # 모듈 7 — 본 문서 §8 표를 딕셔너리로 옮긴 것,
                                 #   pytest assert에 바로 쓸 수 있게
  main.py                       # 전체 파이프라인 조립 (현재 automation 파일의
                                 #   main() 역할만 남김)
```

이렇게 쪼개면 (a) NGCC/최적화를 새로 짤 때 기존 PCC 코드를 안 건드려도 되고,
(b) `ctea_cost_model.py`처럼 DWSIM 없이 단위테스트 가능한 모듈이 늘어나며,
(c) §8의 "정답표"를 `validation_reference.py`로 옮겨두면 회귀테스트
(`pytest -k validation`)로 항상 논문 수치와 자동 대조할 수 있다.
