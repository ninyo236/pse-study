"""ctea_cost_model.py — 시뮬레이터 독립적 결정론적 TEA/CTEA 비용 계산 엔진.

대상: Park et al. (2024) Sec 3.2 (Eq.2-26), Table 8. `process_pcc.py` /
`process_compression.py`의 KPI 출력(또는 이 파일의 엔지니어링 추정 기본값)을
입력으로 받아 CTC → CAC → CAO → CA_CO2 → ICOE(TEA/CTEA)를 계산한다.

**이 모듈은 Aspen Plus 없이 단독으로, 항상 결정론적으로 실행 가능하다** —
`AspenPlusInterface`나 `process_pcc`/`process_compression`을 import하지 않는다
(config.py에만 의존).

구매비 상관식(Eq.6-19)은 원 문헌(Seider et al. 2009; Couper et al. 2012; Park
et al. 2020)의 관행대로 US 관용단위(ft, inch, lb, gpm)를 입력으로 받는다 — 계수
자체가 그 단위계로 회귀(regression)된 상관식이라 SI로 임의 변환하면 안 맞는다.
`config.py`의 `meters_to_ft` 등 변환 헬퍼로 SI 입력을 해당 단위로 바꿔서 사용한다.

⚠️ `ProcessDesignSummary`의 기본값(펌프 유량/양정, HX 면적, 압축기 동력 등)은
Aspen 라이브 실행 결과가 아직 없는 상태의 **엔지니어링 추정치**다 (컬럼 크기·
배가스/린아민 유량 등 논문에 명시된 값은 정확, 나머지는 근사). `process_pcc.py`/
`process_compression.py`가 실제로 수렴하면 그 KPI로 교체할 것 — 각 필드
docstring에 출처(논문 명시 값 vs 추정치)를 표시했다.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

import config


# ---------------------------------------------------------------------------
# 1. 장비 사양 데이터클래스 (구매비 계산 입력)
# ---------------------------------------------------------------------------

@dataclass
class PumpSpec:
    name: str
    volumetric_flow_m3s: float
    head_m: float
    life_expectancy_years: float = config.PLANT_LIFETIME_YEARS


@dataclass
class CompressorSpec:
    name: str
    power_kw: float
    life_expectancy_years: float = (
        config.COMPRESSOR_LIFE_HOURS / config.ANNUAL_OPERATING_HOURS
    )


@dataclass
class HeatExchangerSpec:
    name: str
    area_m2: float
    is_reboiler: bool = False
    life_expectancy_years: float = config.PLANT_LIFETIME_YEARS


@dataclass
class ColumnSpec:
    name: str
    diameter_m: float
    height_m: float
    life_expectancy_years: float = config.PLANT_LIFETIME_YEARS
    shell_thickness_inch: float = 2.0  # 논문 고정 가정 (t_s)
    material_density_lb_in3: float = 0.289  # 논문 고정 가정 (SS316 근사)
    material_factor_fm: float = 2.1  # 논문 고정 가정 (SS316, Seider et al. 2009)


# ---------------------------------------------------------------------------
# 2. 개별 장비 구매비 상관식 (Eq.6-19)
# ---------------------------------------------------------------------------

def compressor_purchase_cost(power_kw: float) -> float:
    """Eq.6: C_Eq,Comp = 1000 x 7.90 x (1.3405 x E_Comp)^0.62  [$], E_Comp in kW."""
    return 1000.0 * 7.90 * (1.3405 * power_kw) ** 0.62


def pump_purchase_cost(volumetric_flow_m3s: float, head_m: float) -> float:
    """Eq.7-9: C_Eq,Pump = F_M * F_T * C_B,Pump  [$].

    Q(gpm)*sqrt(H(ft))가 상관식 입력. F_M(SS316 재질계수)은 BMF_Pump와 별개
    계수라 여기서 명시적으로 곱해준다 (참고문서 §9.3의 지적 반영 — F_M=1.0으로
    생략하던 과거 버그를 처음부터 바로잡음). 논문 본문에 F_M 수치가 명시돼 있지
    않아 컬럼과 동일한 SS316 재질계수(2.1, Seider et al. 2009)를 재사용한다.
    """
    q_gpm = config.m3s_to_gpm(volumetric_flow_m3s)
    h_ft = config.meters_to_ft(head_m)
    x = math.log(q_gpm * math.sqrt(h_ft))

    f_t = math.exp(2.0290 - 0.2371 * x + 0.0102 * x**2)
    c_b_pump = 3.0 * math.exp(8.833 - 0.6019 * x + 0.0519 * x**2)
    f_m = 2.1  # SS316 재질계수 (컬럼과 동일 가정, §9.3 참고)
    return f_m * f_t * c_b_pump


def heat_exchanger_purchase_cost(area_m2: float, is_reboiler: bool = False) -> float:
    """Eq.10-14: C_Eq,HX = 1.218 * F_DT * F_M * F_P * C_B,HX  [$].

    A는 ft^2. 리보일러는 F_DT=1.35 고정 (논문 본문 명시), 그 외는 Eq.11로 계산.
    """
    a_ft2 = _m2_to_ft2(area_m2)
    ln_a = math.log(a_ft2)

    f_dt = 1.35 if is_reboiler else math.exp(-1.1156 + 0.0906 * ln_a)
    f_p = 0.7771 + 0.04981 * ln_a
    f_m = 0.8603 + 0.23296 * ln_a
    c_b_hx = math.exp(8.821 - 0.30863 * ln_a + 0.0681 * ln_a**2)
    return 1.218 * f_dt * f_m * f_p * c_b_hx


def _m2_to_ft2(area_m2: float) -> float:
    return area_m2 / (0.3048**2)


def column_purchase_cost(spec: ColumnSpec) -> tuple[float, float]:
    """Eq.15-19: 컬럼(베셀+플랫폼/사다리+충전재+분배기) 구매비.

    반환값: `(vessel_side_cost, packing_cost)` — 베셀+PL+LR을 하나로,
    충전재를 별도로 반환한다. **두 값 모두 같은 컬럼의 CEq,Column 구성요소이므로
    호출부(`build_equipment_list`)에서 반드시 합산 후 CEPCI 보정 -> BMF_Column을
    한 번만 적용해야 한다** (참고문서 §9.2의 "충전재 BMF 누락" 버그를 애초에
    피하기 위한 구조).
    """
    din_ft = config.meters_to_ft(spec.diameter_m)
    l_ft = config.meters_to_ft(spec.height_m)
    din_in = config.meters_to_inches(spec.diameter_m)
    l_in = config.meters_to_inches(spec.height_m)
    ts_in = spec.shell_thickness_inch
    rho = spec.material_density_lb_in3

    # Eq.17: 베셀 중량 (전부 inch 단위 입력 -> lb)
    weight_lb = math.pi * (din_in + ts_in) * (l_in + 0.8 * din_in) * ts_in * rho

    # Eq.16: 베셀 구매비 (W in lb)
    ln_w = math.log(weight_lb)
    c_vessel = math.exp(7.2756 + 0.18255 * ln_w + 0.02297 * ln_w**2)

    # Eq.18: 플랫폼/사다리 (D, L in ft)
    c_pl = 300.9 * (din_ft**0.63316) * (l_ft**0.80161)

    # Eq.19: 액체 분배기/재분배기. 20 ft마다 1개, 컬럼 높이로 개수 결정.
    n_redistributors = max(1, math.ceil(l_ft / 20.0))
    cross_section_ft2 = math.pi * din_ft**2 / 4.0
    c_lr = n_redistributors * 125.0 * cross_section_ft2

    vessel_side_cost = spec.material_factor_fm * c_vessel + c_pl + c_lr

    # 충전재 구매비: V_PK(충전 부피, m^3) x C_PK($2,000/m^3, Table 8)
    packing_volume_m3 = math.pi * (spec.diameter_m**2) / 4.0 * spec.height_m
    packing_cost = packing_volume_m3 * config.PRICE_PACKING_PER_M3

    return vessel_side_cost, packing_cost


# ---------------------------------------------------------------------------
# 3. 총자본비용(CTC)/연간화 자본비용(CAC) — Eq.4-5
# ---------------------------------------------------------------------------

@dataclass
class EquipmentItem:
    name: str
    bare_module_factor: float
    purchase_cost_usd: float
    cepci_base_year_index: float
    life_expectancy_years: float


def num_purchases_over_plant_life(
    life_expectancy_years: float,
    plant_life_years: int = config.PLANT_LIFETIME_YEARS,
) -> int:
    """장비 수명이 플랜트 수명보다 짧으면 플랜트 수명 동안 몇 번 재구매해야
    하는지 계산 (Eq.5의 k 인덱스 범위)."""
    return max(1, math.ceil(plant_life_years / life_expectancy_years))


def equipment_discounted_cost(
    item: EquipmentItem,
    discount_rate: float = config.DISCOUNT_RATE,
    plant_life_years: int = config.PLANT_LIFETIME_YEARS,
    cepci_2021: float = config.CEPCI_2021_BASE,
) -> float:
    """Eq.5의 내부 항 (단일 장비, BMF·CEPCI 보정 포함, 재구매 전부 할인 합산)."""
    n_purchases = num_purchases_over_plant_life(item.life_expectancy_years, plant_life_years)
    cepci_ratio = cepci_2021 / item.cepci_base_year_index

    total = 0.0
    for k in range(1, n_purchases + 1):
        purchase_year = item.life_expectancy_years * (k - 1)
        discount_factor = 1.0 / (1.0 + discount_rate) ** purchase_year
        total += item.bare_module_factor * item.purchase_cost_usd * discount_factor * cepci_ratio
    return total


def total_capital_cost(equipment: list[EquipmentItem]) -> float:
    """Eq.5: CTC = 1.18 x sum_j sum_k [...]"""
    return 1.18 * sum(equipment_discounted_cost(item) for item in equipment)


def annualized_capital_cost(
    ctc_usd: float,
    discount_rate: float = config.DISCOUNT_RATE,
    plant_life_years: int = config.PLANT_LIFETIME_YEARS,
) -> float:
    """Eq.4: CAC = CTC / sum_{y=1}^{PL} 1/(1+r)^y"""
    annuity_factor = sum(1.0 / (1.0 + discount_rate) ** y for y in range(1, plant_life_years + 1))
    return ctc_usd / annuity_factor


# ---------------------------------------------------------------------------
# 4. 공정설계 요약 (KPI 입력 컨테이너)
# ---------------------------------------------------------------------------

@dataclass
class ProcessDesignSummary:
    """`process_pcc.py`/`process_compression.py`의 KPI 출력을 담는 컨테이너.

    Aspen 라이브 결과가 없는 상태에서도 비용모델을 단독 실행/테스트할 수 있도록
    기본값을 채워 두었다 — 값의 출처를 필드별로 표시:
      [논문 명시] Table 1-8에 실제로 적힌 값 (정확)
      [추정치]   아직 Aspen으로 검증되지 않은 엔지니어링 근사값 (자리표시자)
    """

    # --- 컬럼 (Table 6) [논문 명시] ---
    absorber_diameter_m: float = config.PCC.absorber_diameter_m
    absorber_height_m: float = config.PCC.absorber_packing_height_m
    stripper_diameter_m: float = config.PCC.stripper_diameter_m
    stripper_height_m: float = config.PCC.stripper_packing_height_m

    # --- 펌프 [추정치: 30wt% MEA 순환유량 1600 kg/s(밀도~1010 kg/m3), 토출-흡입
    #     압력차 기준 양정] ---
    rich_pump_flow_m3s: float = 1600.0 / 1010.0
    rich_pump_head_m: float = 18.0
    lean_pump_flow_m3s: float = 1600.0 / 1010.0
    lean_pump_head_m: float = 18.0

    # --- 압축기 6단 [추정치: 단별 압축비 감소에 따른 대략적 동력 배분,
    #     총 ~24 MW] ---
    compressor_stage_power_kw: tuple = (7200.0, 5400.0, 4300.0, 3300.0, 2200.0, 1600.0)

    # --- 열교환기 [추정치: 린/리치 HX가 가장 큼, 인터쿨러 6개 포함] ---
    lean_rich_hx_area_m2: float = 4500.0
    lean_cooler_area_m2: float = 800.0
    condenser_area_m2: float = 600.0
    reboiler_area_m2: float = 1800.0
    intercooler_area_m2: tuple = (250.0, 220.0, 190.0, 160.0, 140.0, 120.0)

    # --- 에너지/유틸리티 소비 ---
    reboiler_duty_gj_h: float = 3300.0  # [추정치] SRD~3.2 GJ/t x 포집량 근사
    m_co2_captured_th: float = 1030.0  # [추정치] 포집률 ~85% 근사
    m_co2_emission_th: float = 180.0  # [추정치] 미포집(slip) CO2
    cooling_water_massflow_th: float = 45000.0  # [추정치]
    steam_massflow_th: float = 1400.0  # [추정치] 리보일러 공급 스팀
    electricity_consumption_kw: float = 25000.0  # [추정치] 펌프+압축기 전력합
    mea_makeup_th: float = 0.5  # [추정치]
    water_makeup_th: float = 8.0  # [추정치]

    # --- NGCC 발전량 (Eq.2-3 분모) ---
    # [논문 명시, 참고자료 §8] CTEA @ $12.5/tonne 최적점의 순발전량 462.33 MW를
    # 검증용 기본값으로 사용 — 실제 Aspen 연동 전까지는 이 값이 "정답"에 가장
    # 가까운 근거 있는 추정치.
    net_power_generation_mw: float = 462.33

    def srd_gj_per_tonne_co2(self) -> float:
        """Eq.1: SRD = Q_steam / m_CO2,captured"""
        if self.m_co2_captured_th <= 0:
            return float("inf")
        return self.reboiler_duty_gj_h / self.m_co2_captured_th


# ---------------------------------------------------------------------------
# 5. 장비 리스트 조립 (컬럼 베셀+충전재 합산 -> BMF 1회 적용 구조)
# ---------------------------------------------------------------------------

def _column_combined_item(name: str, spec: ColumnSpec) -> EquipmentItem:
    """컬럼 1기의 베셀측 비용 + 충전재 비용을 CEPCI 보정 후 합산해 단일
    `EquipmentItem`으로 묶는다 (Eq.15의 전체 합에 BMF_Column을 한 번만 적용).
    """
    vessel_side_cost, packing_cost = column_purchase_cost(spec)
    # 베셀측(Eq.16-19)은 컬럼 CEPCI 기준(2006)이지만, 충전재 단가($2,000/m^3,
    # Table 8)는 이미 2021년 기준 단가로 명시돼 있다. CEPCI 보정 전에 각자의
    # 기준연도로 정규화한 뒤 더해야 하므로, 충전재 비용을 먼저 컬럼 기준연도
    # 물가로 역보정(scale-down)한 뒤 베셀측과 합산 -> 이후 한 번에 CEPCI 보정.
    packing_cost_in_column_base_year = packing_cost * (
        config.CEPCI_2006_COLUMN / config.CEPCI_2021_BASE
    )
    combined_purchase_cost = vessel_side_cost + packing_cost_in_column_base_year
    return EquipmentItem(
        name=name,
        bare_module_factor=config.BMF_COLUMN,
        purchase_cost_usd=combined_purchase_cost,
        cepci_base_year_index=config.CEPCI_2006_COLUMN,
        life_expectancy_years=spec.life_expectancy_years,
    )


def build_equipment_list(design: ProcessDesignSummary) -> list[EquipmentItem]:
    items: list[EquipmentItem] = []

    # 컬럼 (흡수탑/탈기탑)
    items.append(
        _column_combined_item(
            "Absorber (vessel+packing)",
            ColumnSpec("ABS-01", design.absorber_diameter_m, design.absorber_height_m),
        )
    )
    items.append(
        _column_combined_item(
            "Stripper (vessel+packing)",
            ColumnSpec("STR-01", design.stripper_diameter_m, design.stripper_height_m),
        )
    )

    # 펌프
    for name, flow, head in (
        ("Rich pump", design.rich_pump_flow_m3s, design.rich_pump_head_m),
        ("Lean pump", design.lean_pump_flow_m3s, design.lean_pump_head_m),
    ):
        items.append(
            EquipmentItem(
                name=name,
                bare_module_factor=config.BMF_PUMP,
                purchase_cost_usd=pump_purchase_cost(flow, head),
                cepci_base_year_index=config.CEPCI_2009_ROTATING_HX,
                life_expectancy_years=config.PLANT_LIFETIME_YEARS,
            )
        )

    # 압축기 (6단)
    compressor_life = config.COMPRESSOR_LIFE_HOURS / config.ANNUAL_OPERATING_HOURS
    for i, power_kw in enumerate(design.compressor_stage_power_kw, start=1):
        items.append(
            EquipmentItem(
                name=f"Compressor stage {i}",
                bare_module_factor=config.BMF_COMPRESSOR,
                purchase_cost_usd=compressor_purchase_cost(power_kw),
                cepci_base_year_index=config.CEPCI_2009_ROTATING_HX,
                life_expectancy_years=compressor_life,
            )
        )

    # 열교환기
    hx_specs = [
        ("Lean/Rich HX", design.lean_rich_hx_area_m2, False),
        ("Lean cooler", design.lean_cooler_area_m2, False),
        ("Stripper condenser", design.condenser_area_m2, False),
        ("Reboiler", design.reboiler_area_m2, True),
    ]
    for i, area in enumerate(design.intercooler_area_m2, start=1):
        hx_specs.append((f"Intercooler {i}", area, False))

    for name, area, is_reboiler in hx_specs:
        items.append(
            EquipmentItem(
                name=name,
                bare_module_factor=config.BMF_HX,
                purchase_cost_usd=heat_exchanger_purchase_cost(area, is_reboiler),
                cepci_base_year_index=config.CEPCI_2009_ROTATING_HX,
                life_expectancy_years=config.PLANT_LIFETIME_YEARS,
            )
        )

    return items


# ---------------------------------------------------------------------------
# 6. 연간 운전비용(CAO) 및 탄소세 비용 — Eq.20-26
# ---------------------------------------------------------------------------

@dataclass
class OperatingCostBreakdown:
    maintenance_usd: float
    cooling_water_usd: float
    steam_usd: float
    electricity_usd: float
    mea_makeup_usd: float
    water_makeup_usd: float

    @property
    def total_usd(self) -> float:
        return (
            self.maintenance_usd
            + self.cooling_water_usd
            + self.steam_usd
            + self.electricity_usd
            + self.mea_makeup_usd
            + self.water_makeup_usd
        )


def annual_operating_cost(design: ProcessDesignSummary, ctc_usd: float) -> OperatingCostBreakdown:
    oh = config.ANNUAL_OPERATING_HOURS
    return OperatingCostBreakdown(
        maintenance_usd=config.MAINTENANCE_FRACTION_OF_TCC * ctc_usd,  # Eq.20
        cooling_water_usd=config.PRICE_CW_PER_TONNE * design.cooling_water_massflow_th * oh,  # Eq.21
        steam_usd=config.PRICE_STEAM_PER_TONNE * design.steam_massflow_th * oh,  # Eq.22
        electricity_usd=config.PRICE_ELEC_PER_KWH * design.electricity_consumption_kw * oh,  # Eq.23
        mea_makeup_usd=config.PRICE_MEA_PER_TONNE * design.mea_makeup_th * oh,  # Eq.24
        water_makeup_usd=config.PRICE_WATER_MAKEUP_PER_TONNE * design.water_makeup_th * oh,  # Eq.25
    )


def annual_carbon_emission_cost(
    design: ProcessDesignSummary, carbon_tax_usd_per_tonne: float
) -> float:
    """Eq.26: CA_CO2 = Price_CO2 x m_CO2,emission x OH"""
    return carbon_tax_usd_per_tonne * design.m_co2_emission_th * config.ANNUAL_OPERATING_HOURS


# ---------------------------------------------------------------------------
# 7. ICOE (목적함수) — Eq.2-3 / Eq.29-30
# ---------------------------------------------------------------------------

@dataclass
class CTEAResult:
    carbon_tax_usd_per_tonne: float
    ctc_usd: float
    cac_usd: float
    cao_usd: float
    ca_co2_usd: float
    icoe_excl_carbon_usd_per_mwh: float
    icoe_incl_carbon_usd_per_mwh: float
    annual_revenue_usd: float
    annual_expense_usd: float
    annual_profit_usd: float


def evaluate_ctea(
    design: ProcessDesignSummary, carbon_tax_usd_per_tonne: float
) -> CTEAResult:
    equipment = build_equipment_list(design)
    ctc = total_capital_cost(equipment)
    cac = annualized_capital_cost(ctc)
    cao = annual_operating_cost(design, ctc)
    ca_co2 = annual_carbon_emission_cost(design, carbon_tax_usd_per_tonne)

    annual_net_power_mwh = design.net_power_generation_mw * config.ANNUAL_OPERATING_HOURS

    icoe_excl = (cac + cao.total_usd) / annual_net_power_mwh  # Eq.2 / Eq.29
    icoe_incl = (cac + cao.total_usd + ca_co2) / annual_net_power_mwh  # Eq.3 / Eq.30

    revenue = config.ELECTRICITY_SALE_PRICE_PER_MWH * annual_net_power_mwh
    expense = icoe_incl * annual_net_power_mwh
    profit = revenue - expense

    return CTEAResult(
        carbon_tax_usd_per_tonne=carbon_tax_usd_per_tonne,
        ctc_usd=ctc,
        cac_usd=cac,
        cao_usd=cao.total_usd,
        ca_co2_usd=ca_co2,
        icoe_excl_carbon_usd_per_mwh=icoe_excl,
        icoe_incl_carbon_usd_per_mwh=icoe_incl,
        annual_revenue_usd=revenue,
        annual_expense_usd=expense,
        annual_profit_usd=profit,
    )


def run_carbon_tax_sweep(
    design: ProcessDesignSummary,
    tax_list: tuple = config.DEFAULT_CARBON_TAX_SWEEP_USD_PER_TONNE,
) -> list[CTEAResult]:
    return [evaluate_ctea(design, tax) for tax in tax_list]


# ---------------------------------------------------------------------------
# CLI 진입점 (단독 실행 시 §8 검증표 형태로 출력)
# ---------------------------------------------------------------------------

def _print_sweep_table(results: list[CTEAResult]) -> None:
    header = f"{'Tax $/t':>8} {'ICOE excl':>11} {'ICOE incl':>11} {'Revenue M$':>11} {'Expense M$':>11} {'Profit M$':>10}"
    print(header)
    for r in results:
        print(
            f"{r.carbon_tax_usd_per_tonne:8.1f} "
            f"{r.icoe_excl_carbon_usd_per_mwh:11.2f} "
            f"{r.icoe_incl_carbon_usd_per_mwh:11.2f} "
            f"{r.annual_revenue_usd / 1e6:11.2f} "
            f"{r.annual_expense_usd / 1e6:11.2f} "
            f"{r.annual_profit_usd / 1e6:10.2f}"
        )
    if len(results) >= 2:
        p0, p1 = results[0].annual_profit_usd, results[-1].annual_profit_usd
        change_pct = (p1 - p0) / p0 * 100.0
        print(
            f"\nProfit change from ${results[0].carbon_tax_usd_per_tonne}/t to "
            f"${results[-1].carbon_tax_usd_per_tonne}/t: {change_pct:.2f}%"
        )


if __name__ == "__main__":
    design = ProcessDesignSummary()
    results = run_carbon_tax_sweep(design)
    _print_sweep_table(results)
