"""Port-only cocotb suite for the post-A2 routed antifuse_digital_top, N = 3.

The cases of test_antifuse_digital_top_a2.py on
rtl/pnr/n3/a2/antifuse_digital_top_routed.v, run through
rtl/run_gate_sim.sh --n3 --a2. The cases that name array indices come from the
N = 3 pre-A2 suite (test_antifuse_digital_top_n3.py); the A2 cases, and the
reset that drives the A2-era inputs, come from the N = 32 A2 suite.
"""
from test_antifuse_digital_top_a2 import (  # noqa: F401  imported cases are discovered
    read_only_and_unknown_addresses, ttb_disabled_capture_ignores_detect,
    ttb_end_on_detect_shortens_pulse, ttb_hold_detect_keeps_full_width,
    ttb_no_detect_is_censored_at_programmed_width, ttb_registers_reset_and_access,
    ttb_result_cleared_by_next_arm,
)
from test_antifuse_digital_top_n3 import (  # noqa: F401  imported cases are discovered
    arm_timeout_boundary, arm_timeout_expires, bad_frame_length_sets_protocol_error,
    ctrl_arm_disarm_and_reserved, decoder_onehot_all_indices, fire_unarmed_rejected,
    fire_while_busy_rejected, fire_with_other_command_bytes_never_pulses,
    miso_enable_follows_cs, onehot_idle_while_sel_changes,
    out_of_range_row_col_rejected, overlong_fire_frame_never_pulses,
    program_full_sequence, pulse_width_cycle_counts, read_settle_cycle_count_and_data,
    read_while_armed_rejected, reset_values_and_idle_outputs, row_col_pw_read_write,
    status_read_clears_protocol_error, truncated_and_overlong_writes_do_not_commit,
)
