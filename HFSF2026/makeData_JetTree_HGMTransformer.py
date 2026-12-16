import numpy as np
import pandas as pd
import uproot
import os
import torch
from torch_geometric.data import Data
from torch.utils.data import TensorDataset, DataLoader
import pickle
import networkx as nx
from sklearn.model_selection import train_test_split
import argparse
import uproot
import awkward as ak
import numpy as np


def transform(variable):
    '''
    Derived from train data sample, it should be used to transform train AND test ! 
    '''
    mean, std = 0, 0
    if variable=="clusterE": mean, std =  0.515713 , 1.69164
    if variable=="cluster_CENTER_LAMBDA": mean, std =  5.32953 , 1.14798
    if variable=="cluster_FIRST_ENG_DENS": mean, std =  -14.4064 , 1.43416
    if variable=="cluster_SECOND_TIME": mean, std =  -1.65613 , 7.00348
    if variable=="cluster_SIGNIFICANCE": mean, std =  1.42644 , 1.24784
    if variable=="cluster_CENTER_MAG": mean, std =  7.86581 , 0.360147

    return [mean, std] 


def transform_fromCalib_mc20d(variable):
    '''
    Taken from Isabel's code: https://gitlab.cern.ch/issainzs/nn-topocluster-calibration/-/blob/master/dnn-hgm/configs/config_hgm_mc20.yaml?ref_type=heads
    '''
    mean, std = 0, 0
    if variable=="clusterE":                 mean, std =  0.6347346839702431 , 0.7385571482973289
    if variable=="clusterEta":               mean, std =  0.010181442396798685, 1.0730789413750401
    if variable=="cluster_SIGNIFICANCE":     mean, std =  0.8866835528437869, 0.5548024471260036
    if variable=="cluster_time":             mean, std =  256.52423095703125, 0
    if variable=="cluster_SECOND_TIME":      mean, std =  -0.8385087991536135, 3.5133484230525402 
    if variable=="cluster_CENTER_LAMBDA":    mean, std =  2.454458464238727, 0.455548085569537
    if variable=="cluster_CENTER_MAG":       mean, std =  2901.331867871424, 1056.6397559178897
    if variable=="cluster_ENG_FRAC_EM_INCL": mean, std =  -2882.9208984375, 15179.9755859375
    if variable=="cluster_FIRST_ENG_DENS":   mean, std =  -6.154656057568099, 0.6910824492265635
    if variable=="cluster_LONGITUDINAL":     mean, std =  0.7223626116469644, 0.20625686889852246
    if variable=="cluster_LATERAL":          mean, std =  0.7833833900325896, 0.18259941395116977
    if variable=="cluster_PTD":              mean, std =  0.34957693080870894, 0.14286381130028875
    if variable=="cluster_ISOLATION":        mean, std =  0.6027900102955646, 0.2512761803141686
    if variable=="nPrimVtx":                 mean, std =  20.90668211764706, 7.262609335567245
    if variable=="avgMu":                    mean, std =  34.505480862450824, 12.350157368609814
    return [mean, std] 

def transform_fromCalib_mc23a(variable):
    '''
    Taken from Isabel's code: https://gitlab.cern.ch/issainzs/nn-topocluster-calibration/-/blob/master/dnn-hgm/configs/config_hgm_mc20.yaml?ref_type=heads
    '''
    mean, std = 0, 0
    if variable=="clusterE":                 mean, std =  0.5766209774423007, 0.6339320738741636
    if variable=="clusterEta":               mean, std =  0.007599881823824373, 1.1447404342370562
    if variable=="cluster_SIGNIFICANCE":     mean, std =  0.7883709531312437, 0.7883709531312437
    if variable=="cluster_time":             mean, std =  256.52423095703125, 0
    if variable=="cluster_SECOND_TIME":      mean, std =  0.40680159158553814, 2.435533633931277
    if variable=="cluster_CENTER_LAMBDA":    mean, std =  2.430847993361648, 0.4515173263914026
    if variable=="cluster_CENTER_MAG":       mean, std =  2994.807292010656, 1074.3775155747257
    if variable=="cluster_ENG_FRAC_EM_INCL": mean, std =  -1123.34521484375, 19768.548828125
    if variable=="cluster_FIRST_ENG_DENS":   mean, std =  -6.140204666325937, 0.6693527371070433
    if variable=="cluster_LONGITUDINAL":     mean, std =  0.7185987759662663, 0.20238991143119345 
    if variable=="cluster_LATERAL":          mean, std =  0.775975650415203, 0.18266410782555784
    if variable=="cluster_PTD":              mean, std =  0.3540573500181857, 0.1400028164349145
    if variable=="cluster_ISOLATION":        mean, std =  0.6706663459991491, 0.23618198196980586
    if variable=="nPrimVtx":                 mean, std =  28.834555764705883, 8.28773220767808 
    if variable=="avgMu":                    mean, std =  50.24665173830045, 13.864408496482337  
    return [mean, std] 



