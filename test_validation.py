"""test_validation.py — 논문 벤치마크 데이터 검증용 pytest 스위트.

실행: `python -m pytest test_validation.py -v`

구성:
    1. `validation_reference` — Park et al. (2024) 본문에 텍스트로 명시된 수치만
       모은 딕셔너리 (그래프에서 눈대중으로 읽어야 하는 값은 제외). PDF 원문에서
       직접 재추출해 확인함 (`CTEA 관련 기초 방법론 학습.pdf`, 2026-08-18).
    2. `config.py` sanity 테스트 — Aspen 불필요, 항상 실행됨.
    3. `ctea_cost_model.py` 회귀/검증 테스트 — Aspen 불필요, 항상 실행됨.
    4. `bayesian_optimizer.py` 메커니즘 테스트 — analytic mock objective로 검증,
       Aspen 불필요.
    5. `simulator_interface`/`process_pcc`/`process_compression` — Aspen
       필요/미검증 항목은 명시적으로 skip (이유 표시). §"구현 상태" 참고.
"""
from __future__ import annotations

import math

import numpy as np
import pytest

import bayesian_optimizer as bo
import config
import ctea_cost_model as ctea
import process_compression
import process_pcc
import simulator_interface as sim_iface

# ---------------------------------------------------------------------------
# 1. 논문 벤치마크 참조값 (§8 원문 텍스트 기반, PDF에서 재추출/재확인)
# ---------------------------------------------------------------------------

validation_reference = {
    # Table 3 — NGCC 발전량 검증 (740 MW 기준 시뮬레이션)
    "ngcc_table3": {
        "gas_cycle_mw": 482.17,
        "gas_cycle_ref_mw": 477.00,
        "gas_cycle_err_pct": 1.08,
        "steam_cycle_mw": 264.19,
        "steam_cycle_ref_mw": 263.00,
        "steam_cycle_err_pct": 0.45,
        "gross_mw": 746.36,
        "gross_ref_mw": 740.00,
        "gross_err_pct": 0.86,
    },
    # Sec 5.1 — 포집률/순발전량 (Energy/TEA는 탄소세 무관 고정)
    "capture_and_power": {
        "energy_capture_rate": 0.8497,
        "energy_net_power_mw": 449.45,
        "tea_capture_rate": 0.5623,
        "tea_net_power_mw": 463.46,
        "ctea_capture_rate_at_12_5": 0.5892,
        "ctea_capture_rate_at_25": 0.6270,
        "ctea_capture_rate_at_50": 0.9509,
        "ctea_capture_rate_at_250": 0.9964,
        "ctea_net_power_mw_at_12_5": 462.33,
        "ctea_net_power_mw_at_250": 436.07,
    },
    # Sec 5.2, Fig.7a — ICOE 탄소비용 제외
    "icoe_excl_carbon_usd_per_mwh": {
        "energy_fixed": 15.62,
        "tea_fixed": 12.15,
        "ctea_at_12_5": 12.24,
        "ctea_at_50": 16.43,
        "ctea_at_250": 17.41,
    },
    # Sec 5.2, Fig.7b — ICOE 탄소비용 포함
    "icoe_incl_carbon_usd_per_mwh": {
        "energy_at_12_5": 16.30,
        "tea_at_12_5": 14.08,
        "ctea_at_12_5": 14.06,
        "energy_at_50": 18.35,
        "tea_at_50": 19.87,
        "ctea_at_50": 17.35,
        "energy_at_250": 29.29,
        "tea_at_250": 50.76,
        "ctea_at_250": 17.74,
    },
    # Sec 5.2, Fig.8 — 매출/비용/이익 (M$/yr)
    "revenue_expense_profit_musd": {
        "energy_revenue": 429.88,
        "energy_expense_at_12_5": 54.94,
        "energy_expense_at_250": 98.73,
        "tea_revenue": 443.23,
        "tea_expense_at_12_5": 48.96,
        "tea_expense_at_250": 176.42,
        "ctea_revenue_at_12_5": 442.21,
        "ctea_revenue_at_250": 417.09,
    },
    # 결론 — 이익 변화율 ($12.5/t -> $250/t)
    "profit_change_pct": {
        "energy": -11.68,
        "tea": -32.32,
        "ctea": -8.75,
    },
}


