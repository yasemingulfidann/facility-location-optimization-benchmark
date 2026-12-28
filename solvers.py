"""HiGHS, SCIP and CBC through PuLP, all under the same conditions:
one thread, the same time limit, the same target gap."""

import math
import re
import subprocess
import sys
from pathlib import Path

import pulp

SOLVERS = ["highs", "scip", "cbc"]
GAP = 1e-4  # a solution with a gap up to 0.01% counts as optimal


def _highs_with_start(solver):
    """PuLP's HiGHS interface has no warmStart option, so the start goes to highspy itself."""
    build = solver.buildSolverModel

    def build_and_start(lp):
        build(lp)
        import highspy

        start = highspy.HighsSolution()
        start.col_value = [float(v.varValue) for v in lp.variables()]
        lp.solverModel.setSolution(start)

    solver.buildSolverModel = build_and_start
    return solver


def make_solver(name, limit=None, log_path=None, cbc_path=None, start=False):
    """start=True hands over the current values of the variables as a starting solution."""
    log = str(log_path) if log_path else None
    options = dict(msg=False, timeLimit=limit, gapRel=GAP)
    if name == "highs":
        if log:  # write to the log file only, not to the screen
            options.update(msg=True, log_to_console=False, log_file=log)
        solver = pulp.HiGHS(threads=1, **options)
        return _highs_with_start(solver) if start else solver
    if start:
        options.update(warmStart=True)
    if name == "scip":  # always runs on one thread
        if log:
            options.update(logPath=log)
        return pulp.SCIP_PY(**options)
    if start:  # PuLP asks for this on Windows when CBC gets a starting solution
        options.update(keepFiles=True)
    path = cbc_path or pulp.PULP_CBC_CMD.pulp_cbc_path  # by default the CBC inside PuLP
    return pulp.COIN_CMD(path=path, logPath=log, **options)


def available_solvers(cbc_path=None):
    found = []
    for name in SOLVERS:
        try:
            if make_solver(name, cbc_path=cbc_path).available():
                found.append(name)
        except Exception:  # the Python package of this solver is missing
            pass
    return found


def remove_cbc_files(model):
    """Delete the working files that keepFiles leaves in the current folder."""
    for suffix in ("mps", "mst", "sol", "lp"):
        Path(f"{model.name}-pulp.{suffix}").unlink(missing_ok=True)


def read_report(name, model, log_path):
    """Return (lower bound, nodes, version, seconds) as the solver itself reports them.

    PuLP's status is not used: some versions also say "Optimal" when the time limit stopped
    the run. The seconds are the solver's own clock, without PuLP's model transfer."""
    if name == "highs":
        info = model.solverModel.getInfo()
        bound, nodes = info.mip_dual_bound, info.mip_node_count
        version, seconds = model.solverModel.version(), model.solverModel.getRunTime()
    elif name == "scip":
        scip = model.solverModel
        bound, nodes, seconds = scip.getDualbound(), scip.getNTotalNodes(), scip.getSolvingTime()
        version = f"{scip.getMajorVersion()}.{scip.getMinorVersion()}.{scip.getTechVersion()}"
    else:
        text = log_path.read_text(errors="replace") if log_path.exists() else ""

        def last(pattern):
            found = re.findall(pattern, text)
            return found[-1] if found else None

        bound = last(r"Lower bound:\s+(\S+)")
        if bound is None and "Result - Optimal solution found" in text:
            bound = last(r"Objective value:\s+(\S+)")  # CBC prints no bound when optimal
        bound = float(bound) if bound else None
        seconds = last(r"Total time .*?\(Wallclock seconds\):\s+(\S+)")
        seconds = float(seconds) if seconds else None
        nodes = last(r"Enumerated nodes:\s+(\d+)")
        version = (last(r"Version:\s+(.+)") or "unknown").strip()
    if bound is not None and (not math.isfinite(bound) or abs(bound) > 1e19):
        bound = None
    return bound, nodes, version, seconds


START_ACCEPTED = {
    "highs": r"MIP start solution is feasible|Assessing feasibility of MIP.*: feasible",
    "scip": r"transformed [1-9]\d*/\d+ original solutions"
            r"|[1-9]\d*/\d+ feasible solutions? given by solution candidate storage",
    "cbc": r"MIPStart provided solution with cost",
}


def start_accepted(name, log_path):
    """Did the solver really use the starting solution? Read from its own log."""
    text = log_path.read_text(errors="replace") if log_path.exists() else ""
    return bool(re.search(START_ACCEPTED[name], text))


# ------------------------------------------------------------------- Windows only


def _full_speed(handle=None):
    """Turn off Windows power throttling for one process (this one if no handle is given)."""
    import ctypes
    from ctypes import wintypes

    class State(ctypes.Structure):
        _fields_ = [("Version", wintypes.ULONG), ("ControlMask", wintypes.ULONG),
                    ("StateMask", wintypes.ULONG)]

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.GetCurrentProcess.restype = wintypes.HANDLE
    kernel32.SetProcessInformation.argtypes = [
        wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
    kernel32.SetProcessInformation.restype = wintypes.BOOL
    state = State(1, 1, 0)  # version 1, we control the execution speed, throttling off
    handle = kernel32.GetCurrentProcess() if handle is None else handle
    return bool(kernel32.SetProcessInformation(  # 4 = ProcessPowerThrottling
        handle, 4, ctypes.byref(state), ctypes.sizeof(state)))


def disable_windows_throttling():
    """Windows can move a background process to its slow cores after a few seconds. In
    tests that made runs about five times longer, so it is switched off for this process.
    CBC is a separate program and does not inherit the setting, so it gets it as well."""
    if sys.platform != "win32":
        return

    class FullSpeedPopen(subprocess.Popen):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            if not _full_speed(int(self._handle)):
                print("    Warning: Windows may slow down CBC, its time can be too long.")

    if not _full_speed():
        print("Warning: Windows may slow down this process, times can be too long.")
    subprocess.Popen = FullSpeedPopen
