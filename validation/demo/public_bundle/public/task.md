# 合成阈值分类演示

只使用 assets/train.json 拟合分类阈值。assets/validation.json 可用于公开验证。train.py 写模型到 PC_OUT；predict.py 从 PC_INPUTS 读取无标签样本，为 protocol.json 的每个种子写 predictions.json。

这是教学流程，不是研究题。演示参考表现为人为构造，正式流程会拒绝 synthetic=true。预测结构见 submission_contract.json。