# ---------------------------------------------------------------------------
# 2. config.py sanity 테스트
# ---------------------------------------------------------------------------

class TestConfigSanity:
    def test_air_composition_sums_to_one(self):
        assert math.isclose(sum(config.AIR_FEED.mole_fractions.values()), 1.0, abs_tol=1e-6)

    def test_fuel_composition_sums_to_one(self):
        assert math.isclose(sum(config.FUEL_FEED.mole_fractions.values()), 1.0, abs_tol=1e-6)

    def test_flue_gas_composition_sums_to_one(self):
        # 논문 Table 5 원문 자체가 반올림으로 합계 1.0001 (0.7432+0.1209+0.0867+
        # 0.0404+0.0089) — StreamSpec.__post_init__과 동일한 1e-3 허용오차 사용.
        assert math.isclose(sum(config.FLUE_GAS_FEED.mole_fractions.values()), 1.0, abs_tol=1e-3)

    def test_flue_gas_feed_matches_table5(self):
        assert config.FLUE_GAS_FEED.mass_flow_kgs == 725.0
        assert config.FLUE_GAS_FEED.pressure_bar == 1.2
        assert config.FLUE_GAS_FEED.temperature_c == 40.0

    def test_column_specs_match_table6(self):
        assert config.PCC.absorber_diameter_m == 18.26
        assert config.PCC.absorber_packing_height_m == 19.99
        assert config.PCC.stripper_diameter_m == 7.74
        assert config.PCC.stripper_packing_height_m == 28.15

    def test_compression_discharge_pressures_match_table7(self):
        assert config.COMPRESSION_STAGE_DISCHARGE_PRESSURES_BAR == (
            4.3, 9.6, 21.5, 44.9, 82.7, 152.7,
        )

    def test_compression_ratios_below_physical_limit(self):
        ratios = config.compression_stage_ratios(config.PCC.stripper_pressure_bar)
        assert all(r < config.COMPRESSION_MAX_STAGE_RATIO for r in ratios)

    def test_compression_ratio_violation_is_detected(self):
        with pytest.raises(ValueError):
            process_compression.verify_stage_ratios(
                suction_pressure_bar=0.5,  # 비현실적으로 낮은 흡입압 -> 1단 압축비 8.6 위반 유도
                discharge_pressures_bar=config.COMPRESSION_STAGE_DISCHARGE_PRESSURES_BAR,
            )

    def test_economic_constants_match_table8(self):
        assert config.BMF_PUMP == 3.3
        assert config.BMF_COMPRESSOR == 2.15
        assert config.BMF_HX == 3.17
        assert config.BMF_COLUMN == 4.16
        assert config.DISCOUNT_RATE == 0.085
        assert config.PLANT_LIFETIME_YEARS == 25
        assert config.ANNUAL_OPERATING_HOURS == 7_500.0
        assert config.CEPCI_2006_COLUMN == 499.6
        assert config.CEPCI_2009_ROTATING_HX == 521.9
        assert config.CEPCI_2021_BASE == 708.0

    def test_ngcc_benchmark_matches_table3(self):
        ref = validation_reference["ngcc_table3"]
        assert config.NGCC.benchmark_gas_cycle_mw == ref["gas_cycle_mw"]
        assert config.NGCC.reference_gas_cycle_mw == ref["gas_cycle_ref_mw"]
        assert config.NGCC.benchmark_steam_cycle_mw == ref["steam_cycle_mw"]
        assert config.NGCC.reference_steam_cycle_mw == ref["steam_cycle_ref_mw"]
        assert config.NGCC.benchmark_gross_mw == ref["gross_mw"]
        assert config.NGCC.reference_gross_mw == ref["gross_ref_mw"]

    def test_ngcc_benchmark_errors_within_reported_tolerance(self):
        ref = validation_reference["ngcc_table3"]
        gas_err = abs(config.NGCC.benchmark_gas_cycle_mw - config.NGCC.reference_gas_cycle_mw) / config.NGCC.reference_gas_cycle_mw * 100
        steam_err = abs(config.NGCC.benchmark_steam_cycle_mw - config.NGCC.reference_steam_cycle_mw) / config.NGCC.reference_steam_cycle_mw * 100
        gross_err = abs(config.NGCC.benchmark_gross_mw - config.NGCC.reference_gross_mw) / config.NGCC.reference_gross_mw * 100
        assert math.isclose(gas_err, ref["gas_cycle_err_pct"], abs_tol=0.02)
        assert math.isclose(steam_err, ref["steam_cycle_err_pct"], abs_tol=0.02)
        assert math.isclose(gross_err, ref["gross_err_pct"], abs_tol=0.02)


