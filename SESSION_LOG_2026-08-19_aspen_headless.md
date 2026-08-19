# 세션 로그 — 2026-08-19 (Aspen Plus headless 수렴 탐색)

> 목적: `main.py --mode simulate`가 원래 실행 자체가 불가능했던 원인을 찾고,
> 논문 조건으로 수렴시키는 현실적 경로를 확보하는 것. 이 문서는 그 과정에서
> 확인/실패한 것을 다음 세션이 그대로 이어받을 수 있도록 남긴 기록이다.
> 관련: [`CTEA_Paper_Module_Index.md`](CTEA_Paper_Module_Index.md),
> [`process_pcc.py`](process_pcc.py), [`simulator_interface.py`](simulator_interface.py)

## 0. 배경 — 왜 방향을 바꿨나

기존 `process_pcc.py`/`simulator_interface.py`는 "코드로 흐름도를 처음부터
조립"하는 접근이었다. 그런데 실제로 뜯어보니 `AspenPlusInterface.new()`는 빈
문서만 만들고, 블록/스트림을 실제로 생성·연결하는 COM 호출(`Elements.Add` 류)이
프로젝트 어디에도 없었다 — 즉 `--mode simulate`는 애초에 "STR-01 수렴이 안 됨"
단계에 도달하기도 전에 `KeyError`로 죽는 상태였다.

이 머신의 Aspen Plus V14 설치본에 **AspenTech 공식 예제**가 포함돼 있는 것을
발견해 방향을 바꿨다:
```
C:\Program Files\AspenTech\Aspen Plus V14.0\GUI\Examples\Carbon Capture\
Amines ENRTL-RK\ENRTL-RK_Rate_Based_MEA_Model.bkp
```
흡수탑+탈기탑+MEA rate-based 반응화학이 이미 구성돼 있고, **원본 조건 그대로는
headless(GUI 없이, COM으로) 재실행 시 전 블록 정상 수렴**함을 확인했다 (아래 §1).

## 1. 확인된 것 (재현 가능, 신뢰 가능)

### 1.1 headless 실행 자체가 됨
- `win32com.client.Dispatch("Apwn.Document")` → `InitFromArchive2(path)` →
  `Visible=False` (이 순서 중요, §3.1 참고) → `Engine.Reinit()` + `Engine.Run2()`
  → `IsRunning` 폴링으로 GUI 창 없이 완전 자동 실행됨.
- 원본 예제 그대로 재실행: **13~25초**, 전 블록(`ABSORBER`, `STRIPPER`,
  `PUMP`, `HX1~4`, `B3`, `B7`, `B9`) `BLKSTAT=0`(정상).

### 1.2 실제 블록/스트림 이름 (실측)
- 블록: `ABSORBER`, `STRIPPER`, `PUMP`, `HX1`, `HX2`, `HX3`, `HX4`, `B3`(믹서,
  water makeup), `B7`(믹서, MEA makeup), `B9`
- 스트림: `FLUEGAS`, `LEANIN`, `LEANOUT`, `RICHIN`, `RICHOUT`, `CO2OUT`,
  `GASOUT`, `COND`, `MEAMU`, `WATERIN`, `WATERMU`, `WATEROUT`, `S1/S2/S5/S7/S8`, `I1`
- 논문 명칭(파이프라인 기존 코드가 가정하던 이름)과의 대응:
  `ABS-01`→`ABSORBER`, `STR-01`→`STRIPPER`, `FLUEGAS-IN`→`FLUEGAS`,
  `LEAN-COMBINED`→`LEANIN`, `ABS-TREATED-GAS`→`GASOUT`,
  `STR-OVERHEAD-VAPOR`→`CO2OUT`, `STR-LEAN-BOTTOMS`→`LEANOUT`

### 1.3 실측 확인된 노드 경로 (GUI 캡처와 대조 완료)
| 값 | 노드 경로 | GUI 실측값 | 스크립트 조회값 |
|---|---|---|---|
| 리보일러 듀티 | `\Data\Blocks\STRIPPER\Output\REB_DUTY` | 7.048 kW | 7.048 |
| 리보일러(바닥) 온도 | `\Data\Blocks\STRIPPER\Output\BOTTOM_TEMP` | 119.697 C | 119.696715 |
| 응축기 듀티 | `\Data\Blocks\STRIPPER\Output\COND_DUTY` | -3.41161 kW | -3.41160882 |
| CO2OUT 순도 | `\Data\Streams\CO2OUT\Output\MASSFRAC\MIXED\CO2` | — | 0.994185069 |
| GASOUT CO2 유량 | `\Data\Streams\GASOUT\Output\MASSFLOW\MIXED\CO2` | — | 1.67474022 |

**주의**: `\Data\Blocks\STRIPPER\Output\B_TEMP\1`은 **1번 단(맨 위=응축기)**
온도를 반환한다 (18 C, GUI Condenser 표와 일치) — 처음에 이걸 "바닥온도"로
착각해서 18 C가 이상하다고 판단했던 게 이번 세션의 첫 실수였다. `NSTAGE=20`
확인 후 `B_TEMP\20`(마지막 단=바닥)도 119.696715로 `BOTTOM_TEMP`와 일치 확인 —
**1번 단=꼭대기, 마지막 단=바닥** 번호 규칙 확정.

