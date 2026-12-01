v {xschem version=3.4.8RC file_version=1.2}
G {}
K {}
V {}
S {}
E {}
C {res.sym} 0 0 0 0 {name=R1 value=1k}
C {res.sym} 300 0 0 0 {name=R2 value=1k}
C {lab_pin.sym} -200 -100 0 0 {name=l1 sig_type=std_logic lab=VDD}
C {lab_pin.sym} -200 100 0 0 {name=l2 sig_type=std_logic lab=OUT}
N -200 -100 0 -100 {lab=VDD}
N 0 -100 300 -100 {lab=VDD}
N 0 -100 0 -30 {lab=VDD}
N 300 -100 300 -30 {lab=VDD}
N 300 -100 450 -100 {lab=VDD}
N -200 100 0 100 {lab=OUT}
N 0 100 300 100 {lab=OUT}
N 0 30 0 100 {lab=OUT}
N 300 30 300 100 {lab=OUT}
C {res.sym} 700 0 0 0 {name=R3 value=1k}
N 700 -30 700 -100 {lab=#net1}
N 700 30 700 100 {lab=#net2}
