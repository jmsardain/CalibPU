import math
import numpy as np
import pandas as pd
import uproot as ur
import datetime, os
from collections import defaultdict

from sklearn.preprocessing import  QuantileTransformer, StandardScaler
from sklearn.utils import class_weight
import argparse

from sklearn.model_selection import train_test_split
from sklearn import ensemble
import matplotlib.pyplot as plt
import uproot
import torch
from torch.utils.data import DataLoader, TensorDataset
from utils import *

parser = argparse.ArgumentParser(description='Perform signal injection test.')
parser.add_argument('--run',   dest='run',   type=str, default='', help='run2 or run3')
parser.add_argument('--train',    dest='train',    action='store_const', const=True, default=False, help='Train NN  (default: False)')
parser.add_argument('--test',     dest='test',     action='store_const', const=True, default=False, help='Test NN   (default: False)')
parser.add_argument('--merge',    dest='merge',    action='store_const', const=True, default=False, help='Append label and predictions to ROOT test file    (default: False)')
parser.add_argument('--ckpt',     dest='ckpt',     type=str, default='', help='ckpts to use')
parser.add_argument('--outdir',   dest='outdir',   type=str, default='', help='Directory with output is stored')
parser.add_argument('--calibFile',   dest='calibFile',   type=str, default='', help='Numpy array to calibration file')
# Gaussian-mixture transformer hyperparameters
parser.add_argument('--nmax', dest='nmax', type=int, default=1000000, help='Max number of entries to use for training (-1 = all)')
parser.add_argument('--nmix',       dest='nmix',       type=int,   default=3,    help='Number of Gaussians in the mixture')
parser.add_argument('--dmodel',     dest='dmodel',     type=int,   default=64,   help='Transformer embedding size')
parser.add_argument('--nheads',     dest='nheads',     type=int,   default=4,    help='Number of attention heads')
parser.add_argument('--nlayers',    dest='nlayers',    type=int,   default=3,    help='Number of transformer encoder layers')
parser.add_argument('--dff',        dest='dff',        type=int,   default=128,  help='Feed-forward size inside the encoder')
parser.add_argument('--dropout',    dest='dropout',    type=float, default=0.1,  help='Dropout')
parser.add_argument('--epochs',     dest='epochs',     type=int,   default=100,  help='Number of training epochs')
parser.add_argument('--lr',         dest='lr',         type=float, default=3e-4, help='Learning rate')
parser.add_argument('--batch',      dest='batch',      type=int,   default=2048, help='Batch size')
parser.add_argument('--prediction', dest='prediction', type=str,   default='mode', help="'mode' or 'mean' of the mixture")
args = parser.parse_args()

def build_model(n_features, device):
    return GaussianMixtureTransformer(
        device=device, dim_ipt=n_features, num_mixtures=args.nmix,
        d_model=args.dmodel, n_heads=args.nheads, n_layers=args.nlayers,
        dim_feedforward=args.dff, dropout=args.dropout,
    )


def main():


    dir_path = args.outdir
    os.makedirs(dir_path, exist_ok=True)

    path_to_train = '/data/jmsardain/CalibPU/Aug2026/MLInputs/HGMTransformer/dataset_'+args.run+'_train.npy'
    path_to_test  = '/data/jmsardain/CalibPU/Aug2026/MLInputs/HGMTransformer/dataset_'+args.run+'_test.npy'
 
    ### THIS IS TEMPORARY 
    # REMOVE_FEATURE = 'cluster_ENG_FRAC_EM'
    # REMOVE_IDX = feature_branches.index(REMOVE_FEATURE)
    # REMOVE_IDX = 5

    
    if args.train: 

        dataset_train = np.load(path_to_train, mmap_mode='r')
        if args.nmax > 0:
            dataset_train = dataset_train[:args.nmax]
        dataset_train = np.asarray(dataset_train)

        # file layout: [cluster_ENG_CALIB_TOT, y, 15 features]
        LABEL_COL, FEAT_START = 1, 2

        y_all = dataset_train[:, LABEL_COL]
        keep = (y_all != -999) & np.isfinite(y_all) & (y_all > 0)
        dataset_train = dataset_train[keep]

        
        n = len(dataset_train)
        ntrain = int(n * 0.8)
        train_data = dataset_train[:ntrain]
        val_data   = dataset_train[ntrain:]

        x_train = train_data[:, FEAT_START:]
        y_train = train_data[:, LABEL_COL]
        x_val   = val_data[:, FEAT_START:]
        y_val   = val_data[:, LABEL_COL]

        assert (y_train != -999).all() and (y_val != -999).all()
        print("x shape:", x_train.shape, " y range:", y_train.min(), y_train.max())
