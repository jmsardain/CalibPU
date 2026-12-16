# One model to rule them all : can we tag signal clusters and calibrate them ? 

## Inputs 
Cluster features are used at first. Features using jet information are useful and may be added later on. 
```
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
        'zT', ## 15
        'zL', ## 16
        'zRel', ## 17
        'diffEta', ## 18
    ]
```

## Targets 
The model first uses the cluster-level features to get the energy fraction from hard-scatter : 
$$
f_{HS} = E^{DigiHSTruth} / E^{EM}
$$ 

Then this fraction $f_{HS}$ is used in the target of the calibration such as the target response is defined as 
$$
R^{calo} = (E^{EM} / f_{HS}) / E^{dep}
$$ 

## Model 
For a first study, we are using a simple MLP. The loss function is defined such as : 
$$
\mathcal{L}_{total} = \mathcal{L}_{tag} +\mathcal{L}_{calib} 
$$ 
$\mathcal{L}_{tag}$ is a MSE loss and $\mathcal{L}_{calib}$ is a HGM loss. 
