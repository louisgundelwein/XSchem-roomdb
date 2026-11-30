# Independent native Xschem pin-to-net reference. Hex fields avoid Tcl/CSV quoting ambiguities.
set pin_file [open $env(ROOM_PIN_DUMP) w]
for {set instance_index 0} {$instance_index < [xschem get instances]} {incr instance_index} {
    set instance_name [xschem getprop instance $instance_index name]
    foreach pin_name [xschem instance_pins $instance_index] {
        set net_name [xschem instance_net $instance_index $pin_name]
        puts $pin_file "$instance_index\t[binary encode hex $instance_name]\t[binary encode hex $pin_name]\t[binary encode hex $net_name]"
    }
}
close $pin_file
