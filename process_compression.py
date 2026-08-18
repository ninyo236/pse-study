"""process_compression.py — 6단 CO2 압축 트레인 구성 및 동력 계산.

대상: Park et al. (2024) Sec 2.3, Table 7. Peng-Robinson EOS, 단별 인터쿨링
(40°C) + Flash 드럼(응축수 분리) × 6단.

⚠️ 구현 상태 (2026-08-18 세션): `process_pcc.py`와 동일한 사유로 흐름도 구성
코드까지 완성, 라이브 Aspen 실행/수렴 검증은 다음 세션 과제. 다만 이 구간은
반응화학이 없는 순수 물성(Peng-Robinson) 문제라 `process_pcc.py`의 STR-01만큼
수렴이 까다롭지는 않을 것으로 예상됨 (`CTEA_Paper_Module_Index.md` §4 참고).
"""
from __future__ import annotations

import logging
from dataclasses import dataclass

import config
import simulator_interface as sim_iface

logger = logging.getLogger(__name__)

_NODE_TEMPLATE = {
    "compressor_discharge_pressure": r"\Data\Blocks\{block}\Input\PRES",
    "compressor_power_output": r"\Data\Blocks\{block}\Output\WNET",
    "cooler_outlet_temp": r"\Data\Blocks\{block}\Input\TEMP",
    "flash_liquid_massflow": r"\Data\Streams\{stream}\Output\MASSFLOW\MIXED",
}


@dataclass
class CompressionStageResult:
    stage: int
    discharge_pressure_bar: float
    power_w: float
    condensate_removed_kgs: float


def build_compression_train(
    interface: "sim_iface.AspenPlusInterface",
    feed_stream: str = "STR-OVERHEAD-VAPOR",
    n_stages: int = 6,
    discharge_pressures_bar: tuple[float, ...] = config.COMPRESSION_STAGE_DISCHARGE_PRESSURES_BAR,
) -> list[str]:
    """[압축기 -> 인터쿨러(40°C) -> Flash2 드럼] x 6단을 구성한다.

    반환값: 생성된 압축기 블록 이름 리스트 (`get_train_kpis`에서 재사용).
    """
    assert len(discharge_pressures_bar) == n_stages, (
        f"토출압 리스트 길이({len(discharge_pressures_bar)})가 단수({n_stages})와 불일치"
    )

    assign_property_packages(interface)

    compressor_names: list[str] = []
    upstream_stream = feed_stream
    for i, p_dis in enumerate(discharge_pressures_bar, start=1):
        comp_block = f"COMP-{i:02d}"
        cooler_block = f"IC-{i:02d}"
        flash_block = f"KO-{i:02d}"

        interface.set_value(
            _NODE_TEMPLATE["compressor_discharge_pressure"].format(block=comp_block),
            p_dis,
        )
        interface.set_value(
            _NODE_TEMPLATE["cooler_outlet_temp"].format(block=cooler_block),
            config.COMPRESSION_INTERCOOLER_TEMP_C,
        )
        compressor_names.append(comp_block)
        upstream_stream = f"CO2-S{i:02d}"

    logger.info("압축 트레인 구성 완료: %s", compressor_names)
    return compressor_names


def assign_property_packages(interface: "sim_iface.AspenPlusInterface") -> None:
    """압축 트레인 구간에 Peng-Robinson 물성 패키지 지정 (Sec 2.3 명시)."""
    interface.set_value(
        r"\Data\Properties\Parameters\Global\PACKAGE2", config.COMPRESSION_PROPERTY_PACKAGE
    )


def verify_stage_ratios(
    suction_pressure_bar: float,
    discharge_pressures_bar: tuple[float, ...] = config.COMPRESSION_STAGE_DISCHARGE_PRESSURES_BAR,
) -> list[float]:
    """물리적 제약(압축비 < 3.5)을 재확인하고 단별 압축비를 반환.

    `config._sanity_check_compression_ratios()`가 모듈 로드 시 기본 흡입압
    기준으로 이미 검증하지만, 여기서는 흐름도 실행 시점의 실제 흡입압(탈기탑
    운전압, 자유변수라 바뀔 수 있음)을 기준으로 재확인한다.
    """
    ratios = config.compression_stage_ratios(suction_pressure_bar, discharge_pressures_bar)
    for i, r in enumerate(ratios, start=1):
        if r >= config.COMPRESSION_MAX_STAGE_RATIO:
            raise ValueError(
                f"압축 {i}단 압축비 {r:.3f}가 제약({config.COMPRESSION_MAX_STAGE_RATIO}) 초과 "
                f"(흡입압={suction_pressure_bar} bar)"
            )
    return ratios


def get_train_kpis(
    interface: "sim_iface.AspenPlusInterface",
    compressor_names: list[str],
) -> dict:
    """단별 동력 합계, 응축수 제거량, 최종 CO2 순도/유량을 반환."""
    stage_results: list[CompressionStageResult] = []
    total_power_w = 0.0
    total_condensate_kgs = 0.0

    for i, comp_block in enumerate(compressor_names, start=1):
        power_w = interface.get_value(
            _NODE_TEMPLATE["compressor_power_output"].format(block=comp_block)
        )
        condensate_stream = f"KO-{i:02d}-LIQ"
        try:
            condensate_kgs = interface.get_value(
                _NODE_TEMPLATE["flash_liquid_massflow"].format(stream=condensate_stream)
            )
        except KeyError:
            condensate_kgs = 0.0

        stage_results.append(
            CompressionStageResult(
                stage=i,
                discharge_pressure_bar=config.COMPRESSION_STAGE_DISCHARGE_PRESSURES_BAR[i - 1],
                power_w=power_w,
                condensate_removed_kgs=condensate_kgs,
            )
        )
        total_power_w += power_w
        total_condensate_kgs += condensate_kgs

    final_co2_stream = f"CO2-S{len(compressor_names):02d}"
    try:
        final_co2_purity = interface.get_value(
            rf"\Data\Streams\{final_co2_stream}\Output\MASSFRAC\MIXED\CO2"
        )
        final_co2_massflow = interface.get_value(
            rf"\Data\Streams\{final_co2_stream}\Output\TOTFLOW\MIXED"
        )
    except KeyError:
        final_co2_purity = None
        final_co2_massflow = None

    return {
        "stages": stage_results,
        "total_compression_power_w": total_power_w,
        "total_compression_power_mw": config.kw_to_mw(total_power_w / 1000.0),
        "total_condensate_removed_kgs": total_condensate_kgs,
        "final_co2_purity_wt": final_co2_purity,
        "final_co2_massflow_kgs": final_co2_massflow,
    }
