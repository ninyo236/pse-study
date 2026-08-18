"""config.py — 물리 상수, 스트림/장비 사양, 경제성 상수, 단위 환산 계수.

대상 논문: Park, Mun, Park, Lee (2024), *J. Clean. Prod.* 434, 139887
(NGCC 연계 30 wt% MEA 습식 PCC + 6단 CO2 압축 + CTEA).

이 파일은 순수 데이터/상수 모듈이다 — 다른 어떤 모듈도 import하지 않는다
(의존성 그래프의 리프 노드). 모든 물리량은 SI 계열 단위를 기본으로 하되,
논문 표기를 그대로 추적할 수 있도록 원 단위(bar, °C, kg/s 등)를 우선 사용한다.

참고: `CTEA_Paper_Module_Index.md` (같은 폴더) — 이전 세션에서 DWSIM 기반으로
이 상수들을 검증한 기록. 특히 §9.2(컬럼 충전재 BMF 버그)는 `ctea_cost_model.py`
쪽 계산 로직에서 애초에 올바르게 구현한다 — 이 파일의 상수 자체는 그 버그와
무관하다.
"""
from __future__ import annotations

from dataclasses import dataclass, field


# ---------------------------------------------------------------------------
# 0. 단위 환산 헬퍼
# ---------------------------------------------------------------------------

def celsius_to_kelvin(t_c: float) -> float:
    return t_c + 273.15


def kelvin_to_celsius(t_k: float) -> float:
    return t_k - 273.15


def bar_to_pa(p_bar: float) -> float:
    return p_bar * 1.0e5


def pa_to_bar(p_pa: float) -> float:
    return p_pa / 1.0e5


def kgs_to_tonneh(mdot_kgs: float) -> float:
    return mdot_kgs * 3.6


def tonneh_to_kgs(mdot_th: float) -> float:
    return mdot_th / 3.6


def kw_to_mw(p_kw: float) -> float:
    return p_kw / 1000.0


def j_to_gj(e_j: float) -> float:
    return e_j / 1.0e9


def w_to_gj_per_h(power_w: float) -> float:
    """W(=J/s) 동력을 시간당 GJ/h로 환산 (리보일러 듀티 등에 사용)."""
    return power_w * 3600.0 / 1.0e9


# `ctea_cost_model.py`의 Eq.6-19 구매비 상관식은 Seider et al. (2009) / Couper
# et al. (2012) / Park et al. (2020) 원 문헌의 관행에 따라 US 관용단위(ft, inch,
# lb, gpm)를 입력으로 받는다 (논문 원식 자체가 그 단위계로 회귀된 상관식이므로
# SI로 임의 변환하면 계수가 안 맞음). 아래는 그 변환에 필요한 헬퍼.

def meters_to_ft(length_m: float) -> float:
    return length_m / 0.3048


def meters_to_inches(length_m: float) -> float:
    return length_m * 39.3700787


def m3_to_ft3(volume_m3: float) -> float:
    return volume_m3 / (0.3048 ** 3)


def kg_to_lb(mass_kg: float) -> float:
    return mass_kg / 0.45359237


def m3s_to_gpm(flow_m3s: float) -> float:
    """m^3/s -> US gallon/min (Seider 펌프 상관식 입력 단위)."""
    return flow_m3s * 15850.3231


def w_to_kw(power_w: float) -> float:
    return power_w / 1000.0


# ---------------------------------------------------------------------------
# 1. NGCC 발전 플랜트 (Sec 2.1, Table 1-3) — 497 MW 스케일다운 기준
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class StreamSpec:
    """공급 스트림 사양 (질량유량/압력/온도/몰조성)."""

    name: str
    mass_flow_kgs: float
    pressure_bar: float
    temperature_c: float
    mole_fractions: dict[str, float] = field(default_factory=dict)

    def __post_init__(self) -> None:
        total = sum(self.mole_fractions.values())
        if self.mole_fractions and abs(total - 1.0) > 1e-3:
            raise ValueError(
                f"{self.name}: 몰분율 합이 1.0이 아님 (합={total:.6f})"
            )


AIR_FEED = StreamSpec(
    name="AIR-IN",
    mass_flow_kgs=1063.16,
    pressure_bar=1.01,
    temperature_c=15.00,
    mole_fractions={
        "N2": 0.7732,
        "O2": 0.2074,
        "H2O": 0.0099,
        "Ar": 0.0092,
        "CO2": 0.0003,
    },
)

FUEL_FEED = StreamSpec(
    name="FUEL-IN",
    mass_flow_kgs=25.91,
    pressure_bar=29.65,
    temperature_c=26.67,
    mole_fractions={
        "CH4": 0.9310,
        "C2H6": 0.0320,
        "N2": 0.0160,
        "CO2": 0.0100,
        "C3H8": 0.0070,
        "C4H10": 0.0040,
    },
)


