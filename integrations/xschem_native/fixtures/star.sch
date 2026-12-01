v {xschem version=3.4.8RC file_version=1.2}
G {}
K {}
V {}
S {}
E {}
C {res.sym} 0 0 0 0 {name=R1 value=1k}
C {res.sym} 200 0 0 0 {name=R2 value=2k}
C {res.sym} -200 0 0 0 {name=R3 value=3k}
C {lab_pin.sym} 0 -100 0 0 {name=l1 sig_type=std_logic lab=VDD}
C {lab_pin.sym} -200 100 0 0 {name=l2 sig_type=std_logic lab=GND}
N 0 -30 0 -100 {lab=VDD}
N 0 -30 -200 -30 {lab=VDD}
N 0 -30 200 -30 {lab=VDD}
N 0 30 0 100 {lab=#net1}
N 200 30 200 100 {lab=#net1}
N 0 100 200 100 {lab=#net1}
N -200 30 -200 100 {lab=GND}
