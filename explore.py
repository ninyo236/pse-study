"""explore.py — 모듈을 한 블록(cell)씩 실행해보며 확인하기 위한 탐색용 스크립트.

VS Code에서 쓰는 법:
    1. 왼쪽 아래(또는 우측 상단)에서 Python 인터프리터를 이 프로젝트의
       `.venv\\Scripts\\python.exe`로 선택 (Ctrl+Shift+P -> "Python: Select
       Interpreter" -> `.venv` 항목 선택). `.vscode/settings.json`에 이미
       기본값으로 지정해뒀지만, VS Code가 이 폴더(C:\\Users\\USER\\Desktop\\aspen)
       자체를 워크스페이스 루트로 열었을 때만 자동 적용된다.
    2. 이 파일을 열면 `# %%`로 구분된 각 블록 위에 "Run Cell"이 뜬다 — 그걸
       누르면 그 블록만 Jupyter 커널(ipykernel, venv에 이미 설치됨)에서 실행되고
       결과가 우측에 인터랙티브 창으로 뜬다. 변수는 커널에 남아있으니 다음 셀에서
       이어서 확인 가능.
    3. 터미널에서 한 번에 다 돌리고 싶으면: `.venv\\Scripts\\python.exe explore.py`

pytest(`test_validation.py`)는 "맞는지 자동 검증"용이고, 이 파일은 "값을 눈으로
찍어보면서 감을 잡는" 용도 — 용도가 다르니 둘 다 남겨둔다.
"""

# %% [1] config.py — 상수 확인
import config

print("배가스 유량/압력/온도:", config.FLUE_GAS_FEED.mass_flow_kgs, "kg/s",
      config.FLUE_GAS_FEED.pressure_bar, "bar", config.FLUE_GAS_FEED.temperature_c, "C")
print("흡수탑 D x L:", config.PCC.absorber_diameter_m, "x", config.PCC.absorber_packing_height_m, "m")
print("압축 6단 토출압:", config.COMPRESSION_STAGE_DISCHARGE_PRESSURES_BAR)
print("탈기탑 압력 기준 압축비:", [round(r, 2) for r in config.compression_stage_ratios(config.PCC.stripper_pressure_bar)])


# %% [2] ctea_cost_model.py — 장비 하나씩 구매비 확인
import ctea_cost_model as ctea

design = ctea.ProcessDesignSummary()
equipment = ctea.build_equipment_list(design)
for item in equipment:
    print(f"{item.name:<24} BMF={item.bare_module_factor:.2f}  purchase=${item.purchase_cost_usd:,.0f}")


# %% [3] ctea_cost_model.py — CTC/CAC/CAO 단계별로 뜯어보기
ctc = ctea.total_capital_cost(equipment)
cac = ctea.annualized_capital_cost(ctc)
cao = ctea.annual_operating_cost(design, ctc)

print(f"CTC (총자본비용)  = ${ctc:,.0f}")
print(f"CAC (연간화자본비용) = ${cac:,.0f}/yr")
print("CAO 세부내역:")
for k, v in cao.__dict__.items():
    print(f"  {k:<18} ${v:,.0f}")
print(f"CAO 합계 = ${cao.total_usd:,.0f}/yr")


# %% [4] ctea_cost_model.py — 탄소세 스윕 (§6 표와 동일)
results = ctea.run_carbon_tax_sweep(design)
ctea._print_sweep_table(results)


# %% [5] bayesian_optimizer.py — LHS 샘플이 실제로 범위 안에 고르게 퍼지는지
import numpy as np
import bayesian_optimizer as bo

bounds = bo.default_bounds()
print("탐색 범위 (config.OPT_VARIABLE_NAMES 순서):")
for name, b in zip(config.OPT_VARIABLE_NAMES, bounds):
    print(f"  {name:<20} {b}")

samples = bo.latin_hypercube_initial_samples(bounds, n_samples=500, seed=0)
print("샘플 500개 shape:", samples.shape)
print("각 변수별 min/max (요청한 bounds와 거의 같아야 정상):")
print(np.round(samples.min(axis=0), 2))
print(np.round(samples.max(axis=0), 2))


# %% [6] bayesian_optimizer.py — Aspen 없이 BO 루프 자체를 눈으로 확인 (analytic mock)
f = bo.sphere_objective(seed=3)
print("이번에 감춰둔 '정답' 설계점:", np.round(f.x_opt, 2))

result = bo.optimize(f, n_initial=100, n_top=20, n_iterations=20, seed=3)
print("BO가 찾은 설계점        :", np.round(result.best_x, 2))
print("목적함수 값 (작을수록 좋음):", round(result.best_objective, 4))
print("수렴 여부/평가 횟수:", result.converged, result.n_evaluations)


# %% [7] process_pcc.py — Aspen 없이도 볼 수 있는 부분만 (자유변수 구조)
import process_pcc

dv = process_pcc.PCCDesignVariables(lean_flow_kgs=1800, stripper_inlet_t_c=108,
                                     distillate_rate_kgs=18, stripper_p_bar=1.6,
                                     condenser_t_c=42)
print("자유변수 dataclass:", dv)
print("최적화 배열로 변환:", dv.as_array())

import simulator_interface as sim_iface
print("\nAspen COM 사용 가능 여부(AVAILABLE):", sim_iface.AVAILABLE)
if sim_iface.AVAILABLE:
    print("-> pywin32/Aspen Plus가 이 환경에 있음. 다만 process_pcc.evaluate_design()을")
    print("   실제로 부르면 Aspen Plus가 라이브로 뜨고 STR-01 수렴 튜닝이 필요한 단계로")
    print("   들어간다 (계획서에서 이번 세션 범위 밖으로 합의한 부분). 아래 줄의 주석을")
    print("   풀면 실제로 시도해볼 수 있음:")
    print("   kpis, feasible = process_pcc.evaluate_design(dv)")


# %% [8] main.py 한 줄로 전체 cost-only 파이프라인
import subprocess, sys
subprocess.run([sys.executable, "main.py", "--mode", "cost-only"])
