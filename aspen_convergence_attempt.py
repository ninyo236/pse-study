"""aspen_convergence_attempt.py — 스트림 조성/조건을 오버라이드해서 headless로
재수렴을 시도하고 블록별 BLKSTAT를 보고하는 도구.

2026-08-19 세션에 이 스크립트의 원형으로 논문 Table 5 배가스 조성 쪽으로 3차례
이동을 시도했고, 전부 논문 스케일까지는 수렴시키지 못했다 (자세한 원인 분석은
`SESSION_LOG_2026-08-19_aspen_headless.md` §2 참고) — 그 3번의 시도를 아래
SCENARIOS 프리셋에 그대로 남겨뒀다 (재현/회귀 확인용). 다음 세션에 새 시도를
추가할 땐 SCENARIOS에 항목 하나 더 넣고 --scenario로 선택해서 돌리면 된다.

사용법:
    python aspen_convergence_attempt.py --list
    python aspen_convergence_attempt.py --scenario fluegas_full_move
    python aspen_convergence_attempt.py --scenario fluegas_full_move --save-if-converged out.bkp
"""
from __future__ import annotations

import argparse
import time

import simulator_interface as sim_iface

DEFAULT_BKP = (
    r"C:\Program Files\AspenTech\Aspen Plus V14.0\GUI\Examples\Carbon Capture"
    r"\Amines ENRTL-RK\ENRTL-RK_Rate_Based_MEA_Model.bkp"
)

# 시나리오별 스트림 조성 오버라이드: (스트림명, basis 또는 None(원본 basis 유지), {성분: 값})
SCENARIOS: dict[str, dict] = {
    "fluegas_full_move": {
        "설명": "시도1 — FLUEGAS를 논문 Table5 몰분율로 한번에 이동 (830초 소요, "
                "ABSORBER/STRIPPER=경고 수준까지 근접, PUMP 등 4개 블록=에러)",
        "composition": [
            ("FLUEGAS", "MOLE-FRAC", {"N2": 0.7499, "O2": 0.1220, "H2O": 0.0875, "CO2": 0.0408}),
        ],
    },
    "fluegas_half_move": {
        "설명": "시도2 — 원본↔목표 조성의 중간점만 이동 (109초 소요, "
                "ABSORBER는 오히려 더 나빠짐 — 스텝 크기 축소만으론 해결 안 되는 유형임을 확인)",
        "composition": [
            ("FLUEGAS", "MOLE-FRAC", {"N2": 0.74800, "O2": 0.10539, "H2O": 0.09918, "CO2": 0.04757}),
        ],
    },
    "fluegas_move_leanin_spec": {
        "설명": "시도3 — FLUEGAS 이동 + LEANIN을 30wt%MEA로 직접 지정 (298초 소요, "
                "전 블록 미실행 — LEANIN은 전해질 스트림이라 MEA/H2O만 덮어쓰면 "
                "반응 이온종과 불일치해서 플래시부터 실패함. 비권장, 실패 사례 보존용)",
        "composition": [
            ("FLUEGAS", "MOLE-FRAC", {"N2": 0.7499, "O2": 0.1220, "H2O": 0.0875, "CO2": 0.0408}),
            ("LEANIN", None, {"MEA": 0.30, "H2O": 0.70}),
        ],
    },
}


def apply_composition(
    interface: sim_iface.AspenPlusInterface, stream: str, basis: str | None, fracs: dict[str, float]
) -> None:
    if basis is not None:
        interface.set_value(rf"\Data\Streams\{stream}\Input\BASIS\MIXED", basis)
    for comp, value in fracs.items():
        interface.set_value(rf"\Data\Streams\{stream}\Input\FLOW\MIXED\{comp}", value)


def run_scenario(bkp_path: str, scenario_name: str, save_if_converged: str | None) -> bool:
    scenario = SCENARIOS[scenario_name]
    with sim_iface.AspenPlusInterface(visible=False) as interface:
        print(f"파일 여는 중: {bkp_path}")
        interface.open(bkp_path)

        print(f"시나리오 적용: {scenario_name} — {scenario['설명']}")
        for stream, basis, fracs in scenario["composition"]:
            apply_composition(interface, stream, basis, fracs)

        print("Reinit + Run 시작 (수 분 소요될 수 있음)...")
        t0 = time.time()
        interface.run(reinit=True)
        print(f"실행 종료 ({time.time() - t0:.1f}초)")

        print("\n=== 블록별 BLKSTAT ===")
        all_ok = True
        for name in interface.list_elements(r"\Data\Blocks"):
            try:
                status = interface.block_status(name)
            except KeyError:
                status = "?"
            ok = status == 0
            all_ok = all_ok and ok
            print(f"  {name}: BLKSTAT={status} {'OK' if ok else '<<< 문제'}")

        if all_ok and save_if_converged:
            interface.save(save_if_converged)
            print(f"전 블록 수렴 — 저장됨: {save_if_converged}")

        return all_ok


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--bkp", default=DEFAULT_BKP)
    parser.add_argument("--scenario", choices=list(SCENARIOS), default=None)
    parser.add_argument("--list", action="store_true", help="시나리오 목록만 출력하고 종료")
    parser.add_argument("--save-if-converged", default=None, help="전 블록 수렴 시 저장할 .bkp 경로")
    args = parser.parse_args()

    if args.list or not args.scenario:
        print("사용 가능한 시나리오:")
        for name, spec in SCENARIOS.items():
            print(f"  {name}: {spec['설명']}")
        return

    if not sim_iface.AVAILABLE:
        raise SystemExit("pywin32(win32com)를 사용할 수 없습니다.")

    run_scenario(args.bkp, args.scenario, args.save_if_converged)


if __name__ == "__main__":
    main()