######## 

        # x_train = np.delete(x_train, REMOVE_IDX, axis=1)
        # x_val   = np.delete(x_val, REMOVE_IDX, axis=1)

        data_train = np.concatenate([x_train, y_train[:, None]], axis=-1)
        print(f"Training dataset size {y_train.shape[0]}")

        data_val = np.concatenate([x_val, y_val[:, None]], axis=-1)
        print(f"Validation dataset size {y_val.shape[0]}")
        
        ## Get DataLoaders
        train_dataset = TensorDataset(torch.tensor(x_train, dtype=torch.float32), torch.tensor(y_train, dtype=torch.float32))
        train_loader = DataLoader(train_dataset, batch_size=args.batch, shuffle=True)

        val_dataset = TensorDataset(torch.tensor(x_val, dtype=torch.float32), torch.tensor(y_val, dtype=torch.float32))
        val_loader = DataLoader(val_dataset, batch_size=args.batch, shuffle=False)


        device = torch.device("cuda" if torch.cuda.is_available() else "cpu")

        model = build_model(x_train.shape[1], device)
        model.to(device)
        print(f"Model has {sum(p.numel() for p in model.parameters() if p.requires_grad)} trainable parameters")

        optimizer = torch.optim.AdamW(model.parameters(), lr=args.lr, weight_decay=1e-5)
        scheduler = torch.optim.lr_scheduler.CosineAnnealingLR(optimizer, T_max=args.epochs)

        print('Start training')
        train_loss = []
        val_loss   = []

        model.to(device)
        best_val = float('inf')
        
        for epoch in range(args.epochs):
            print("Epoch:{}".format(epoch+1))
            train_loss.append(train_gm(train_loader, model, device, optimizer))
            val_loss.append(validate_gm(val_loader, model, device))
            scheduler.step()
            print('Epoch: {:03d}, LR: {:.2e}, Train NLL: {:.5f}, Val NLL: {:.5f}'.format(epoch+1, scheduler.get_last_lr()[0], train_loss[epoch], val_loss[epoch]))
            torch.save(model.state_dict(), dir_path+"/GMTransformer_e{:03d}".format(epoch+1) + "_losstrain{:.3f}".format(train_loss[epoch]) + "_lossval{:.3f}".format(val_loss[epoch]) + ".pt")
            if val_loss[epoch] < best_val:
                best_val = val_loss[epoch]
                torch.save(model.state_dict(), dir_path+"/GMTransformer_best.pt")


        metrics = pd.DataFrame({"Train_Loss":train_loss,"Val_Loss":val_loss})
        metrics.to_csv(dir_path+"/metrics.csv", index = False)

        return

    if args.test:
        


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

        dataset_test = np.load(path_to_test, mmap_mode='r')
        # if args.nmax > 0:
        #     dataset_test = dataset_test[:args.nmax]
        # dataset_test = np.asarray(dataset_test)
        
        x_test = dataset_test[:, 3:]
        y_test = dataset_test[:, 2]

        # x_test  = np.delete(x_test, REMOVE_IDX, axis=1)
        
        data_test = np.concatenate([x_test, y_test[:, None]], axis=-1)
        print(f"Test dataset size {y_test.shape[0]}")

        ## Get DataLoaders
        test_dataset = TensorDataset(torch.tensor(x_test, dtype=torch.float32), torch.tensor(y_test, dtype=torch.float32))
        test_loader = DataLoader(test_dataset, batch_size=1024, shuffle=False, pin_memory=True)

        device = torch.device("cuda" if torch.cuda.is_available() else "cpu")

        model = build_model(x_test.shape[1], device)
        model.load_state_dict(torch.load(args.ckpt, map_location=device))
        print(f'Loaded checkpoint {args.ckpt}')
        labels_test, preds, sigmas, mus, sigma2s, alphas = test_gm(test_loader, model, device, prediction=args.prediction)

        eventNumber                = dataset_test[:, 0]
        jetCnt                     = dataset_test[:, 1]
        # jetAreaE                   = dataset_test[:, 2]
        # jetAreaPt                  = dataset_test[:, 3]
        # jetRawE                    = dataset_test[:, 4]
        # jetRawPt                   = dataset_test[:, 5]
        # truthJetE                  = dataset_test[:, 6]
        # truthJetPt                 = dataset_test[:, 7]
        # jetCalE                    = dataset_test[:, 8]
        # jetCalPt                   = dataset_test[:, 9]
        # cluster_ENG_CALIB_TOT      = dataset_test[:, 10]
        # raw_clusterE               = dataset_test[:, 11]
        # raw_cluster_CENTER_LAMBDA  = dataset_test[:, 12]
        # raw_cluster_FIRST_ENG_DENS = dataset_test[:, 13]
        # raw_cluster_SECOND_TIME    = dataset_test[:, 14]
        # raw_cluster_SIGNIFICANCE   = dataset_test[:, 15]
        # raw_cluster_CENTER_MAG     = dataset_test[:, 16]
        # clusterPt                  = dataset_test[:, 17]

        Xfinal_out_only = np.column_stack([
                                eventNumber, jetCnt,
                                labels_test, preds, sigmas
                                ])

        np.save(dir_path+'/total_predictions_only.npy', Xfinal_out_only)
        branches = { 
            "eventNumber":                  Xfinal_out_only[:, 0].astype(np.int64),
            "jetCnt":                       Xfinal_out_only[:, 1].astype(np.int32),
            "r_e_calculated":               Xfinal_out_only[:, 2].astype(np.float32),
            "prediction":                   Xfinal_out_only[:, 3].astype(np.float32),
            "sigma":                        Xfinal_out_only[:, 4].astype(np.float32)
        }
        root_path = dir_path + "/total_predictions_only.root"
        with uproot.recreate(root_path) as f:
            f["JetTree"] = branches

        print("Saved ROOT file to:", root_path)

    if args.merge: 
        
        # Xfinal_out_only = np.load(dir_path+'/total_predictions_only.npy')
        Xfinal_out_only = np.load(dir_path+'/total_predictions_only.npy')
        # X_pu            = np.load("/data/jmsardain/CalibPU/datasets/pu/final_calib_output.npy")
        X_pu = np.load(args.calibFile) 

        infile = ''
        infile   = '/data/jmsardain/CalibPU/Aug2026/data/JetTree_all_test.root'
        outfile  = "./final_new.root"
        treename = "JetTree"  

        ## Pileup tagging output
        eventNumber_out  = Xfinal_out_only[:, 0].astype(np.int64)
        jetCnt_out       = Xfinal_out_only[:, 1].astype(np.int64)
        r_em             = Xfinal_out_only[:, 2].astype(np.float32)
        r_trans          = Xfinal_out_only[:, 3].astype(np.float32)
        sigma_trans      = Xfinal_out_only[:, 4].astype(np.float32)
        print(f" NClusters : {len(eventNumber_out)}")

        # ## calibration output (it's a structured array, so we need to access the fields by name)
        eventNumber_pu = X_pu["eventNumber"].astype(np.int64)
        jetCnt_pu      = X_pu["jetCnt"].astype(np.int64)
        r_e_calc       = X_pu["r_e_calculated"].astype(np.float32)
        pred_resp      = X_pu["predicted_response"].astype(np.float32)
        err_resp       = X_pu["error_on_response"].astype(np.float32)
        print(f" NClusters : {len(eventNumber_pu)}")


        if len(eventNumber_out) != len(eventNumber_pu):
            raise ValueError("pu and calibration are not of the same length!!")

        jet_map_label = defaultdict(list)
        jet_map_pred  = defaultdict(list)
        jet_map_sigma  = defaultdict(list)
        
        jet_map_re   = defaultdict(list)
        jet_map_predresp = defaultdict(list)
        jet_map_err  = defaultdict(list)
        print("I am here 1")

        ## build maps 
        for e, j, l, p, s in zip(eventNumber_out, jetCnt_out, r_em, r_trans, sigma_trans):
            jet_map_label[(e,j)].append(l)
            jet_map_pred[(e,j)].append(p)
            jet_map_sigma[(e,j)].append(s)
        
        for e, j, r, pr, er in zip(eventNumber_pu, jetCnt_pu, r_e_calc, pred_resp, err_resp):
            key = (e, j)
            jet_map_re[key].append(r)
            jet_map_predresp[key].append(pr)
            jet_map_err[key].append(er)

        print("I am here 2")
        # convert to numpy arrays
        for k in jet_map_label:
            jet_map_label[k] = np.array(jet_map_label[k], dtype=np.float32)
            jet_map_pred[k]  = np.array(jet_map_pred[k], dtype=np.float32)
            jet_map_sigma[k] = np.array(jet_map_sigma[k], dtype=np.float32)
        for k in jet_map_re:
            jet_map_re[k]       = np.array(jet_map_re[k], dtype=np.float32)
            jet_map_predresp[k] = np.array(jet_map_predresp[k], dtype=np.float32)
            jet_map_err[k]      = np.array(jet_map_err[k], dtype=np.float32)

        print("I am here 3")
        with uproot.open(infile) as f:
            tree = f[treename]
            arrays = tree.arrays(library="np") 

        eventNumber = arrays["eventNumber"]
        jetCnt      = arrays["jetCnt"]

        labels_branch = np.empty(len(eventNumber), dtype=object)
        nodes_branch  = np.empty(len(eventNumber), dtype=object)
        sigma_branch  = np.empty(len(eventNumber), dtype=object)
        
        re_branch   = np.empty(len(eventNumber), dtype=object)
        predr_branch = np.empty(len(eventNumber), dtype=object)
        err_branch  = np.empty(len(eventNumber), dtype=object)

        print("I am here 4")
        for i, (e,j) in enumerate(zip(eventNumber, jetCnt)):
            key = (int(e), int(j))
            labels_branch[i] = jet_map_label[key]
            nodes_branch[i]  = jet_map_pred[key]
            sigma_branch[i]  = jet_map_sigma[key]
            re_branch[i]     = jet_map_re[key]
            predr_branch[i]  = jet_map_predresp[key]
            err_branch[i]    = jet_map_err[key]

        arrays["r_e_calculated"] = labels_branch
        arrays["r_transHGM"]   = nodes_branch
        arrays["sigma_transHGM"]       = sigma_branch
        arrays["r_e_calculated_1"]     = re_branch
        arrays["r_dnnHGM"] = predr_branch
        arrays["sigma_dnnHGM"]  = err_branch

        print("I am here 5")
        with uproot.recreate(outfile) as f:
            f[treename] = arrays

        return 


# Main function call.
if __name__ == '__main__':
    main()
    pass

