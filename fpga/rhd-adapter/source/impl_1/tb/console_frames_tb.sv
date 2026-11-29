//testbench
//
//	Testbench for the console in the frames build (T5.7; kuntur-notes
//	docs/interfaces/companion-console.md §8.10, C1-C11, D10-D16; and
//	U3-U10 of §8). The bench build is console_tb.sv.
//
//	  clkin ─► console_por ─► con_rst_n ─► console #(DIV, TIMEOUT, MODE_PATTERN = 0,
//	                                         STORED_PHASE = 200)
//	    clkin sources: lock_sync, link_down, down_events, down_cause
//	    wclk  sources: frames_received/_crc_failed/_cut, frame_index_gaps,
//	                   stepping, sts_strobe + sts_design_id, smp_commit + smp_flags
//	    sck   sources: frames_sentinel_served, slip_repeat, slip_skip,
//	                   host_write_changes, host_mismatch_regs, cfg_valid_s
//	    ─► con_tx ─► UART decoder ─► lines file ─► check_console_frames.py
//
//	DIV = 360,000 (30 ms "seconds"), TIMEOUT the real 120,000 (10 ms).
//	clkin 12 MHz; wclk 9.4875 MHz with +-2 ns jitter, stoppable; sck in
//	Intan-like words (16 rising edges at 24 MHz, a 2-6 period CS gap),
//	stoppable for whole seconds (RHX not streaming).
//
//	Sources, chosen so that a record mixing two edges is caught:
//	  wclk: on every falling edge, with kw the count of wclk edges, the
//	    four counters are kw, 3 kw, 5 kw, 7 kw (mod 2^32; all FFFFFFFF in
//	    the saturation seconds); stepping per scenario; smp_commit about
//	    every 380 edges and sts_strobe about every 2000, one wclk each, with
//	    random smp_flags / sts_design_id.
//	  sck: on every falling edge, with ks the count of sck edges, the four
//	    counters are 2 ks, 3 ks, 5 ks, 7 ks; host_mismatch_regs random;
//	    cfg_valid_s per scenario.
//	  clkin: 1 ns after a rising edge: lock_sync per scenario; link_down
//	    pulses (with down_events + 1 at each rise) and down_cause pulses of
//	    1 to 3000 clocks, some shorter than a second.
//
//	For every snap_req (wclk) and snap_req_s (sck) toggle, probed in
//	console, the tb records the inputs as sampled by the 1st..6th edge of
//	that clock after it (the shadows copy on the 3rd, S2). For design and
//	flags it records the latch state both before and after that edge
//	(C5: a latch and a copy in the same clock may give either). For the
//	supervisor fields it records link, down, why and lock as latched at
//	the completion clock c (the clock before go, H5) and at c - 1 and
//	c + 1: why = OR of down_cause over the clocks since the previous
//	completion (H6).
//
//	Checks in the tb (at the pin, and on the two requests):
//	  1. U3 UART: con_tx never X/Z, 1 from time 0 and between bytes, 8N1,
//	     edges on the bit grid.
//	  2. Lines start with 'C', end in \r\n, <= 270 bytes (U4, C7).
//	  3. U4: line k starts 3..TIMEOUT+300 clocks after tick k and ends
//	     before tick k+1; one line per tick; one go per tick.
//	  4. snap_req and snap_req_s toggle only within 3 clocks after a tick,
//	     and snap_req_s never while its previous request is unanswered
//	     (N2s, probed snap_ack_s).
//	  5. The rows for check_console_frames.py (U5-U9, C3-C6): the line
//	     parsed with companion_console.parse_line, layout after T5.7 only.
//
//	Scenario (k = tick number; each "second" 30 ms):
//	  1-2  power-up, no wclk, no sck: stale/idle, zeros, design ----,
//	       flags --, mm ------, ph ---/336 (stepping); wclk 4 ms into 2
//	  3    sck starts (spi ok); stepping ends 12 ms into 3
//	  4-   smp_commit (flags), sts_strobe (design) begin; cfg_valid_s 1
//	       from 6 (mm)
//	  8-10 sck stopped (spi idle, last good values), wclk running
//	  11   sck back 2 ms into the second
//	  12-13 wclk stopped (snap stale), sck running
//	  14-15 both stopped; 16 both back
//	  17   sck back right at the window end (either)
//	  18-20 link_down / down_cause pulses: shorter than a second, over a
//	       tick, during a line's link field (18), several in one second; lock_sync changed 1 ms after the
//	       tick (after the wclk capture, before the completion when sck is
//	       idle)
//	  21-28 random: clock stops, pulses, lock, stepping, cfg_valid_s
//	  29-  every counter FFFFFFFF, t preset near FFFFFFFF (256 bytes with
//	       snap=ok spi=ok; the frames build's longest, with stale/idle, is 261)
//
//	Probe names (console wrapper wires, §8.10 J): change here if the RTL
//	names them otherwise.
`define P_SNAP_REQ    console0.snap_req
`define P_SNAP_REQ_S  console0.snap_req_s
`define P_SNAP_ACK_S  console0.snap_ack_s
`define P_GO          console0.go
`define P_TIMER_T     console0.console_timer_0.t
//
//	Plusargs: +seed=<n>, +out=<path> (default console_frames_lines.txt).
//
//	Run (from this directory):
//	  tr '\r' '\n' < ../intan_rec_adapter.v | awk '/^module (console|console_por|console_timer|console_snap|console_shadow|console_shadow_s|console_fmt|bin2dec|console_uart)[ #(]/,/^endmodule/' > /tmp/conf_rtl.v
//	  iverilog -g2012 -o conf.vvp console_frames_tb.sv /tmp/conf_rtl.v && vvp conf.vvp && python3 check_console_frames.py console_frames_lines.txt
//	Expected: "console_frames_tb: ALL PASS" and "check_console_frames: ALL PASS".
//
//	Validated 2026-11-26 (before the RTL existed) on a behavioural reference
//	of the §8.10 console (scratch, not in the repo): it passes, seeds 1-3;
//	these 12 mutants of it each FAIL the tb or the checker:
//	  1 why not ORed over the second     7 sck shadow copies on the 1st edge
//	  2 spi follows snap                 8 ph printed while stepping
//	  3 lock latched at the wclk capture 9 link read live by the formatter
//	  4 design printed before seen       10 cut shows crc
//	  5 design_seen never set            11 mm in lowercase hex
//	  6 mm printed with cfg_valid_s = 0  12 snap_req_s re-sent while pending

`timescale 1ns/1ps

