"""simulator_interface.py — Aspen Plus COM 자동화 추상화 인터페이스.

`process_pcc.py` / `process_compression.py`가 실제 공정 시뮬레이터(Aspen Plus)와
주고받는 모든 저수준 통신(COM 객체 생성, 노드 경로 기반 값 읽기/쓰기, 실행, 수렴
확인, 저장)을 이 파일 하나로 모은다 — 다른 모듈은 Aspen COM API를 직접 건드리지
않는다 (결합도 최소화).

⚠️ 구현 상태 메모 (2026-08-19 세션, headless 실측 검증 완료):
    이 클래스는 실제 `win32com.client` COM 객체를 다루는 진짜 구현이다 (더미가
    아님). 이번 세션에서 GUI 없이(visible=False) 실제로 Aspen Plus COM
    인스턴스를 띄워 AspenTech 공식 예제(`ENRTL-RK_Rate_Based_MEA_Model.bkp`,
    흡수탑+탈기탑+MEA 반응화학 rate-based 모델)를 열고, Reinit()+Run2()로
    재실행해서 전 블록(ABSORBER/STRIPPER 포함) `BLKSTAT=0`(정상)으로 수렴하는
    것과, `REB_DUTY`/`MASSFRAC`/`MASSFLOW` 등 결과 노드에서 실제 KPI 값을
    읽어오는 것까지 확인했다 (소요 시간 약 15~20초/회, 창 없이 완전 headless).
    이번 검증에서 발견/수정한 것:
      1. `Visible` 프로퍼티는 `InitFromTemplate2`/`InitFromArchive2` **이후에**
         세팅해야 한다 (이전 순서는 COM 예외 발생 — 아래 `new()`/`open()` 참고).
      2. `\\Data\\Results Summary\\Run-Status\\Output\\UOSSTAT2`(전역 상태)는
         실행 전/후 값이 그대로(`8`)라 신뢰 불가 — `is_converged()`는 이제
         블록별 `BLKSTAT` 기준으로 판단하도록 변경함.
    아직 확인 안 된 것: 이 프로젝트의 `process_pcc.py`/`process_compression.py`
    가 가정하는 블록/스트림 이름(`ABS-01`, `STR-01`, `HX-LR` 등)은 이 예제의
    실제 이름(`ABSORBER`, `STRIPPER`, `HX1~4` 등)과 다르다 — 이 예제를 베이스로
    쓰려면 `_NODE` 딕셔너리를 예제의 실제 이름에 맞게 고쳐야 한다.

Aspen Plus가 없는 환경(CI, 이 세션의 테스트 등)에서도 다른 모듈의 import/테스트가
깨지지 않도록, 모듈 로드 시 `pywin32`/Aspen 등록 여부를 확인해 `AVAILABLE`
플래그로 노출한다.
"""
from __future__ import annotations

import logging
from types import TracebackType
from typing import Any, Optional

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# 가용성 탐지: pywin32(win32com) import 가능 여부만 확인한다.
# Aspen Plus COM 서버(ProgID "Apwn.Document")가 실제로 등록돼 있는지는
# connect() 시점에 가서야 확실히 알 수 있으므로 (레지스트리 조회는 그 자체로
# 실패할 수 있어) 여기서는 보수적으로 "라이브러리 사용 가능 여부"만 판단한다.
# ---------------------------------------------------------------------------
try:
    import win32com.client  # type: ignore
    import pythoncom  # type: ignore

    AVAILABLE = True
    _IMPORT_ERROR: Optional[Exception] = None
except ImportError as exc:  # pragma: no cover - 환경에 따라 갈림
    win32com = None  # type: ignore
    pythoncom = None  # type: ignore
    AVAILABLE = False
    _IMPORT_ERROR = exc


ASPEN_PROGID = "Apwn.Document"


class SimulatorNotAvailableError(RuntimeError):
    """pywin32 미설치 또는 Aspen Plus COM 서버 미등록 시 발생."""


