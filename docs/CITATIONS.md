# Citations

| Name | Kind | Role | Reference | Link |
|---|---|---|---|---|
| VTR (Verilog-to-Routing) | paper | Flow, architectures and benchmarks Wyrd drives | K. E. Murray et al. (2020). VTR 8: High-Performance CAD and Customizable FPGA Architecture Modelling. ACM Trans. Reconfigurable Technol. Syst. 13(2). | https://verilogtorouting.org |
| Odin II | paper | Predecessor of Odin III | P. Jamieson, K. B. Kent, F. Gharibian, L. Shannon (2010). Odin II - An Open-Source Verilog HDL Synthesis Tool for CAD Research. IEEE FCCM. |  |
| Odin | paper | Original Verilog synthesis tool; ancestor of Odin II | P. Jamieson, J. Rose (2005). A Verilog RTL Synthesis Tool for Heterogeneous FPGAs. FPL 2005. |  |
| Odin III | software | The synthesis tool Wyrd runs |  | https://github.com/drpaj12/odin3 |
| ABC | paper | Logic optimisation and LUT mapping | R. Brayton, A. Mishchenko (2010). ABC: An Academic Industrial-Strength Verification Tool. CAV 2010. | https://github.com/berkeley-abc/abc |
| Yosys | paper | Reference front end in VTR | C. Wolf, J. Glaser (2013). Yosys - A Free Verilog Synthesis Suite. Austrochip 2013. | https://yosyshq.net/yosys/ |
| Parmys | software | VTR's Yosys-based flow that Odin III matches under --vtr-compat |  | https://github.com/verilog-to-routing/vtr-verilog-to-routing |
| slang | software | SystemVerilog front end | M. Popoloski. | https://github.com/MikePopoloski/slang |
| PySide6 / Qt | software | The GUI toolkit |  | https://doc.qt.io/qtforpython-6/ |
| pygame-ce | software | Window, input and drawing for Midgard III (W4) |  | https://pyga.me |
| Creepster | font | Title and menu font of Midgard III (W4) | Font Diner, Inc (2011). |  |
| netlistsvg | software | Optional schematic drawing (Node.js) for the Schematic panel; not bundled | N. Turley (2020). | https://github.com/nturley/netlistsvg |
| GTKWave | software | External waveform viewer opened from the Simulate tab |  | https://gtkwave.sourceforge.net |
| verilogTown | paper | The Verilog teaching game, ported as Midgard III (W4) | P. Jamieson, L. Grace, N. Mizuno, B. Zhang (2017). verilogTown - Improving Students Learning Hardware Description Language Design - Verilog - with a Video Game. ASEE Annual Conference and Exposition. |  |
| GraphCrunch | paper | Graph analysis background | T. Milenkovic, J. Lai, N. Przulj (2008). GraphCrunch: a tool for large network analyses. BMC Bioinformatics 9:70. |  |
| theryx | software | Verilog RTL schematic and LSP VS Code extension (opened from the GUI) | L. C. Filho. | https://github.com/luigicfilho/theryx |
| Gate-Breaker | paper | Netlist-to-RTL baseline for Loki | M. O. Faruque, P. Jamieson, A. Patooghy, A.-H. A. Badawy (2025). Gate-Breaker: An LLM-Powered Netlist-to-RTL Reverse Engineering Tool. IEEE IPCCC 2025, pp. 363-370, doi:10.1109/IPCCC66453.2025.11304682. | https://github.com/NMSU-PEARL/Gate-Breaker |
| Bai et al., uncertainty-aware optimization | paper | Source of the 'wall' in the slack histogram and its 'height'; the name behind our slack wall and wall height | X. Bai, C. Visweswariah, P. N. Strenski, D. J. Hathaway (2002). Uncertainty-aware circuit optimization. Proc. 39th Design Automation Conference (DAC), pp. 58-63. | https://doi.org/10.1109/DAC.2002.1012594 |
| Visweswariah et al., block-based SSTA | paper | Criticality probability of a timing graph edge or node (local and global criticality probabilities) | C. Visweswariah, K. Ravindran, K. Kalafala, S. G. Walker, S. Narayan (2004). First-order incremental block-based statistical timing analysis. Proc. 41st Design Automation Conference (DAC), pp. 331-336. | https://doi.org/10.1145/996566.996663 |
| Van Slyke | paper | First criticality index: the probability that an activity is on the critical path | R. M. Van Slyke (1963). Monte Carlo Methods and the PERT Problem. Operations Research 11(5), pp. 839-860 (listed as a Letter to the Editor). | https://doi.org/10.1287/opre.11.5.839 |
| Dodin and Elmaghraby | paper | Criticality index of an activity as the sum over the paths containing it; of a path as the probability it is the longest; a method that avoids enumerating paths | B. M. Dodin, S. E. Elmaghraby (1985). Approximating the Criticality Indices of the Activities in PERT Networks. Management Science 31(2), pp. 207-223. | https://doi.org/10.1287/mnsc.31.2.207 |
| Williams | paper | Argues the criticality index alone is too narrow; cruciality as the companion measure | T. M. Williams (1992). Criticality in stochastic networks. J. Operational Research Society 43(4), pp. 353-357. | https://doi.org/10.1057/jors.1992.50 |
| Marquardt, Betz and Rose, T-VPlace | paper | VPR timing-driven placement: connection slack, criticality = 1 - Slack/Dmax raised to Criticality_Exponent | A. Marquardt, V. Betz, J. Rose (2000). Timing-driven placement for FPGAs. Proc. 2000 ACM/SIGDA 8th Int. Symp. on Field Programmable Gate Arrays (FPGA), pp. 203-213. | https://doi.org/10.1145/329166.329208 |
| Adams, Balas and Zawack | paper | Fixing the bottleneck machine moves the bottleneck to another; the same shape as a slack wall moving after the trunk is fixed | J. Adams, E. Balas, D. Zawack (1988). The Shifting Bottleneck Procedure for Job Shop Scheduling. Management Science 34(3), pp. 391-401. | https://doi.org/10.1287/mnsc.34.3.391 |