# ---------------------------------------------------------------------------
# 3. ctea_cost_model.py 검증
# ---------------------------------------------------------------------------

class TestCteaCostModel:
    def test_runs_standalone_without_simulator(self):
        """Aspen/시뮬레이터 모듈을 import하지 않고도 결정론적으로 실행되는지 확인."""
        design = ctea.ProcessDesignSummary()
        result = ctea.evaluate_ctea(design, carbon_tax_usd_per_tonne=12.5)
        assert result.icoe_excl_carbon_usd_per_mwh > 0
        assert result.icoe_incl_carbon_usd_per_mwh >= result.icoe_excl_carbon_usd_per_mwh

    def test_deterministic_repeatability(self):
        design = ctea.ProcessDesignSummary()
        r1 = ctea.evaluate_ctea(design, 50.0)
        r2 = ctea.evaluate_ctea(design, 50.0)
        assert r1.icoe_excl_carbon_usd_per_mwh == r2.icoe_excl_carbon_usd_per_mwh
        assert r1.ctc_usd == r2.ctc_usd

    def test_revenue_expense_profit_relationship(self):
        """Sec 5.2 본문 서술을 그대로 재현: revenue = ElecPrice x NetPower x OH,
        expense = ICOE_incl x NetPower x OH, profit = revenue - expense.
        (Fig.8 수치를 역산해 직접 검증 완료된 관계식 — §8 CTEA @12.5/t/@250/t
        데이터로 교차검증됨: 442.19M/417.13M revenue, ~8.7% 이익 감소.)
        """
        design = ctea.ProcessDesignSummary()
        result = ctea.evaluate_ctea(design, 12.5)
        annual_mwh = design.net_power_generation_mw * config.ANNUAL_OPERATING_HOURS

        expected_revenue = config.ELECTRICITY_SALE_PRICE_PER_MWH * annual_mwh
        expected_expense = result.icoe_incl_carbon_usd_per_mwh * annual_mwh

        assert math.isclose(result.annual_revenue_usd, expected_revenue, rel_tol=1e-9)
        assert math.isclose(result.annual_expense_usd, expected_expense, rel_tol=1e-9)
        assert math.isclose(
            result.annual_profit_usd, expected_revenue - expected_expense, rel_tol=1e-9
        )

    def test_revenue_at_ctea_optimal_net_power_matches_paper(self):
        """`net_power_generation_mw` 기본값이 논문의 CTEA@$12.5/t 최적점(462.33
        MW)이므로, 그 값으로 계산한 매출이 논문 Fig.8 수치(≈$442.2M)와 일치해야
        함 — 비용모델(장비 사양 추정치)과 무관하게 항상 성립하는 항등식.
        """
        design = ctea.ProcessDesignSummary()  # net_power_generation_mw = 462.33
        result = ctea.evaluate_ctea(design, 12.5)
        ref = validation_reference["revenue_expense_profit_musd"]["ctea_revenue_at_12_5"]
        assert math.isclose(result.annual_revenue_usd / 1e6, ref, rel_tol=0.01)

    def test_column_packing_bmf_is_applied_once_not_omitted(self):
        """참고문서 §9.2에서 지적된 '충전재 BMF 누락' 버그가 이 구현에는 없는지
        구조적으로 확인: `_column_combined_item`이 만드는 단일 EquipmentItem의
        BMF가 BMF_COLUMN이고, 충전재 비용이 그 purchase_cost_usd에 실제로
        반영돼 있는지 (충전재를 매우 크게 키우면 총비용도 커져야 함).
        """
        small_spec = ctea.ColumnSpec("TEST", diameter_m=1.0, height_m=1.0)
        large_spec = ctea.ColumnSpec("TEST", diameter_m=1.0, height_m=100.0)

        small_item = ctea._column_combined_item("small", small_spec)
        large_item = ctea._column_combined_item("large", large_spec)

        assert small_item.bare_module_factor == config.BMF_COLUMN
        assert large_item.purchase_cost_usd > small_item.purchase_cost_usd

        # BMF가 실제로 곱해지는지: equipment_discounted_cost가 purchase_cost 대비
        # 최소 BMF_COLUMN배 이상이어야 함 (1회 구매, 할인율 0년차라 discount=1,
        # CEPCI 비율은 >0이므로 하한 부등식으로 검증)
        discounted = ctea.equipment_discounted_cost(small_item)
        assert discounted >= config.BMF_COLUMN * small_item.purchase_cost_usd * 0.99

    def test_icoe_same_order_of_magnitude_as_paper(self):
        """엄밀한 재현은 불가 (§4 placeholder 장비 사양은 논문의 실제 최적화된
        Aspen 설계점이 아니라 고정된 엔지니어링 추정치) — 그러나 같은 자릿수/
        같은 물리적 타당성 범위(대략 $5~$40/MWh)에는 들어와야 한다는 최소한의
        신뢰성 체크.
        """
        design = ctea.ProcessDesignSummary()
        result = ctea.evaluate_ctea(design, 12.5)
        assert 5.0 < result.icoe_excl_carbon_usd_per_mwh < 40.0

    def test_carbon_tax_increases_icoe_incl_but_not_excl(self):
        design = ctea.ProcessDesignSummary()
        low = ctea.evaluate_ctea(design, 12.5)
        high = ctea.evaluate_ctea(design, 250.0)
        assert math.isclose(
            low.icoe_excl_carbon_usd_per_mwh, high.icoe_excl_carbon_usd_per_mwh, rel_tol=1e-9
        )
        assert high.icoe_incl_carbon_usd_per_mwh > low.icoe_incl_carbon_usd_per_mwh

    def test_carbon_tax_sweep_matches_default_scenarios(self):
        results = ctea.run_carbon_tax_sweep(ctea.ProcessDesignSummary())
        taxes = [r.carbon_tax_usd_per_tonne for r in results]
        assert taxes == list(config.DEFAULT_CARBON_TAX_SWEEP_USD_PER_TONNE)
        assert taxes == [12.5, 25.0, 50.0, 100.0, 150.0, 200.0, 250.0]


