# Audit of the independent 2026-11-30 failure artifacts

This reads the existing reviewer artifacts; it is not a rerun of the changed suite.

## upstream

- `sky130-opamp/0X_SimDefs/opamp_cascode_op_point.sch`: expected pass_in_context, observed export_mismatch; recent_files diagnostics: ["Problems opening recent_files: invalid command name \"}\""]; replay netlist/pin equal: [(True, True), (True, True)].
- `sky130-opamp/0X_SimDefs/opamp_cascode_op_power.sch`: expected pass_in_context, observed export_mismatch; recent_files diagnostics: ["Problems opening recent_files: invalid command name \"}\""]; replay netlist/pin equal: [(True, True), (True, True)].
- `ihp-to-nov2024/AC3E_USM_TDBUCK/design_data/xschem/GD/tb_GD_vto1v1.sch`: expected pass, observed export_mismatch; recent_files diagnostics: ["Problems opening recent_files: invalid command name \"rray\""]; replay netlist/pin equal: [(True, True)].
- `ihp-to-nov2024/CHIPCHILE_CANELOS24_WorkshopTO/design_data/xschem/tgate/transmission_gate_tb_Cinject.sch`: expected pass, observed export_mismatch; recent_files diagnostics: ["Problems opening recent_files: invalid command name \"}\""]; replay netlist/pin equal: [(True, True)].
- `ihp-to-nov2024/CHIPCHILE_CANELOS24_WorkshopTO/design_data/xschem/tgate/transmission_gate_tb_Ileak.sch`: expected pass, observed incomplete_reference; recent_files diagnostics: ["Problems opening recent_files: invalid command name \"}\""]; replay netlist/pin equal: [].
- `ihp-to-nov2024/CHIPCHILE_CANELOS24_WorkshopTO/design_data/xschem/tgate/transmission_gate_tb_Off-Isolation.sch`: expected pass, observed export_mismatch; recent_files diagnostics: ["Problems opening recent_files: invalid command name \"}\""]; replay netlist/pin equal: [(True, True)].
- `ihp-to-nov2024/CHIPCHILE_CANELOS24_WorkshopTO/design_data/xschem/tgate/transmission_gate_tb_On-Off-time.sch`: expected pass, observed export_mismatch; recent_files diagnostics: ["Problems opening recent_files: invalid command name \"}\""]; replay netlist/pin equal: [(True, True)].
- `ihp-to-sep2025/trident_test_structures/design_data/xschem/IOPadAnalogGuardLayerSense/pad_guard_to_vdd_first_stage_esd_sense.sch`: expected pass, observed export_mismatch; recent_files diagnostics: ["Problems opening recent_files: invalid command name \":c_toolbar::c_t_602000249\""]; replay netlist/pin equal: [(True, True)].
- `ihp-to-sep2025/trident_test_structures/design_data/xschem/IOPadAnalogGuardLayerSense/pad_guard_to_vss_first_stage_esd_sense.sch`: expected pass, observed incomplete_reference; recent_files diagnostics: ["Problems opening recent_files: invalid command name \":c_toolbar::c_t_602000249\""]; replay netlist/pin equal: [].
## xschem

- `sky130-opamp/0X_SimDefs/opamp_cascode_op_point.sch`: expected pass_in_context, observed export_mismatch; recent_files diagnostics: ["Problems opening recent_files: invalid command name \"ay\""]; replay netlist/pin equal: [(True, True)].
- `xschem/xschem_library/gschem_import/lightning.sch`: expected pass, observed export_mismatch; recent_files diagnostics: ["Problems opening recent_files: invalid command name \"ay\""]; replay netlist/pin equal: [(True, True)].
- `xschem/xschem_library/gschem_import/show_all_syms.sch`: expected pass, observed incomplete_reference; recent_files diagnostics: ["Problems opening recent_files: invalid command name \"ay\""]; replay netlist/pin equal: [].
- `ihp-to-apr2025/GPS_LNA/design_data/xschem/lna_all_pad.sch`: expected pass, observed export_mismatch; recent_files diagnostics: ["Problems opening recent_files: invalid command name \"}\""]; replay netlist/pin equal: [(True, True)].
- `ihp-to-apr2025/GPS_LNA/design_data/xschem/lna_full_base.sch`: expected pass, observed export_mismatch; recent_files diagnostics: ["Problems opening recent_files: invalid command name \"}\""]; replay netlist/pin equal: [(True, True)].
- `ihp-to-july2025/30_MHz_Fractional_N_PLL/design_data/xschem/BIAS_GEN.sch`: expected pass, observed export_mismatch; recent_files diagnostics: ["Problems opening recent_files: invalid command name \"}}\""]; replay netlist/pin equal: [(True, True)].
- `ihp-to-july2025/30_MHz_Fractional_N_PLL/design_data/xschem/BIAS_GEN_TB.sch`: expected pass, observed export_mismatch; recent_files diagnostics: ["Problems opening recent_files: invalid command name \"}}\""]; replay netlist/pin equal: [(True, True)].
- `ihp-to-sep2025/trident_test_structures/design_data/xschem/IOPadAnalog/IOPadAnalog_tb_overcurrent.sch`: expected pass, observed incomplete_reference; recent_files diagnostics: ["Problems opening recent_files: invalid command name \"::c_toolbar::c_t_1764988419\""]; replay netlist/pin equal: [].
- `ihp-to-sep2025/trident_test_structures/design_data/xschem/IOPadAnalog/IOPadAnalog_tb_tran_overvoltage.sch`: expected pass, observed incomplete_reference; recent_files diagnostics: ["Problems opening recent_files: invalid command name \"::c_toolbar::c_t_1764988419\""]; replay netlist/pin equal: [].
- `PDK/ihp-sg13g2/libs.ref/sg13g2_stdcell/sch/xschem/sg13g2_antennanp.sch`: expected pass, observed export_mismatch; recent_files diagnostics: ["Problems opening recent_files: invalid command name \"}}\""]; replay netlist/pin equal: [(True, True)].
- `PDK/ihp-sg13g2/libs.ref/sg13g2_stdcell/sch/xschem/sg13g2_buf_1.sch`: expected pass, observed incomplete_reference; recent_files diagnostics: ["Problems opening recent_files: invalid command name \"}}\""]; replay netlist/pin equal: [].

Every unmatched status above contains recent_files corruption. Completed replay comparisons
are equal. No electrical mismatch exception was added. The separate verifier must rerun all
identities using rebuilt binaries with isolated config, and inspect any remaining failure.

The cross-binary diff_amp fingerprint difference comes from the symbol's literal
`pre_osdi $USER_CONF_DIR/xschem_library/diff_amp.osdi` directive. Case-local HOME now gives both
binaries equivalent paths under the existing case-directory normalization.

The crossing fixture export inserts `lab=#net1` on its vertical wire. Native Xschem then reports
a named-pin short at the crossing in both binaries. Reviewer device netlists agree; this is a
documented exporter ERC discrepancy, still asserted exactly, not a claim of perfect roundtrip fidelity.