@dataclass(frozen=True)
class NGCCSpec:
    # 압축기 / 가스터빈
    compressor_pressure_ratio: float = 17.0
    compressor_isentropic_eff: float = 0.837
    combustor_pressure_drop_frac: float = 0.05
    combustor_outlet_temp_c: float = 1423.0
    gas_turbine_outlet_temp_c: float = 625.0
    gas_turbine_outlet_pressure_bar: float = 1.07
    gas_turbine_isentropic_eff: float = 0.914

    # 증기 사이클 (STEAMNBS)
    hp_steam_pressure_bar: float = 165.0
    ip_steam_pressure_bar: float = 35.1
    lp_steam_pressure_bar: float = 5.1
    hp_superheater_outlet_temp_c: float = 585.0
    ip_reheater_outlet_temp_c: float = 584.0
    hrsg_pinch_point_c: float = 10.0
    hp_turbine_eff: float = 0.880
    ip_turbine_eff: float = 0.924
    lp_turbine_eff: float = 0.937
    pump_eff: float = 0.75
    condenser_pressure_kpa: float = 6.8

    # Table 3 벤치마크 (740 MW 기준 시뮬레이션 결과, NETL 참조값)
    benchmark_gas_cycle_mw: float = 482.17
    benchmark_steam_cycle_mw: float = 264.19
    benchmark_gross_mw: float = 746.36
    reference_gas_cycle_mw: float = 477.00
    reference_steam_cycle_mw: float = 263.00
    reference_gross_mw: float = 740.00

    # 스케일다운 목표 (본 프로젝트 기준)
    target_net_power_mw: float = 497.0


NGCC = NGCCSpec()


# ---------------------------------------------------------------------------
# 2. PCC 공정 (Sec 2.2, Table 4-6) — 30 wt% MEA
# ---------------------------------------------------------------------------

FLUE_GAS_FEED = StreamSpec(
    name="FLUEGAS-IN",
    mass_flow_kgs=725.0,
    pressure_bar=1.2,
    temperature_c=40.0,
    mole_fractions={
        "N2": 0.7432,
        "O2": 0.1209,
        "H2O": 0.0867,
        "CO2": 0.0404,
        "Ar": 0.0089,
    },
)


@dataclass(frozen=True)
class PCCDesignSpec:
    # 공통 설계기준 (Table 4)
    equipment_pressure_drop_bar: float = 0.0
    cooling_water_inlet_temp_c: float = 30.0
    cooling_water_delta_t_c: float = 10.0
    hx_min_approach_temp_c: float = 5.0
    mea_wt_fraction: float = 0.30
    rich_lean_pump_discharge_bar: float = 3.0
    pump_efficiency: float = 0.75

    # 흡수탑 (Table 6)
    absorber_pressure_bar: float = 1.01
    absorber_diameter_m: float = 18.26
    absorber_packing_height_m: float = 19.99

    # 탈기탑 (Table 6)
    stripper_pressure_bar: float = 1.50
    stripper_diameter_m: float = 7.74
    stripper_packing_height_m: float = 28.15

    packing_type: str = "Mellapak 250Y"

    # 운전 제약
    reboiler_tmax_c: float = 122.0
    co2_product_purity_min_wt: float = 0.98

    # 린아민 스트림 (Table 5 — 자유변수 초기값)
    lean_amine_pressure_bar: float = 2.0
    lean_amine_temperature_c: float = 40.0


PCC = PCCDesignSpec()


@dataclass(frozen=True)
class OptimizationBounds:
    """베이지안 최적화 5개 자유변수의 탐색 범위 (Sec 4.2)."""

    lean_flow_kgs: tuple[float, float] = (300.0, 3000.0)
    stripper_inlet_t_c: tuple[float, float] = (90.0, 122.0)
    distillate_rate_kgs: tuple[float, float] = (5.0, 40.0)
    stripper_p_bar: tuple[float, float] = (1.2, 2.0)
    condenser_t_c: tuple[float, float] = (30.0, 60.0)


OPT_BOUNDS = OptimizationBounds()

# 최적화 변수 이름 (순서 고정 — bayesian_optimizer.py의 배열 인덱싱과 일치해야 함)
OPT_VARIABLE_NAMES: tuple[str, ...] = (
    "lean_flow_kgs",
    "stripper_inlet_t_c",
    "distillate_rate_kgs",
    "stripper_p_bar",
    "condenser_t_c",
)


# ---------------------------------------------------------------------------
# 3. 6단 CO2 압축 트레인 (Sec 2.3, Table 7) — Peng-Robinson EOS
# ---------------------------------------------------------------------------

COMPRESSION_STAGE_DISCHARGE_PRESSURES_BAR: tuple[float, ...] = (
    4.3, 9.6, 21.5, 44.9, 82.7, 152.7,
)
COMPRESSION_INTERCOOLER_TEMP_C: float = 40.0
COMPRESSION_MAX_STAGE_RATIO: float = 3.5


