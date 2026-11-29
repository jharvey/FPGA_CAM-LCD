// A delay line in block memory: q is d of N steps before (a step = a clock with en high).  Read before write at the
// same address, so one memory port pair does it; q changes only on a step.
module fcl_delay #(
    parameter W = 18,
    parameter N = 64
) (
    input  wire         clk,
    input  wire         en,
    input  wire [W-1:0] d,
    output reg  [W-1:0] q
);
    localparam A = N > 1 ? $clog2(N) : 1;
    reg [W-1:0] mem [0:N-1];
    reg [A-1:0] p = 0;
    always @(posedge clk)
        if (en) begin
            q <= mem[p];
            mem[p] <= d;
            p <= p == N - 1 ? {A{1'b0}} : p + 1'b1;
        end
endmodule
