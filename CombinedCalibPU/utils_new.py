import math
import numpy as np
import torch
import torch.nn as nn
import torch.nn.functional as F
import pandas as pd

from model import GaussianMixtureDNN

class PUMitigationModel(nn.Module):
    def __init__(self, input_size):
        super(PUMitigationModel, self).__init__()
        self.flatten = nn.Flatten()
        self.fc1 = nn.Linear(input_size, 256)
        self.fc2 = nn.Linear(256, 128)
        self.fc3 = nn.Linear(128, 64)
        self.fc4 = nn.Linear(64, 64)
        self.fc5 = nn.Linear(64, 1)
        # self.sigmoid = nn.Sigmoid()
        self.out_act = nn.ReLU()

    def forward(self, x):
        x = self.flatten(x)
        x = F.relu(self.fc1(x))
        x = F.relu(self.fc2(x))
        x = F.relu(self.fc3(x))
        x = F.relu(self.fc4(x))
        # x = self.sigmoid(self.fc5(x))
        x = self.out_act(self.fc5(x))

        return x

def forward_combined(x, model_tag, model_calib, couple=False):
    """
    Run both models on the same cluster features.

    Returns
      y_batch_tag   : [B, 1]  predicted f_HS (PU model, sigmoid output)
      y_batch_calib : [B]     predicted response (mean of the Gaussian mixture)
      gm_params     : (mus, log_sigma2s, alphas), each [B, num_mixtures]
    If couple=True, the predicted f_HS is appended to the calibration inputs,
    so the calib model sees the PU-model estimate (gradients flow through it).
    """
    y_batch_tag = model_tag(x)
    x_calib = torch.cat([x, y_batch_tag], dim=1) if couple else x
    mus, log_sigma2s, alphas = model_calib(x_calib)
    # mixture mean is cheap; the mode (model_calib.modes()) needs a 1000-point grid scan,
    # so keep that for evaluation only
    y_batch_calib = torch.sum(alphas * mus, dim=-1)
    return y_batch_tag, y_batch_calib, (mus, log_sigma2s, alphas)


def combined_loss(x, y_tag, y_calib, model_tag, model_calib, w_tag=1.0, w_calib=1.0, couple=False):
    """
    loss_tag   : MSE between predicted and true f_HS
    loss_calib : Gaussian-mixture NLL defined in model.py (same as GaussianMixtureDNN.neg_log_likelihood,
                 but reusing the forward pass above instead of running the network twice)
    loss_total : w_tag*loss_tag + w_calib*loss_calib
    """
    y_batch_tag, y_batch_calib, (mus, log_sigma2s, alphas) = forward_combined(x, model_tag, model_calib, couple)

    loss_tag = F.mse_loss(y_batch_tag, y_tag.view(-1, 1))
    loss_calib = -model_calib.log_likelihood(y_calib[:, None], mus, log_sigma2s, alphas).mean()
    loss_total = w_tag * loss_tag + w_calib * loss_calib

    return loss_total, loss_tag, loss_calib, y_batch_tag, y_batch_calib


def train_combined(loader, model_tag, model_calib, device, optimizer, w_tag=1.0, w_calib=1.0, couple=False):
    """One epoch over the training set. Returns average per-batch losses."""
    model_tag.train()
    model_calib.train()
    sums = {"total": 0.0, "tag": 0.0, "calib": 0.0}
    n_batches = 0

    for x_batch, y_batch_tag_true, y_batch_calib_true in loader:
        x_batch = x_batch.to(device)
        y_batch_tag_true = y_batch_tag_true.to(device)
        y_batch_calib_true = y_batch_calib_true.to(device)

        optimizer.zero_grad()
        loss_total, loss_tag, loss_calib, _, _ = combined_loss(
            x_batch, y_batch_tag_true, y_batch_calib_true,
            model_tag, model_calib, w_tag, w_calib, couple)
        loss_total.backward()
        optimizer.step()

        sums["total"] += loss_total.item()
        sums["tag"]   += loss_tag.item()
        sums["calib"] += loss_calib.item()
        n_batches += 1

    return {k: v / max(n_batches, 1) for k, v in sums.items()}


