from __future__ import annotations
from dataclasses import dataclass
from typing import List, Optional
import numpy as np
from core.models import Order

_KAPPA_ZERO_THRESHOLD = 1e-8  #


@dataclass
class AlmgrenChrissParams:

    sigma: float                          # volatility, price units per sqrt(second)
    eta: float                            # temporary impact coefficient ($ per share per (share/sec))
    gamma: float                          # permanent impact coefficient ($ per share^2)
    risk_aversion: Optional[float] = None  # lambda; falls back to order.risk_aversion if None

@dataclass
class AlmgrenChrissTrajectory:
    times: List[float]          # seconds from start, length N+1 (t_0 .. t_N)
    holdings: List[float]       # shares REMAINING to execute at each t_j; holdings[0]=X, holdings[-1]=0
    trade_sizes: List[float]    # shares executed in interval j (holdings[j-1] - holdings[j]); length N
    expected_cost: float        # total expected implementation cost, in price*shares ($) units
    kappa: float                # solved urgency parameter (1/seconds), for diagnostics

class AlmgrenChrissModel:
    def __init__(self, params: AlmgrenChrissParams):
        self.params = params

    def optimal_trajectory(self, order: Order, num_intervals: int) -> AlmgrenChrissTrajectory:
        if num_intervals < 1:
            raise ValueError(f"num_intervals must be >= 1, got {num_intervals}")

        X = order.quantity
        T = order.horizon_seconds
        lam = self.params.risk_aversion if self.params.risk_aversion is not None else order.risk_aversion
        if lam is None:
            raise ValueError(
                "risk_aversion is required -- set it on AlmgrenChrissParams or on the Order itself"
            )
        if lam < 0:
            raise ValueError(f"risk_aversion must be non-negative, got {lam}")

        sigma, eta, gamma = self.params.sigma, self.params.eta, self.params.gamma
        tau = T / num_intervals
        eta_tilde = eta - 0.5 * gamma * tau
        if eta_tilde <= 0:
            raise ValueError(
                f"eta_tilde = eta - 0.5*gamma*tau = {eta_tilde} is non-positive. "
                f"Reduce gamma, increase eta, or use more intervals (smaller tau)."
            )

        kappa = self._solve_kappa(lam, sigma, eta_tilde, tau)

        times = [j * tau for j in range(num_intervals + 1)]
        holdings = self._holdings_trajectory(X, T, kappa, times)
        trade_sizes = [holdings[j - 1] - holdings[j] for j in range(1, num_intervals + 1)]

        expected_cost = self._expected_cost(trade_sizes, holdings, eta_tilde, gamma, tau)

        return AlmgrenChrissTrajectory(
            times=times, holdings=holdings, trade_sizes=trade_sizes,
            expected_cost=expected_cost, kappa=kappa,
        )

    @staticmethod
    def _solve_kappa(lam: float, sigma: float, eta_tilde: float, tau: float) -> float:
        if lam == 0:
            return 0.0  # risk-neutral: degenerates to linear (TWAP-like) trajectory

        kappa_tilde_sq = (lam * sigma**2) / eta_tilde
        arg = 0.5 * kappa_tilde_sq * tau**2 + 1.0
        # arccosh requires arg >= 1; it always is here since kappa_tilde_sq >= 0
        kappa = np.arccosh(arg) / tau
        return float(kappa)

    @staticmethod
    def _holdings_trajectory(X: float, T: float, kappa: float, times: List[float]) -> List[float]:
        if kappa < _KAPPA_ZERO_THRESHOLD:
            return [X * (1.0 - t / T) for t in times]

        denom = np.sinh(kappa * T)
        return [float(X * np.sinh(kappa * (T - t)) / denom) for t in times]

    @staticmethod
    def _expected_cost(
        trade_sizes: List[float], holdings: List[float], eta_tilde: float, gamma: float, tau: float
    ) -> float:
        temporary_cost = sum((eta_tilde / tau) * n_j**2 for n_j in trade_sizes)
        permanent_cost = sum(
            0.5 * gamma * trade_sizes[j] * (holdings[j] + holdings[j + 1])
            for j in range(len(trade_sizes))
        )

        return float(temporary_cost + permanent_cost)