# CIM V0 functional model + V1 SG13G2 transistor-level experiments + V2 programmable macro.
# SPICE targets need ngspice (>= 44, OSDI) and IHP-Open-PDK with compiled OSDI models:
# see docs/spice_env.md. Override paths with CIM_NGSPICE=... PDK_ROOT=...
PY      ?= python3
S       := cd scripts && $(PY)

.PHONY: test spice-check spice-cell spice-cim spice-sense spice-sweep spice-logic \
        spice-writeback spice-arith spice-arith-exhaustive spice-column characterize \
        report spice-all clean test-rtl spice-quick spice-array spice-characterize \
        spice-extended compare-models characterize-v1 report-v1 synth-check
V2      := cd scripts/v2 && $(PY)

test:                     ## V0 + V2 functional models, kernels, cost models (no SPICE, no RTL)
	$(PY) -m unittest discover -s tests -v

test-rtl:                 ## V2 controller + behavioral macro vs Python (Verilator + Icarus)
	$(PY) -m unittest verif.test_rtl -v

synth-check:              ## optional: synthesize the controller to SG13G2 std cells (Yosys)
	$(V2) synth_check.py

# ---- V2 transistor level (CIM_LEVEL=quick|standard|extended, CIM_WORKERS=8) --------------
spice-quick:              ## V1 audit + 2x1 and 16x4 macro regression, coarse (~10 min)
	cd scripts/v2 && CIM_LEVEL=quick $(PY) stabilize.py
	cd scripts/v2 && CIM_LEVEL=quick $(PY) array_tests.py

spice-array:              ## 2x1, 8x1, 16x1, 16x4 arrays through RTL-driven SPICE vs Python
	$(V2) array_tests.py

spice-characterize:       ## SA study + selection, V1 audit, V2 operating region/PVT/MC (hours)
	$(V2) sa_study.py
	$(V2) sa_select.py
	$(V2) stabilize.py
	$(V2) char_v2.py

spice-extended:           ## larger MC, 32x1 / 64x1 arrays, extended sweeps (long)
	cd scripts/v2 && CIM_LEVEL=extended $(PY) char_v2.py
	cd scripts/v2 && CIM_LEVEL=extended $(PY) array_tests.py

compare-models:           ## Python vs RTL vs SPICE on representative programs
	$(PY) verif/compare_models.py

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

characterize-v1:          ## V1 per-operation energy/latency -> characterization/sg13g2_6t.json
	$(S) characterize.py

characterize:             ## V2 cost tables -> characterization/sg13g2_v2.json, kernel estimates
	$(V2) characterize_v2.py

report-v1:                ## regenerate results/REPORT.md (V1)
	$(S) report.py

report:                   ## regenerate results/v2/V2_REPORT.md and plots
	$(V2) report_v2.py

spice-all: spice-check spice-cell spice-sweep spice-cim spice-column characterize-v1 report-v1

clean:
	rm -rf build