def apply_save_log(x):

    #########
    epsilon = 1e-10
    #########

    minimum = x.min()
    if x.min() <= 0:
        x = x - x.min() + epsilon
    else:
        minimum = 0
        epsilon = 0

    return np.log(x)


def main():

    parser = argparse.ArgumentParser(description='ROOT file to run on')
    parser.add_argument('--run',   dest='run',   type=str, default='', help='run2 or run3')
    parser.add_argument('--step',   dest='step',   type=str, default='', help='train or test')
    parser.add_argument('--isdata',     dest='isdata',     action='store_const', const=True, default=False, help='Get data numpy arrays   (default: False)')
    parser.add_argument('--chunk',   dest='chunk',   type=str, default='', help='Data chunk')
    args = parser.parse_args()



    feature_branches = [
        'clusterE',  ## 0 
        'clusterEta', ## 1
        'cluster_SIGNIFICANCE', ## 2
        'cluster_time', ## 3
        'cluster_SECOND_TIME', ## 4
        'cluster_CENTER_LAMBDA', ## 5
        'cluster_CENTER_MAG', ## 6
        'cluster_ENG_FRAC_EM_INCL', ## 7
        'cluster_FIRST_ENG_DENS', ## 8
        'cluster_LONGITUDINAL', ## 9
        'cluster_LATERAL', ## 10
        'cluster_PTD', ## 11
        'cluster_ISOLATION', ## 12 
        'nPrimVtx', ## 13
        'avgMu', ## 14
    ]


    

    label_branch = "r_e_calculated" 
    tree_name = "JetTree"
    path_to_file = ''
    
    ## THE DIFFERENCE IS SUBTLE IN THE PATH, RUN2 IS IN datasets/pu/ WHILE RUN3 IS IN Aug2026/data/
    if args.run == "run2":
        path_to_file = '/data/jmsardain/CalibPU/datasets/pu/JetTree_all_'+args.step+'.root'
    if args.run == "run3":
        path_to_file = '/data/jmsardain/CalibPU/Aug2026/data/JetTree_all_'+args.step+'.root'


    with uproot.open(path_to_file) as f:
        tree = f[tree_name]
        if args.step == "train":
            features = tree.arrays(feature_branches + [label_branch, "cluster_ENG_CALIB_TOT"], library="ak")
        if args.step == "test":
            features = tree.arrays(feature_branches + [
                                                        label_branch, 
                                                        "eventNumber", "jetCnt",
                                                        "jetAreaE", "jetAreaPt",
                                                        "jetRawE", "jetRawPt",
                                                        "truthJetE", "truthJetPt",
                                                        "jetCalE", "jetCalPt",
                                                        "cluster_ENG_CALIB_TOT",
                                                        "clusterPt",
                                                     ], 
                                    library="ak")

    nclus = ak.to_numpy(ak.num(features["clusterE"]))

    X_list = []
    for feat in feature_branches:
        X_list.append(ak.to_numpy(ak.flatten(features[feat])))

    X = np.stack(X_list, axis=1)


    y = ak.to_numpy(ak.flatten(features[label_branch]))
    cluster_ENG_CALIB_TOT = ak.to_numpy(ak.flatten(features["cluster_ENG_CALIB_TOT"]))
    clusterE = ak.to_numpy(ak.flatten(features["clusterE"]))
    cluster_FIRST_ENG_DENS = ak.to_numpy(ak.flatten(features["cluster_FIRST_ENG_DENS"]))
    cluster_CENTER_LAMBDA = ak.to_numpy(ak.flatten(features["cluster_CENTER_LAMBDA"]))

    # raw values (X is not transformed yet here)
    good = ((cluster_ENG_CALIB_TOT > 0.3) &
            (clusterE > 0) &    # clusterE
            (cluster_FIRST_ENG_DENS > 0) &    # cluster_FIRST_ENG_DENS
            (cluster_CENTER_LAMBDA > 0))     # cluster_CENTER_LAMBDA
    y = np.log(y, out=np.full_like(y, -999.0), where=good)

    
    feature_branches = [
        'clusterE',  ## 0 
        'clusterEta', ## 1
        'cluster_SIGNIFICANCE', ## 2
        'cluster_time', ## 3
        'cluster_SECOND_TIME', ## 4
        'cluster_CENTER_LAMBDA', ## 5
        'cluster_CENTER_MAG', ## 6
        'cluster_ENG_FRAC_EM_INCL', ## 7
        'cluster_FIRST_ENG_DENS', ## 8
        'cluster_LONGITUDINAL', ## 9
        'cluster_LATERAL', ## 10
        'cluster_PTD', ## 11
        'cluster_ISOLATION', ## 12 
        'nPrimVtx', ## 13
        'avgMu', ## 14
    ]

    if args.step == "test":
        raw_clusterE               = X[:, 0].copy()
        raw_cluster_SIGNIFICANCE   = X[:, 2].copy()
        raw_cluster_SECOND_TIME    = X[:, 4].copy()
        raw_cluster_CENTER_LAMBDA  = X[:, 5].copy()
        raw_cluster_CENTER_MAG     = X[:, 6].copy()
        raw_cluster_FIRST_ENG_DENS = X[:, 8].copy()
        
        if not args.isdata: 
            cluster_ENG_CALIB_TOT      = ak.to_numpy(ak.flatten(features["cluster_ENG_CALIB_TOT"]))
            clusterPt                  = ak.to_numpy(ak.flatten(features["clusterPt"]))

    if args.run == "run2":
        transform_fromCalib = transform_fromCalib_mc20d
    elif args.run == "run3":
        transform_fromCalib = transform_fromCalib_mc23a
    else:
        raise ValueError(f"Unknown run: {args.run}")

    #### Transform 
    # clusterE, LogTenStandard
    X[:,0] = (apply_save_log(X[:,0]) - transform_fromCalib("clusterE")[0]) / transform_fromCalib("clusterE")[1]
    ## clusterEta, Standard
    X[:,1] = (X[:,1] - transform_fromCalib("clusterEta")[0]) / transform_fromCalib("clusterEta")[1]
    ## cluster_SIGNIFICANCE, LogTenStandard
    X[:,2] = (apply_save_log(X[:,2]) - transform_fromCalib("cluster_SIGNIFICANCE")[0]) / transform_fromCalib("cluster_SIGNIFICANCE")[1]
    ## cluster_time, MaxAbsolute is just x = x / max(x) and max(x) is stored
    X[:,3] = (X[:,3] / transform_fromCalib("cluster_time")[0])
    ## cluster_SECOND_TIME, LogTenStandard
    X[:,4] = (apply_save_log(X[:,4]) - transform_fromCalib("cluster_SECOND_TIME")[0]) / transform_fromCalib("cluster_SECOND_TIME")[1]
    ## cluster_CENTER_LAMBDA, LogTenStandard
    X[:,5] = (apply_save_log(X[:,5]) - transform_fromCalib("cluster_CENTER_LAMBDA")[0]) / transform_fromCalib("cluster_CENTER_LAMBDA")[1]
    ## cluster_CENTER_MAG, Standard
    X[:,6] = (X[:,6] - transform_fromCalib("cluster_CENTER_MAG")[0]) / transform_fromCalib("cluster_CENTER_MAG")[1]
    ## cluster_ENG_FRAC_EM_INCL, MinMaxNorm
    X[:,7] = (X[:,7] -  transform_fromCalib("cluster_ENG_FRAC_EM_INCL")[0]) / (X[:,7] - transform_fromCalib("cluster_ENG_FRAC_EM_INCL")[1])
    ## cluster_FIRST_ENG_DENS, LogTenStandard
    X[:,8] = (apply_save_log(X[:,8]) - transform_fromCalib("cluster_FIRST_ENG_DENS")[0]) / transform_fromCalib("cluster_FIRST_ENG_DENS")[1]
    ## cluster_LONGITUDINAL, Standard
    X[:,9] = (X[:,9] - transform_fromCalib("cluster_LONGITUDINAL")[0]) / transform_fromCalib("cluster_LONGITUDINAL")[1]
    ## cluster_LATERAL, Standard
    X[:,10] = (X[:,10] - transform_fromCalib("cluster_LATERAL")[0]) / transform_fromCalib("cluster_LATERAL")[1]
    ## cluster_PTD, Standard
    X[:,11] = (X[:,11] - transform_fromCalib("cluster_PTD")[0]) / transform_fromCalib("cluster_PTD")[1]
    ## cluster_ISOLATION, Standard
    X[:,12] = (X[:,12] - transform_fromCalib("cluster_ISOLATION")[0]) / transform_fromCalib("cluster_ISOLATION")[1]
    ## nPrimVtx, Standard
    X[:,13] = (X[:,13] - transform_fromCalib("nPrimVtx")[0]) / transform_fromCalib("nPrimVtx")[1]
    ## avgMu, Standard
    X[:,14] = (X[:,14] - transform_fromCalib("avgMu")[0]) / transform_fromCalib("avgMu")[1]

    


    if args.step == "train":
        Xfinal = np.column_stack([cluster_ENG_CALIB_TOT, y, X])
        if args.run == "run2": 
            np.save("/data/jmsardain/CalibPU/Aug2026/MLInputs/HGMTransformer/dataset_run2_"+args.step+".npy", Xfinal)
        elif args.run == "run3": 
            np.save("/data/jmsardain/CalibPU/Aug2026/MLInputs/HGMTransformer/dataset_run3_"+args.step+".npy", Xfinal)
        else:
            raise ValueError(f"saving training stage. Unknown run: {args.run}")


    if args.step == "test":
        
        ## add jet-level variables
        eventNumber = np.repeat(ak.to_numpy(features["eventNumber"]), nclus)
        jetCnt      = np.repeat(ak.to_numpy(features["jetCnt"]), nclus)
        jetAreaE    = np.repeat(ak.to_numpy(features["jetAreaE"]), nclus)
        jetAreaPt   = np.repeat(ak.to_numpy(features["jetAreaPt"]), nclus)
        jetRawE     = np.repeat(ak.to_numpy(features["jetRawE"]), nclus)
        jetRawPt    = np.repeat(ak.to_numpy(features["jetRawPt"]), nclus)
        truthJetE   = np.repeat(ak.to_numpy(features["truthJetE"]), nclus)
        truthJetPt  = np.repeat(ak.to_numpy(features["truthJetPt"]), nclus)
        jetCalE     = np.repeat(ak.to_numpy(features["jetCalE"]), nclus)
        jetCalPt    = np.repeat(ak.to_numpy(features["jetCalPt"]), nclus)
        ## add cluster level variables 

        Xfinal = np.column_stack([
                                eventNumber, jetCnt, 
                                # jetAreaE, jetAreaPt, 
                                # jetRawE, jetRawPt, truthJetE, truthJetPt, jetCalE, jetCalPt, 
                                # cluster_ENG_CALIB_TOT,
                                # raw_clusterE, raw_cluster_CENTER_LAMBDA, raw_cluster_FIRST_ENG_DENS, raw_cluster_SECOND_TIME, raw_cluster_SIGNIFICANCE, raw_cluster_CENTER_MAG,
                                # clusterPt,
                                y, X
                                ])
        
        if args.run == "run2": 
            np.save("/data/jmsardain/CalibPU/Aug2026/MLInputs/HGMTransformer/dataset_run2_"+args.step+".npy", Xfinal)
        elif args.run == "run3":
            np.save("/data/jmsardain/CalibPU/Aug2026/MLInputs/HGMTransformer/dataset_run3_"+args.step+".npy", Xfinal)
        else:
            raise ValueError(f"saving testing stage. Unknown run: {args.run}")

    return



# Main function call.
if __name__ == '__main__':
    main()
    pass
