"""process_pcc.py — PCC(습식 아민 탄소포집) 흐름도 구성, 실행, KPI 추출.

대상: Park et al. (2024) Sec 2.2, Fig.2, Table 4-6. 30 wt% MEA, 흡수탑+탈기탑+
린/리치 HX+펌프+쿨러 구성.

⚠️ 구현 상태 (2026-08-18 세션): 흐름도를 **구성하는 코드**까지 완성. 실제 Aspen
Plus를 라이브로 띄워 흡수탑/탈기탑(MEA-CO2 반응화학 포함)을 수렴시키는 튜닝은
이번 세션에서 하지 않았다 — `simulator_interface.py`가 참조하는 것과 동일한 이유로,
반응평형/반응속도론이 걸린 RadFrac 컬럼은 원래 여러 차례 시행착오가 필요한 영역
(과거 DWSIM 시도에서도 같은 지점에서 막혔던 기록이 `CTEA_Paper_Module_Index.md`
§3에 남아 있음). 이 파일의 `_NODE` 경로 상수와 블록 스펙 딕셔너리는 다음 라이브
세션에서 실제 Aspen Plus GUI로 흐름도를 한 번 손으로 그려보면서 정확한 노드 경로로
교정하는 것을 전제로 작성됐다.

공개 API (다른 모듈 — 특히 `bayesian_optimizer.py` — 가 쓰는 진입점):
    - `evaluate_design(design_vars) -> (kpis: dict, feasible: bool)`
"""
from __future__ import annotations

import logging
from dataclasses import asdict, dataclass

import config
import simulator_interface as sim_iface

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# 자유변수 (베이지안 최적화 대상, Sec 4.2) — config.OPT_VARIABLE_NAMES 순서와 일치
# ---------------------------------------------------------------------------

@dataclass
class PCCDesignVariables:
    lean_flow_kgs: float = 1500.0
    stripper_inlet_t_c: float = 105.0
    distillate_rate_kgs: float = 15.0
    stripper_p_bar: float = config.PCC.stripper_pressure_bar
    condenser_t_c: float = 40.0

    def as_array(self) -> list[float]:
        return [getattr(self, name) for name in config.OPT_VARIABLE_NAMES]

    @classmethod
    def from_array(cls, values) -> "PCCDesignVariables":
        return cls(**dict(zip(config.OPT_VARIABLE_NAMES, values)))


# ---------------------------------------------------------------------------
# Aspen Tree 노드 경로 (⚠️ 라이브 세션에서 재확인 필요 — 상단 docstring 참고)
# ---------------------------------------------------------------------------

_NODE = {
    "fluegas_massflow": r"\Data\Streams\FLUEGAS-IN\Input\TOTFLOW\MIXED",
    "fluegas_pressure": r"\Data\Streams\FLUEGAS-IN\Input\PRES\MIXED",
    "fluegas_temperature": r"\Data\Streams\FLUEGAS-IN\Input\TEMP\MIXED",
    "lean_amine_massflow": r"\Data\Streams\LEAN-COMBINED\Input\TOTFLOW\MIXED",
    "lean_amine_pressure": r"\Data\Streams\LEAN-COMBINED\Input\PRES\MIXED",
    "lean_amine_temperature": r"\Data\Streams\LEAN-COMBINED\Input\TEMP\MIXED",
    "absorber_pressure": r"\Data\Blocks\ABS-01\Input\PRES1\1",
    "absorber_stages": r"\Data\Blocks\ABS-01\Input\NSTAGE",
    "stripper_pressure": r"\Data\Blocks\STR-01\Input\PRES1\1",
    "stripper_stages": r"\Data\Blocks\STR-01\Input\NSTAGE",
    "stripper_feed_stage": r"\Data\Blocks\STR-01\Input\FEED_STAGE\LEAN-RICH-HOT",
    "stripper_distillate_rate": r"\Data\Blocks\STR-01\Input\D:F",
    "stripper_condenser_temp": r"\Data\Blocks\STR-01\Input\TEMP\1",
    "reboiler_duty_output": r"\Data\Blocks\STR-01\Output\REB_DUTY",
    "reboiler_temp_output": r"\Data\Blocks\STR-01\Output\BOTTOM_TEMP",
    "co2_captured_massflow": r"\Data\Streams\STR-OVERHEAD-VAPOR\Output\MASSFLOW\MIXED\CO2",
    "co2_product_purity": r"\Data\Streams\STR-OVERHEAD-VAPOR\Output\MASSFRAC\MIXED\CO2",
    "treated_gas_co2_massflow": r"\Data\Streams\ABS-TREATED-GAS\Output\MASSFLOW\MIXED\CO2",
}


# ---------------------------------------------------------------------------
# 흐름도 구성
# ---------------------------------------------------------------------------

