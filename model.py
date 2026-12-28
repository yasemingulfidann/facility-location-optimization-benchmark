"""The data and the optimization model (PuLP), in a weak and a strong formulation.

    minimise    sum_i f_i y_i + sum_i sum_j c_ij x_ij

    subject to  sum_i x_ij = 1                    for every customer j       (demand)
                sum_j d_j x_ij <= Q_i y_i         for every facility i      (capacity)
                x_ij <= y_i                       for every pair i, j        (link, strong only)
                y_i in {0, 1},  x_ij >= 0

y_i says whether facility i opens, x_ij is the share of customer j's demand served from i.
"""

import math
from dataclasses import dataclass
from pathlib import Path

import pulp

# ------------------------------------------------------------------------- data


@dataclass
class Instance:
    """i = facility, j = customer.

    Q[i]     capacity of facility i
    f[i]     fixed cost of opening facility i
    d[j]     demand of customer j
    c[i][j]  cost of serving ALL of customer j's demand from facility i
    """

    Q: list
    f: list
    d: list
    c: list

    @property
    def facilities(self):
        return range(len(self.f))

    @property
    def customers(self):
        return range(len(self.d))


def read_orlib(path, capacity=8000, customers=None):
    """Read capa.txt and keep the first `customers` customers (all if None).

    The file holds the word "capacity" instead of a number, so the capacity is an argument.
    When customers are dropped, capacities and fixed costs shrink with total demand. That
    keeps the balance between fixed and transport costs similar to the full instance.
    """
    tokens = Path(path).read_text().split()
    m, n = int(tokens[0]), int(tokens[1])
    pos = 2
    f = []
    for _ in range(m):  # one facility: the word "capacity", then the fixed cost
        f.append(float(tokens[pos + 1]))
        pos += 2
    d, c = [], [[] for _ in range(m)]
    for _ in range(n):  # one customer: the demand, then m allocation costs
        d.append(float(tokens[pos]))
        for i in range(m):
            c[i].append(float(tokens[pos + 1 + i]))
        pos += 1 + m
    Q = [float(capacity)] * m

    if customers is not None and customers < n:
        share = sum(d[:customers]) / sum(d)
        d = d[:customers]
        c = [row[:customers] for row in c]
        f = [round(value * share) for value in f]
        Q = [float(math.ceil(value * share)) for value in Q]
    return Instance(Q, f, d, c)


# ------------------------------------------------------------------------ model


def build_model(inst, strong=False, bounds=None):
    """Return (model, x, y).

    strong  adds the link constraints. They remove no integer solution, so both formulations
            have the same optimum. They do cut off fractional solutions, which gives the
            solver a much better lower bound to start from, at the price of one extra row
            for every facility-customer pair.
    bounds  (y_low, y_up, x_up) from preprocessing. Adds no constraint, only tighter bounds.
    """
    I, J = inst.facilities, inst.customers
    model = pulp.LpProblem("facility_location", pulp.LpMinimize)
    y = pulp.LpVariable.dicts("y", I, cat=pulp.LpBinary)
    x = pulp.LpVariable.dicts("x", (I, J), lowBound=0)

    # Objective: opening cost + transport cost
    model += (pulp.lpSum(inst.f[i] * y[i] for i in I)
              + pulp.lpSum(inst.c[i][j] * x[i][j] for i in I for j in J))

    # Demand: every customer is served in full, possibly by several facilities
    for j in J:
        model += pulp.lpSum(x[i][j] for i in I) == 1, f"demand_{j}"

    # Capacity: a closed facility ships nothing, an open one at most its capacity
    for i in I:
        model += (pulp.lpSum(inst.d[j] * x[i][j] for j in J) <= inst.Q[i] * y[i],
                  f"capacity_{i}")

    # Link: the ONLY difference of the strong formulation
    if strong:
        for i in I:
            for j in J:
                model += x[i][j] <= y[i], f"link_{i}_{j}"

    if bounds is not None:
        y_low, y_up, x_up = bounds
        for i in I:
            y[i].lowBound, y[i].upBound = int(y_low[i]), int(y_up[i])
            for j in J:
                x[i][j].upBound = float(x_up[i, j])
    return model, x, y


def check_solution(inst, x, y, tol=1e-4):
    """Recompute the cost from the data. Returns None if any constraint is violated, so no
    solver's own report has to be taken on trust."""
    I, J = inst.facilities, inst.customers
    is_open = [round(y[i].varValue) for i in I]
    share = [[x[i][j].varValue for j in J] for i in I]
    feasible = (
        all(abs(y[i].varValue - is_open[i]) <= tol for i in I)
        and all(share[i][j] >= -tol for i in I for j in J)
        and all(abs(sum(share[i][j] for i in I) - 1) <= tol for j in J)
        and all(sum(inst.d[j] * share[i][j] for j in J) <= inst.Q[i] * (is_open[i] + tol)
                for i in I)
    )
    if not feasible:
        return None
    return (sum(inst.f[i] * is_open[i] for i in I)
            + sum(inst.c[i][j] * share[i][j] for i in I for j in J))