### 1.4 조성 입력 구조 (실측, `\Data\Streams\FLUEGAS\Input` 서브트리 덤프)
- `BASIS\MIXED` 노드가 `'MASS-FRAC'` / `'MOLE-FRAC'` 등 기준을 결정하고,
  `FLOW\MIXED\<성분>` 노드에 실제 숫자를 넣는다 — **BASIS를 먼저 바꾸지 않고
  몰분율 숫자를 그대로 넣으면 질량분율로 잘못 해석**된다 (이번 세션에서 실제로
  겪은 함정 — GUI에서도 처음에 이 실수를 했었음).
- 원본 예제 값: `BASIS='MASS-FRAC'`, N2=0.743/O2=0.101/H2O=0.071/CO2=0.085
  (합 1.0 정확히 일치, Ar 성분 자체가 이 물성세트에 없음).
- 총유량은 `TOTFLOW\MIXED`(72.0 kg/hr, `FLOWBASE\MIXED='MASS'`), 온도/압력은
  `TEMP\MIXED`(48.01 C) / `PRES\MIXED`(1.00449 bar) — 논문 Table 5(40C/1.2bar)와
  다름 (원본 예제 데모 조건 그대로, 아직 안 바꿈).

### 1.5 simulator_interface.py 버그 2건 수정 완료
1. `Visible` 프로퍼티는 `InitFromTemplate2`/`InitFromArchive2` **이후**에
   세팅해야 함 (이전 순서는 COM 예외 발생) — `connect()`에서 `new()`/`open()`
   내부로 이동시킴.
2. `\Data\Results Summary\Run-Status\Output\UOSSTAT2`(전역 상태)는 실행
   전/후 값이 그대로(`8`)라 신뢰 불가 확인 — `is_converged()`를 블록별
   `BLKSTAT` 기준으로 교체함.

## 2. 실패한 것 — 논문 조성으로 이동 시도 2건

목표 몰분율(논문 Table 5, Ar 0.89%는 이 물성세트에 없어 나머지 4개로 재정규화):
`N2=0.7499, O2=0.1220, H2O=0.0875, CO2=0.0408`

원본을 몰분율로 환산하면 `N2≈0.746, O2≈0.089, H2O≈0.111, CO2≈0.054`로,
목표와 차이가 아주 크지는 않다 (수 %p 수준).

| 시도 | 조성 | 소요시간 | 결과 |
|---|---|---|---|
| 전체 이동 | 목표값 그대로 (BASIS→MOLE-FRAC 변경 포함) | 830.5초 | `ABSORBER`/`STRIPPER`=경고(1), `PUMP`/`B3`/`B7`/`HX2`=에러(2), `B9`/`HX1`=정상(0) |
| 절반 이동 | 원본↔목표 중간점 | 109.1초 | `STRIPPER`=경고(1) 동일, **`ABSORBER`=에러(2)로 악화**, `B7`=정상으로 호전, `HX4`=에러로 악화 |

**결론**: 스텝을 반으로 줄여도 일관되게 좋아지지 않음 (블록별로 호전/악화가
뒤섞임) — 이는 재순환 루프의 Broyden 솔버가 원본 지점 근처에서 근사한
자코비안을 새 지점에서도 그대로 쓰다가 발산하는 전형적 패턴으로 보이며, 단순
스텝 크기 축소로는 해결되지 않는 유형. GUI에서 사용자가 직접 시도했을 때도
동일한 계열의 발산(HX1 온도크로스오버 → 재순환 tear stream 붕괴 → 하류 전체
연쇄 에러)을 겪었음 — headless와 GUI 양쪽에서 같은 근본 문제 재현됨.

성분 4개 중 실제로 크게 움직인 건 O2(+3.3~5.5%p)와 H2O/CO2(각각
−1.3~1.5%p 안팎) — N2는 거의 고정. 다음 시도 시 이 성분들을 한꺼번에 말고
분리해서 옮겨보는 것도 고려할 만함 (§3 참고).

### 2.1 시도 3 — "재순환을 정답 근처에서 시작시키기" (부분적 시도, 더 악화)

`$OLVER01`(Broyden 재순환 블록)의 반복횟수 제한/방법 전환 노드를 COM Tree에서
찾으려 시도했으나 (`\Data\Convergence\Convergence\$OLVER01\Input\{MAXIT,METHOD,
TOL}` 등 다수 후보 전부 `FindNode`가 None 반환) 실패 — 이 설정은 트리 경로
추측으로 접근 가능한 위치에 없는 것으로 보임 (GUI의 전용 Convergence 폼을
통해서만 접근 가능할 가능성). 대안으로 LEANIN 조성을 논문 Table 4 스펙
(MEA 0.30/H2O 0.70, mass-frac, 원래 basis 그대로 유지)으로 직접 덮어써서
재순환이 "정답 근처"에서 출발하도록 유도했다.