def add_compounds_and_property_packages(interface: "sim_iface.AspenPlusInterface") -> None:
    """성분 등록 (config.COMPONENT_ID_MAP) + 물성 패키지(ENRTL-RK) 지정.

    MEA-CO2 반응화학(카바메이트 생성/가수분해 등)은 Aspen Plus의 Amines
    Rate-Based 템플릿이 제공하는 반응 세트를 그대로 불러오는 것이 정석 — 처음부터
    반응식을 손으로 입력하지 않는다 (그게 이전 DWSIM 시도가 막혔던 지점).
    """
    interface.set_value(r"\Data\Properties\Parameters\Global\PACKAGE1", config.PCC_PROPERTY_PACKAGE)
    for paper_name, aspen_id in config.COMPONENT_ID_MAP.items():
        if paper_name in ("CH4", "C2H6", "C3H8", "C4H10"):
            continue  # 연료 성분은 NGCC 모듈 담당, PCC 흐름도에는 불필요
        interface.set_value(rf"\Data\Components\Specifications\{aspen_id}", aspen_id)
    interface.set_value(r"\Data\Components\Specifications\MEA", "MEA")


def build_absorber(interface: "sim_iface.AspenPlusInterface", stages: int = 20) -> None:
    """흡수탑(ABS-01, RadFrac) 생성 — Table 6 사양."""
    interface.set_value(_NODE["absorber_stages"], stages)
    interface.set_value(_NODE["absorber_pressure"], config.PCC.absorber_pressure_bar)


def build_stripper(
    interface: "sim_iface.AspenPlusInterface",
    design: PCCDesignVariables,
    stages: int = 20,
) -> None:
    """탈기탑(STR-01, RadFrac) 생성 — 리보일러 T<=122C 제약이 걸린 자유변수 반영."""
    interface.set_value(_NODE["stripper_stages"], stages)
    interface.set_value(_NODE["stripper_pressure"], design.stripper_p_bar)
    interface.set_value(_NODE["stripper_distillate_rate"], design.distillate_rate_kgs)
    interface.set_value(_NODE["stripper_condenser_temp"], design.condenser_t_c)


def build_lean_rich_hx(interface: "sim_iface.AspenPlusInterface") -> None:
    """린/리치 열교환기 (HX-LR, HeatX) — ΔT_min >= 5°C 제약.

    ⚠️ 콜드/핫사이드 포트 배정(리치아민=콜드, 린아민=핫)은 미검증 — 실제 solve 후
    온도 프로파일이 반대로 나오면 포트를 뒤집어야 함 (참고문서 §9.4와 동일한 함정).
    """
    interface.set_value(
        r"\Data\Blocks\HX-LR\Input\DT_MIN", config.PCC.hx_min_approach_temp_c
    )


def build_pump(interface: "sim_iface.AspenPlusInterface", block_name: str, discharge_bar: float) -> None:
    interface.set_value(rf"\Data\Blocks\{block_name}\Input\PRES", discharge_bar)
    interface.set_value(rf"\Data\Blocks\{block_name}\Input\EFF", config.PCC.pump_efficiency)


def build_cooler(interface: "sim_iface.AspenPlusInterface", block_name: str, outlet_temp_c: float) -> None:
    interface.set_value(rf"\Data\Blocks\{block_name}\Input\TEMP", outlet_temp_c)


def build_recycle(interface: "sim_iface.AspenPlusInterface", block_name: str = "RCY-01") -> None:
    """린아민 복귀 재순환 블록 — wegstein 수렴법 지정."""
    interface.set_value(rf"\Data\Blocks\{block_name}\Input\METHOD", "WEGSTEIN")


def build_flowsheet(
    interface: "sim_iface.AspenPlusInterface",
    design: PCCDesignVariables,
) -> None:
    """전체 PCC 흐름도 조립: 배가스/린아민 유입 -> 흡수탑 -> 리치펌프 -> 린/리치
    HX -> 탈기탑 -> 린/리치 HX -> 린펌프 -> 린쿨러 -> 메이크업 합류 -> 흡수탑 복귀.
    """
    add_compounds_and_property_packages(interface)

    interface.set_value(_NODE["fluegas_massflow"], config.FLUE_GAS_FEED.mass_flow_kgs)
    interface.set_value(_NODE["fluegas_pressure"], config.FLUE_GAS_FEED.pressure_bar)
    interface.set_value(_NODE["fluegas_temperature"], config.FLUE_GAS_FEED.temperature_c)

    interface.set_value(_NODE["lean_amine_massflow"], design.lean_flow_kgs)
    interface.set_value(_NODE["lean_amine_pressure"], config.PCC.lean_amine_pressure_bar)
    interface.set_value(_NODE["lean_amine_temperature"], design.stripper_inlet_t_c)

    build_absorber(interface)
    build_stripper(interface, design)
    build_lean_rich_hx(interface)
    build_pump(interface, "PUMP-RICH", config.PCC.rich_lean_pump_discharge_bar)
    build_pump(interface, "PUMP-LEAN", config.PCC.rich_lean_pump_discharge_bar)
    build_cooler(interface, "COOLER-LEAN", design.stripper_inlet_t_c)
    build_recycle(interface)

    logger.info("PCC 흐름도 구성 완료 (자유변수=%s)", asdict(design))


