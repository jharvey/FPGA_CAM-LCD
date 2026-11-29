// Small-object finder for drone ranging: finds the pixels that stand out from the sky around them (a colour
// local-contrast test) above a line (the horizon, given by the ESP32), gathers them into up to 8 boxes per picture,
// keeps the boxes of the last picture for the bridge (command 0x2B) and draws a frame around each of them.  The
// ESP32 turns a box's width into a distance (fcl_calc.drone_ranges).
//
// It watches the camera picture on its way to the panel, before the overlay.  The exact rules (fpga/osd/
// blob_model.py, the Python model it is tested against, pixel for pixel):
//   * contrast (blob_model.contrast): each pixel P is compared with four others, L and R KX columns left and right,
//     U and D KY rows up and down (outside the picture the opposite one stands in; the last KY rows are not looked
//     at).  With d = |dR| + |dG| + |dB| and M the mean of the four, P stands out when d(P, S) > T for all four and
//     d(P, M) > T (T = cfg's threshold, 0..63);
//   * a pixel counts when cfg bit 0 is set, it stands out, it lies MARGIN or more pixels inside the picture, and
//     a*dx + b*dy + 128*c < 0 with dx = x - 240, dy = y - 240 (the overlay's horizon line, shifted);
//   * a box is "near" a pixel when the pixel lies at most GAP columns left or right of it and at most GAP rows below
//     its last row; the pixel joins the first box near it, every other box near it is merged into that one and freed;
//   * a pixel near no box opens one in the first free slot; with none free, the overflow flag is set;
//   * at vertical sync the boxes are copied to `result` and the table is emptied.
// The test needs pixels KY rows further down, so it runs KY rows and KX pixels behind the picture: five delay lines
// in block memory (fcl_delay.v, about 16 blocks for KX = 64, KY = 16) hold the pixels between.
// cfg bit 1 draws the boxes of the last picture: a frame 2 pixels outside each (output `box`, for the pixel now on
// rgb; the caller paints it).  cfg comes from the bridge's clock and is taken over during vertical sync, when two
// samples in a row agree (as in fcl_osd_stream.v).
module fcl_blob #(
    parameter BITS = 6,
    parameter GAP = 6,
    parameter MARGIN = 6,
    parameter KX = 64,
    parameter KY = 16
) (
    input  wire              pix_clk,
    input  wire              de,
    input  wire              vs,                     // low during vertical sync
    input  wire [3*BITS-1:0] rgb,
    input  wire [40:0]       cfg,                    // {threshold[5:0], c[10:0], b[10:0], a[10:0], draw, on}
    output reg               box,
    output reg  [296:0]      result                  // {over, valid[7:0], slot 7 .. slot 0: {y1, x1, y0, x0} 9 bits each}
);
    // ---- pixel position, as fcl_osd_stream.v counts it
    reg [9:0] xc = 0, yc = 0;
    reg       de_d = 0, vs_d = 1;
    always @(posedge pix_clk) begin
        de_d <= de;
        vs_d <= vs;
        xc   <= de ? xc + 10'd1 : 10'd0;
        if (!vs) yc <= 0;
        else if (de_d && !de) yc <= yc + 10'd1;
    end

    // ---- configuration, taken over during vertical sync
    reg [40:0] s1 = 0, s2 = 0, cf = 0;
    always @(posedge pix_clk) begin
        s1 <= cfg;
        s2 <= s1;
        if (!vs && s1 == s2) cf <= s2;
    end
    wire               on   = cf[0];
    wire               draw = cf[1];
    wire signed [23:0] a = {{13{cf[12]}}, cf[12:2]};
    wire signed [23:0] b = {{13{cf[23]}}, cf[23:13]};
    wire signed [23:0] c = {{13{cf[34]}}, cf[34:24]};
    wire        [7:0]  thr = {2'b00, cf[40:35]};

    // ---- the delay lines.  They step with de only, so a delay of n is n picture pixels (480 a row); a line's output
    // is its input n steps before, plus one step for each line before it in the chain.  After a step: D = pixel
    // n - KX, R = n - 480 KY, C (the pixel tested) = n - 480 KY - KX, L = C - KX, U = C - 480 KY.
    localparam W = 3 * BITS;
    wire [W-1:0] qd, qr, qc, ql, qu;
    fcl_delay #(.W(W), .N(KX))               dl_d (.clk(pix_clk), .en(de), .d(rgb), .q(qd));
    fcl_delay #(.W(W), .N(480 * KY - KX - 1)) dl_r (.clk(pix_clk), .en(de), .d(qd), .q(qr));
    fcl_delay #(.W(W), .N(KX - 1))           dl_c (.clk(pix_clk), .en(de), .d(qr), .q(qc));
    fcl_delay #(.W(W), .N(KX - 1))           dl_l (.clk(pix_clk), .en(de), .d(qc), .q(ql));
    fcl_delay #(.W(W), .N(480 * KY - 1))     dl_u (.clk(pix_clk), .en(de), .d(qc), .q(qu));

    // where C is: counted along with the delay lines, from (480 - KX, -KY - 1) at the picture's first pixel
    reg signed [10:0] ncx = 480 - KX, ncy = -KY - 1, ccx = 0, ccy = -1;
    always @(posedge pix_clk) begin
        if (!vs) begin
            ncx <= 480 - KX;
            ncy <= -KY - 1;
        end else if (de) begin
            ccx <= ncx;
            ccy <= ncy;
            ncx <= ncx == 479 ? 11'sd0 : ncx + 11'sd1;
            if (ncx == 479) ncy <= ncy + 11'sd1;
        end
    end

    // ---- the contrast test on C, in the step after de (de_d); its result one clock later
    function [7:0] dist(input [W-1:0] p, input [W-1:0] q);
        reg [BITS-1:0] r1, r2, g1, g2, b1, b2;
        begin
            {r1, g1, b1} = p;
            {r2, g2, b2} = q;
            dist = (r1 > r2 ? r1 - r2 : r2 - r1) + (g1 > g2 ? g1 - g2 : g2 - g1) + (b1 > b2 ? b1 - b2 : b2 - b1);
        end
    endfunction
    wire [W-1:0] sl = ccx >= KX ? ql : qr;                            // outside the picture: the opposite one
    wire [W-1:0] sr = ccx < 480 - KX ? qr : ql;
    wire [W-1:0] su = ccy >= KY ? qu : qd;
    wire [BITS+1:0] mr = sl[W-1 -: BITS] + sr[W-1 -: BITS] + su[W-1 -: BITS] + qd[W-1 -: BITS];
    wire [BITS+1:0] mg = sl[2*BITS-1 -: BITS] + sr[2*BITS-1 -: BITS] + su[2*BITS-1 -: BITS] + qd[2*BITS-1 -: BITS];
    wire [BITS+1:0] mb = sl[BITS-1:0] + sr[BITS-1:0] + su[BITS-1:0] + qd[BITS-1:0];
    wire [W-1:0] mean = {mr[BITS+1:2], mg[BITS+1:2], mb[BITS+1:2]};
    wire [7:0] d_l = dist(qc, sl), d_r = dist(qc, sr), d_u = dist(qc, su), d_d = dist(qc, qd), d_m = dist(qc, mean);
    wire stands = d_l > thr && d_r > thr && d_u > thr && d_d > thr && d_m > thr;
    wire inside = ccx >= MARGIN && ccx < 480 - MARGIN && ccy >= MARGIN && ccy < 480 - KY;

    // stage 1: the test's result; stage 2: the line, e = a*dx + b*dy + 128*c, for C
    reg               v1 = 0, v2 = 0;
    reg        [8:0]  x1r = 0, y1r = 0, x2r = 0, y2r = 0;
    reg signed [23:0] e2 = 0;
    always @(posedge pix_clk) begin
        v1  <= de_d && stands && inside;
        x1r <= ccx[8:0];
        y1r <= ccy[8:0];
        v2  <= v1;
        x2r <= x1r;
        y2r <= y1r;
        e2  <= a * ($signed({2'b00, x1r}) - 24'sd240) + b * ($signed({2'b00, y1r}) - 24'sd240) + (c <<< 7);
    end

    // ---- the box table
    reg [8:0] x0 [0:7], y0 [0:7], x1 [0:7], y1 [0:7];
    reg [7:0] valid = 0;
    reg       over = 0;
    wire [8:0] x = x2r, y = y2r;
    wire count = on && v2 && e2 < 0;

    // near: x + GAP >= x0, x - GAP <= x1, y - GAP <= y1.  The offsets go on the pixel once, not on every box; a
    // counted pixel lies MARGIN >= GAP inside the picture, so x - GAP and y - GAP do not go below 0.
    wire [8:0] xp = x + GAP, xm = x - GAP, ym = y - GAP;
    reg [7:0] near;
    reg [2:0] first, free;
    reg       any, has_free;
    reg [8:0] vx0 [0:7], vy0 [0:7], vx1 [0:7];
    reg [8:0] ax0 [0:3], ay0 [0:3], ax1 [0:3], bx0 [0:1], by0 [0:1], bx1 [0:1];
    reg [8:0] nx0, ny0, nx1;
    integer   i;
    always @* begin
        for (i = 0; i < 8; i = i + 1) begin
            near[i] = valid[i] && xp >= x0[i] && xm <= x1[i] && ym <= y1[i];
            vx0[i] = near[i] ? x0[i] : 9'h1FF;                      // boxes not near take no part in the merge
            vy0[i] = near[i] ? y0[i] : 9'h1FF;
            vx1[i] = near[i] ? x1[i] : 9'h000;
        end
        any = |near;
        first = 0;
        for (i = 7; i >= 0; i = i - 1) if (near[i]) first = i;
        has_free = ~&valid;
        free = 0;
        for (i = 7; i >= 0; i = i - 1) if (!valid[i]) free = i;
        for (i = 0; i < 4; i = i + 1) begin                         // the merged box: a tree of 3 levels, then the pixel
            ax0[i] = vx0[2 * i] < vx0[2 * i + 1] ? vx0[2 * i] : vx0[2 * i + 1];
            ay0[i] = vy0[2 * i] < vy0[2 * i + 1] ? vy0[2 * i] : vy0[2 * i + 1];
            ax1[i] = vx1[2 * i] > vx1[2 * i + 1] ? vx1[2 * i] : vx1[2 * i + 1];
        end
        for (i = 0; i < 2; i = i + 1) begin
            bx0[i] = ax0[2 * i] < ax0[2 * i + 1] ? ax0[2 * i] : ax0[2 * i + 1];
            by0[i] = ay0[2 * i] < ay0[2 * i + 1] ? ay0[2 * i] : ay0[2 * i + 1];
            bx1[i] = ax1[2 * i] > ax1[2 * i + 1] ? ax1[2 * i] : ax1[2 * i + 1];
        end
        nx0 = bx0[0] < bx0[1] ? bx0[0] : bx0[1];
        ny0 = by0[0] < by0[1] ? by0[0] : by0[1];
        nx1 = bx1[0] > bx1[1] ? bx1[0] : bx1[1];
        if (x < nx0) nx0 = x;
        if (y < ny0) ny0 = y;
        if (x > nx1) nx1 = x;
    end

    integer k;
    always @(posedge pix_clk) begin
        if (!vs && vs_d) begin                                      // vertical sync begins: keep and start again
            for (k = 0; k < 8; k = k + 1)
                result[36 * k +: 36] <= valid[k] ? {y1[k], x1[k], y0[k], x0[k]} : 36'd0;
            result[295:288] <= valid;
            result[296] <= over;
            valid <= 0;
            over <= 0;
        end else if (count) begin
            if (any) begin
                x0[first] <= nx0; y0[first] <= ny0; x1[first] <= nx1; y1[first] <= y;
                valid <= valid & ~(near & ~(8'd1 << first));
            end else if (has_free) begin
                x0[free] <= x; y0[free] <= y; x1[free] <= x; y1[free] <= y;
                valid[free] <= 1'b1;
            end else
                over <= 1'b1;
        end
    end

    // ---- frames around the boxes of the last picture, 2 pixels outside each box.  Only equality tests: the pixel
    // position moved by 2 against the box's edges, and per box a flag for "between the left and right edge" (set at
    // the left edge, cleared after the right one) and one for "between the top and bottom row".
    wire [9:0] xc_p = xc + 10'd2, xc_m = xc - 10'd2, yc_p = yc + 10'd2, yc_m = yc - 10'd2;
    reg  [7:0] ex0, ex1, ey0, ey1, inx, iny, stx = 0, sty = 0;
    reg        hit;
    always @* begin
        for (i = 0; i < 8; i = i + 1) begin
            ex0[i] = xc_p == {1'b0, result[36 * i +: 9]};           // x = x0 - 2
            ey0[i] = yc_p == {1'b0, result[36 * i + 9 +: 9]};       // y = y0 - 2
            ex1[i] = xc_m == {1'b0, result[36 * i + 18 +: 9]};      // x = x1 + 2
            ey1[i] = yc_m == {1'b0, result[36 * i + 27 +: 9]};      // y = y1 + 2
        end
        inx = ex0 | stx;
        iny = ey0 | sty;
        hit = |(result[295:288] & (((ex0 | ex1) & iny) | ((ey0 | ey1) & inx)));
        box = draw && de && hit;
    end
    always @(posedge pix_clk) begin
        if (!de) stx <= 0;
        else stx <= (stx | ex0) & ~ex1;
        if (!vs) sty <= 0;
        else if (de_d && !de) sty <= (sty | ey0) & ~ey1;           // at the end of a line, from that line's yc
    end

    initial result = 0;
endmodule
