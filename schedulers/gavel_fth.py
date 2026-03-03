from .scheduler_policy import SchedulingPolicy   # 从本地模块导入SchedulingPolicy调度策略的抽象基类
import pandas as pd   # 导入pandas用于数据处理
from copy import deepcopy   # 导入deepcopy用于深度拷贝对象
from operator import getitem   # 导入getitem用于获取对象的值

from typing import Optional   # 导入Optional用于类型注解，表示可以为None

from .policy import Policy, PolicyWithPacking   # 导入Policy以及PolicyWithPacking策略基类
from .proportional import ProportionalPolicy   # 导入ProportionalPolicy比例分配策略
import pdb   # 导入pdb用于调试

class Gavel(SchedulingPolicy):   # 定义Gavel类，继承自SchedulingPolicy，表示Gavel的最大最小公平性策略
    """
    Implement Gavels Maxmin Fairness Policy1   # 实现Gavel的最大最小公平性策略1（翻译原英文注释）
    """

    def __init__(self, args, **kwargs):   # 初始化函数，包含参数args和可变参数kwargs
        """ """  # 空文档字符串

        self.metric_to_track = ["per_iter_time", "attained_service"]   # 需要追踪的指标（迭代时间、已获得服务量）
        self.default_metric_value = [0, 0]   # 指标的默认值为0,0
        try:
            self.solver = kwargs["solver"]   # 试图从参数中获取求解器solver
        except KeyError:
            print("Solver not provided to Gavel")  # 没有提供求解器则打印警告
        # self._max_min_fairness_perf_policy = MaxMinFairnessPolicyWithPerf(self.solver)
        self.solver = 'ECOS' # fth  # 这里将solver直接设为'ECOS'，fth为作者调试标志
        self._max_min_fairness_perf_policy = MaxMinFairnessPolicyWithPerf(self.solver) # fth  # 创建最大最小公平性性能策略

    def schedule(
        self,
        job_dict: dict,   # 表示所有作业的信息，字典类型 （参数类型注释）
        node_info: dict,  # 节点信息字典
        gpu_df: pd.DataFrame, # GPU资源描述表
        global_placement_policy: Optional[str] = None, # 总体放置策略，可为None
    ) -> dict:   # 返回分配结果的字典

        # mostly copied from gavel policies/max_min_fairness.py   # 主要实现复制自gavel的最大最小公平性策略（原英文注释）

        scale_factors = dict()   # 存储每个作业的scale factor（所需GPU数量）
        priority_weights = dict()   # 存储每个作业的优先级权重
        unflattened_throughputs = dict()   # 存储未展开的吞吐量信息

        # pdb.set_trace() # fth # 此处断点，便于调试

        cluster_spec = gpu_df.GPU_type.value_counts().to_dict()   # 统计各类GPU的数量，得到集群GPU规格（GPU类型: 数量）

        for jid in job_dict.keys():   # 遍历每一个作业ID
            # job_throughputs[jid] = job_dict[jid]["throughput"]   # 获取作业的吞吐量（注：job_throughputs在此未定义，需结合上下文调整）；作业ID对应的吞吐量
            unflattened_throughputs[jid] = job_dict[jid]["throughput"]
            scale_factors[jid] = job_dict[jid]["job_gpu_demand"]   # 记录作业所需的GPU数量
            priority_weights[jid] = job_dict[jid]["priority_weights"]   # 记录作业的优先级权重

        new_unflattened_throughput = dict()   # 记录新的未展开吞吐量

        for job_id in unflattened_throughputs:   # 遍历unflattened_throughputs中的每个作业ID
            new_unflattened_throughputs[job_id] = {}   # 为每个作业分配一个空字典
            for worker_type in unflattened_throughputs[job_id]:   # 遍历该作业下所有worker类型
                new_unflattened_throughputs[job_id][worker_type] = 1.0   # 将所有worker的吞吐量暂设为1.0（初始化）

        allocation_gavel = self._max_min_fairness_perf_policy.get_allocation(   # 调用最大最小公平性分配函数，获得分配结果
            new_unflattened_throughput, scale_factors, priority_weights, cluster_spec   # 输入未展开吞吐量、扩展因子、优先级权重、集群配置
        )
        return allocation_gavel   # 返回分配结果


