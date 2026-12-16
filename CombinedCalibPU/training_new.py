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
from utils_new import *
from model import GaussianMixtureDNN

parser = argparse.ArgumentParser(description='Perform signal injection test.')
parser.add_argument('--train',    dest='train',    action='store_const', const=True, default=False, help='Train NN  (default: False)')
parser.add_argument('--test',     dest='test',     action='store_const', const=True, default=False, help='Test NN   (default: False)')
parser.add_argument('--merge',    dest='merge',    action='store_const', const=True, default=False, help='Append label and predictions to ROOT test file    (default: False)')
parser.add_argument('--ckpt',     dest='ckpt',     type=str, default='', help='ckpts to use')
parser.add_argument('--outdir',   dest='outdir',   type=str, default='', help='Directory with output is stored')
parser.add_argument('--calibFile',   dest='calibFile',   type=str, default='', help='Numpy array to calibration file')
parser.add_argument('--epochs',   dest='epochs',   type=int,   default=100,  help='Number of training epochs')
parser.add_argument('--batch',    dest='batch',    type=int,   default=1024, help='Batch size')
parser.add_argument('--lr',       dest='lr',       type=float, default=1e-4, help='Learning rate (shared optimizer)')
parser.add_argument('--w_tag',    dest='w_tag',    type=float, default=1.0,  help='Weight of the PU (MSE) loss in the total loss')
parser.add_argument('--w_calib',  dest='w_calib',  type=float, default=1.0,  help='Weight of the calibration (GM NLL) loss in the total loss')
parser.add_argument('--couple',   dest='couple',   action='store_true',      help='Feed predicted f_HS as an extra input to the calibration model')
parser.add_argument('--prediction', dest='prediction', type=str, default='mode', choices=['mode', 'mean'], help='GM point estimate used at test time')
args = parser.parse_args()


