import os, sys
sys.path.append(os.path.dirname(os.path.realpath(__file__)))  # 将当前文件所在目录添加到系统路径，方便导入本地模块

import numpy as np  # 导入numpy模块用于数值计算

from policy import Policy  # 导入自定义的Policy基类

class ProportionalPolicy(Policy):  # 定义按比例分配的策略类，继承自Policy

    def __init__(self):  # 初始化方法
        self._name = 'Proportional'  # 设置策略名称为“Proportional按比例”

    def get_throughputs(self, throughputs, index,
                        cluster_spec):  # 计算每个作业的按比例加权吞吐量
        if throughputs is None: return None  # 如果吞吐量为空，则直接返回None
        (job_ids, worker_types) = index  # 获取所有作业ID和工作节点类型
        (m, n) = throughputs.shape  # 获取吞吐量矩阵的形状m行n列

        x_proportional = self._get_allocation(  # 计算按比例分配矩阵
            throughputs, index,
            cluster_spec)
        proportional_throughputs = np.sum(np.multiply(throughputs, x_proportional),  # 按比例分配后，计算每个作业的总吞吐
                                          axis=1).reshape((m, 1))  # 沿列求和，并reshape成m行1列
        return proportional_throughputs  # 返回加权后的吞吐量

    def _get_allocation(self, throughputs, index,
                        cluster_spec):  # 内部函数，执行具体的按比例分配
        (_, worker_types) = index  # 只需要工作节点类型列表
        (m, n) = throughputs.shape  # m为作业数，n为工作节点类型数

        # Split cluster over users (m).
        # x[i, j] proportional to num_workers[j].
        # \sum_j x[i, j] <= 1 for all i.
        # \sum_i x[i, j] <= 1 for all j.
        # 中文：将集群资源在所有作业(m)之间分配
        # x[i, j] 按照每类资源数量的比例分，对于每个作业i，其分配可以不超过总容量
        x = np.array([[cluster_spec[worker_type] / m for worker_type in worker_types]  # 按作业数平均分配每类资源
                      for i in range(m)])  # 对每个作业i都一样
        max_per_row_sum = np.sum(x, axis=1).max()  # 统计每个作业分配的总资源和的最大值
        x = x / max_per_row_sum  # 归一化每行，保证行和不超过1

        return x  # 返回分配矩阵

    def get_allocation(self, unflattened_throughputs,
                       cluster_spec):  # 公开方法，返回按比例分配方案（对应二维字典）
        throughputs, index = super().flatten(unflattened_throughputs,  # 调用父类方法，将字典压平成numpy矩阵及索引元组
                                             cluster_spec)
        if throughputs is None: return None  # 若吞吐量为空直接返回None
        (job_ids, worker_types) = index  # 拆出作业ID和节点类型
        (m, n) = throughputs.shape  # 获得行列数

        x = self._get_allocation(throughputs, index,
                                 cluster_spec)  # 得到分配矩阵

        return super().unflatten(x, index)  # 调用父类方法，将矩阵还原成二维字典形式并返回