`ifndef LATTICE_PRIMS
// FD1P3DX for simulation, as in console_tb.sv (GSR stand-in at 1 ps).
module FD1P3DX #(parameter GSR = "ENABLED") (input wire D, input wire SP,
		input wire CK, input wire CD, output reg Q);
	initial #0.001 Q = 1'b0;
	always @(posedge CK or posedge CD)
		if (CD) Q <= 1'b0;
		else if (SP) Q <= D;
endmodule
`endif

module console_frames_tb;
	localparam real TH = 41.667;			// clkin half period
	localparam real T = 2 * TH;			// clkin period, ns
	localparam real WH = 1000.0 / 9.4875 / 2.0;	// wclk half period
	localparam real SH = 1000.0 / 24.0 / 2.0;	// sck half period
	localparam integer DIV = 360_000;
	localparam integer TO = 120_000;
	localparam integer BIT = 104;
	localparam real TB = BIT * T;
	localparam integer NTICKS = 32;
	localparam integer NH = 1 << 20;		// clkin history depth (> 2 seconds)

	integer seed = 1;
	reg [8*256-1:0] outname;
	integer fd;
	integer fails = 0;

	task fail(input [8*120-1:0] msg);
		begin
			fails = fails + 1;
			if (fails <= 30) $display("FAIL  %0s  (t=%0.3f ms, tick %0d)", msg, $realtime / 1e6, ntick);
		end
	endtask

	// ---------------- clocks ----------------
	reg clkin = 0;
	always #(TH) clkin = ~clkin;

	reg wclk = 0, wclk_en = 0;
	always begin
		if (wclk_en) begin
			#(WH + ({$random(seed)} % 400) / 100.0 - 2.0) wclk = 1;
			#(WH + ({$random(seed)} % 400) / 100.0 - 2.0) wclk = 0;
		end else @(wclk_en);
	end

	reg sck = 0, sck_en = 0;
	integer e;
	always begin
		if (sck_en) begin
			for (e = 0; e < 16; e = e + 1) begin
				#(SH) sck = 1;
				#(SH) sck = 0;
			end
			#(2 * SH * (2 + {$random(seed)} % 5));
		end else @(sck_en);
	end

	// ---------------- wclk sources ----------------
	reg [31:0] kw = 0;
	reg sat = 0;				// saturation seconds: every counter FFFFFFFF
	reg [31:0] frames_received = 0, frames_crc_failed = 0, frames_cut = 0, frame_index_gaps = 0;
	reg stepping = 1, sts_strobe = 0, smp_commit = 0;
	reg [15:0] sts_design_id = 0;
	reg [7:0] smp_flags = 0;
	reg strobes_on = 0;
	// the tb's model of the C5 latches (state after each wclk edge)
	reg [15:0] m_design = 0; reg m_design_seen = 0;
	reg [7:0] m_flags = 0;   reg m_flags_seen = 0;

	always @(negedge wclk) begin
		kw = kw + 1;
		frames_received   <= sat ? 32'hFFFFFFFF : kw;
		frames_crc_failed <= sat ? 32'hFFFFFFFF : 3 * kw;
		frames_cut        <= sat ? 32'hFFFFFFFF : 5 * kw;
		frame_index_gaps  <= sat ? 32'hFFFFFFFF : 7 * kw;
		smp_commit <= strobes_on && ({$random(seed)} % 380 == 0);
		smp_flags <= $random(seed);
		sts_strobe <= strobes_on && ({$random(seed)} % 2000 == 0);
		sts_design_id <= $random(seed);
	end

	// ---------------- sck sources ----------------
	reg [31:0] ks = 0;
	reg [31:0] frames_sentinel_served = 0, slip_repeat = 0, slip_skip = 0, host_write_changes = 0;
	reg [21:0] host_mismatch_regs = 0;
	reg cfg_valid_s = 0;
	always @(negedge sck) begin
		ks = ks + 1;
		frames_sentinel_served <= sat ? 32'hFFFFFFFF : 2 * ks;
		slip_repeat            <= sat ? 32'hFFFFFFFF : 3 * ks;
		slip_skip              <= sat ? 32'hFFFFFFFF : 5 * ks;
		host_write_changes     <= sat ? 32'hFFFFFFFF : 7 * ks;
		host_mismatch_regs     <= sat ? 22'h3FFFFF : $random(seed);
	end

	// ---------------- clkin sources ----------------
	reg lock_sync = 0, link_down = 1;
	reg [31:0] down_events = 0;
	reg [3:0] down_cause = 4'hF;

	// ---------------- DUT ----------------
	wire con_rst_n, con_tx;

	console_por console_por_0 (.clk(clkin), .con_rst_n(con_rst_n));

	console #(.DIV(DIV), .TIMEOUT(TO), .MODE_PATTERN(1'b0), .STORED_PHASE(9'd200)) console0 (
		.clkin(clkin), .wclk(wclk), .sck(sck), .con_rst_n(con_rst_n), .lock_sync(lock_sync),
		.cdr_rdy(1'b0), .cdr_valid(1'b0), .phase(9'd0), .eye_center(9'd0), .eye_width(9'd0),
		.pat_blocks(32'd0), .pat_errors(32'd0),
		.link_down(link_down), .down_events(down_events), .down_cause(down_cause),
		.frames_received(frames_received), .frames_crc_failed(frames_crc_failed),
		.frames_cut(frames_cut), .frame_index_gaps(frame_index_gaps), .stepping(stepping),
		.sts_strobe(sts_strobe), .sts_design_id(sts_design_id),
		.smp_commit(smp_commit), .smp_flags(smp_flags),
		.frames_sentinel_served(frames_sentinel_served), .slip_repeat(slip_repeat),
		.slip_skip(slip_skip), .host_write_changes(host_write_changes),
		.host_mismatch_regs(host_mismatch_regs), .cfg_valid_s(cfg_valid_s),
		.con_tx(con_tx));

	// ---------------- clkin history, ticks, go ----------------
	integer ce = 0, ntick = 0;
	real tick_t [0:63];
	reg [31:0] t_at [0:63];
	reg [31:0] mt = 0;
	reg h_ld [0:NH-1];
	reg [31:0] h_de [0:NH-1];
	reg [3:0] h_dc [0:NH-1];
	reg h_lk [0:NH-1];
	integer go_c [0:63];
	integer ngo = 0, last_c = 0;
	// supervisor candidates for each line: offsets -1, 0, +1
	reg sup_ld [0:63][0:2];
	reg [31:0] sup_de [0:63][0:2];
	reg [3:0] sup_why [0:63][0:2];
	reg sup_lk [0:63][0:2];
	integer prev_c [0:2];

	always @(posedge clkin)
		if (con_rst_n === 1'b1) begin
			ce = ce + 1;
			h_ld[ce % NH] = link_down;		// values in front of edge ce
			h_de[ce % NH] = down_events;
			h_dc[ce % NH] = down_cause;
			h_lk[ce % NH] = lock_sync;
			if (ce % DIV == 0) begin
				ntick = ntick + 1;
				tick_t[ntick] = $realtime;
				if (mt != 32'hFFFFFFFF) mt = mt + 1;
				t_at[ntick] = mt;
			end
		end

	integer o, n, c;
	reg [3:0] w;
	initial begin prev_c[0] = 0; prev_c[1] = 0; prev_c[2] = 0; end
	always @(posedge `P_GO)
		if (con_rst_n === 1'b1) begin
			ngo = ngo + 1;
			if (ngo != ntick) fail("go not once per tick (N6)");
			c = ce - 1;				// the completion clock
			go_c[ngo] = c;
			for (o = 0; o < 3; o = o + 1) begin
				w = 0;
				for (n = prev_c[o] + 1; n <= c + o - 1 && n <= c; n = n + 1) w = w | h_dc[n % NH];
				if (o == 2) begin			// clock c + 1 is still to come
					@(posedge clkin) #0.001;
					w = w | h_dc[(c + 1) % NH];
				end
				sup_ld[ngo][o] = h_ld[(c + o - 1) % NH];
				sup_de[ngo][o] = h_de[(c + o - 1) % NH];
				sup_why[ngo][o] = w;
				sup_lk[ngo][o] = h_lk[(c + o - 1) % NH];
				prev_c[o] = c + o - 1;
			end
		end

	// ---------------- requests and candidate records ----------------
	// wclk record: rx crc cut gap stepping | design before/after, seen before/after | flags ...
	integer ntw = 0, capw = 0, nts = 0, caps = 0;
	reg [31:0] cw_rx [1:63][0:5], cw_crc [1:63][0:5], cw_cut [1:63][0:5], cw_gap [1:63][0:5];
	reg cw_st [1:63][0:5];
	reg [15:0] cw_d0 [1:63][0:5], cw_d1 [1:63][0:5];
	reg cw_ds0 [1:63][0:5], cw_ds1 [1:63][0:5];
	reg [7:0] cw_f0 [1:63][0:5], cw_f1 [1:63][0:5];
	reg cw_fs0 [1:63][0:5], cw_fs1 [1:63][0:5];
	real cw_t [1:63][0:5];
	integer cw_n [1:63];
	reg [31:0] cs_sent [1:63][0:5], cs_rep [1:63][0:5], cs_skip [1:63][0:5], cs_hw [1:63][0:5];
	reg [21:0] cs_mm [1:63][0:5];
	reg cs_cv [1:63][0:5];
	real cs_t [1:63][0:5];
	integer cs_n [1:63];
	integer tog_tick_w [1:63], tog_tick_s [1:63];

	always @(`P_SNAP_REQ)
		if (con_rst_n === 1'b1) begin
			ntw = ntw + 1; cw_n[ntw] = 0; capw = 6; tog_tick_w[ntw] = ntick;
			if (ntick == 0 || $realtime - tick_t[ntick] > 3.5 * T)
				fail("snap_req changed other than just after a tick (N2)");
		end
	// N2s: snap_req_s toggles only after a tick, and never while unanswered
	reg acked_s = 1;
	always @(`P_SNAP_ACK_S) if (con_rst_n === 1'b1) acked_s = 1;
	always @(`P_SNAP_REQ_S)
		if (con_rst_n === 1'b1) begin
			nts = nts + 1; cs_n[nts] = 0; caps = 6; tog_tick_s[nts] = ntick;
			if (ntick == 0 || $realtime - tick_t[ntick] > 3.5 * T)
				fail("snap_req_s changed other than just after a tick (N2s)");
			if (!acked_s) fail("snap_req_s toggled while its request was unanswered (N2s)");
			acked_s = 0;
		end

	always @(posedge wclk) begin
		if (capw > 0) begin
			cw_rx[ntw][cw_n[ntw]] = frames_received; cw_crc[ntw][cw_n[ntw]] = frames_crc_failed;
			cw_cut[ntw][cw_n[ntw]] = frames_cut; cw_gap[ntw][cw_n[ntw]] = frame_index_gaps;
			cw_st[ntw][cw_n[ntw]] = stepping;
			cw_d0[ntw][cw_n[ntw]] = m_design; cw_ds0[ntw][cw_n[ntw]] = m_design_seen;
			cw_f0[ntw][cw_n[ntw]] = m_flags;  cw_fs0[ntw][cw_n[ntw]] = m_flags_seen;
		end
		// the latch model: this edge's strobes
		if (sts_strobe) begin m_design = sts_design_id; m_design_seen = 1; end
		if (smp_commit) begin m_flags = smp_flags; m_flags_seen = 1; end
		if (capw > 0) begin
			cw_d1[ntw][cw_n[ntw]] = m_design; cw_ds1[ntw][cw_n[ntw]] = m_design_seen;
			cw_f1[ntw][cw_n[ntw]] = m_flags;  cw_fs1[ntw][cw_n[ntw]] = m_flags_seen;
			cw_t[ntw][cw_n[ntw]] = $realtime;
			cw_n[ntw] = cw_n[ntw] + 1;
			capw = capw - 1;
		end
	end
	always @(posedge sck)
		if (caps > 0) begin
			cs_sent[nts][cs_n[nts]] = frames_sentinel_served; cs_rep[nts][cs_n[nts]] = slip_repeat;
			cs_skip[nts][cs_n[nts]] = slip_skip; cs_hw[nts][cs_n[nts]] = host_write_changes;
			cs_mm[nts][cs_n[nts]] = host_mismatch_regs; cs_cv[nts][cs_n[nts]] = cfg_valid_s;
			cs_t[nts][cs_n[nts]] = $realtime;
			cs_n[nts] = cs_n[nts] + 1;
			caps = caps - 1;
		end
	always @(negedge con_rst_n) begin m_design_seen = 0; m_flags_seen = 0; end

	// ---------------- con_tx level checks, UART decoder ----------------
	initial begin
		#0.01;
		if (con_tx !== 1'b1) fail("con_tx not 1 at time 0 (U3, power-on hold)");
	end
	always @(con_tx)
		if ($realtime > 0.005 && con_tx !== 1'b0 && con_tx !== 1'b1) fail("con_tx X or Z");

	real bs = -1.0e9;
	reg inbyte = 0;
	always @(con_tx)
		if (inbyte && $realtime > bs + 0.01) begin
			if ((($realtime - bs) / TB) - $floor(($realtime - bs) / TB + 0.5) > 0.5 / TB
			    || (($realtime - bs) / TB) - $floor(($realtime - bs) / TB + 0.5) < -0.5 / TB)
				fail("con_tx edge off the 104-clock bit grid (U3)");
		end

	reg [7:0] lb [0:511];
	integer ln = 0, nlines = 0, i, maxlen = 0;
	reg inline_ = 0;
	real ls, le, lprev_end = -1.0, L;
	integer lk, ltw, lts;
	reg [7:0] b;
	reg [9:0] fr;

	always begin
		@(negedge con_tx);
		if (con_rst_n !== 1'b1 && $realtime > 0.01) fail("start bit while con_rst_n = 0");
		bs = $realtime;
		inbyte = 1;
		if (!inline_) begin
			inline_ = 1;
			ln = 0;
			ls = bs;
			lk = ntick;
			ltw = ntw;
			lts = nts;
			nlines = nlines + 1;
			if (lk != nlines) fail("line not one per tick (U4)");
			if (lk >= 1) begin
				L = (ls - tick_t[lk]) / T;
				if (L < 3 || L > TO + 300) fail("line start not 3..TIMEOUT+300 clocks after its tick (U4)");
			end
			if (lprev_end > ls) fail("line starts before the previous one ended (U4)");
		end
		for (i = 0; i < 10; i = i + 1) begin
			#((i == 0 ? 0.5 : 1.0) * TB);
			fr[i] = con_tx;
		end
		inbyte = 0;
		if (fr[0] !== 1'b0) fail("start bit not 0 at its centre (U3)");
		if (fr[9] !== 1'b1) fail("stop bit not 1 (U3)");
		b = fr[8:1];
		if (ln < 512) lb[ln] = b;
		ln = ln + 1;
		if (ln == 1 && b != "C") fail("line does not start with 'C'");
		if (b == 8'h0A) begin
			le = bs + 10 * TB;
			lprev_end = le;
			inline_ = 0;
			if (ln < 2 || lb[ln - 2] != 8'h0D) fail("line does not end in \\r\\n (D7)");
			if (ln > 270) fail("line longer than 270 bytes (U4, C7)");
			if (ln > maxlen) maxlen = ln;
			if (lk >= 1 && le > tick_t[lk] + DIV * T) fail("line not ended before the next tick (U4)");
			write_row;
		end else if (ln > 300) begin
			fail("no \\n within 300 bytes");
			inline_ = 0;
		end
	end

	// expected ok / stale / any for one domain, from its 3rd-edge (copy) time
	function [8*6-1:0] exp_of(input integer ncand, input real c3, input real tk, input real lend);
		real wend;
		begin
			wend = tk + TO * T;
			if (ncand < 3) exp_of = (lend > wend + 1000.0) ? "stale" : "any";
			else if (c3 >= tk - 1000.0 && c3 + 1000.0 <= wend) exp_of = "ok";
			else if (c3 > wend + 1000.0) exp_of = "stale";
			else exp_of = "any";
		end
	endfunction

	// row: k t ew es | sup(3) | wclk cands(6) | sck cands(6) | line
	task write_row;
		reg [8*6-1:0] ew, es;
		integer j;
		begin
			if (lk < 1 || ltw < 1) ew = "any";
			else ew = exp_of(cw_n[ltw], (cw_n[ltw] >= 3) ? cw_t[ltw][2] : 0.0, tick_t[lk], le);
			if (lk < 1 || lts < 1) es = (lk >= 1 && le > tick_t[lk] + TO * T + 1000.0) ? "stale" : "any";
			else es = exp_of(cs_n[lts], (cs_n[lts] >= 3) ? cs_t[lts][2] : 0.0, tick_t[lk], le);
			$fwrite(fd, "%0d %0d %0s %0s |", lk, t_at[lk], ew, es);
			for (j = 0; j < 3; j = j + 1)
				if (lk >= 1 && lk <= ngo)
					$fwrite(fd, " %0d,%0d,%0d,%0d", sup_ld[lk][j], sup_de[lk][j], sup_why[lk][j], sup_lk[lk][j]);
				else $fwrite(fd, " -");
			$fwrite(fd, " |");
			for (j = 0; j < 6; j = j + 1)
				if (ltw >= 1 && j < cw_n[ltw])
					$fwrite(fd, " %0d,%0d,%0d,%0d,%0d,%0d,%0d,%0d,%0d,%0d,%0d,%0d,%0d",
						cw_rx[ltw][j], cw_crc[ltw][j], cw_cut[ltw][j], cw_gap[ltw][j], cw_st[ltw][j],
						cw_ds0[ltw][j], cw_d0[ltw][j], cw_ds1[ltw][j], cw_d1[ltw][j],
						cw_fs0[ltw][j], cw_f0[ltw][j], cw_fs1[ltw][j], cw_f1[ltw][j]);
				else $fwrite(fd, " -");
			$fwrite(fd, " |");
			for (j = 0; j < 6; j = j + 1)
				if (lts >= 1 && j < cs_n[lts])
					$fwrite(fd, " %0d,%0d,%0d,%0d,%0d,%0d", cs_sent[lts][j], cs_rep[lts][j],
						cs_skip[lts][j], cs_hw[lts][j], cs_mm[lts][j], cs_cv[lts][j]);
				else $fwrite(fd, " -");
			$fwrite(fd, " | ");
			for (j = 0; j < ln && j < 512; j = j + 1)
				if (lb[j] == 8'h0D) $fwrite(fd, "\\r");
				else if (lb[j] == 8'h0A) $fwrite(fd, "\\n");
				else if (lb[j] < 8'h20 || lb[j] > 8'h7E) $fwrite(fd, "<%02X>", lb[j]);
				else $fwrite(fd, "%c", lb[j]);
			$fwrite(fd, "\n");
		end
	endtask

	// ---------------- scenario ----------------
	task automatic at(input integer k, input real ms);
		real target;
		begin
			wait (ntick >= k);
			target = tick_t[k] + ms * 1.0e6;
			if ($realtime < target) #(target - $realtime);
		end
	endtask
	task automatic clk1;			// 1 ns after a clkin edge
		begin @(posedge clkin); #1; end
	endtask
	// a link-down pulse of n clocks, with a cause
	task automatic down_pulse(input integer n, input [3:0] cause);
		begin
			clk1; link_down = 1; down_events = down_events + 1; down_cause = cause;
			repeat (n) @(posedge clkin);
			#1 link_down = 0; down_cause = 0;
		end
	endtask
	// a cause pulse without a link change (a detector blinking under another)
	task automatic cause_pulse(input integer n, input [3:0] cause);
		begin
			clk1; down_cause = down_cause | cause;
			repeat (n) @(posedge clkin);
			#1 down_cause = link_down ? down_cause : 4'h0;
		end
	endtask

	integer k, r;
	real off, len;

	initial begin
		if (!$value$plusargs("seed=%d", seed)) seed = 1;
		if (!$value$plusargs("out=%s", outname)) outname = "console_frames_lines.txt";
		fd = $fopen(outname, "w");
		r = $random(seed);

		// 1-2 power-up; link down from the start (cause all), wclk in 2
		at(2, 4); wclk_en = 1;
		// 3: sck starts; stepping ends; the link comes up
		at(3, 2); sck_en = 1;
		at(3, 12); stepping = 0;
		at(3, 13); clk1; link_down = 0; down_cause = 0;
		at(4, 1); strobes_on = 1;
		at(6, 12); cfg_valid_s = 1;
		// 8-10: sck stopped; back 2 ms into 11
		at(7, 29); sck_en = 0;
		at(11, 2); sck_en = 1;
		// 12-13: wclk stopped
		at(11, 29); wclk_en = 0;
		at(14, 0.5); wclk_en = 1;
		// 14-15: both stopped; 16 back
		at(14, 15); wclk_en = 0; sck_en = 0;
		at(16, 0.2); wclk_en = 1; sck_en = 1;
		// 17: sck back right at the window end
		at(16, 29.9); sck_en = 0;
		at(17, TO * T / 1.0e6 - 0.0003); sck_en = 1;
		// 18: a short drop inside the second; 19: over the tick; 20: several,
		// a cause blink, lock changed 1 ms after the tick with sck idle
		// 18: down 0.3..1.3 ms after the tick, after the capture (both clocks
		// running, link up then), while the line's link field goes out:
		// catches a live link
		at(18, 0.3); down_pulse(12000, 4'b0001);
		at(18, 15); down_pulse(5, 4'b0001);
		at(18, 29.99); down_pulse(300, 4'b0110);
		at(20, 0.5); sck_en = 0;
		at(20, 1.0); clk1; lock_sync = 1;
		at(20, 12); down_pulse(1, 4'b1000);
		at(20, 14); cause_pulse(2, 4'b0010);
		at(20, 16); down_pulse(3000, 4'b0100);
		at(20, 25); sck_en = 1;
		// 21-28: random
		for (k = 21; k <= 28; k = k + 1) begin
			at(k, 0.3);
			if ({$random(seed)} % 3 == 0) cfg_valid_s = ~cfg_valid_s;
			if ({$random(seed)} % 4 == 0) stepping = ~stepping;
			if ({$random(seed)} % 2) begin
				off = ({$random(seed)} % 2900) / 100.0;
				len = ({$random(seed)} % 4000) / 100.0;
				at(k, off);
				case ({$random(seed)} % 3)
					0: wclk_en = 0;
					1: sck_en = 0;
					default: begin wclk_en = 0; sck_en = 0; end
				endcase
				#(len * 1.0e6); wclk_en = 1; sck_en = 1;
			end
			at(k, 1.0 + ({$random(seed)} % 2700) / 100.0);
			if ({$random(seed)} % 2) down_pulse(1 + {$random(seed)} % 4000, $random(seed));
			at(k, 1.5 + ({$random(seed)} % 2700) / 100.0);
			if ({$random(seed)} % 2) begin clk1; lock_sync = ~lock_sync; end
		end
		// 29-: saturation and the longest line
		at(29, 0.5); wclk_en = 1; sck_en = 1; stepping = 0; cfg_valid_s = 1;
		sat = 1;
		clk1; down_events = 32'hFFFFFFFF; down_cause = 4'hF; link_down = 1;
		at(29, 12);
		`P_TIMER_T = 32'hFFFFFFFD; mt = 32'hFFFFFFFD;
		at(NTICKS, 29);

		if (nlines != NTICKS) fail("not one line per tick by the end (U4)");
		if (maxlen < 256) fail("no line with every counter at FFFFFFFF (C7)");
		$fclose(fd);
		$display("      %0d lines, longest %0d bytes; %0d snap_req, %0d snap_req_s toggles",
			nlines, maxlen, ntw, nts);
		if (fails == 0) $display("console_frames_tb: ALL PASS");
		else $display("console_frames_tb: %0d FAIL", fails);
		$finish;
	end
endmodule
