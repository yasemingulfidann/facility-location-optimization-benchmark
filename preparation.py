"""Work done before the solver starts: a heuristic and a preprocessing step.

heuristic      finds a good solution in about a second, with no proof that it is optimal
preprocessing  uses the cost of that solution to rule out facilities and tighten bounds

Both start from a Lagrangian relaxation of the demand constraints: every customer j "pays"
price[j] for its demand, and each facility picks its own most profitable load without looking
at the others. For ANY prices this gives a lower bound on the total cost.

To try your own method, replace the body of `local_search` or `tighten_bounds`.
"""

import numpy as np
import pulp

# ------------------------------------------------------------ Lagrangian prices


def best_loads(Q, f, d, c, price):
    """Best load of each facility at the given prices, a fractional knapsack. Returns

    net[i]      cost of opening i minus the profit of its best load
    load[i, j]  that best load
    theta[i]    value of one more unit of capacity in i
    """
    m, n = c.shape
    row = np.arange(m)
    profit = price - c
    order = np.argsort(-profit / d, axis=1)  # most profitable per unit of demand first
    wanted = np.where(profit > 0, d, 0)[row[:, None], order]
    before = np.cumsum(wanted, axis=1) - wanted
    given = np.clip(Q[:, None] - before, 0, wanted)
    load = np.zeros((m, n))
    load[row[:, None], order] = given / d[order]
    net = f - (profit * load).sum(axis=1)
    cut = given < wanted
    first = cut.argmax(axis=1)  # first customer that no longer fits
    ratio = profit[row, order[row, first]] / d[order[row, first]]
    theta = np.where(cut.any(axis=1), ratio, 0.0)
    return net, load, theta


def find_prices(Q, f, d, c, iterations=600):
    """Subgradient search for good prices.

    Returns (price, usage). usage[i] says how often facility i was open in the last steps,
    which is a good hint of whether it belongs in the solution."""
    m, n = c.shape
    price = np.sort(c, axis=0)[min(3, m - 1)] + f.mean() / n
    best_bound, best_price, usage = -np.inf, price, np.zeros(m)
    scale, stalled = 1.0, 0
    for _ in range(iterations):
        net, load, _ = best_loads(Q, f, d, c, price)
        is_open = net < 0
        bound = price.sum() + net[is_open].sum()
        usage = 0.95 * usage + 0.05 * is_open
        if bound > best_bound:
            best_bound, best_price, stalled = bound, price, 0
        else:
            stalled += 1
            if stalled == 15:  # no progress: go back to the best prices, halve the step
                scale, stalled, price = scale / 2, 0, best_price
                net, load, _ = best_loads(Q, f, d, c, price)
                is_open = net < 0
                bound = best_bound
        missing = 1 - load[is_open].sum(axis=0)  # demand not served at these prices
        norm = (missing**2).sum()
        if norm < 1e-12:
            break
        step = scale * (1.03 * abs(best_bound) - bound + 0.02 * abs(best_bound)) / norm
        price = price + step * missing
    return best_price, usage


# -------------------------------------------------------------------- heuristic


def assign(Q, f, d, c, opened, lp_solver):
    """Cheapest way to serve all customers from a FIXED set of open facilities. With y fixed
    this is a small linear program. Returns (total cost, x)."""
    m, n = c.shape
    opened = sorted(opened)
    lp = pulp.LpProblem("assignment", pulp.LpMinimize)
    x = pulp.LpVariable.dicts("x", (opened, range(n)), lowBound=0)
    lp += pulp.lpSum(c[i, j] * x[i][j] for i in opened for j in range(n))
    for j in range(n):
        lp += pulp.lpSum(x[i][j] for i in opened) == 1
    for i in opened:
        lp += pulp.lpSum(d[j] * x[i][j] for j in range(n)) <= Q[i]
    lp.solve(lp_solver)
    if pulp.LpStatus[lp.status] != "Optimal":
        raise RuntimeError("the assignment LP of the heuristic was not solved")
    share = np.zeros((m, n))
    for i in opened:
        share[i] = [min(1.0, max(0.0, x[i][j].varValue)) for j in range(n)]
    return f[opened].sum() + (c * share).sum(), share


