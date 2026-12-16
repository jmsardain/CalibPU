import math
import numpy as np
import torch
import torch.nn as nn
import torch.nn.functional as F
import pandas as pd

from model import GaussianMixtureDNN


# =============================================================================
#  Transformer backbone + Gaussian-mixture head (regression, e.g. cluster response)
# =============================================================================

class FeatureTokenizer(nn.Module):
    """
    Turns a flat feature vector (B, F) into a sequence of F tokens (B, F, d_model).
    Each scalar feature i gets its own learned embedding:  token_i = x_i * W_i + b_i
    (FT-Transformer style tokenization for tabular inputs).
    """
    def __init__(self, n_features, d_model):
        super().__init__()
        self.weight = nn.Parameter(torch.empty(n_features, d_model))
        self.bias   = nn.Parameter(torch.empty(n_features, d_model))
        nn.init.kaiming_uniform_(self.weight, a=math.sqrt(5))
        nn.init.kaiming_uniform_(self.bias,   a=math.sqrt(5))

    def forward(self, x):
        # x: (B, F) -> (B, F, d_model)
        return x.unsqueeze(-1) * self.weight + self.bias


class PreNormEncoderLayer(nn.Module):
    """
    Pre-LayerNorm transformer encoder layer, written by hand so it works with old
    PyTorch versions (no need for norm_first / batch_first in nn.TransformerEncoderLayer).
    Input/output shape: (B, T, d_model)
    """
    def __init__(self, d_model, n_heads, dim_feedforward, dropout):
        super().__init__()
        self.norm1 = nn.LayerNorm(d_model)
        self.attn  = nn.MultiheadAttention(d_model, n_heads, dropout=dropout)  # expects (T, B, d)
        self.drop1 = nn.Dropout(dropout)
        self.norm2 = nn.LayerNorm(d_model)
        self.ff    = nn.Sequential(
            nn.Linear(d_model, dim_feedforward),
            nn.GELU(),
            nn.Dropout(dropout),
            nn.Linear(dim_feedforward, d_model),
        )
        self.drop2 = nn.Dropout(dropout)

    def forward(self, x):
        h = self.norm1(x).transpose(0, 1)                 # (T, B, d)
        h, _ = self.attn(h, h, h, need_weights=False)
        x = x + self.drop1(h.transpose(0, 1))             # back to (B, T, d)
        x = x + self.drop2(self.ff(self.norm2(x)))
        return x


class TransformerBackbone(nn.Module):
    """
    Feature tokens + [CLS] token -> TransformerEncoder -> MLP head on the [CLS] output.
    Output dimension = dim_opt (= 3 * num_mixtures for the Gaussian mixture).
    """
    def __init__(self, n_features, dim_opt, d_model=64, n_heads=4, n_layers=3,
                 dim_feedforward=128, dropout=0.1):
        super().__init__()
        self.tokenizer = FeatureTokenizer(n_features, d_model)
        self.cls_token = nn.Parameter(torch.zeros(1, 1, d_model))
        nn.init.normal_(self.cls_token, std=0.02)

        self.encoder = nn.Sequential(*[
            PreNormEncoderLayer(d_model, n_heads, dim_feedforward, dropout)
            for _ in range(n_layers)
        ])
        self.norm = nn.LayerNorm(d_model)
        self.head = nn.Sequential(
            nn.Linear(d_model, d_model),
            nn.GELU(),
            nn.Linear(d_model, dim_opt),
        )

    def forward(self, x):
        x = x.flatten(1)                              # (B, F)
        tokens = self.tokenizer(x)                    # (B, F, d)
        cls = self.cls_token.expand(x.shape[0], -1, -1)
        h = self.encoder(torch.cat([cls, tokens], dim=1))
        return self.head(self.norm(h[:, 0]))          # (B, dim_opt)


