#include <iostream>
#include "TString.h"
#include "MakeJets.h"
#include "TChain.h"
#include "TFile.h"
#include "TTree.h"
#include "TROOT.h"
#include <string>
#include <iostream>
#include <fstream>

using namespace std ;

int main(int argc, char* argv[]){

	std::string jzslice(argv[1]);
	std::string data_chunk(argv[2]);

	TString JZSlice  = TString(jzslice.c_str());
	TString chunk    = TString(data_chunk.c_str());
	TString theLink;
	TString path = "/data/jmsardain/CalibPU/CombinedCalibPU/Dec2026/";

	if(JZSlice=="all"){
		// theLink = path + "MC20d_JZ*.root";
		theLink = path + "MC23a_JZ*.root";
	} else if(JZSlice=="JZ0"){
		theLink  = "/data/jmsardain/CalibPU/MC20d_JZ0_putagging_snapshot.root";
	} else if(JZSlice.Contains("data")){
		JZSlice = "data_" + chunk;
		// 2017 
		// theLink  = "/data/jmsardain/CalibPU/data/data_features_snapshot_"+chunk+".root";
		// 2022
		theLink  = "/data/jmsardain/CalibPU/Aug2026/data/data22_features_snapshot_"+chunk+".root";
	} else {
		std::cout << " Choose data or JZ*" << std::endl;
		return 0;
	}

	TString treeName = "ClusterTree";
	TChain * myChain = new TChain( treeName ) ;
	myChain->Add( theLink );
	cout << "my chain = " << myChain->GetEntries() << endl ;

	MakeJets * myAnalysis ;
	myAnalysis =  new MakeJets( myChain ) ;
	myAnalysis->Loop(JZSlice);
	
	return 0;

}
