<p align="center">
  <img src="results/header.png" alt="Customers connected to the open facilities, with closed facilities left out">
</p>

<h1 align="center">Facility Location Optimization Benchmark</h1>

<p align="center">
  <a href="LICENSE"><img src="https://img.shields.io/badge/licence-MIT-2F5BEA" alt="Licence: MIT"></a>
  <img src="https://img.shields.io/badge/python-3.11%2B-111C40" alt="Python 3.11 or newer">
  <img src="https://img.shields.io/badge/modelling-PuLP%203.3.2-111C40" alt="Modelling: PuLP 3.3.2">
  <img src="https://img.shields.io/badge/solvers-HiGHS%20%7C%20SCIP%20%7C%20CBC-A51C30" alt="Solvers: HiGHS, SCIP, CBC">
</p>

A facility location problem was formulated in four ways and solved with three open source solvers: [HiGHS](https://highs.dev), [SCIP](https://www.scipopt.org) and [CBC](https://github.com/coin-or/Cbc). The aim was to see how the model and the work done before the solver starts affect the result.

This page is a short summary; the methods and results are explained in detail in the [report (PDF)](report/one-problem-four-models-three-solvers.pdf).

**Contents:** [Problem](#the-problem) · [Mathematical model](#the-mathematical-model) · [Four models](#the-four-models) · [Results](#results) · [How to run it](#how-to-run-it) · [Files](#what-is-in-the-folder) · [Limits](#limits) · [Data](#data) · [References](#references) · [Licence](#licence)

## The problem

There are 100 candidate facilities and a set of customers with known demand. Which facilities should open, and from where should each customer be served, so that the total of opening and transport costs is as low as possible? Every facility has a limited capacity.

This is known as the capacitated facility location problem. A customer may be served by more than one facility.

## The mathematical model

This is the baseline, the weak model.

| Symbol | Meaning |
|:---:|---|
| $I$, $J$ | facilities and customers |
| $Q_i$, $f_i$ | capacity and opening cost of facility $i$ |
| $d_j$ | demand of customer $j$ |
| $c_{ij}$ | cost of serving all demand of customer $j$ from facility $i$ |
| $y_i$ | 1 if facility $i$ opens, 0 if not |
| $x_{ij}$ | share of the demand of customer $j$ served from facility $i$ |

**Objective:** opening cost plus transport cost

```math
\min \; \sum_{i \in I} f_i \, y_i + \sum_{i \in I} \sum_{j \in J} c_{ij} \, x_{ij}
```

**Demand:** every customer is served in full

```math
\sum_{i \in I} x_{ij} = 1 \qquad \forall j \in J
```

**Capacity:** an open facility ships at most its capacity, a closed one ships nothing

```math
\sum_{j \in J} d_j \, x_{ij} \le Q_i \, y_i \qquad \forall i \in I
```

**Variables**

```math
y_i \in \{0, 1\}, \qquad x_{ij} \ge 0 \qquad \forall i \in I, \; j \in J
```

The strong model adds one more line, the link between every facility and customer pair:

```math
x_{ij} \le y_i \qquad \forall i \in I, \; j \in J
```

## The four models

| Model | What it does |
|---|---|
| **Weak** | Only the demand and capacity constraints. This is the baseline. |
| **Strong** | Adds the rule "a closed facility cannot serve any customer" separately for every facility and customer pair. |
| **Weak + heuristic** | Gives the solver a good solution to start from. |
| **Weak + preprocessing** | Rules out facilities that have no place in an optimal solution before the solver starts. |

## Results

**Small instance (200 customers).** Every run proved the optimum. The strong model cut the solve time by 29–66%, preprocessing by 43–57%. The heuristic did not help consistently.

![Solve time of every model and solver with 200 customers](results/solve_time_200_customers.png)

**Large instance (500 customers).** Within 5 minutes, the strong model and preprocessing left a smaller gap than the baseline in all three solvers. Only HiGHS with preprocessing proved the optimum. The other runs stopped at the limit. The labels show the gap that was left between the best solution found and the solver's lower bound.

![Solve time and remaining gap of every model and solver with 500 customers](results/solve_time_500_customers.png)

What helped most changed from solver to solver.

All 24 runs, with costs, bounds and node counts, are in [results/results.csv](results/results.csv). Conditions were the same for every run: one thread, a target gap of 0.01%, and a 5-minute limit that includes the preprocessing or heuristic time. The small linear programs inside that step are solved with HiGHS in every run. Versions: HiGHS 1.16.1, SCIP 10.1.1, CBC 2.10.3, PuLP 3.3.2, on Windows with an Intel Core i7-13700H.

## How to run it

You need Python 3.11 or newer. The three solvers are installed with the packages.

```bash
python -m venv .venv
.venv\Scripts\activate            # Windows
source .venv/bin/activate         # macOS and Linux
pip install -r requirements.txt
```

Choose a solver and a model:

```bash
python run.py --solver highs --model strong
```

Leave out an option to use its default:

| Option | Choices | Default |
|---|---|---|
| `--solver` | `highs` `scip` `cbc` | all |
| `--model` | `weak` `strong` `weak+preprocessing` `weak+heuristic` | all |
| `--customers` | 1 to 1000, uses the first N customers | 200 |
| `--time-limit` | seconds per run | 300 |

Your results and the solver logs go to a new `runs/` folder, so the published results stay as they are. For a quick check of the installation, run `python -m unittest discover tests`.

## What is in the folder

| File | Content |
|---|---|
| `model.py` | Reads the data and builds the weak and strong models in PuLP |
| `preparation.py` | Preprocessing and heuristic |
| `solvers.py` | Settings for the three solvers, and reading their reports |
| `run.py` | Runs the chosen models and solvers |
| `data/` | The dataset and its licence |
| `results/` | Results table, charts and the header image |
| [`report/`](report/one-problem-four-models-three-solvers.pdf) | The report: the maths, the methods and the results in detail (PDF) |

## Limits

This is one dataset and one run for each combination, so it is not a general ranking of the solvers.

## Data

The data is the `capa` instance of [OR-Library](https://people.brunel.ac.uk/~mastjjb/jeb/orlib/capinfo.html) by J. E. Beasley, with a facility capacity of 8,000. Smaller versions keep the first N customers and scale capacities and opening costs down with total demand.

## References

**Problem and methods**

- J. E. Beasley (1988). An algorithm for solving large capacitated warehouse location problems. *European Journal of Operational Research* 33, 314–325.
- J. E. Beasley (1993). Lagrangean heuristics for location problems. *European Journal of Operational Research* 65, 383–399.
- M. Held, P. Wolfe, H. P. Crowder (1974). Validation of subgradient optimization. *Mathematical Programming* 6, 62–88.
- A. A. Kuehn, M. J. Hamburger (1963). A heuristic program for locating warehouses. *Management Science* 9(4), 643–666.
- J. P. Pedroso, A. Rais, M. Kubo, M. Muramatsu. *Mathematical Optimization: Solving Problems using SCIP and Python*, [facility location chapter](https://scipbook.readthedocs.io/en/latest/flp.html). Covers the weak and strong formulations.

**Data**

- J. E. Beasley (1990). OR-Library: distributing test problems by electronic mail. *Journal of the Operational Research Society* 41(11), 1069–1072.

**Software**

- HiGHS: Q. Huangfu, J. A. J. Hall (2018). Parallelizing the dual revised simplex method. *Mathematical Programming Computation* 10, 119–142. [highs.dev](https://highs.dev)
- SCIP: C. Hojny et al. (2025). The SCIP Optimization Suite 10.0. [arXiv:2511.18580](https://arxiv.org/abs/2511.18580)
- CBC: COIN-OR branch and cut solver. [github.com/coin-or/Cbc](https://github.com/coin-or/Cbc)
- PuLP: S. Mitchell, M. O'Sullivan, I. Dunning (2011). PuLP: A Linear Programming Toolkit for Python. [github.com/coin-or/pulp](https://github.com/coin-or/pulp)

## Licence

Written by Yasemin Gülfidan. The code is under the [MIT licence](LICENSE). The data has its own MIT licence, in [data/LICENSE](data/LICENSE).
