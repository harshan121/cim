# CIM V0 functional model + V1 SG13G2 transistor-level experiments.
# SPICE targets need ngspice (>= 44, OSDI) and IHP-Open-PDK with compiled OSDI models:
# see docs/spice_env.md. Override paths with CIM_NGSPICE=... PDK_ROOT=...
PY      ?= python3
S       := cd scripts && $(PY)

.PHONY: test spice-check spice-cell spice-cim spice-sense spice-sweep spice-logic \
        spice-writeback spice-arith spice-arith-exhaustive spice-column characterize \
        report spice-all clean

test:                     ## V0 functional model + cost-model unit tests (no SPICE)
	$(PY) -m unittest discover -s tests -v

spice-check:              ## simulator + SG13G2 model sanity check (inverter)
	$(S) spice_check.py

spice-cell:               ## 6T cell: SNM, write trip, write/hold/read transient
	$(S) cell_tests.py

spice-sense:              ## sense amplifier: delay, energy, kickback, offset MC
	$(S) sense_tests.py

spice-sweep: spice-sense  ## two-row operating region, operating-point selection, Monte Carlo
	$(S) sweep.py

spice-cim:                ## two-row AND/NOR with real writes, nominal + operating point
	$(S) cim_tests.py

spice-logic:              ## column logic, full adder, latches vs V0
	$(S) logic_tests.py

spice-writeback:          ## local and tag-masked writeback vs V0
	$(S) writeback_tests.py

spice-arith:              ## 4-bit bit-serial addition vs V0 (representative cases)
	$(S) arith_tests.py

spice-arith-exhaustive:   ## all 256 4-bit pairs at transistor level (32 sims; CIM_WORKERS=8 default, ~0.5 GB each)
	$(S) arith_tests.py --exhaustive

spice-column: spice-logic spice-writeback spice-arith

characterize:             ## per-operation energy/latency -> characterization/, kernel estimates
	$(S) characterize.py

report:                   ## regenerate results/REPORT.md from results/*.json
	$(S) report.py

spice-all: spice-check spice-cell spice-sweep spice-cim spice-column characterize report

clean:
	rm -rf build