def main():


    dir_path = args.outdir
    os.makedirs(dir_path, exist_ok=True)

    path_to_train = '/data/jmsardain/CalibPU/CombinedCalibPU/Dec2026/dataset_run3_train.npy'
    path_to_test  = '/data/jmsardain/CalibPU/CombinedCalibPU/Dec2026/dataset_run3_test.npy'
 
    ### THIS IS TEMPORARY 
    # REMOVE_FEATURE = 'cluster_ENG_FRAC_EM'
    # REMOVE_IDX = feature_branches.index(REMOVE_FEATURE)
    # REMOVE_IDX = 5

    
    if args.train: 

        dataset_train = np.load(path_to_train)
        LABEL_TAG, LABEL_CALIB, FEAT_START = 0, 1, 2
        
        n = len(dataset_train)
        ntrain = int(n * 0.8)
        train_data = dataset_train[:ntrain]
        val_data   = dataset_train[ntrain:]

        x_train = train_data[:, FEAT_START:]
        x_val   = val_data[:, FEAT_START:]
        
        y_train_tag   = train_data[:, LABEL_TAG]
        y_train_calib = train_data[:, LABEL_CALIB]
        y_val_tag     = val_data[:, LABEL_TAG]
        y_val_calib   = val_data[:, LABEL_CALIB]

    
        # data_train = np.concatenate([x_train, y_train_tag[:, None], y_train_calib[:, None]], axis=-1)
        print(f"Training dataset size {y_train_tag.shape[0]}")

        # data_val = np.concatenate([x_val, y_val_tag[:, None], y_val_calib[:, None]], axis=-1)
        print(f"Validation dataset size {y_val_tag.shape[0]}")
        
        ## Get DataLoaders
        train_dataset = TensorDataset(torch.tensor(x_train, dtype=torch.float32), torch.tensor(y_train_tag, dtype=torch.float32), torch.tensor(y_train_calib, dtype=torch.float32))
        train_loader = DataLoader(train_dataset, batch_size=args.batch, shuffle=True)

        val_dataset = TensorDataset(torch.tensor(x_val, dtype=torch.float32), torch.tensor(y_val_tag, dtype=torch.float32), torch.tensor(y_val_calib, dtype=torch.float32))
        val_loader = DataLoader(val_dataset, batch_size=args.batch, shuffle=False)


        device = torch.device("cuda" if torch.cuda.is_available() else "cpu")

        ## model for pile-up tagging: predicts f_HS = E^{DigiHSTruth} / E^{EM}
        model_tag = PUMitigationModel(x_train.shape[1]).to(device)

        ## model for calibration: Gaussian mixture on R^{EM}
        layers = [ 64, 64, 64, 64 ]
        num_mixtures = 3
        dim_calib_in = x_train.shape[1] + (1 if args.couple else 0)
        model_calib = GaussianMixtureDNN(device, layers, dim_calib_in, num_mixtures, activation="relu").to(device)

        n_tag   = sum(p.numel() for p in model_tag.parameters()   if p.requires_grad)
        n_calib = sum(p.numel() for p in model_calib.parameters() if p.requires_grad)
        print(f"Trainable params: tag {n_tag}, calib {n_calib}")

        ## one optimizer over both models, since we minimise loss_tag + loss_calib
        optimizer = torch.optim.Adam(list(model_tag.parameters()) + list(model_calib.parameters()), lr=args.lr)

        loss_kw = dict(w_tag=args.w_tag, w_calib=args.w_calib, couple=args.couple)

        print('Start training')
        history = defaultdict(list)
        best_val = float('inf')

        for epoch in range(args.epochs):
            trn = train_combined(train_loader, model_tag, model_calib, device, optimizer, **loss_kw)
            val = validate_combined(val_loader, model_tag, model_calib, device, **loss_kw)

            for k in ("total", "tag", "calib"):
                history[f"Train_{k}"].append(trn[k])
                history[f"Val_{k}"].append(val[k])

            print('Epoch {:03d} | Train: total {:.5f}  tag(MSE) {:.6f}  calib(NLL) {:.5f} | '
                  'Val: total {:.5f}  tag(MSE) {:.6f}  calib(NLL) {:.5f}'.format(
                      epoch+1, trn["total"], trn["tag"], trn["calib"],
                      val["total"], val["tag"], val["calib"]))

            ckpt = {
                "epoch": epoch+1,
                "model_tag": model_tag.state_dict(),
                "model_calib": model_calib.state_dict(),
                "optimizer": optimizer.state_dict(),
                "couple": args.couple,
                "num_mixtures": num_mixtures,
                "layers": layers,
            }
            torch.save(ckpt, dir_path + "/Combined_e{:03d}_losstrain{:.3f}_lossval{:.3f}.pt".format(
                epoch+1, trn["total"], val["total"]))
            if val["total"] < best_val:
                best_val = val["total"]
                torch.save(ckpt, dir_path + "/Combined_best.pt")

        metrics = pd.DataFrame(history)
        metrics.to_csv(dir_path+"/metrics.csv", index = False)

        return

    if args.test:
    

        dataset_test = np.load(path_to_test)

        x_test       = dataset_test[:, 4:]
        y_test_tag   = dataset_test[:, 2]
        y_test_calib = dataset_test[:, 3]
        
        print(f"Test dataset size {y_test_tag.shape[0]}")

        test_dataset = TensorDataset(torch.tensor(x_test, dtype=torch.float32),
                                     torch.tensor(y_test_tag, dtype=torch.float32),
                                     torch.tensor(y_test_calib, dtype=torch.float32))
        test_loader = DataLoader(test_dataset, batch_size=1024, shuffle=False, pin_memory=True)

        device = torch.device("cuda" if torch.cuda.is_available() else "cpu")

        ## rebuild both models from what was stored in the checkpoint
        ckpt   = torch.load(args.ckpt, map_location=device)
        couple = ckpt["couple"]
        model_tag   = PUMitigationModel(x_test.shape[1]).to(device)
        model_calib = GaussianMixtureDNN(device, ckpt["layers"], x_test.shape[1] + (1 if couple else 0),
                                         ckpt["num_mixtures"], activation="relu").to(device)
        model_tag.load_state_dict(ckpt["model_tag"])
        model_calib.load_state_dict(ckpt["model_calib"])
        print(f'Loaded checkpoint {args.ckpt} (epoch {ckpt["epoch"]}, couple={couple})')

        res = test_combined(test_loader, model_tag, model_calib, device,
                            couple=couple, prediction=args.prediction)

        eventNumber = np.asarray(dataset_test[:, 0])
        jetCnt      = np.asarray(dataset_test[:, 1])


        Xfinal_out_only = np.column_stack([
            eventNumber, jetCnt,
            res["calib_true"], res["calib_pred"], res["sigma"],
            res["tag_true"], res["tag_pred"],
        ])
        np.save(dir_path+'/total_predictions_only.npy', Xfinal_out_only)

        branches = {
            "eventNumber":    Xfinal_out_only[:, 0].astype(np.int64),
            "jetCnt":         Xfinal_out_only[:, 1].astype(np.int32),
            "calib_true":     Xfinal_out_only[:, 2].astype(np.float32),
            "calib_pred":     Xfinal_out_only[:, 3].astype(np.float32),
            "sigma":          Xfinal_out_only[:, 4].astype(np.float32),
            "fhs_true":       Xfinal_out_only[:, 5].astype(np.float32),
            "fhs_pred":       Xfinal_out_only[:, 6].astype(np.float32),
        }
        root_path = dir_path + "/total_predictions_only.root"
        with uproot.recreate(root_path) as f:
            f["JetTree"] = branches
        print("Saved ROOT file to:", root_path)

    if args.merge: 
        

        Xfinal_out_only = np.load(dir_path+'/total_predictions_only.npy')

        infile = ''
        infile   = '/data/jmsardain/CalibPU/CombinedCalibPU/Dec2026/JetTree_all_test.root'
        outfile  = dir_path+"/final_new.root"
        treename = "JetTree"  

        ## combined training/testing output
        eventNumber_out  = Xfinal_out_only[:, 0].astype(np.int64)
        jetCnt_out       = Xfinal_out_only[:, 1].astype(np.int64)
        calib_true       = Xfinal_out_only[:, 2].astype(np.float32)
        calib_pred       = Xfinal_out_only[:, 3].astype(np.float32)
        sigma            = Xfinal_out_only[:, 4].astype(np.float32)
        fhs_true         = Xfinal_out_only[:, 5].astype(np.float32)
        fhs_pred         = Xfinal_out_only[:, 6].astype(np.float32)
        print(f" NClusters : {len(eventNumber_out)}")



        jet_map_calib_true  = defaultdict(list)
        jet_map_calib_pred  = defaultdict(list)
        jet_map_sigma       = defaultdict(list)
        jet_map_fhs_true    = defaultdict(list)
        jet_map_fhs_pred    = defaultdict(list)

        

        ## build maps 
        for e, j, ct, cp, s, ft, fp in zip(eventNumber_out, jetCnt_out, calib_true, calib_pred, sigma, fhs_true, fhs_pred):
            jet_map_calib_true[(e,j)].append(ct)
            jet_map_calib_pred[(e,j)].append(cp)
            jet_map_sigma[(e,j)].append(s)
            jet_map_fhs_true[(e,j)].append(ft)
            jet_map_fhs_pred[(e,j)].append(fp)

        
        for k in jet_map_calib_true:
            jet_map_calib_true[k] = np.array(jet_map_calib_true[k], dtype=np.float32)
            jet_map_calib_pred[k]  = np.array(jet_map_calib_pred[k], dtype=np.float32)
            jet_map_sigma[k] = np.array(jet_map_sigma[k], dtype=np.float32)
            jet_map_fhs_true[k] = np.array(jet_map_fhs_true[k], dtype=np.float32)
            jet_map_fhs_pred[k] = np.array(jet_map_fhs_pred[k], dtype=np.float32)

        print("I am here 3")
        with uproot.open(infile) as f:
            tree = f[treename]
            arrays = tree.arrays(library="np") 

        eventNumber = arrays["eventNumber"]
        jetCnt      = arrays["jetCnt"]

        calib_true_branch = np.empty(len(eventNumber), dtype=object)
        calib_pred_branch  = np.empty(len(eventNumber), dtype=object)
        sigma_branch  = np.empty(len(eventNumber), dtype=object)
        fhs_true_branch  = np.empty(len(eventNumber), dtype=object)
        fhs_pred_branch  = np.empty(len(eventNumber), dtype=object)
        
        print("I am here 4")
        for i, (e,j) in enumerate(zip(eventNumber, jetCnt)):
            key = (int(e), int(j))
            calib_true_branch[i] = jet_map_calib_true[key]
            calib_pred_branch[i] = jet_map_calib_pred[key]
            sigma_branch[i]      = jet_map_sigma[key]
            fhs_true_branch[i]   = jet_map_fhs_true[key]
            fhs_pred_branch[i]   = jet_map_fhs_pred[key]


        arrays["calib_true"] = calib_true_branch
        arrays["calib_pred"] = calib_pred_branch
        arrays["sigma"]      = sigma_branch
        arrays["fhs_true"]   = fhs_true_branch
        arrays["fhs_pred"]   = fhs_pred_branch


        print("I am here 5")
        with uproot.recreate(outfile) as f:
            f[treename] = arrays

        return 


# Main function call.
if __name__ == '__main__':
    main()
    pass