def compression_stage_ratios(
    suction_pressure_bar: float,
    discharge_pressures_bar: tuple[float, ...] = COMPRESSION_STAGE_DISCHARGE_PRESSURES_BAR,
) -> list[float]:
    """단별 압축비(직전 단 토출압 대비, 1단은 흡입압 대비) 리스트를 반환."""
    ratios = []
    prev = suction_pressure_bar
    for p_dis in discharge_pressures_bar:
        ratios.append(p_dis / prev)
        prev = p_dis
    return ratios


def _sanity_check_compression_ratios() -> None:
    """모듈 로드 시 자동 검증: 모든 단 압축비가 물리적 제약(<3.5)을 만족하는지.

    흡입압은 탈기탑 운전압(기본 1.5 bar)을 기준으로 한다 — 논문 Table 7의
    "1단 압축비 ~2.87"은 흡입압 1.5 bar 기준 수치이므로 그것과 일치시킨다.
    """
    ratios = compression_stage_ratios(PCC.stripper_pressure_bar)
    for i, r in enumerate(ratios, start=1):
        assert r < COMPRESSION_MAX_STAGE_RATIO, (
            f"압축 {i}단 압축비 {r:.3f}가 물리적 제약({COMPRESSION_MAX_STAGE_RATIO}) 초과"
        )


_sanity_check_compression_ratios()


# ---------------------------------------------------------------------------
# 4. CTEA 경제성 상수 (Sec 3.2, Table 8)
# ---------------------------------------------------------------------------

# Bare Module Factor (BMF)
BMF_PUMP: float = 3.3
BMF_COMPRESSOR: float = 2.15
BMF_HX: float = 3.17
BMF_COLUMN: float = 4.16

# 시간/할인율
DISCOUNT_RATE: float = 0.085
PLANT_LIFETIME_YEARS: int = 25
COMPRESSOR_LIFE_HOURS: float = 50_000.0
ANNUAL_OPERATING_HOURS: float = 7_500.0

# 유지보수
MAINTENANCE_FRACTION_OF_TCC: float = 0.04

# CEPCI (Chemical Engineering Plant Cost Index)
CEPCI_2006_COLUMN: float = 499.6
CEPCI_2009_ROTATING_HX: float = 521.9
CEPCI_2021_BASE: float = 708.0

# 유틸리티/원료 단가
PRICE_ELEC_PER_KWH: float = 0.127531
PRICE_STEAM_PER_TONNE: float = 0.00945
PRICE_CW_PER_TONNE: float = 0.0000157
PRICE_MEA_PER_TONNE: float = 2_200.0
PRICE_WATER_MAKEUP_PER_TONNE: float = 1.25
PRICE_PACKING_PER_M3: float = 2_000.0

# 판매/탄소세
ELECTRICITY_SALE_PRICE_PER_MWH: float = 127.53

DEFAULT_CARBON_TAX_SWEEP_USD_PER_TONNE: tuple[float, ...] = (
    12.5, 25.0, 50.0, 100.0, 150.0, 200.0, 250.0,
)


# ---------------------------------------------------------------------------
# 5. 컴포넌트/물성패키지 마스터 인덱스 (시뮬레이터별 이름 차이 흡수용)
# ---------------------------------------------------------------------------

# 논문 표기 -> Aspen Plus V14 COM/DB 상 표준 성분 ID.
# (DWSIM을 썼던 이전 세션의 `CTEA_Paper_Module_Index.md` §1 표는 DWSIM 전용 이름이라
#  여기서는 Aspen Plus 기준으로 새로 정리한다. Aspen Properties 데이터뱅크의
#  PURE component ID는 대개 논문 표기와 거의 동일하지만, 하이픈/철자 차이가 있는
#  항목만 명시적으로 매핑해 둔다. 실제 Aspen Plus 세션에서 `Components\Specifications`
#  탭으로 재확인 필요.)
COMPONENT_ID_MAP: dict[str, str] = {
    "CO2": "CO2",
    "MEA": "MEA",
    "N2": "N2",
    "O2": "O2",
    "Ar": "AR",
    "H2O": "H2O",
    "CH4": "CH4",
    "C2H6": "C2H6",
    "C3H8": "C3H8",
    "C4H10": "N-BUT-01",  # n-Butane 기본 ID (Aspen 데이터뱅크)
}

# PCC(흡수탑/탈기탑) 물성 패키지: 논문은 Electrolyte NRTL 또는 Kent-Eisenberg를 명시.
# Aspen Plus에는 아민-CO2 계용 내장 패키지 "ENRTL-RK"(Electrolyte NRTL + Redlich-Kwong)가
# 있고, MEA 반응화학 템플릿(Aspen Plus "Amines" package / APV14 Rate-Based Model Library)을
# 함께 로드하는 것이 표준 관행이다.
PCC_PROPERTY_PACKAGE: str = "ENRTL-RK"

# CO2 압축 트레인 물성 패키지 (Sec 2.3 명시)
COMPRESSION_PROPERTY_PACKAGE: str = "PENG-ROB"

# 증기 사이클 물성 패키지
STEAM_PROPERTY_PACKAGE: str = "STEAMNBS"
