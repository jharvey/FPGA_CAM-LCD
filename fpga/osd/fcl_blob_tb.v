// Test bench for fcl_blob.v: video timing as the camera design's LCD driver makes it (640 x 506 clocks, picture in
// columns 80..559 of lines 0..479), the same picture (tb_white.txt: one 0/1 per pixel, row by row) three times.
// Prints the boxes kept after the first picture and writes where the second picture is framed (tb_box.txt: x y).
// cfg from +on +draw +a +b +c.  Run through fpga/osd/test_blob.py.
`timescale 1ns/1ps
module fcl_blob_tb;
    reg pix = 0;
    always #27.7 pix = ~pix;
    reg  [9:0] x = 0, y = 486;
    wire       de = (x >= 80) && (x < 560) && (y < 480);
    wire       vs = ~((y >= 490) && (y < 496));
    reg        white [0:480 * 480 - 1];
    wire [17:0] rgb = (de && white[y * 480 + x - 80]) ? 18'h3FFFF : 18'h0A5A5;
    wire       box;
    wire [296:0] result;
    integer    oni, drawi, ai, bi, ci, frames = 0, f;
    reg [34:0] cfg = 0;

    fcl_blob dut (.pix_clk(pix), .de(de), .vs(vs), .rgb(rgb), .cfg(cfg), .box(box), .result(result));

    always @(posedge pix) begin
        if (x == 639) begin
            x <= 0;
            if (y == 505) begin y <= 0; frames = frames + 1; end else y <= y + 1;
        end else x <= x + 1;
        if (frames == 2 && de && box) $fwrite(f, "%0d %0d\n", x - 80, y);
        if (frames == 2 && x == 0 && y == 485) begin
            $display("RESULT %h", result);
            $fclose(f);
            $finish;
        end
    end

    initial begin
        $readmemb("tb_white.txt", white);
        if (!$value$plusargs("on=%d", oni)) oni = 1;
        if (!$value$plusargs("draw=%d", drawi)) drawi = 1;
        if (!$value$plusargs("a=%d", ai)) ai = 0;
        if (!$value$plusargs("b=%d", bi)) bi = 0;
        if (!$value$plusargs("c=%d", ci)) ci = 0;
        cfg = {ci[10:0], bi[10:0], ai[10:0], drawi[0], oni[0]};
        f = $fopen("tb_box.txt", "w");
    end
endmodule