def validate_combined(loader, model_tag, model_calib, device, w_tag=1.0, w_calib=1.0, couple=False):
    """Validation pass (no gradients). Returns average per-batch losses."""
    model_tag.eval()
    model_calib.eval()
    sums = {"total": 0.0, "tag": 0.0, "calib": 0.0}
    n_batches = 0

    with torch.no_grad():
        for x_batch, y_batch_tag_true, y_batch_calib_true in loader:
            x_batch = x_batch.to(device)
            y_batch_tag_true = y_batch_tag_true.to(device)
            y_batch_calib_true = y_batch_calib_true.to(device)

            loss_total, loss_tag, loss_calib, _, _ = combined_loss(
                x_batch, y_batch_tag_true, y_batch_calib_true,
                model_tag, model_calib, w_tag, w_calib, couple)

            sums["total"] += loss_total.item()
            sums["tag"]   += loss_tag.item()
            sums["calib"] += loss_calib.item()
            n_batches += 1

    return {k: v / max(n_batches, 1) for k, v in sums.items()}

def test_combined(loader, model_tag, model_calib, device, couple=False, prediction='mode'):
    model_tag.to(device).eval()
    model_calib.to(device).eval()
    res = {k: [] for k in ("tag_true", "tag_pred", "calib_true", "calib_pred", "sigma", "mus", "sigma2s", "alphas")}

    with torch.no_grad():
        for x_batch, y_tag, y_calib in loader:
            x_batch = x_batch.to(device, non_blocking=True)

            f_hs = model_tag(x_batch)                                   # [B,1]
            x_calib = torch.cat([x_batch, f_hs], dim=1) if couple else x_batch
            mus, sigma2s, alphas = model_calib.compute_predictions(x_calib)
            r_pred = model_calib.modes() if prediction.lower() == 'mode' else model_calib.means()
            sigma = model_calib.sigma_stoch()

            res["tag_true"].append(y_tag.numpy())
            res["tag_pred"].append(f_hs.squeeze(-1).cpu().numpy())
            res["calib_true"].append(y_calib.numpy())
            res["calib_pred"].append(r_pred.cpu().numpy())
            res["sigma"].append(sigma.cpu().numpy())
            res["mus"].append(mus.cpu().numpy())
            res["sigma2s"].append(sigma2s.cpu().numpy())
            res["alphas"].append(alphas.cpu().numpy())

    return {k: np.concatenate(v) for k, v in res.items()}
    

# Below : Original single-task helpers (PU model only, BCE)
def train(loader, model, device, optimizer):
    model.train()
    loss_all = 0

    for x_batch, y_batch in loader:

        x_batch = x_batch.to(device)
        y_batch = y_batch.to(device)
        optimizer.zero_grad()
        out = model(x_batch)

        labels = y_batch.float().view(-1, 1)


        loss =  torch.nn.BCELoss()(out, labels)
        loss.backward()
        optimizer.step()
        loss_all += loss.item()

    return loss_all


def validate(loader, model, device ):
    model.eval()
    loss_all = 0


    for x_batch, y_batch in loader:
        x_batch = x_batch.to(device)
        y_batch = y_batch.to(device)
        out = model(x_batch)

        # out = out.view(-1, out.shape[-1])

        labels = y_batch.float().view(-1, 1)

        loss = torch.nn.BCELoss()(out, labels)
        loss_all += loss.item()
    return loss_all


def test(loader, model, device, outdir):

    model.to(device)
    model.eval()

    nodes_out = []
    labels_test = []

    with torch.no_grad():
        for x_batch, y_batch in loader:
            x_batch = x_batch.to(device, non_blocking=True)

            out = model(x_batch)

            nodes_out.append(out.cpu())
            labels_test.append(y_batch.view(-1, 1).cpu())

    nodes_out = torch.cat(nodes_out, dim=0).squeeze().numpy()
    labels_test = torch.cat(labels_test, dim=0).squeeze().numpy()

    return labels_test, nodes_out