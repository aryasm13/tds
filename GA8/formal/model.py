# The Formaliser's Gauntlet -- reconciled constraint model + solver
# instance token: FG-82B339FD53
# solver: ortools CP-SAT  (constraint programming)
#
# Reconciliation notes (brief governs over the stale data block):
#  - Section E is a DISTRACTOR ("use at least four lines") -> NOT encoded.
#  - Section E2 is a HARD equality: line M1 runs EXACTLY 3 jobs.
#  - Section F bars J14 from M5, but Section G (governing) WAIVES it,
#    so J14 is cleared for M5 and M6 (its Section B list). The stale data
#    block lists J14:[M6] only -- ignored. Target 29 requires J14 on M5.
from ortools.sat.python import cp_model

JOBS  = ["J1","J2","J3","J4","J5","J6","J7","J8","J9","J10",
         "J11","J12","J13","J14","J15","J16","J17","J18"]
LINES = ["M1","M2","M3","M4","M5","M6"]           # M1=tier1 (highest priority) .. M6=tier6
TIER  = {m: int(m[1:]) for m in LINES}

COST = {
 "J1":{"M1":11,"M2":1,"M3":9,"M4":10,"M5":10,"M6":7},
 "J2":{"M1":11,"M2":10,"M3":2,"M4":8,"M5":8,"M6":11},
 "J3":{"M1":2,"M2":12,"M3":13,"M4":8,"M5":10,"M6":7},
 "J4":{"M1":8,"M2":12,"M3":11,"M4":13,"M5":1,"M6":12},
 "J5":{"M1":11,"M2":7,"M3":13,"M4":12,"M5":8,"M6":1},
 "J6":{"M1":13,"M2":11,"M3":10,"M4":3,"M5":9,"M6":13},
 "J7":{"M1":9,"M2":1,"M3":12,"M4":10,"M5":12,"M6":9},
 "J8":{"M1":11,"M2":11,"M3":3,"M4":12,"M5":11,"M6":8},
 "J9":{"M1":2,"M2":11,"M3":13,"M4":10,"M5":13,"M6":10},
 "J10":{"M1":9,"M2":10,"M3":10,"M4":1,"M5":10,"M6":8},
 "J11":{"M1":10,"M2":7,"M3":13,"M4":9,"M5":1,"M6":2},
 "J12":{"M1":13,"M2":9,"M3":7,"M4":13,"M5":1,"M6":13},
 "J13":{"M1":13,"M2":11,"M3":2,"M4":12,"M5":8,"M6":10},
 "J14":{"M1":10,"M2":8,"M3":7,"M4":13,"M5":1,"M6":11},
 "J15":{"M1":13,"M2":10,"M3":13,"M4":13,"M5":1,"M6":10},
 "J16":{"M1":11,"M2":10,"M3":13,"M4":12,"M5":12,"M6":2},
 "J17":{"M1":1,"M2":10,"M3":8,"M4":10,"M5":12,"M6":8},
 "J18":{"M1":12,"M2":2,"M3":13,"M4":10,"M5":13,"M6":7},
}

# Section B clearances, reconciled by Section G (J14 keeps M5).
CLEAR = {
 "J1":["M1","M2"], "J2":["M2","M3","M4","M5"], "J3":["M1","M6"],
 "J4":["M4","M5","M6"], "J5":["M3","M4","M6"], "J6":["M3","M4","M5"],
 "J7":["M2","M5"], "J8":["M1","M2","M3"], "J9":["M1","M2","M3","M6"],
 "J10":["M1","M2","M4","M6"], "J11":["M1","M5","M6"], "J12":["M1","M3","M5","M6"],
 "J13":["M2","M3","M4","M6"], "J14":["M5","M6"], "J15":["M1","M3","M5","M6"],
 "J16":["M3","M6"], "J17":["M1","M4","M5","M6"], "J18":["M1","M2","M4","M6"],
}
SEP  = [("J16","J3"),("J6","J8"),("J16","J9"),("J12","J8"),("J1","J10")]   # Section C
PREC = [("J17","J1"),("J8","J4"),("J9","J18"),("J1","J11")]                 # Section D: first on lower tier number

def solve():
    m = cp_model.CpModel()
    x = {(j,l): m.NewBoolVar(f"{j}_{l}") for j in JOBS for l in CLEAR[j]}
    for j in JOBS:
        m.Add(sum(x[j,l] for l in CLEAR[j]) == 1)          # exactly one line
    pos = {}
    for j in JOBS:
        pos[j] = m.NewIntVar(1, 6, f"pos_{j}")
        m.Add(pos[j] == sum(TIER[l]*x[j,l] for l in CLEAR[j]))
    for l in LINES:                                         # Section A + E2
        load = sum(x[j,l] for j in JOBS if (j,l) in x)
        m.Add(load == 3) if l == "M1" else m.Add(load <= 4)
    for a,b in SEP:                                         # Section C
        for l in LINES:
            if (a,l) in x and (b,l) in x:
                m.Add(x[a,l] + x[b,l] <= 1)
    for a,b in PREC:                                        # Section D
        m.Add(pos[a] < pos[b])
    m.Minimize(sum(COST[j][l]*x[j,l] for j in JOBS for l in CLEAR[j]))
    s = cp_model.CpSolver()
    r = s.Solve(m)
    assign = {j: next(l for l in CLEAR[j] if s.Value(x[j,l])) for j in JOBS}
    return assign, int(s.ObjectiveValue())

if __name__ == "__main__":
    assign, obj = solve()
    print("instance FG-82B339FD53")
    print("objective:", obj)      # 29 (== target)
    print("assignment:", assign)
