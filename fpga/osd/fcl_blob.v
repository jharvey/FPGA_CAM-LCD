// Small-object finder for drone ranging: gathers the edge pixels above a line (the horizon, given by the ESP32)
// into up to 8 boxes per picture, keeps the boxes of the last picture for the bridge (command 0x2B) and draws a frame
// around each of them.  The ESP32 turns a box's width into a distance (fcl_calc.drone_ranges).
//
// It watches the picture on its way to the panel, before the overlay: in the edge view an edge pixel is white.
// The exact rules (fpga/osd/blob_model.py, the Python model it is tested against, pixel for pixel):
//   * a pixel counts when cfg bit 0 is set, it is white (all ones), it lies MARGIN or more pixels inside the
//     picture, and a*dx + b*dy + 128*c < 0 with dx = x - 240, dy = y - 240 (the overlay's horizon line, shifted);
//   * a box is "near" a pixel when the pixel lies at most GAP columns left or right of it and at most GAP rows below
//     its last row; the pixel joins the first box near it, every other box near it is merged into that one and freed;
//   * a pixel near no box opens one in the first free slot; with none free, the overflow flag is set;
//   * at vertical sync the boxes are copied to `result` and the table is emptied.
// cfg bit 1 draws the boxes of the last picture: a frame 2 pixels outside each (output `box`, for the pixel now on
// rgb; the caller paints it).  cfg comes from the bridge's clock and is taken over during vertical sync, when two
// samples in a row agree (as in fcl_osd_stream.v).
module fcl_blob #(
    parameter BITS = 6,
    parameter GAP = 3,
    parameter MARGIN = 4
) (
    input  wire              pix_clk,
    input  wire              de,
    input  wire              vs,                     // low during vertical sync
    input  wire [3*BITS-1:0] rgb,
    input  wire [34:0]       cfg,                    // {c[10:0], b[10:0], a[10:0], draw, on}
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
    reg [34:0] s1 = 0, s2 = 0, cf = 0;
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

    // ---- the line: e = a*dx + b*dy + 128*c, kept by adding a per pixel and b per line
    reg signed [23:0] e_row = 0, e = 0;
    always @(posedge pix_clk) begin
        if (!vs) e_row <= (c <<< 7) - (a <<< 8) + (a <<< 4) - (b <<< 8) + (b <<< 4);      // dx = dy = -240
        else if (de_d && !de) e_row <= e_row + b;
        e <= de ? e + a : e_row;
    end

    // ---- the box table
    reg [8:0] x0 [0:7], y0 [0:7], x1 [0:7], y1 [0:7];
    reg [7:0] valid = 0;
    reg       over = 0;
    wire [8:0] x = xc[8:0], y = yc[8:0];
    wire count = on && de && (&rgb) && xc >= MARGIN && xc < 480 - MARGIN && yc >= MARGIN && yc < 480 - MARGIN && e < 0;

    reg [7:0] near;
    reg [2:0] first, free;
    reg       any, has_free;
    reg [8:0] nx0, ny0, nx1;
    integer   i;
    always @* begin
        for (i = 0; i < 8; i = i + 1)
            near[i] = valid[i] && ({1'b0, x} + GAP >= {1'b0, x0[i]}) && ({1'b0, x} <= {1'b0, x1[i]} + GAP)
                      && ({1'b0, y} <= {1'b0, y1[i]} + GAP);
        any = |near;
        first = 0;
        for (i = 7; i >= 0; i = i - 1) if (near[i]) first = i;
        has_free = ~&valid;
        free = 0;
        for (i = 7; i >= 0; i = i - 1) if (!valid[i]) free = i;
        nx0 = x; ny0 = y; nx1 = x;
        for (i = 0; i < 8; i = i + 1) if (near[i]) begin
            if (x0[i] < nx0) nx0 = x0[i];
            if (y0[i] < ny0) ny0 = y0[i];
            if (x1[i] > nx1) nx1 = x1[i];
        end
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

    // ---- frames around the boxes of the last picture
    reg hit;
    reg [9:0] fx0, fx1, fy0, fy1;
    always @* begin
        hit = 0;
        for (i = 0; i < 8; i = i + 1) begin
            fx0 = {1'b0, result[36 * i +: 9]} - 10'd2;
            fy0 = {1'b0, result[36 * i + 9 +: 9]} - 10'd2;
            fx1 = {1'b0, result[36 * i + 18 +: 9]} + 10'd2;
            fy1 = {1'b0, result[36 * i + 27 +: 9]} + 10'd2;
            if (result[288 + i] && (((xc == fx0 || xc == fx1) && yc >= fy0 && yc <= fy1) ||
                                    ((yc == fy0 || yc == fy1) && xc >= fx0 && xc <= fx1)))
                hit = 1;
        end
        box = draw && de && hit;
    end

    initial result = 0;
endmodule
