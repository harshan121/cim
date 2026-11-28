# SPICE environment (V1)

Everything installs user-locally under `~/eda`, with no administrator rights. Nothing in `~/eda` is committed to this repository.

| Component | Version / revision | Location |
|---|---|---|
| ngspice | 47 (source release; OSDI on, X11 and readline off) | `~/eda/ngspice/bin/ngspice` |
| IHP-Open-PDK | commit `e73adb4045731ddec21634146d536380057f6a26` (2026-11-10), sparse checkout | `~/eda/IHP-Open-PDK` |
| SG13G2 MOS models | PSP 103.6 via OSDI, `cornerMOSlv.lib` (mos_tt/ss/ff/sf/fs, plus `_mismatch`) | `$PDK_ROOT/ihp-sg13g2/libs.tech/ngspice/models` |
| Verilog-A compiler | OpenVAF-reloaded 20260616-3-g0e83f1ed (Linux x64 binary) | `~/eda/openvaf/openvaf-r` |
| Compiled models | `psp103.osdi`, `psp103_nqs.osdi`, `r3_cmc.osdi`, `mosvar.osdi` | `$PDK_ROOT/ihp-sg13g2/libs.tech/ngspice/osdi` |
| Python | 3.14, numpy 2.3, matplotlib 3.10 | system |
| Xschem | not installed. Netlists are hand-written SPICE, so no schematic capture is needed. | — |

Device limits used, from the SG13G2 process specification: thin-oxide LV MOS at 1.2 V nominal, VGS ≤ 1.65 V, L ≥ 0.13 µm, W ≥ 0.15 µm. Models are extracted for −40 °C to 125 °C. All devices are `sg13_lv_nmos` / `sg13_lv_pmos`. No generic models are used anywhere.

## Install (reproducible)

```bash
mkdir -p ~/eda/src && cd ~/eda/src
# ngspice 47 (official SourceForge release)
curl -L -o ngspice-47.tar.gz https://sourceforge.net/projects/ngspice/files/ng-spice-rework/47/ngspice-47.tar.gz/download
tar xzf ngspice-47.tar.gz && cd ngspice-47 && mkdir release && cd release
../configure --prefix=$HOME/eda/ngspice --with-x=no --with-readline=no --enable-osdi --enable-openmp --disable-debug
make -j$(nproc) && make install

# IHP-Open-PDK (official GitHub), only the parts needed for ngspice
cd ~/eda && git clone --depth 1 --filter=blob:none --sparse https://github.com/IHP-GmbH/IHP-Open-PDK.git
cd IHP-Open-PDK && git sparse-checkout set ihp-sg13g2/libs.tech/ngspice ihp-sg13g2/libs.tech/verilog-a ihp-sg13g2/libs.doc

# OpenVAF-reloaded (binaries linked from github.com/OpenVAF-Reloaded/OpenVAF README)
mkdir -p ~/eda/openvaf && cd ~/eda/openvaf
curl -LO https://fides.fe.uni-lj.si/openvaf/download/openvaf-reloaded-20260616-3-g0e83f1ed-linux_x64.tar.gz
tar xzf openvaf-reloaded-*.tar.gz     # sha256 82ce7587c7e5f54faac997aefb91de99a30a6d2ac4eb6bd2dbbff17ddcd1b1a3

# compile the PDK Verilog-A models (same commands as the PDK's install.py)
export PDK_ROOT=~/eda/IHP-Open-PDK PDK=ihp-sg13g2
O=$PDK_ROOT/$PDK/libs.tech/ngspice/osdi; mkdir -p $O
cd $PDK_ROOT/$PDK/libs.tech/verilog-a
(cd psp103 && ~/eda/openvaf/openvaf-r psp103.va --output $O/psp103.osdi)
(cd psp103 && ~/eda/openvaf/openvaf-r psp103_nqs.va --output $O/psp103_nqs.osdi)
(cd r3_cmc && ~/eda/openvaf/openvaf-r r3_cmc.va --output $O/r3_cmc.osdi)
(cd mosvar && ~/eda/openvaf/openvaf-r mosvar.va --output $O/mosvar.osdi)

cd /path/to/cim-v0 && make spice-check
```

## Notes and blockers met

- The ngspice configure step fails without GNU readline headers, and the machine has none. Building with `--with-readline=no` fixes this. Interactive line editing isn't needed in batch mode.
- The PDK ships Verilog-A sources, not compiled `.osdi` files. The GitHub release of OpenVAF-reloaded has no binary assets. The binaries come from the download page that the project README points to.
- Monte Carlo seeds: only `.option seed=N` in the netlist gave reproducible `agauss` mismatch samples. `-D rndseed`, `pre_set rndseed` and `.spiceinit` did not.
- `OMP_NUM_THREADS=1` is set for every ngspice process, because parallelism comes from running many simulations at once.
- The scripts find tools through `CIM_NGSPICE` (default `~/eda/ngspice/bin/ngspice`, or `ngspice` on PATH) and `PDK_ROOT` (default `~/eda/IHP-Open-PDK`). Netlists are generated into `build/`, which is git-ignored.

## V2 additions

| Tool | Version | Source | Used for |
|---|---|---|---|
| Verilator | 5.032 (Debian package) | system | RTL lint, 2-state simulation with assertions, control-trace generation for SPICE |
| Icarus Verilog | 12.0 (Debian package) | system | 4-state RTL simulation (X propagation) |
| Yosys (YoWASP build) | 0.71 (`yowasp-yosys` 0.71.0.0.post1285) | `python3 -m venv ~/eda/yowasp && ~/eda/yowasp/bin/pip install yowasp-yosys` | optional `make synth-check` |
| Python | 3.14 with numpy and matplotlib | system | all scripts |

PDK revision and models are unchanged from V1 (IHP-Open-PDK `e73adb4`, PSP 103.6 OSDI). V2 also reads two kinds of file directly from the PDK git repository, without changing the sparse checkout:
- the SG13G2 standard-cell Liberty file (`libs.ref/sg13g2_stdcell/lib/sg13g2_stdcell_typ_1p20V_25C.lib`), for synthesis;
- the IHP SRAM CDL netlists (`libs.ref/sg13g2_sram/cdl`), used only as a bitcell sizing reference.

Metal sheet resistance and area capacitance for the estimated parasitics come from `libs.doc/doc/SG13G2_os_process_spec.pdf` (see `characterization/parasitics.json`).

Reproduction, from a clean checkout of branch `cim-v2`:

```bash
make test test-rtl                 # no SPICE
make synth-check                   # optional, needs yosys or yowasp-yosys
make spice-quick                   # ~10-20 min
make spice-characterize            # hours: SA study + selection, V1 audit, V2 characterization
make spice-array compare-models characterize report
make spice-extended                # optional, long
```

`CIM_WORKERS` (default 8) limits parallel ngspice processes. One 16 × 4 macro simulation needs about 0.3–0.5 GB and 1–20 minutes, depending on program length.