결과: **더 나빠짐** — 전 블록 `BLKSTAT=None`(298.2초). 이전 두 시도는 최소한
블록들이 계산은 되고 상태 코드(0/1/2)가 나왔는데, 이번엔 흐름도 실행 자체가
시작도 못 함. 원인: `LEANIN`은 전해질(MEA-CO2 반응) 스트림이라 MEA/H2O 외에도
반응 생성 이온종(MEACOO⁻, HCO3⁻, MEAH⁺, H3O⁺ 등)이 함께 조성을 구성하는데,
그 값들은 그대로 둔 채 MEA/H2O만 덮어써서 조성/이온평형이 깨진 스트림이 됐고
Aspen이 그 스트림의 최초 플래시 계산 단계에서부터 실패한 것으로 보임.

**교훈**: 전해질 스트림은 주성분 2개만 손으로 고쳐서 되는 게 아니다 — 나머지
이온종까지 화학평형에 맞게 같이 조정하거나(수동으로는 사실상 불가능), 아예
안 건드리고 원본 값을 그대로 둬야 한다. 다음 시도 땐 LEANIN은 원본 값 그대로
두고 FLUEGAS만 옮기는 쪽(시도 1과 동일)으로 되돌아가는 게 안전.

## 3. 다음 세션 우선순위

3회 시도 전부 실패(§2, §2.1) — 특히 시도 3(LEANIN 수동 조성 편집)은 전해질
스트림을 반쪽만 고쳐서 오히려 최악의 결과(전 블록 미실행)를 냈다. 이 교훈을
반영해 우선순위를 재정렬함:

1. **GUI의 Convergence 폼을 직접 사용** (권장 1순위, 방향 전환) — headless
   COM Tree에서 `$OLVER01`의 Method/MAXIT/Tear 추정치 노드를 여러 경로로
   추측했지만 전부 실패했다 (`\Data\Convergence\Convergence\$OLVER01\Input\...`
   계열 전부 `FindNode`가 None). 이 설정은 트리 경로 추측으로는 접근이 안 되고
   GUI의 전용 폼(Data Browser → Convergence → Convergence → `$OLVER01` →
   Method/Parameters/Tear streams 탭)에서만 다루는 것으로 보인다. **다음
   세션엔 이 폼을 GUI로 한 번 열어서 정확한 항목명을 스크린샷으로 확인하는
   것부터 시작할 것** — 그러면 (a) Broyden→Wegstein 전환, (b) tear stream
   초기 추정치 수동 리셋, (c) 재순환 반복 1회 제한(사실상 재순환 차단) 셋 다
   훨씬 정확하게 접근 가능해짐.
2. **전해질 스트림(LEANIN 등)은 주성분 2개만 손으로 편집하지 말 것** — MEA/
   H2O만 바꾸면 MEACOO⁻/HCO3⁻/MEAH⁺ 등 반응 이온종과 불일치해서 플래시 자체가
   실패함(시도 3 원인). 조성을 바꿔야 한다면 FLUEGAS처럼 반응이 없는 순수
   혼합물 스트림만 대상으로 하고, LEANIN은 원본 값을 그대로 둔 채 재순환이
   알아서 새 평형을 찾도록 두는 편이 안전.
3. **조성 성분을 한 번에 4개 다 말고 1~2개씩만** 옮기며 재시도 (O2 단독 →
   H2O/CO2 순) — 시도 1/2 결과상 스텝 크기 자체보다 솔버 안정성이 문제일
   가능성이 크지만, 그래도 시도해볼 가치는 있음.
4. 컬럼 수렴 이후에나 의미 있는 다음 단계: 유량 725 kg/s 스케일업, Table 6
   컬럼 사양(직경/충전높이) 반영, 5개 자유변수 세팅 — 아직 손 안 댐.

## 4. 오늘 만든 재사용 가능한 도구 (저장소에 정식 반영됨)

세션 중 급하게 짠 스크래치패드 스크립트들(`inspect_example.py`,
`dump_fluegas_input.py`, `try_fluegas_*.py` 등, 7개)을 정리해서 다음 두 개로
합쳤다 — 둘 다 `simulator_interface.AspenPlusInterface`를 그대로 사용(dogfooding)
하며, `list_elements()` 헬퍼를 이번에 그 인터페이스에 새로 추가했다.

- [`aspen_flowsheet_inspect.py`](aspen_flowsheet_inspect.py) — 블록/스트림 목록
  조회, 임의 Tree 서브트리 덤프(`--dump`), KPI 조회(`--run`)까지 하나로.
  ```
  python aspen_flowsheet_inspect.py --run
  python aspen_flowsheet_inspect.py --dump "\Data\Streams\FLUEGAS\Input" --depth 2
  ```
- [`aspen_convergence_attempt.py`](aspen_convergence_attempt.py) — §2/§2.1의
  3번 시도를 `SCENARIOS` 딕셔너리에 이름 붙여 그대로 보존 (재현/회귀 확인용).
  다음 세션에 새 시도를 추가할 땐 여기 항목만 하나 추가하면 됨.
  ```
  python aspen_convergence_attempt.py --list
  python aspen_convergence_attempt.py --scenario fluegas_full_move
  ```
