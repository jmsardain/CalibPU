# python makeData_JetTree_HGMTransformer.py --run run3 --step train  
# python makeData_JetTree_HGMTransformer.py --run run3 --step test

# python training.py \
#     --run run3 \
#     --train \
#     --outdir /home/jmsardain/CalibPU/HFSF2026/10Dec2026/ \
#     --epochs 2

# python training.py \
#     --run run3 \
#     --test \
#     --ckpt /home/jmsardain/CalibPU/HFSF2026/11Dec2026/GMTransformer_best.pt \
#     --outdir /home/jmsardain/CalibPU/HFSF2026/11Dec2026/


python training.py \
    --run run3 \
    --merge \
    --calibFile /data/jmsardain/CalibPU/Aug2026/ForCalib/hgm-mc23a-nom-mc23a-inf/final_output.npy \
    --outdir /home/jmsardain/CalibPU/HFSF2026/11Dec2026/