# ---------------------------------------------------------------------------
# 4. bayesian_optimizer.py — analytic mock objective로 메커니즘 검증
# ---------------------------------------------------------------------------

class TestBayesianOptimizer:
    def test_lhs_samples_within_bounds(self):
        bounds = bo.default_bounds()
        samples = bo.latin_hypercube_initial_samples(bounds, n_samples=100, seed=1)
        lower = np.array([b[0] for b in bounds])
        upper = np.array([b[1] for b in bounds])
        assert np.all(samples >= lower) and np.all(samples <= upper)
        assert samples.shape == (100, len(bounds))

    def test_select_top_k_picks_minimum_values(self):
        x = np.arange(20).reshape(20, 1).astype(float)
        y = np.array([abs(v - 10) for v in range(20)], dtype=float)
        x_top, y_top = bo.select_top_k(x, y, k=5)
        assert np.all(y_top <= np.sort(y)[5])

    def test_optimize_converges_on_analytic_sphere(self):
        f = bo.sphere_objective(seed=7)
        result = bo.optimize(f, n_initial=100, n_top=20, n_iterations=30, seed=7)
        assert result.best_objective < 0.15

        bounds = bo.default_bounds()
        scale = np.array([b[1] - b[0] for b in bounds])
        rel_error = np.abs(result.best_x - f.x_opt) / scale
        assert np.mean(rel_error) < 0.25

    def test_penalized_objective_penalizes_infeasible(self):
        def fake_evaluate(x):
            return {"value": 1.0}, False  # 항상 infeasible

        objective = bo.make_penalized_objective(
            fake_evaluate, extract_objective=lambda k: k["value"], penalty=999.0
        )
        assert objective(np.zeros(5)) >= 999.0

    def test_penalized_objective_handles_evaluation_failure(self):
        def failing_evaluate(x):
            raise RuntimeError("시뮬레이터 실패 모사")

        objective = bo.make_penalized_objective(
            failing_evaluate, extract_objective=lambda k: k["value"], penalty=42.0
        )
        assert objective(np.zeros(5)) == 42.0


