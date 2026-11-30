# Physical-verification and extraction toolchain (approved 2026-11-30)

**Rules:**
- All installs are in user space under `/home/harshan/eda`.
- The system and the existing PDK installation (`/home/harshan/eda/IHP-Open-PDK`, transistor models) are **unchanged**; `git status` is clean.
- Environment: `/home/harshan/eda/pex_env.sh`.

| Component | Version / pin | Source | Location |
|---|---|---|---|
| IHP DRC / LVS decks, KLayout tech, Magic tech, netgen setup | IHP-Open-PDK **e73adb4045731ddec21634146d536380057f6a26** (the same commit as the models) | separate sparse checkout of `ihp-sg13g2/libs.tech/{klayout,magic,netgen,parasitics}` | `/home/harshan/eda/IHP-Open-PDK-tech-e73adb4` |
| KLayout (GUI / batch) | 0.30.0 | system package (already installed) | `/usr/bin/klayout` |
| KLayout Python module | 0.30.14 | pip (dependency of KPEX) | `/home/harshan/eda/venv-kpex` |
| KPEX (klayout-pex) | **0.11.1** | pip, dedicated venv; bundled `ihp-sg13g2` technology catalog (nominal scenario only) | `/home/harshan/eda/venv-kpex/bin/kpex` |
| FasterCap | **6.4.0** (iic-jku fork; KPEX requires ≥ 6.4.0 for its numerical corrections) | release `FasterCap-6.4.0.linux-ubuntu24-amd64.tar.gz`, sha256 `051988f7987dba25ca64ab3a52bc68ad4522450c54f645b1ba580afaaaeba644` | `/home/harshan/eda/fastercap-6.4.0/FasterCap` |
| wxWidgets base runtime (FasterCap dependency) | 3.2.9 | Ubuntu packages unpacked with `dpkg -x` (no root) | `/home/harshan/eda/local` |
| Magic | **8.3.105** | Ubuntu package `magic_8.3.105+ds.1-1.1` unpacked locally; launcher and Tcl paths relocated (`magic-local`); `libGLU` / `libOpenGL` unpacked likewise | `/home/harshan/eda/local/usr/bin/magic-local` |

**Not installed:** netgen, a full DRC / LVS regression of the decks.

## Capacitance test structures (`scripts/v21/pex/capstruct21.py`)

The structures are straight victim lines on Metal3 with separately labelled conductors (victim VIC, same-layer neighbours NL / NR, Metal2 below PB, Metal4 above PT, substrate). The extracted matrix therefore gives **ground and coupling capacitance separately**.

| Structure | Geometry | Purpose |
|---|---|---|
| S1_iso | 0.20 µm × 50 µm, alone | solver set-up reference |
| S2_plane | over a solid Metal2 plate | one-plane case |
| S3_dense | min width, min space (0.21 µm) neighbours, Metal2 plate below, Metal4 plate above | dense bound |
| S3_dense_L2 | S3 at 100 µm | end-effect removal: per-µm = (C(100) − C(50)) / 50 µm |
| S4_trunk | 0.6 µm line, 0.6 µm space, plates | designed trunk |
| S5_column | min-width line with neighbours over vertical Metal2 bitline pairs at 2.81 µm pitch, under Metal4 lines at 1.07 µm pitch | array-like environment |

**Engines:**
- KPEX 2.5D (analytical-geometric);
- FasterCap (3-D boundary-element field solver; the reference);
- Magic `extresist` / CC extraction with the IHP Magic tech file (independent cross-check).

**Convergence:**
- FasterCap is run at KPEX defaults (tolerance and mesh as recorded in each run log).
- The raw matrix symmetry is reported as a convergence indicator: the averaged matrix is symmetric by construction, while the raw one differs by the residual error.

*Results: see `physical_scaling_model.md` §4.3 when the batch completes.*