def local_search(Q, f, d, c, usage, lp_solver, max_lps=40):
    """Open the facilities that the Lagrangian relaxation uses most, then try to close, swap
    or open one facility at a time and keep every improvement.

    The number of LPs is limited instead of the time, so the result does not depend on the
    speed of the computer. Returns (set of open facilities, x, cost)."""

    def neighbours(opened):
        weakest = sorted(opened, key=lambda i: usage[i])[:5]
        candidates = [int(i) for i in np.argsort(-usage)
                      if i not in opened and usage[i] > 1e-3][:5]
        for i in weakest:
            yield opened - {i}
        for i in weakest:
            for k in candidates:
                yield opened - {i} | {k}
        for k in candidates:
            yield opened | {k}

    opened = set()
    for i in np.argsort(-usage, kind="stable"):
        if usage[i] < 0.5 and Q[list(opened)].sum() >= d.sum():
            break
        opened.add(int(i))
    cost, x = assign(Q, f, d, c, opened, lp_solver)
    lps, tried, improved = 1, {frozenset(opened)}, True
    while improved:
        improved = False
        for trial in neighbours(opened):
            if lps >= max_lps:
                break
            if frozenset(trial) in tried or Q[list(trial)].sum() < d.sum():
                continue
            tried.add(frozenset(trial))
            lps += 1
            new_cost, new_x = assign(Q, f, d, c, trial, lp_solver)
            if new_cost < cost - 1e-6:
                opened, cost, x, improved = trial, new_cost, new_x, True
                break
    return opened, x, cost


# ---------------------------------------------------------------- preprocessing


def tighten_bounds(Q, f, d, c, price, known_cost):
    """Tighten variable bounds with the cost of a known solution (here, the heuristic's).

    The prices give a lower bound on the total cost. A solution at least as good as the known
    one can exceed that bound by at most `slack`. So:

      * a facility whose opening alone costs more than the slack is closed for good,
      * a facility whose closing alone costs more than the slack is opened for good,
      * x_ij is continuous, so a high penalty cannot forbid the pair (i, j). It only limits
        the share: x_ij <= x_up[i, j].

    No solution at least as good as the known one is lost. Returns (y_low, y_up, x_up)."""
    net, _, theta = best_loads(Q, f, d, c, price)
    lower_bound = price.sum() + np.minimum(net, 0).sum()
    slack = known_cost - lower_bound + 1e-6 * abs(known_cost)

    y_up = np.where(net > slack, 0, 1)
    y_low = np.where(-net > slack, 1, 0)
    # what facility i loses, compared with its own best load, by serving all of customer j
    penalty = np.maximum(theta[:, None] * d + c - price, 0)
    # using x_ij also means opening i, so that part of the slack is already spent
    left = np.maximum(slack - np.maximum(net, 0), 0)[:, None]
    x_up = np.divide(left, penalty, out=np.ones(c.shape), where=penalty > 1e-9)
    x_up = np.minimum(1, x_up * (1 + 1e-6))
    x_up[y_up == 0] = 0
    return y_low, y_up, x_up


# --------------------------------------------------------------- used by run.py


def prepare(inst, model_name, lp_solver):
    """Work done before the solver starts. Returns (bounds, start, heuristic cost).

    Preprocessing needs the cost of a known solution, so the heuristic runs for both variants.
    With weak+preprocessing only its cost is used; the solver never sees the solution."""
    Q, f, d, c = (np.array(part, dtype=float) for part in (inst.Q, inst.f, inst.d, inst.c))
    price, usage = find_prices(Q, f, d, c)
    opened, x, cost = local_search(Q, f, d, c, usage, lp_solver)
    if model_name == "weak+preprocessing":
        return tighten_bounds(Q, f, d, c, price, cost), None, float(cost)
    return None, (opened, x), float(cost)
