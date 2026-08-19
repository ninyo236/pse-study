"""aspen_flowsheet_inspect.py — Aspen Plus 흐름도(.bkp) 구조를 headless로 점검하는 CLI 도구.

2026-08-19 세션에 AspenTech 공식 예제(ENRTL-RK_Rate_Based_MEA_Model.bkp)의 블록/
스트림 실명, 조성 입력 구조(BASIS/FLOW\\MIXED\\<comp>), 리보일러 출력 노드
(BOTTOM_TEMP/REB_DUTY/COND_DUTY) 등을 확인하는 데 실제로 사용한 스크립트를
재사용 가능한 형태로 정리한 것. 배경/발견 사항은
`SESSION_LOG_2026-08-19_aspen_headless.md` 참고.

사용법:
    python aspen_flowsheet_inspect.py                # 블록/스트림 목록만 출력
    python aspen_flowsheet_inspect.py --run           # 위에 더해 Reinit+Run 후 KPI까지 출력
    python aspen_flowsheet_inspect.py --dump "\\Data\\Streams\\FLUEGAS\\Input" --depth 2
    python aspen_flowsheet_inspect.py --bkp "다른 파일 경로.bkp"
"""
from __future__ import annotations

import argparse

import simulator_interface as sim_iface

DEFAULT_BKP = (
    r"C:\Program Files\AspenTech\Aspen Plus V14.0\GUI\Examples\Carbon Capture"
    r"\Amines ENRTL-RK\ENRTL-RK_Rate_Based_MEA_Model.bkp"
)

# 2026-08-19 세션에 실측 확인된 주요 KPI 노드 (process_pcc.py의 _NODE와 동일 출처)
KPI_NODES = {
    "리보일러 듀티": r"\Data\Blocks\STRIPPER\Output\REB_DUTY",
    "리보일러(바닥) 온도": r"\Data\Blocks\STRIPPER\Output\BOTTOM_TEMP",
    "응축기 듀티": r"\Data\Blocks\STRIPPER\Output\COND_DUTY",
    "CO2OUT 순도": r"\Data\Streams\CO2OUT\Output\MASSFRAC\MIXED\CO2",
}


def dump_subtree(interface: sim_iface.AspenPlusInterface, path: str, depth: int, max_depth: int) -> None:
    """`path` 이하 Tree 서브트리를 `max_depth`까지 재귀적으로 출력 (구조 탐색용)."""
    try:
        value = interface.get_value(path)
    except KeyError:
        print(f"{'  ' * depth}(노드 없음: {path})")
        return
    line = f"{'  ' * depth}{path}"
    if value not in (None, ""):
        line += f"  = {value!r}"
    print(line)
    if depth >= max_depth:
        return
    try:
        for name in interface.list_elements(path):
            dump_subtree(interface, f"{path}\\{name}", depth + 1, max_depth)
    except KeyError:
        pass


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--bkp", default=DEFAULT_BKP, help=".bkp/.apwz 파일 경로")
    parser.add_argument("--dump", default=None, help=r"구조를 덤프할 Tree 노드 경로 (예: \Data\Streams\FLUEGAS\Input)")
    parser.add_argument("--depth", type=int, default=2, help="--dump 사용 시 재귀 깊이")
    parser.add_argument("--run", action="store_true", help="열기만 하지 않고 Reinit+Run까지 실행 후 KPI 출력")
    args = parser.parse_args()

    if not sim_iface.AVAILABLE:
        raise SystemExit("pywin32(win32com)를 사용할 수 없습니다 — Aspen Plus/pywin32 설치 필요.")

    with sim_iface.AspenPlusInterface(visible=False) as interface:
        print(f"파일 여는 중: {args.bkp}")
        interface.open(args.bkp)

        if args.dump:
            print(f"\n=== 구조 덤프: {args.dump} (depth={args.depth}) ===")
            dump_subtree(interface, args.dump, 0, args.depth)
            return

        print("\n=== 블록 ===")
        for name in interface.list_elements(r"\Data\Blocks"):
            print(f"  - {name}")
        print("\n=== 스트림 ===")
        for name in interface.list_elements(r"\Data\Streams"):
            print(f"  - {name}")

        if args.run:
            print("\nReinit + Run 실행 중...")
            interface.run(reinit=True)
            print(f"수렴 여부(전 블록 BLKSTAT=0 기준): {interface.is_converged()}")
            print("\n=== 주요 KPI ===")
            for label, path in KPI_NODES.items():
                try:
                    print(f"  {label}: {interface.get_value(path)}")
                except KeyError:
                    print(f"  {label}: (노드 없음)")


if __name__ == "__main__":
    main()
