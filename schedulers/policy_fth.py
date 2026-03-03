import os, sys
sys.path.append(os.path.dirname(os.path.dirname(os.path.realpath(__file__))))  # 将上一级目录加入系统路径，便于模块导入

import cvxpy as cp  # 导入cvxpy用于凸优化建模
import numpy as np  # 导入numpy用于数值计算

# import job_id_pair
# from .job_id_pair import JobIdPair
from schedulers.job_id_pair import JobIdPair  # 从schedulers.job_id_pair导入JobIdPair类

class Policy:  # 定义调度策略基类

    def __init__(self, solver='ECOS'):  # 初始化方法，默认求解器为ECOS
        self._name = None  # 策略名称，初始为None
        self._solver = solver  # 求解器名

    @property
    def name(self):  # 策略名称属性
        return self._name  # 返回策略名称

    def scale_factors_array(self, scale_factors, job_ids, m, n):
        scale_factors_array = np.zeros((m, n))  # 创建m*n的全零矩阵
        for i in range(m):  # 遍历每个作业
            for j in range(n):  # 遍历每个工作节点
                scale_factors_array[i, j] = scale_factors[job_ids[i]]  # 分配缩放因子
        return scale_factors_array  # 返回缩放因子数组

    def flatten(self, d, cluster_spec):
        """Converts a 2-level dict to a NumPy array."""  # 中文：将两级字典转换为NumPy数组

        job_ids = sorted(list(d.keys()))  # 获取并排序作业ID列表
        if len(job_ids) == 0:  # 如果没有作业
            return None, None  # 返回空
        worker_types = sorted(list(d[job_ids[0]].keys()))  # 获取并排序工作节点类型
        self._num_workers = \
            [cluster_spec[worker_type] for worker_type in worker_types]  # 记录每类工作节点的数量
        if len(worker_types) == 0:  # 如果没有工作节点类型
            return None, None  # 返回空
        m = []
        for job_id in job_ids:  # 遍历所有作业ID
            m_row = []
            for worker_type in worker_types:  # 遍历所有工作节点类型
                m_row.append(d[job_id][worker_type])  # 将对应的值加入行列表
            m.append(m_row)  # 将每个作业对应的行加入总矩阵
        return np.array(m), (job_ids, worker_types)  # 以numpy数组和索引元组返回

    def unflatten(self, m, index):
        """Converts a NumPy array to a 2-level dict."""  # 中文：将NumPy数组恢复为两级字典

        (job_ids, worker_types) = index  # 解包索引信息
        d = {}  # 新建字典
        for i in range(len(job_ids)):  # 遍历行
            d[job_ids[i]] = {}  # 每个作业ID新建子字典
            for j in range(len(worker_types)):  # 遍历列
                d[job_ids[i]][worker_types[j]] = m[i][j]  # 赋值
        return d  # 返回转换后的字典

    def get_base_constraints(self, x, scale_factors_array):
        """Return base constraints."""  # 中文：返回基础约束条件
        return [
            x >= 0,  # 所有分配决策都要非负
            cp.sum(cp.multiply(
                scale_factors_array, x), axis=0) <= self._num_workers,  # 每类工作节点分配量受限于节点总数
            cp.sum(x, axis=1) <= 1,  # 每个作业总分配不能超过1
        ]


