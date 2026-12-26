# 与 scikit-learn 1.8.0 的可选对照

[English](README.md) · [实测记录](result.json) · [固定依赖版本](requirements.txt)

记录使用 judge-agreement-lab 0.1.0 的源码 [`e567153`](https://github.com/mabjjack-commits/judge-agreement-lab/tree/e567153f60b81b80b5425d08b77b0dad20e23704)，实测环境为 macOS 26.6.2 arm64、CPython 3.12.15。脚本生成临时合成 CSV，通过当前源码目录的 `python -m judge_agreement_lab` 入口读取 JSON 报告。运行对照时无需联网。

## 从仓库根目录复现

请在全新源码目录中使用独立的 CPython 3.12 虚拟环境。科学计算依赖要求 Python ≥3.11，系统须有对应的 PyPI 二进制包。本次使用的 arm64 构建要求 macOS 14 或更新版本。其他平台和解释器尚未实测。只有安装依赖需要网络。

```sh
python3.12 -m venv .venv
.venv/bin/python -m pip --isolated install --index-url https://pypi.org/simple --only-binary=:all: -r reference/requirements.txt
.venv/bin/python -m pip check
.venv/bin/python -I reference/check.py
```

成功时输出 JSON 并退出 0。校验失败或依赖缺失时退出非零。不同构建的末位浮点数可能不同，请按下文容差核对结果。对照仅随仓库源码提供，产品运行依赖和原有的 `python3 -m unittest discover -s tests` 均保持不变。

## 对照范围

使用 [cohen_kappa_score](https://scikit-learn.org/1.8/modules/generated/sklearn.metrics.cohen_kappa_score.html) 时，双方必须使用**完全相同且顺序一致的完整标签表**。名义权重对应 `weights=None`，线性和二次权重分别使用等级距离和距离平方。未出现的等级仍占位置。

对 n 个条目，D 表示逐项配对的损失总和，C 表示两位评审跨条目全部 n² 种组合的损失总和。n ≥ 2 且 C > 0 时，独立有理数复算为 κ = 1 − nD/C。要求 CLI 等于该分数转换的浮点值，并与 scikit-learn 的绝对差不超过 10⁻¹²。[脚本](check.py) 覆盖 8 组输入、每组 3 种权重，实测最大绝对差为 1.11 × 10⁻¹⁶。记录中的键依次给出标签顺序和两人的评分序列。

| 评审 A / B | 标签顺序 | 线性 κ | 二次 κ |
| --- | --- | ---: | ---: |
| ZZBBQA / ZBQQAA | Z,B,Q,A | 1/2 | 37/49 |
| ZZBBQA / ZBQQAA | Z,A,Q,B | 5/23 | 1/5 |
| ZZZZTA / ZZTTAA | Z,B,Q,W,T,A | 20/47 | 12/23 |

末例在参考库省略 `labels` 后，顺序改变且未使用的等级被移除，二次 κ 约为 2/3。这个对照不计入误差统计。

两列恒定且相同时，期望分歧为零，CLI 返回 null，参考库返回 NaN。只有一个条目且两人意见不同时，CLI 不报告 κ，参考库返回 0。上述六项策略检查单列。本次仅验证完整双评审数据，未对照多评审 Conger κ 或缺失处理。一致性不能说明准确率。
