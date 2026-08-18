"""simulator_interface.py — Aspen Plus COM 자동화 추상화 인터페이스.

`process_pcc.py` / `process_compression.py`가 실제 공정 시뮬레이터(Aspen Plus)와
주고받는 모든 저수준 통신(COM 객체 생성, 노드 경로 기반 값 읽기/쓰기, 실행, 수렴
확인, 저장)을 이 파일 하나로 모은다 — 다른 모듈은 Aspen COM API를 직접 건드리지
않는다 (결합도 최소화).

⚠️ 구현 상태 메모 (2026-08-18 세션):
    이 클래스는 실제 `win32com.client` COM 객체를 다루는 진짜 구현이다 (더미가
    아님) — 이 머신에는 Aspen Plus V14.0이 설치돼 있고 `pywin32`도 사용 가능함을
    확인했다. 다만 이번 세션에서는 Aspen Plus를 라이브로 띄워 실제 흐름도를
    수렴시키는 검증까지는 하지 않았다. 아래 두 가지는 **다음 라이브 세션에서
    실제 Aspen Plus GUI/COM으로 재확인이 필요**하다:
      1. `get_value`/`set_value`에 넘기는 Tree 노드 경로 문자열
         (`\\Data\\Streams\\...`)이 실제 이 V14 설치본의 트리 구조와 정확히
         일치하는지 (블록/스트림 이름을 어떻게 짓느냐에 따라 경로가 달라짐).
      2. `is_converged()`가 참조하는 에러/경고 노드 경로.
    이 두 가지를 빼면 나머지(연결 수명주기, 컨텍스트 매니저, 예외 처리, Aspen
    미설치 환경에서의 안전한 폴백)는 이번 세션에서 완성된 부분이다.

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
        self._app.Visible = self._visible
        logger.info("Aspen Plus COM 세션 연결됨 (visible=%s)", self._visible)
        return self

    def new(self, template: Optional[str] = None) -> None:
        """새 흐름도 문서를 생성한다. `template`은 .apt 템플릿 경로(선택)."""
        self._require_connected()
        if template:
            self._app.InitFromTemplate2(template)
        else:
            self._app.InitFromTemplate2("General")

    def open(self, bkp_path: str) -> None:
        """기존 .bkp/.apw/.apwz 파일을 연다."""
        self._require_connected()
        self._app.InitFromArchive2(bkp_path)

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

    def is_converged(self) -> bool:
        """모든 블록의 수렴 상태를 확인한다.

        Aspen Plus는 시뮬레이션 상태를 `\\Data\\Results Summary\\Run-Status\\
        Output\\UOSSTAT2` (전역 상태 코드) 및 블록별
        `\\Data\\Blocks\\<name>\\Output\\BLKSTAT` 노드로 노출한다. 여기서는
        전역 상태 코드만 확인하는 보수적 구현 — 0이면 정상 수렴, 그 외(경고/
        에러)면 False.

        ⚠️ 실제 V14 설치본에서 이 경로가 정확한지는 라이브 세션에서 재확인 필요
        (docstring 상단 메모 참고).
        """
        self._require_connected()
        try:
            status = self.get_value(r"\Data\Results Summary\Run-Status\Output\UOSSTAT2")
        except KeyError:
            logger.warning("수렴 상태 노드를 찾지 못함 — 실행이 안 됐거나 경로가 다름")
            return False
        return int(status) == 0

    def block_status(self, block_name: str) -> Any:
        """개별 블록의 상태 코드를 조회 (수렴 실패 블록 진단용)."""
        return self.get_value(rf"\Data\Blocks\{block_name}\Output\BLKSTAT")
