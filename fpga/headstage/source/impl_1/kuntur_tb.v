//testbench

`timescale 1ns/1ns
`include "kuntur_fpga.v"

module kuntur_tb();
	//parameter
	parameter n=16;
	// inputs
	reg rstb,clk;
	reg csb,sck,mosi;
	// outputs
	wire miso;
	wire cmd_is_00;
	
	// parameters
	parameter data_mosi = 16'ha5a5;
	

	kuntur_fpga dut (
		.rstb		(rstb),
		.clk		(clk),
		.csb		(csb),
		.sck		(sck),
		.miso		(miso),
		.mosi		(mosi),
		.cmd_is_00	(cmd_is_00)
	);	
	
	// clk @ 250MHz
	always #2	clk = ~clk;
	

	// test signals
	initial
	begin
		rstb = 1'b0;
		clk = 1'b0;
		csb = 1'b1;
		sck = 1'b0;
		mosi = 1'b0;
		#100 rstb = 1'b1;
		#100 csb = 1'b0;
		#20  mosi = data_mosi[15];
		#20 sck = 1'b1;
		#20 sck = 1'b0; mosi = data_mosi[14];
		#20 sck = 1'b1;
		#20 sck = 1'b0; mosi = data_mosi[13];
		#20 sck = 1'b1;
		#20 sck = 1'b0; mosi = data_mosi[12];
		#20 sck = 1'b1;
		#20 sck = 1'b0; mosi = data_mosi[11];
		#20 sck = 1'b1;
		#20 sck = 1'b0; mosi = data_mosi[10];
		#20 sck = 1'b1;
		#20 sck = 1'b0; mosi = data_mosi[9];
		#20 sck = 1'b1;
		#20 sck = 1'b0; mosi = data_mosi[8];
		#20 sck = 1'b1;
		#20 sck = 1'b0; mosi = data_mosi[7];
		#20 sck = 1'b1;
		#20 sck = 1'b0; mosi = data_mosi[6];
		#20 sck = 1'b1;
		#20 sck = 1'b0; mosi = data_mosi[5];
		#20 sck = 1'b1;
		#20 sck = 1'b0; mosi = data_mosi[4];
		#20 sck = 1'b1;
		#20 sck = 1'b0; mosi = data_mosi[3];
		#20 sck = 1'b1;
		#20 sck = 1'b0; mosi = data_mosi[2];
		#20 sck = 1'b1;
		#20 sck = 1'b0; mosi = data_mosi[1];
		#20 sck = 1'b1;
		#20 sck = 1'b0; mosi = data_mosi[0];
		#20 sck = 1'b1;
		#20 sck = 1'b0; mosi = data_mosi[0];
		#20 mosi = 1'b0;
		#20 csb = 1'b1;
		
		#100 csb = 1'b0;
		#20  mosi = data_mosi[15];
		#20 sck = 1'b1;
		#20 sck = 1'b0; mosi = data_mosi[14];
		#20 sck = 1'b1;
		#20 sck = 1'b0; mosi = data_mosi[13];
		#20 sck = 1'b1;
		#20 sck = 1'b0; mosi = data_mosi[12];
		#20 sck = 1'b1;
		#20 sck = 1'b0; mosi = data_mosi[11];
		#20 sck = 1'b1;
		#20 sck = 1'b0; mosi = data_mosi[10];
		#20 sck = 1'b1;
		#20 sck = 1'b0; mosi = data_mosi[9];
		#20 sck = 1'b1;
		#20 sck = 1'b0; mosi = data_mosi[8];
		#20 sck = 1'b1;
		#20 sck = 1'b0; mosi = data_mosi[7];
		#20 sck = 1'b1;
		#20 sck = 1'b0; mosi = data_mosi[6];
		#20 sck = 1'b1;
		#20 sck = 1'b0; mosi = data_mosi[5];
		#20 sck = 1'b1;
		#20 sck = 1'b0; mosi = data_mosi[4];
		#20 sck = 1'b1;
		#20 sck = 1'b0; mosi = data_mosi[3];
		#20 sck = 1'b1;
		#20 sck = 1'b0; mosi = data_mosi[2];
		#20 sck = 1'b1;
		#20 sck = 1'b0; mosi = ~data_mosi[1];
		#20 sck = 1'b1;
		#20 sck = 1'b0; mosi = data_mosi[0];
		#20 sck = 1'b1;
		#20 sck = 1'b0; mosi = data_mosi[0];
		#20 mosi = 1'b0;
		#20 csb = 1'b1;
		
	end

endmodule