# ---------------------------------------------------------------------------
# 실행 및 KPI 추출
# ---------------------------------------------------------------------------

def solve_and_get_kpis(interface: "sim_iface.AspenPlusInterface") -> dict:
    """흐름도를 실행하고 KPI 딕셔너리를 반환.

    Eq.1: SRD = Q_steam / m_CO2,captured  [GJ/tonne CO2]
    """
    interface.run(reinit=True)
    converged = interface.is_converged()

    q_reboiler_w = interface.get_value(_NODE["reboiler_duty_output"])
    reboiler_temp_c = interface.get_value(_NODE["reboiler_temp_output"])
    m_co2_captured_kgs = interface.get_value(_NODE["co2_captured_massflow"])
    co2_purity_wt = interface.get_value(_NODE["co2_product_purity"])
    m_co2_slip_kgs = interface.get_value(_NODE["treated_gas_co2_massflow"])

    m_co2_captured_th = config.kgs_to_tonneh(m_co2_captured_kgs)
    q_reboiler_gj_h = config.w_to_gj_per_h(q_reboiler_w)
    srd_gj_per_tonne_co2 = (
        q_reboiler_gj_h / m_co2_captured_th if m_co2_captured_th > 0 else float("inf")
    )

    m_co2_in_fluegas_kgs = (
        config.FLUE_GAS_FEED.mass_flow_kgs
        * config.FLUE_GAS_FEED.mole_fractions.get("CO2", 0.0)
        * 44.01
        / _flue_gas_avg_molar_mass()
    )
    capture_rate = (
        m_co2_captured_kgs / m_co2_in_fluegas_kgs if m_co2_in_fluegas_kgs > 0 else 0.0
    )

    return {
        "converged": converged,
        "q_reboiler_w": q_reboiler_w,
        "q_reboiler_gj_h": q_reboiler_gj_h,
        "reboiler_temp_c": reboiler_temp_c,
        "m_co2_captured_kgs": m_co2_captured_kgs,
        "m_co2_captured_th": m_co2_captured_th,
        "m_co2_slip_kgs": m_co2_slip_kgs,
        "co2_purity_wt": co2_purity_wt,
        "srd_gj_per_tonne_co2": srd_gj_per_tonne_co2,
        "capture_rate": capture_rate,
    }


def _flue_gas_avg_molar_mass() -> float:
    """배가스 평균 분자량 (kg/kmol) — 몰조성 기반 근사 (성분 근사 분자량 사용)."""
    molar_masses = {"N2": 28.01, "O2": 32.00, "H2O": 18.02, "CO2": 44.01, "Ar": 39.95}
    return sum(
        frac * molar_masses[comp]
        for comp, frac in config.FLUE_GAS_FEED.mole_fractions.items()
    )


def check_constraints(kpis: dict) -> bool:
    """공정 운전 제약 조건 검사 — 리보일러 T<=122C, CO2 순도>=98wt%."""
    if not kpis.get("converged", False):
        return False
    if kpis["reboiler_temp_c"] > config.PCC.reboiler_tmax_c:
        return False
    if kpis["co2_purity_wt"] < config.PCC.co2_product_purity_min_wt:
        return False
    return True


def evaluate_design(design_vars) -> tuple[dict, bool]:
    """`bayesian_optimizer.py`가 호출하는 단일 진입점.

    `design_vars`는 `PCCDesignVariables` 인스턴스 또는 `config.OPT_VARIABLE_NAMES`
    순서의 길이-5 시퀀스.

    Aspen이 사용 불가능한 환경에서는 명확한 `RuntimeError`로 실패한다 (조용히
    가짜 값을 반환하지 않음).
    """
    if not sim_iface.AVAILABLE:
        raise RuntimeError(
            "Aspen Plus COM 인터페이스를 사용할 수 없습니다 (pywin32 미설치 또는 "
            "Aspen Plus 미등록). ctea_cost_model.py의 논문 기본값 기반 평가나 "
            "bayesian_optimizer.py의 analytic mock objective를 대신 사용하세요."
        )

    if not isinstance(design_vars, PCCDesignVariables):
        design_vars = PCCDesignVariables.from_array(design_vars)

    with sim_iface.AspenPlusInterface(visible=False) as interface:
        interface.new()
        build_flowsheet(interface, design_vars)
        kpis = solve_and_get_kpis(interface)

    feasible = check_constraints(kpis)
    return kpis, feasible
