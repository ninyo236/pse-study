"""main.py — 전체 파이프라인 조립 및 실행 스크립트.

사용법:
    python main.py --mode cost-only [--carbon-tax 12.5 25 50 100 150 200 250]
    python main.py --mode simulate  [--target icoe_ctea --carbon-tax 12.5]
    python main.py --mode optimize  [--target icoe_ctea --carbon-tax 12.5]
                                     [--n-initial 500 --n-top 50 --n-iterations 50]

모드:
    cost-only : Aspen 없이 `ctea_cost_model.py`만 실행 — 논문 기본 설계점 기준
                탄소세 스윕 표 출력 (§6 재현용, 이번 세션 기준 유일하게 항상
                끝까지 도는 경로).
    simulate  : `process_pcc.py` + `process_compression.py`로 Aspen 라이브 실행.
                ⚠️ 이번 세션 기준 "흐름도 구성 코드는 있으나 수렴 미검증" 상태 —
                Aspen Plus가 설치/등록돼 있어야 하고, STR-01(탈기탑) 수렴 실패로
                끝까지 실행되지 않을 수 있음 (계획 문서 참고).
    optimize  : `bayesian_optimizer.py`의 5변수 BO 루프 실행. 내부적으로
                `simulate`와 동일하게 Aspen이 필요.
"""
from __future__ import annotations

import argparse
import logging
import sys

import config
import ctea_cost_model as ctea

logger = logging.getLogger(__name__)


def run_cost_only(carbon_taxes: tuple[float, ...]) -> None:
    design = ctea.ProcessDesignSummary()
    results = ctea.run_carbon_tax_sweep(design, tuple(carbon_taxes))
    ctea._print_sweep_table(results)


def run_simulate(target: str, carbon_tax: float) -> None:
    import simulator_interface as sim_iface

    if not sim_iface.AVAILABLE:
        print(
            "Aspen Plus COM 인터페이스를 사용할 수 없습니다 (pywin32 미설치 또는 "
            "Aspen Plus 미등록). '--mode cost-only'로 결정론적 비용모델만 실행하세요.",
            file=sys.stderr,
        )
        raise SystemExit(1)

    import process_pcc

    design_vars = process_pcc.PCCDesignVariables()
    print(f"PCC 흐름도 구성 및 실행 중 (자유변수={design_vars})...")
    print(
        "⚠️  이 경로는 이번 세션 기준 '흐름도 구성 코드는 완성, 라이브 수렴 미검증' "
        "상태입니다 — STR-01(탈기탑) 반응화학 수렴에 실패할 수 있습니다."
    )
    kpis, feasible = process_pcc.evaluate_design(design_vars)
    print(f"KPI: {kpis}")
    print(f"제약조건 만족: {feasible}")

    if target != "srd":
        power_loss_mw = kpis["q_reboiler_gj_h"] * 0.10
        cost_design = ctea.ProcessDesignSummary(
            reboiler_duty_gj_h=kpis["q_reboiler_gj_h"],
            m_co2_captured_th=kpis["m_co2_captured_th"],
            m_co2_emission_th=config.kgs_to_tonneh(kpis["m_co2_slip_kgs"]),
            net_power_generation_mw=max(0.0, config.NGCC.target_net_power_mw - power_loss_mw),
        )
        result = ctea.evaluate_ctea(cost_design, carbon_tax)
        print(f"ICOE (제외): {result.icoe_excl_carbon_usd_per_mwh:.2f} $/MWh")
        print(f"ICOE (포함): {result.icoe_incl_carbon_usd_per_mwh:.2f} $/MWh")


def run_optimize(
    target: str,
    carbon_tax: float,
    n_initial: int,
    n_top: int,
    n_iterations: int,
) -> None:
    import bayesian_optimizer as bo

    print(
        f"베이지안 최적화 시작 (target={target}, carbon_tax=${carbon_tax}/t, "
        f"n_initial={n_initial}, n_top={n_top}, n_iterations={n_iterations})"
    )
    print(
        "⚠️  이 경로는 `process_pcc.evaluate_design`을 통해 Aspen 라이브 실행을 "
        "필요로 하며, 이번 세션 기준 흐름도 수렴이 미검증 상태입니다."
    )
    result = bo.optimize_pcc(
        target=target,
        carbon_tax_usd_per_tonne=carbon_tax,
        n_initial=n_initial,
        n_top=n_top,
        n_iterations=n_iterations,
    )
    print(f"최적 설계변수: {result.best_design}")
    print(f"최적 목적함수 값: {result.best_objective:.4f}")
    print(f"수렴 여부: {result.converged} (평가 횟수: {result.n_evaluations})")


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument(
        "--mode", choices=["cost-only", "simulate", "optimize"], default="cost-only",
    )
    parser.add_argument(
        "--target", choices=["srd", "icoe_tea", "icoe_ctea"], default="icoe_ctea",
        help="Eq.28(srd) / Eq.29(icoe_tea) / Eq.30(icoe_ctea) 중 목적함수 선택",
    )
    parser.add_argument("--carbon-tax", type=float, nargs="*", default=list(config.DEFAULT_CARBON_TAX_SWEEP_USD_PER_TONNE))
    parser.add_argument("--n-initial", type=int, default=500)
    parser.add_argument("--n-top", type=int, default=50)
    parser.add_argument("--n-iterations", type=int, default=50)
    parser.add_argument("-v", "--verbose", action="store_true")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_arg_parser().parse_args(argv)
    logging.basicConfig(level=logging.DEBUG if args.verbose else logging.INFO)

    if args.mode == "cost-only":
        run_cost_only(tuple(args.carbon_tax))
    elif args.mode == "simulate":
        single_tax = args.carbon_tax[0] if args.carbon_tax else 12.5
        run_simulate(args.target, single_tax)
    elif args.mode == "optimize":
        single_tax = args.carbon_tax[0] if args.carbon_tax else 12.5
        run_optimize(args.target, single_tax, args.n_initial, args.n_top, args.n_iterations)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
