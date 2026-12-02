module strobe_reg(input clk, input load, input [1:0] op, input [11:0] a, b, c,
                  output reg [11:0] r, output reg [11:0] s);
  always @(posedge clk) begin
    if (load) r <= a + b;
  end
  always @(posedge clk) begin
    case (op)
      2'd0: s <= r + c;
      2'd1: s <= r ^ a;
      2'd2: s <= b - c;
      default: s <= s;
    endcase
  end
endmodule
