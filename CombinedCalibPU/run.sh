# python makeData_JetTree.py --run run3 --step train  
# python makeData_JetTree.py --run run3 --step test

# python training_new.py --train --outdir /home/jmsardain/CalibPU/CombinedCalibPU/Dec2026 --epochs 20
python training_new.py --test --outdir /home/jmsardain/CalibPU/CombinedCalibPU/Dec2026/ --ckpt /home/jmsardain/CalibPU/CombinedCalibPU/Dec2026/Combined_best.pt --prediction mode
python training_new.py --merge --outdir /home/jmsardain/CalibPU/CombinedCalibPU/Dec2026/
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


# python training.py \
#     --run run3 \
#     --merge \
#     --calibFile /data/jmsardain/CalibPU/Aug2026/ForCalib/hgm-mc23a-nom-mc23a-inf/final_output.npy \
#     --outdir /home/jmsardain/CalibPU/HFSF2026/11Dec2026/