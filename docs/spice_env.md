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