class ConvergenceError(RuntimeError):
    """`run()` 이후 시뮬레이션이 수렴하지 않았을 때 발생."""


class AspenPlusInterface:
    """Aspen Plus 문서(.bkp/.apw) 하나에 대한 COM 세션 래퍼.

    사용 예::

        with AspenPlusInterface(visible=False) as sim:
            sim.new()
            sim.set_value(r"\\Data\\Streams\\FLUEGAS-IN\\Input\\TOTFLOW\\MIXED", 725.0)
            sim.run()
            if sim.is_converged():
                co2_flow = sim.get_value(r"\\Data\\Streams\\...")
    """

    def __init__(self, visible: bool = False) -> None:
        if not AVAILABLE:
            raise SimulatorNotAvailableError(
                "pywin32(win32com)를 import할 수 없습니다. "
                f"원인: {_IMPORT_ERROR!r}. `pip install pywin32` 필요."
            )
        self._visible = visible
        self._app: Any = None
        self._com_initialized = False

    # -- 연결 수명주기 ------------------------------------------------------

    def connect(self) -> "AspenPlusInterface":
        """새 Aspen Plus COM 인스턴스를 기동한다."""
        pythoncom.CoInitialize()
        self._com_initialized = True
        try:
            self._app = win32com.client.Dispatch(ASPEN_PROGID)
        except Exception as exc:  # noqa: BLE001 - COM 예외를 통일된 타입으로 변환
            self._teardown_com()
            raise SimulatorNotAvailableError(
                f"Aspen Plus COM 서버({ASPEN_PROGID})에 연결할 수 없습니다: {exc}"
            ) from exc
        logger.info("Aspen Plus COM 세션 연결됨")
        return self

    def new(self, template: Optional[str] = None) -> None:
        """새 흐름도 문서를 생성한다. `template`은 .apt 템플릿 경로(선택).

        ⚠️ 2026-08-19 headless 검증 세션에서 확인: `Visible` 프로퍼티는
        `InitFromTemplate2`/`InitFromArchive2`로 문서를 초기화하기 **이전**에
        세팅하면 `Application has not been initialized...` COM 예외가 난다
        (`connect()`에서 곧바로 세팅하던 이전 코드가 이 순서 버그였음). 그래서
        문서 초기화 직후에 세팅하도록 여기로 옮김.
        """
        self._require_connected()
        if template:
            self._app.InitFromTemplate2(template)
        else:
            self._app.InitFromTemplate2("General")
        self._app.Visible = self._visible

    def open(self, bkp_path: str) -> None:
        """기존 .bkp/.apw/.apwz 파일을 연다 (`new()`와 동일한 순서 이유로 Visible을
        `InitFromArchive2` 이후에 세팅)."""
        self._require_connected()
        self._app.InitFromArchive2(bkp_path)
        self._app.Visible = self._visible

    def save(self, path: str) -> None:
        self._require_connected()
        self._app.SaveAs(path)
        logger.info("Aspen Plus 문서 저장: %s", path)

    def close(self) -> None:
        if self._app is not None:
            try:
                self._app.Close()
            except Exception:  # noqa: BLE001 - 종료 단계 예외는 로깅만
                logger.warning("Aspen Plus 문서 Close() 중 예외 발생", exc_info=True)
            try:
                self._app.Quit()
            except Exception:  # noqa: BLE001
                logger.warning("Aspen Plus Quit() 중 예외 발생", exc_info=True)
            self._app = None
        self._teardown_com()

    def _teardown_com(self) -> None:
        if self._com_initialized:
            pythoncom.CoUninitialize()
            self._com_initialized = False

    def __enter__(self) -> "AspenPlusInterface":
        return self.connect()

    def __exit__(
        self,
        exc_type: Optional[type[BaseException]],
        exc: Optional[BaseException],
        tb: Optional[TracebackType],
    ) -> None:
        self.close()

    # -- 노드 기반 값 읽기/쓰기 ----------------------------------------------

    def _require_connected(self) -> None:
        if self._app is None:
            raise RuntimeError("Aspen Plus에 연결되어 있지 않습니다 (connect() 먼저 호출).")

    def get_value(self, node_path: str) -> Any:
        """`Application.Tree.FindNode(node_path).Value`를 반환."""
        self._require_connected()
        node = self._app.Tree.FindNode(node_path)
        if node is None:
            raise KeyError(f"Aspen Tree 노드를 찾을 수 없음: {node_path!r}")
        return node.Value

    def set_value(self, node_path: str, value: Any) -> None:
        self._require_connected()
        node = self._app.Tree.FindNode(node_path)
        if node is None:
            raise KeyError(f"Aspen Tree 노드를 찾을 수 없음: {node_path!r}")
        node.Value = value

    # -- 실행/수렴 -----------------------------------------------------------

    def run(self, reinit: bool = True, wait: bool = True) -> None:
        """흐름도를 실행한다.

        `reinit=True`면 이전 실행 결과를 초기화하고 처음부터 재수렴 시도
        (`Engine.Reinit()`), 아니면 이전 수렴점에서 이어서(`Engine.Run2`) 실행.
        """
        self._require_connected()
        engine = self._app.Engine
        if reinit:
            engine.Reinit()
        engine.Run2()
        if wait:
            while self._app.Engine.IsRunning:
                pythoncom.PumpWaitingMessages()

    def is_converged(self, block_names: Optional[list[str]] = None) -> bool:
        """블록별 `BLKSTAT` 코드를 기준으로 수렴 여부를 확인한다.

        ⚠️ 2026-08-19 headless 검증 세션 결과: `\\Data\\Results Summary\\
        Run-Status\\Output\\UOSSTAT2`(전역 상태 코드)는 이 V14 설치본에서
        AspenTech 공식 예제(ENRTL-RK_Rate_Based_MEA_Model.bkp)를 열었을 때
        실행 전/후 모두 `8`로 **변화가 없어 신뢰할 수 없는 것으로 확인됨**
        (실행 전 값을 그대로 캐싱해 반환하는 것으로 보임). 반면 블록별
        `\\Data\\Blocks\\<name>\\Output\\BLKSTAT`는 실행 후 전 블록에서 `0`
        (정상)으로 정확히 갱신되는 것을 확인했다 — 그래서 이 메서드는 이제
        블록별 상태를 근거로 판단한다. `block_names`를 안 넘기면
        `\\Data\\Blocks`에 존재하는 전체 블록을 조회한다.
        """
        self._require_connected()
        if block_names is None:
            try:
                block_names = self.list_elements(r"\Data\Blocks")
            except KeyError:
                logger.warning("\\Data\\Blocks 노드를 찾지 못함 — 흐름도가 비어있거나 미실행")
                return False

        if not block_names:
            return False

        for name in block_names:
            try:
                status = int(self.block_status(name))
            except KeyError:
                logger.warning("블록 %r의 BLKSTAT 노드를 찾지 못함", name)
                return False
            if status != 0:
                logger.info("블록 %r 미수렴/경고 (BLKSTAT=%s)", name, status)
                return False
        return True

    def list_elements(self, node_path: str) -> list[str]:
        """주어진 Tree 노드의 자식 Elements 이름 목록을 반환한다.

        블록/스트림 전체 목록 조회(`\\Data\\Blocks`, `\\Data\\Streams`)나 임의
        서브트리 구조 탐색에 사용 — `aspen_flowsheet_inspect.py` 참고.
        """
        self._require_connected()
        node = self._app.Tree.FindNode(node_path)
        if node is None:
            raise KeyError(f"Aspen Tree 노드를 찾을 수 없음: {node_path!r}")
        return [el.Name for el in node.Elements]

    def block_status(self, block_name: str) -> Any:
        """개별 블록의 상태 코드를 조회 (0=정상, 그 외=경고/에러/미수렴 — 수렴 실패
        블록 진단용)."""
        return self.get_value(rf"\Data\Blocks\{block_name}\Output\BLKSTAT")