class GaussianMixtureTransformer(GaussianMixtureDNN):
    """
    Same Gaussian-mixture likelihood, loss, mode/mean prediction and uncertainty as
    GaussianMixtureDNN (model.py), but the MLP is replaced by a transformer.

    forward(x) -> (mus, log_sigma2s, alphas), each of shape (B, num_mixtures)
    """
    def __init__(self, device, dim_ipt, num_mixtures=3, d_model=64, n_heads=4, n_layers=3,
                 dim_feedforward=128, dropout=0.1, log_sigma2_min=-14.0, log_sigma2_max=6.0):
        # layers=[] -> parent builds a tiny throwaway MLP, which we replace right away
        super().__init__(device=device, layers=[], dim_ipt=dim_ipt,
                         num_mixtures=num_mixtures, activation='relu')
        self.model = TransformerBackbone(
            n_features=dim_ipt, dim_opt=3 * num_mixtures, d_model=d_model, n_heads=n_heads,
            n_layers=n_layers, dim_feedforward=dim_feedforward, dropout=dropout,
        )
        self.log_sigma2_min = log_sigma2_min
        self.log_sigma2_max = log_sigma2_max

    def forward(self, x):
        m, s, a = super().forward(x)
        s = self.log_sigma2_min + (self.log_sigma2_max - self.log_sigma2_min) * torch.sigmoid(s)
        return m, s, a


def train_gm(loader, model, device, optimizer, grad_clip=1.0):
    """One epoch of training. Returns the mean NLL per sample."""
    model.train()
    loss_sum, n = 0.0, 0
    for x_batch, y_batch in loader:
        x_batch = x_batch.to(device, non_blocking=True)
        y_batch = y_batch.to(device, non_blocking=True).float().view(-1)

        optimizer.zero_grad()
        loss = model.neg_log_likelihood(x_batch, y_batch)
        loss.backward()
        if grad_clip is not None:
            torch.nn.utils.clip_grad_norm_(model.parameters(), grad_clip)
        optimizer.step()

        loss_sum += loss.item() * x_batch.size(0)
        n += x_batch.size(0)
    return loss_sum / n


@torch.no_grad()
def validate_gm(loader, model, device):
    """Returns the mean NLL per sample on the validation set."""
    model.eval()
    loss_sum, n = 0.0, 0
    for x_batch, y_batch in loader:
        x_batch = x_batch.to(device, non_blocking=True)
        y_batch = y_batch.to(device, non_blocking=True).float().view(-1)
        loss = model.neg_log_likelihood(x_batch, y_batch)
        loss_sum += loss.item() * x_batch.size(0)
        n += x_batch.size(0)
    return loss_sum / n


@torch.no_grad()
def test_gm(loader, model, device, prediction='mode'):
    """
    Returns numpy arrays:
      labels      (N,)    true target
      preds       (N,)    mode (default) or mean of the Gaussian mixture
      sigmas      (N,)    std. dev. of the full mixture (uncertainty)
      mus, sigma2s, alphas (N, num_mixtures)   mixture parameters
    """
    model.to(device)
    model.eval()

    labels, preds, sigmas, mus, sigma2s, alphas = [], [], [], [], [], []
    for x_batch, y_batch in loader:
        x_batch = x_batch.to(device, non_blocking=True)

        mu, sigma2, alpha = model.compute_predictions(x_batch)
        if prediction.lower() == 'mode':
            y_pred = model.modes()
        elif prediction.lower() == 'mean':
            y_pred = model.means()
        else:
            raise ValueError(f"prediction must be 'mode' or 'mean', got {prediction}")

        labels.append(y_batch.view(-1).cpu())
        preds.append(y_pred.float().view(-1).cpu())
        sigmas.append(model.sigma_stoch().float().view(-1).cpu())
        mus.append(mu.cpu())
        sigma2s.append(sigma2.cpu())
        alphas.append(alpha.cpu())

    cat = lambda l: torch.cat(l, dim=0).numpy()
    return cat(labels), cat(preds), cat(sigmas), cat(mus), cat(sigma2s), cat(alphas)


# =============================================================================
#  Old pile-up tagging model (binary classification), kept for reference
# =============================================================================

class PUMitigationModel(nn.Module):
    def __init__(self, input_size):
        super(PUMitigationModel, self).__init__()
        self.flatten = nn.Flatten()
        self.fc1 = nn.Linear(input_size, 256)
        self.fc2 = nn.Linear(256, 128)
        self.fc3 = nn.Linear(128, 64)
        self.fc4 = nn.Linear(64, 64)
        self.fc5 = nn.Linear(64, 1)
        self.sigmoid = nn.Sigmoid()

    def forward(self, x):
        x = self.flatten(x)
        x = F.relu(self.fc1(x))
        x = F.relu(self.fc2(x))
        x = F.relu(self.fc3(x))
        x = F.relu(self.fc4(x))
        x = self.sigmoid(self.fc5(x))

        return x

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