class PolicyWithPacking(Policy):  # 定义支持作业打包的策略类，继承自Policy

    def __init__(self, solver='ECOS'):  # 初始化方法
        Policy.__init__(self, solver)  # 调用父类初始化方法

    def scale_factors_array(self, scale_factors, job_ids, m, n):
        scale_factors_array = np.zeros((m, n))  # 创建m*n的全零矩阵
        for i in range(m):  # 遍历行
            scale_factor = None  # 当前缩放因子
            for single_job_id in job_ids[i].singletons():  # 遍历组合中的每个单一作业ID
                if (scale_factor is not None and
                    scale_factor != scale_factors[single_job_id]):
                    scale_factor = 0  # 若多个作业缩放因子不一致则记为0
                else:
                    scale_factor = scale_factors[single_job_id]  # 采用该作业缩放因子
            for j in range(n):  # 遍历列
                scale_factors_array[i, j] = scale_factor  # 赋值
        return scale_factors_array  # 返回缩放因子数组

    def flatten(self, d, cluster_spec, priority_weights=None):
        """
        Converts a 2-level dict to a NumPy array.

        Job ID combinations in the input dict are either a tuple or an integer.
        If a tuple, represents a combination run on a GPU concurrently.
        If an integer, represents a single job / application run on the
        GPU.

        Returns a list of each user's throughput matrix and an
        index to reconstruct the allocation as a dict.
        """
        # 中文：将两级字典转换为NumPy数组
        # 输入字典中的作业ID可以是元组(并行组合)或整数(单独作业)
        # 返回每个用户的吞吐矩阵列表及可逆向还原分配方案的索引

        job_ids = sorted(list(d.keys()))  # 获取所有组合（或单项）作业ID
        if len(job_ids) == 0:  # 作业为空
            return None, None  # 返回空
        worker_types = sorted(list(d[job_ids[0]].keys()))  # 所有计算资源类型
        self._num_workers = \
            [cluster_spec[worker_type] for worker_type in worker_types]  # 各类型资源数量

        relevant_combinations = {}  # 字典，记录每个作业对应的所有可能组合的索引
        single_job_ids = set()  # 全部单独作业编号集合
        sorted_single_job_ids = []  # 排好序的所有单独作业编号
        for i, job_id in enumerate(job_ids):  # 遍历所有作业ID或组合
            if not job_id.is_pair():  # 不是打包，为单独作业
                single_job_ids.add(job_id)  # 收集单独作业
                sorted_single_job_ids.append(job_id)  # 加入排序用列表
                if job_id not in relevant_combinations:  # 若还没收录
                    relevant_combinations[job_id] = []  # 新建list
                relevant_combinations[job_id].append(i)  # 添加当前索引
            else:  # 否则为组合打包
                for single_job_id in job_id.singletons():  # 组合中每个单独作业
                    if single_job_id not in relevant_combinations:
                        relevant_combinations[single_job_id] = []
                    relevant_combinations[single_job_id].append(i)  # 登记包含该作业的组合索引

        if len(worker_types) == 0:  # 没资源类型
            return None, None

        shape = (len(single_job_ids), len(job_ids), len(worker_types))  # 吞吐矩阵形状：(单独作业数, 所有组合数, 类型数)
        all_m = np.zeros(shape, dtype=np.float32)  # 初始化吞吐矩阵
        # 计算每个单独作业的吞吐矩阵
        for i, single_job_id in enumerate(sorted_single_job_ids):  # 遍历单独作业
            # 每个矩阵维度为 (作业组合数 × 设备类型数)
            for j in relevant_combinations[single_job_id]:  # 包含该作业的所有组合
                job_id = job_ids[j]  # 获取组合ID
                for k, worker_type in enumerate(worker_types):  # 遍历所有设备类型
                    # 如果是单独作业
                    if job_id in single_job_ids:
                        if job_id == single_job_id:  # 只记录当前主作业
                            all_m[i][j][k] = d[job_id][worker_type]  # 赋值
                    else:  # 否则为组合
                        if single_job_id.overlaps_with(job_id):  # 如果当前主作业在本组合中
                            # 查找主作业在组合中的位置
                            index = job_id.as_tuple().index(single_job_id[0])
                            throughputs = d[job_id][worker_type]  # 拿到吞吐数据
                            all_m[i][j][k] = d[job_id][worker_type][index]  # 只存本作业的吞吐
            # 归一化，若有优先级权重
            if priority_weights is not None:
                all_m[i] /= priority_weights[single_job_id]  # 用权重归一
        return all_m, (job_ids, sorted_single_job_ids, worker_types,
                       relevant_combinations)  # 返回吞吐矩阵和索引辅助数据

    def unflatten(self, m, index):
        """Converts a NumPy array to a 2-level dict."""  # 中文：将NumPy数组还原为两级字典

        (job_id_combinations, single_job_ids, worker_types, _) = index  # 解包索引
        d = {}
        for i in range(len(job_id_combinations)):  # 遍历每个组合
            d[job_id_combinations[i]] = {}  # 新建组合键
            for j in range(len(worker_types)):  # 遍历所有类型
                d[job_id_combinations[i]][worker_types[j]] = m[i][j]  # 填值
        return d  # 返回还原的字典

    def get_base_constraints(self, x, single_job_ids,
                             scale_factors_array, relevant_combinations):
        """Return base constraints."""  # 中文：返回基础约束条件
        constraints = [
            x >= 0,  # 决策变量非负
            cp.sum(cp.multiply(
                scale_factors_array, x), axis=0) <= np.array(self._num_workers),  # 确保每种资源不超量
        ]

        # 每个作业总分配时间占比不能超过1.0
        idx = []
        for single_job_id in single_job_ids:  # 遍历所有单独作业
            indexes = relevant_combinations[single_job_id]  # 包含该作业的组合索引
            idx += indexes  # 合并所有索引
        index_var = x[idx]  # 取得相关决策变量
        index_var = cp.reshape(index_var,
            (len(single_job_ids), int(np.prod(index_var.shape) /
             len(single_job_ids))), order='C')  # 按单独作业分组重整
        constraints.append(cp.sum(index_var, axis=1) <= 1)  # 每个作业总分配不超过1
        return constraints  # 返回所有约束

    def convert_job_type_allocation(self, allocation, job_id_to_job_type_key):
        """Converts a job-job_type allocation to a job-job allocation."""  # 中文：作业-类型到作业-作业分配的转换
        job_ids = sorted(allocation.keys())  # 作业内排序
        worker_types = sorted(allocation[job_ids[0]].keys())  # 资源类型排序
        job_type_keys = \
            sorted(set([job_id_to_job_type_key[job_id] for job_id in job_ids]))  # 所有作业类型key集合

        # 初始化job_type-job_type分配字典
        job_type_allocation = {}  # 资源类型 -> 作业类型 -> 另一作业类型 -> 数量
        for worker_type in worker_types:
            job_type_allocation[worker_type] = {}
            for job_type_key in job_type_keys:
                job_type_allocation[worker_type][job_type_key] = {}
                job_type_allocation_ = \
                    job_type_allocation[worker_type][job_type_key]
                for other_job_type_key in [None] + job_type_keys:
                    job_type_allocation_[other_job_type_key] = 0.0

        # 填充job_type-job_type分配
        for worker_type in worker_types:
            for job_id in allocation:
                job_type_key = job_id_to_job_type_key[job_id]  # 当前作业类型
                for other_job_type_key in allocation[job_id][worker_type]:
                    job_type_allocation[worker_type][job_type_key][other_job_type_key] += \
                        allocation[job_id][worker_type][other_job_type_key]  # 累加分配

        # 逐步计算作业-作业分配:
        # x_{i,j} = x_{i, job_type(j)} * x_{j, job_type(i)} /
        #   sum x_{k, job_type(j)} for all k 属于 job_type(i)
        converted_allocation = {}  # 新分配字典
        for i, job_id in enumerate(job_ids):
            converted_allocation[job_id] = {}
            job_type_key = job_id_to_job_type_key[job_id]
            # 填写单独分配量
            for worker_type in worker_types:
                converted_allocation[job_id][worker_type] = \
                    allocation[job_id][worker_type][None]
            # 填写打包分配量
            for other_job_id in job_ids[i+1:]:
                other_job_type_key = job_id_to_job_type_key[other_job_id]
                merged_job_id = \
                    job_id_pair.JobIdPair(job_id[0], other_job_id[0])  # 组成合并ID
                converted_allocation[merged_job_id] = {}
                for worker_type in worker_types:
                    current_job_type_allocation = \
                        job_type_allocation[worker_type][job_type_key][other_job_type_key]
                    if current_job_type_allocation > 0.0:
                        if job_type_key == other_job_type_key:
                            current_job_type_allocation -= \
                                allocation[job_id][worker_type][job_type_key]
                        converted_allocation[merged_job_id][worker_type] = \
                            (allocation[job_id][worker_type][other_job_type_key] *\
                             allocation[other_job_id][worker_type][job_type_key] /\
                             current_job_type_allocation)
                    else:
                        converted_allocation[merged_job_id][worker_type] = 0.0

        return converted_allocation  # 返回转换后分配
