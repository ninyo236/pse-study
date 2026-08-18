"""bayesian_optimizer.py — 5변수 베이지안 최적화 루프 (Sec 4, Fig.4, Eq.27-30).

알고리즘 (논문 Fig.4 그대로):
    1. LHS(Latin Hypercube Sampling)로 초기 샘플 500개 생성
    2. 각 샘플 목적함수 평가 -> 오름차순 정렬 -> 상위 50개(10%) 선택
    3. 그 50개로 초기 surrogate(Gaussian Process, Matern 5/2 커널) 구축
    4. Expected Improvement(EI) 획득함수로 다음 샘플 추천 -> 평가 -> surrogate
       갱신을 반복
    5. 제약조건(리보일러 T<=122C, CO2 순도>=98wt%) 만족 + 수렴 시 종료

이 모듈은 **시뮬레이터에 의존하지 않는 형태**로 설계했다: 최적화 메커니즘
자체(`optimize()`)는 `evaluate_fn: Callable[[np.ndarray], tuple[dict, bool]]`
만 받으므로, Aspen 없이도 analytic mock objective(`sphere_objective` 등)로
LHS->top-k->GP->EI 루프가 실제로 최적점에 수렴하는지 테스트할 수 있다
(`test_validation.py` 참고). 실제 PCC 최적화에는 `default_pcc_objective()`가
만드는 wrapper(`process_pcc.evaluate_design` + `ctea_cost_model.evaluate_ctea`
결합)를 사용한다.

라이브러리: `scikit-optimize`(skopt) 미사용 — 이미 설치된 `scikit-learn`
(GaussianProcessRegressor + Matern) + `scipy.stats.qmc`(LHS)만으로 직접 구현.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Callable, Optional

import numpy as np
from scipy.stats import norm, qmc
from sklearn.gaussian_process import GaussianProcessRegressor
from sklearn.gaussian_process.kernels import ConstantKernel, Matern

import config

logger = logging.getLogger(__name__)

Bounds = list[tuple[float, float]]
EvaluateFn = Callable[[np.ndarray], tuple[dict, bool]]


def default_bounds() -> Bounds:
    """`config.OPT_BOUNDS`를 `config.OPT_VARIABLE_NAMES` 순서의 리스트로 변환."""
    return [getattr(config.OPT_BOUNDS, name) for name in config.OPT_VARIABLE_NAMES]


# ---------------------------------------------------------------------------
# 1. LHS 초기 샘플링
# ---------------------------------------------------------------------------

def latin_hypercube_initial_samples(
    bounds: Bounds, n_samples: int = 500, seed: Optional[int] = None
) -> np.ndarray:
    """[0,1]^d LHS 샘플을 생성하고 각 변수 범위로 스케일링한다."""
    dim = len(bounds)
    sampler = qmc.LatinHypercube(d=dim, seed=seed)
    unit_samples = sampler.random(n=n_samples)
    lower = np.array([b[0] for b in bounds])
    upper = np.array([b[1] for b in bounds])
    return qmc.scale(unit_samples, lower, upper)


def select_top_k(x: np.ndarray, y: np.ndarray, k: int = 50) -> tuple[np.ndarray, np.ndarray]:
    """목적함수 값 오름차순(최소화 기준) 정렬 후 상위 k개(최솟값 k개)를 반환."""
    order = np.argsort(y)
    top_idx = order[:k]
    return x[top_idx], y[top_idx]


# ---------------------------------------------------------------------------
# 2. Surrogate 모델 (GP, Matern 5/2)
# ---------------------------------------------------------------------------

def build_gp(seed: Optional[int] = None) -> GaussianProcessRegressor:
    kernel = ConstantKernel(1.0, (1e-3, 1e3)) * Matern(
        length_scale=1.0, length_scale_bounds=(1e-3, 1e3), nu=2.5
    )
    return GaussianProcessRegressor(
        kernel=kernel,
        normalize_y=True,
        n_restarts_optimizer=5,
        random_state=seed,
    )


# ---------------------------------------------------------------------------
# 3. Expected Improvement 획득함수
# ---------------------------------------------------------------------------

def expected_improvement(
    x_candidates: np.ndarray,
    gp: GaussianProcessRegressor,
    y_best: float,
    xi: float = 0.01,
) -> np.ndarray:
    """최소화 문제 기준 EI. `x_candidates`: (n, d)."""
    mu, sigma = gp.predict(x_candidates, return_std=True)
    sigma = np.maximum(sigma, 1e-9)

    improvement = y_best - mu - xi
    z = improvement / sigma
    ei = improvement * norm.cdf(z) + sigma * norm.pdf(z)
    ei[sigma < 1e-9] = 0.0
    return ei


def propose_next_point(
    gp: GaussianProcessRegressor,
    y_best: float,
    bounds: Bounds,
    rng: np.random.Generator,
    n_candidates: int = 2000,
    xi: float = 0.01,
) -> np.ndarray:
    """무작위 후보 풀에서 EI를 최대화하는 점을 다음 샘플로 제안한다."""
    lower = np.array([b[0] for b in bounds])
    upper = np.array([b[1] for b in bounds])
    candidates = rng.uniform(lower, upper, size=(n_candidates, len(bounds)))

    ei = expected_improvement(candidates, gp, y_best, xi=xi)
    best_idx = int(np.argmax(ei))
    return candidates[best_idx]


# ---------------------------------------------------------------------------
# 4. 메인 최적화 루프
# ---------------------------------------------------------------------------

@dataclass
class OptimizationResult:
    best_x: np.ndarray
    best_design: dict
    best_objective: float
    history_x: np.ndarray
    history_y: np.ndarray
    n_evaluations: int
    converged: bool


def optimize(
    objective_fn: Callable[[np.ndarray], float],
    bounds: Optional[Bounds] = None,
    n_initial: int = 500,
    n_top: int = 50,
    n_iterations: int = 50,
    xi: float = 0.01,
    seed: Optional[int] = None,
    convergence_tol: float = 1e-4,
    patience: int = 10,
) -> OptimizationResult:
    """LHS(500) -> 상위 10%(50) -> GP(Matern 5/2) -> EI 반복 루프.

    `objective_fn(x) -> float`: 이미 제약조건 페널티까지 반영된 스칼라 목적함수
    (작을수록 좋음). `evaluate_fn`을 직접 감쌀 때는 `make_penalized_objective`를
    사용해 제약조건 위반을 페널티로 변환한다.
    """
    bounds = bounds or default_bounds()
    rng = np.random.default_rng(seed)

    x_init = latin_hypercube_initial_samples(bounds, n_samples=n_initial, seed=seed)
    y_init = np.array([objective_fn(x) for x in x_init])

    x_top, y_top = select_top_k(x_init, y_init, k=n_top)

    x_history = x_top.copy()
    y_history = y_top.copy()

    gp = build_gp(seed=seed)
    gp.fit(x_history, y_history)

    best_y = float(np.min(y_history))
    no_improve_count = 0
    converged = False

    for iteration in range(n_iterations):
        x_next = propose_next_point(gp, best_y, bounds, rng, xi=xi)
        y_next = objective_fn(x_next)

        x_history = np.vstack([x_history, x_next])
        y_history = np.append(y_history, y_next)

        improvement = best_y - y_next
        if y_next < best_y:
            best_y = y_next

        gp.fit(x_history, y_history)

        if improvement < convergence_tol:
            no_improve_count += 1
        else:
            no_improve_count = 0

        if no_improve_count >= patience:
            converged = True
            logger.info("BO 수렴: %d회 연속 개선폭 < %g (iteration=%d)", patience, convergence_tol, iteration)
            break

    best_idx = int(np.argmin(y_history))
    best_x = x_history[best_idx]
    best_design = dict(zip(config.OPT_VARIABLE_NAMES, best_x))

    return OptimizationResult(
        best_x=best_x,
        best_design=best_design,
        best_objective=float(y_history[best_idx]),
        history_x=x_history,
        history_y=y_history,
        n_evaluations=len(y_history),
        converged=converged,
    )


# ---------------------------------------------------------------------------
# 5. 제약조건 페널티 래퍼 + PCC 목적함수 (Eq.28-30)
# ---------------------------------------------------------------------------

def make_penalized_objective(
    evaluate_fn: EvaluateFn,
    extract_objective: Callable[[dict], float],
    penalty: float = 1.0e6,
) -> Callable[[np.ndarray], float]:
    """`evaluate_fn(x) -> (kpis, feasible)`를 스칼라 페널티 목적함수로 변환.

    실패/비수렴/제약조건 위반 시 큰 값을 반환해 BO가 해당 영역을 회피하도록 함.
    """

    def wrapped(x: np.ndarray) -> float:
        try:
            kpis, feasible = evaluate_fn(x)
        except Exception:  # noqa: BLE001 - 시뮬레이터 실패도 "탐색 회피 대상"으로 처리
            logger.warning("evaluate_fn 실행 실패 -> 페널티 부여", exc_info=True)
            return penalty
        value = extract_objective(kpis)
        if not feasible:
            return penalty + abs(value)
        return value

    return wrapped


# 스팀 인출에 따른 NGCC 발전량 감소분 근사 계수 (매우 단순화된 placeholder).
# ⚠️ 논문 Sec 3.2 본문: "스팀 사용에 따른 발전량 감소는 동일 스팀량으로 LP터빈
# 에서 낼 수 있었던 발전량 기준으로 계산" — 정확한 값은 NGCC 증기사이클(HRSG/LP
# 터빈) 모델이 완성돼야 산출 가능. 그 전까지 문헌에서 흔히 쓰이는 근사치
# (~0.10 MWh 발전 손실 / GJ 스팀)를 임시로 사용한다.
STEAM_POWER_LOSS_MW_PER_GJ_H: float = 0.10


def default_pcc_objective(
    target: str = "icoe_ctea",
    carbon_tax_usd_per_tonne: float = 12.5,
    ngcc_baseline_gross_mw: float = config.NGCC.target_net_power_mw,
) -> Callable[[np.ndarray], tuple[dict, bool]]:
    """`process_pcc.evaluate_design` + `ctea_cost_model.evaluate_ctea`를 엮은
    `evaluate_fn`. `optimize()`에 바로 넘기려면 `make_penalized_objective`로
    한 번 더 감싸야 한다.

    `target`: "srd"(Eq.28) | "icoe_tea"(Eq.29) | "icoe_ctea"(Eq.30)

    ⚠️ Aspen이 필요하므로 이 함수가 반환하는 wrapper는 라이브 세션에서만 실행
    가능 (`process_pcc.evaluate_design`이 `simulator_interface.AVAILABLE=False`
    면 `RuntimeError`). Aspen 없이 BO 메커니즘만 검증하려면 `sphere_objective`
    를 대신 사용할 것.
    """
    import ctea_cost_model
    import process_pcc

    def evaluate(x: np.ndarray) -> tuple[dict, bool]:
        pcc_kpis, feasible = process_pcc.evaluate_design(x)

        if target == "srd":
            kpis = dict(pcc_kpis)
            kpis["objective_value"] = pcc_kpis["srd_gj_per_tonne_co2"]
            return kpis, feasible

        design = ctea_cost_model.ProcessDesignSummary(
            reboiler_duty_gj_h=pcc_kpis["q_reboiler_gj_h"],
            m_co2_captured_th=pcc_kpis["m_co2_captured_th"],
            m_co2_emission_th=config.kgs_to_tonneh(pcc_kpis["m_co2_slip_kgs"]),
        )
        power_loss_mw = pcc_kpis["q_reboiler_gj_h"] * STEAM_POWER_LOSS_MW_PER_GJ_H
        design.net_power_generation_mw = max(0.0, ngcc_baseline_gross_mw - power_loss_mw)

        result = ctea_cost_model.evaluate_ctea(design, carbon_tax_usd_per_tonne)
        kpis = dict(pcc_kpis)
        kpis["ctea_result"] = result
        kpis["objective_value"] = (
            result.icoe_excl_carbon_usd_per_mwh
            if target == "icoe_tea"
            else result.icoe_incl_carbon_usd_per_mwh
        )
        return kpis, feasible

    return evaluate


def optimize_pcc(
    target: str = "icoe_ctea",
    carbon_tax_usd_per_tonne: float = 12.5,
    **optimize_kwargs,
) -> OptimizationResult:
    """`obj 1/2/3`(Eq.28-30) 중 하나를 선택해 5변수 PCC 설계 최적화를 실행."""
    evaluate_fn = default_pcc_objective(target=target, carbon_tax_usd_per_tonne=carbon_tax_usd_per_tonne)
    objective_fn = make_penalized_objective(
        evaluate_fn, extract_objective=lambda kpis: kpis["objective_value"]
    )
    return optimize(objective_fn, bounds=default_bounds(), **optimize_kwargs)


# ---------------------------------------------------------------------------
# 6. Analytic mock objective (Aspen 없이 BO 메커니즘 자체를 검증하기 위함)
# ---------------------------------------------------------------------------

def sphere_objective(bounds: Optional[Bounds] = None, seed: Optional[int] = None) -> Callable[[np.ndarray], float]:
    """탐색범위 내 임의의 최솟점을 갖는 5차원 quadratic bowl. Aspen 불필요 —
    `test_validation.py`가 LHS->top-k->GP->EI 루프의 수렴성을 검증하는 데 사용.
    """
    bounds = bounds or default_bounds()
    rng = np.random.default_rng(seed)
    lower = np.array([b[0] for b in bounds])
    upper = np.array([b[1] for b in bounds])
    x_opt = lower + rng.uniform(0.3, 0.7, size=len(bounds)) * (upper - lower)
    scale = (upper - lower)

    def f(x: np.ndarray) -> float:
        return float(np.sum(((np.asarray(x) - x_opt) / scale) ** 2))

    f.x_opt = x_opt  # type: ignore[attr-defined]
    return f