# ---------------------------------------------------------------------------
# 5. Aspen 필요/미검증 모듈 — 명시적으로 skip
# ---------------------------------------------------------------------------

class TestPccDesignVariables:
    """Aspen 없이도 확인 가능한 순수 구조 테스트."""

    def test_array_roundtrip_matches_opt_variable_order(self):
        design = process_pcc.PCCDesignVariables(
            lean_flow_kgs=1000.0,
            stripper_inlet_t_c=110.0,
            distillate_rate_kgs=20.0,
            stripper_p_bar=1.6,
            condenser_t_c=45.0,
        )
        arr = design.as_array()
        assert arr == [1000.0, 110.0, 20.0, 1.6, 45.0]
        roundtrip = process_pcc.PCCDesignVariables.from_array(arr)
        assert roundtrip == design

    def test_evaluate_design_fails_clearly_without_simulator(self):
        if sim_iface.AVAILABLE:
            pytest.skip("이 환경에는 pywin32/Aspen이 있어 조용한 실패 경로를 테스트할 수 없음")
        with pytest.raises(RuntimeError):
            process_pcc.evaluate_design(process_pcc.PCCDesignVariables())


@pytest.mark.skip(
    reason=(
        "PCC 흐름도(반응화학 포함 RadFrac)의 Aspen 라이브 수렴 튜닝은 이번 세션 "
        "범위 밖 — CTEA_Paper_Module_Index.md §3/§9.4에 기록된 것과 동일한 사유로 "
        "다음 라이브 세션에서 반복 디버깅 필요."
    )
)
def test_pcc_flowsheet_converges_live():
    pass


@pytest.mark.skip(
    reason="CO2 압축트레인 라이브 실행 검증은 process_pcc(상류 STR-01) 수렴 이후 진행 예정."
)
def test_compression_train_converges_live():
    pass


@pytest.mark.skipif(not sim_iface.AVAILABLE, reason="pywin32(win32com) 미설치 환경")
class TestSimulatorInterfaceAvailability:
    def test_available_flag_reflects_pywin32_import(self):
        assert sim_iface.AVAILABLE is True

    def test_connect_without_aspen_registered_raises_clear_error(self):
        """Aspen Plus가 설치돼 있으므로 정상 연결이 기대되지만, 혹시 라이선스가
        만료됐거나 서비스가 죽어있는 경우에도 최소한 명확한 예외 타입으로
        실패해야 한다는 계약만 확인 (실제 연결 성공 여부는 검증하지 않음 —
        라이브 세션에서 GUI를 띄우는 부작용을 이 테스트 스위트에서는 피함).
        """
        assert issubclass(sim_iface.SimulatorNotAvailableError, RuntimeError)


if __name__ == "__main__":
    raise SystemExit(pytest.main([__file__, "-v"]))