class MaxMinFairnessPolicyWithPerf(Policy):   # 定义一个带性能考虑的最大最小公平性策略类，继承自Policy
    def __init__(self, solver):   # 初始化函数
        Policy.__init__(self, solver)   # 调用父类构造函数
        self._name = "MaxMinFairness_Perf"   # 策略名称设为"MaxMinFairness_Perf"
        self._proportional_policy = ProportionalPolicy()   # 创建比例分配策略对象实例

    def get_allocation(
        self,
        unflattened_throughputs,    # 输入，各个作业在不同worker类型下的吞吐量（未展开格式，字典）
        scale_factors,        # 各作业所需GPU数量
        unflattened_priority_weights,     # 各作业优先级权重
        cluster_spec,    # 集群GPU规格（不同GPU类型及数量）
    ):
        throughputs, index = super().flatten(unflattened_throughputs, cluster_spec)   # 扁平化所有作业的吞吐量，便于后续构建矩阵
        if throughputs is None:   # 若扁平化结果为空
            return None   # 返回None，表示无法分配
        (m, n) = throughputs.shape   # m个作业，n种worker类型
        (job_ids, worker_types) = index   # 获取所有作业ID和worker类型列表

        # Row i of scale_factors_array is the scale_factor of job i   # scale_factors_array的每一行，是作业i的scale_factor
        # repeated len(worker_types) times.  # 该行长度等于所有worker类型总数（翻译原英文注释）
        scale_factors_array = self.scale_factors_array(scale_factors, job_ids, m, n)   # 构造scale_factors的二维数组，行与作业，列与worker类型对应

        priority_weights = np.array(   # 计算每个作业的优先级权重，求其倒数
            [1.0 / unflattened_priority_weights[job_id] for job_id in job_ids]   # 针对每个作业ID的优先级权重取倒数
        )

        proportional_throughputs = self._proportional_policy.get_throughputs(   # 获取每个作业（按比例策略）可达的吞吐量
            throughputs, index, cluster_spec   # 输入扁平吞吐量和索引以及集群配置
        )
        priority_weights = np.multiply(   # 将优先级权重与1/比例吞吐量 相乘，实现带性能约束的优先级权重
            priority_weights.reshape((m, 1)),   # 把优先权重转成(m,1)形状
            1.0 / proportional_throughputs.reshape((m, 1)),   # 用吞吐量的倒数增强优先级差异
        )

        x = cp.Variable(throughputs.shape)   # 定义cvxpy变量x，表示各作业各worker上分配的资源比率矩阵
        # Multiply throughputs by scale_factors to ensure that scale_factor   # 吞吐量要乘以scale_factor，确保扩展因子的作用被考虑
        # is taken into account while allocating times to different jobs.   # 以公平分配不同作业的时间
        # A job run on 1 GPU should receive `scale_factor` more time than   # 一个只需要1张GPU的作业应获得scale_factor倍于多卡作业的调度时间
        # a job run on `scale_factor` GPUs if throughputs are equal.  # 如果吞吐量相同，需要scale_factor调度公平性（翻译原英文注释）
        objective = cp.Maximize(   # 定义目标函数，最大化最小值（最大最小公平性）
            cp.min(   # 最小化以下向量中所有作业的总获得“服务量”
                cp.sum(
                    cp.multiply(
                        np.multiply(
                            throughputs * priority_weights.reshape((m, 1)),  # 将吞吐量按优先级权重放大
                            scale_factors_array,  # 考虑scale_factor影响
                        ),
                        x,   # 乘以分配给各作业各worker类型的比率
                    ),
                    axis=1,    # 软件对每一作业一行求和
                )
            )
        )
        # Make sure that the allocation can fit in the cluster.   # 确保总分配不会超过集群的资源限制（翻译原英文注释）
        constraints = self.get_base_constraints(x, scale_factors_array)  # 获取基本约束条件，确保资源分配可行
        cvxprob = cp.Problem(objective, constraints)   # 构建CVXPY优化问题
        result = cvxprob.solve(solver=self._solver)   # 使用指定求解器求解优化问题

        if cvxprob.status != "optimal":   # 如果优化问题的结果不是最优
            print("WARNING: Allocation returned by policy not optimal!")   # 打印警告，分配非最优

        return super().unflatten(x.value.clip(min=0.0).clip(max=1.0), index)   # 将最优解x解包成原始格式，并将其裁剪在[0,1]范围，返回分配结果

