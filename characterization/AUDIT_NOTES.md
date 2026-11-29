# Characterization tables: audit status

The circuit audit (`docs/v2_audit_summary.md`, branch `cim-v2-circuit-audit`) supersedes three earlier tables. They are kept unchanged as historical records.

| Earlier table | Problem | Superseded by |
|---|---|---|
| `v2_kernel_comparison.csv` | 16 × 4 macro energy (4 columns + a 64-column wordline) combined with a 64-lane throughput | `audit_kernel_comparison.csv` |
| `v2_area_energy.csv` | ROWDEC8 density (5.72 µm²/T) applied to the NAND row gates; no routing allowance; energy per 4-column macro | `audit_area_breakdown.csv`, `audit_primitive_costs.csv` |
| `v2_scalability.csv` | the I row status compares t149 with the nominal 1.30 ns instead of the measured 1.10 ns window; the I column status is outdated (control lines fail at ≥ 16 columns) | `audit_scalability.csv` |

`v2_architecture_comparison.csv` remains the architecture-selection record. The audit adds the width limitation: 16 × 4 is the only validated configuration.
