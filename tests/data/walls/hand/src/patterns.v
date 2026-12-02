module patterns(input clk, input start, input load, input [2:0] op, input [3:0] ra,
                input [15:0] d, input [15:0] e, input [15:0] f,
                output reg [15:0] wide, output reg [15:0] rot, output reg [15:0] sel,
                output [15:0] rd, output is_idle, output tick);
  reg [2:0] state;
  reg [7:0] cnt;
  reg [15:0] mem [0:15];
  reg [15:0] ra_r, rb_r, rc_r;
  always @(posedge clk) begin
    case (state)
      3'd0: ra_r <= d;
      3'd1: rb_r <= e;
      3'd2: rc_r <= f;
      default: ra_r <= ra_r;
    endcase
  end
  always @(posedge clk) begin
    if (load) wide <= d;
  end
  always @(posedge clk) begin
    if (start) rot <= {rot[7:0], rot[15:8]} ^ d;
  end
  always @(posedge clk) begin
    case (op)
      3'd0: sel <= d;
      3'd1: sel <= e;
      3'd2: sel <= f;
      default: sel <= 16'd0;
    endcase
  end
  always @(posedge clk) state <= op;
  assign rd = mem[ra];
  assign is_idle = (state == 3'd0);
  always @(posedge clk) cnt <= cnt - 1;
  assign tick = (cnt == 8'd0);
endmodule
