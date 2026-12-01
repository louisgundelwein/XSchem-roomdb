# Evaluate parameterized symbol programs inside the isolated native-tool container.
# Geometry and symbol metadata are exported; connectivity remains ROOM's responsibility.
set manifest [open $env(ROOM_GENERATED_MANIFEST) w]
set index 0
foreach instance [split [xschem instance_list] \n] {
    set symbol [lindex $instance 1]
    # tcleval([xschem get current_dirname]/x.sym) names a file, it does not generate one.
    if {[string first "(" $symbol] >= 0 && ![string match "tcleval(*" $symbol]} {
        set translated [xschem translate $index $symbol]
        if {![regexp {^(.+)\((.*)\)$} $translated -> program arguments]} {
            error "Unsupported generator reference: $translated"
        }
        set text [exec [abs_sym_path $program] {*}[split $arguments ,] 2>@stderr]
        if {[string trim $text] eq ""} {error "Empty generated symbol: $translated"}
        # Named like Xschem's get_cell(sanitize()) names the subckt: symbolgen.tcl(inv,1200) -> symbolgen_tcl_inv_1200
        set filename "[file tail [regsub {_$} [regsub -all { *[.(),] *} $translated _] {}]].sym"
        set output [open [file join [file dirname $env(ROOM_GENERATED_MANIFEST)] $filename] w]
        puts -nonewline $output $text
        close $output
        puts $manifest "$index\t$filename"
    }
    incr index
}
close $manifest
