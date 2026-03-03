from .scheduler_policy import SchedulingPolicy  # 导入调度策略基类
import pandas as pd  # 导入pandas库用于数据处理
from operator import getitem  # 导入getitem函数用于获取对象的元素
import os  # 导入os模块，用于访问环境变量
from typing import Optional  # 导入Optional类型用于类型注解


class Optimus(SchedulingPolicy):
    """
    实现Optimus调度器，采用最短剩余时间优先（SRTF）策略
    """

    def __init__(self, args):
        """
        初始化调度器，可以保存调度器需要的任何额外状态
        :param args: 参数对象，包含配置信息
        """
        self.metric_to_track = ["per_iter_time", "attained_service"]  # 要跟踪的指标
        self.default_metric_value = [0, 0]  # 指标的默认值
        # self.marginal_utility = {'resnet50':  # 示例代码，被注释掉
        pass

    @SchedulingPolicy.copy_arguments
    def schedule(
        self,
        job_dict: dict,
        node_info: dict,
        gpu_df: pd.DataFrame,
        global_placement_policy: Optional[str] = None,
    ) -> dict:
        """
        Optimus调度器核心方法。假设已知最接近收敛的作业，类似于Pollux的Optimus Oracle。
        """
        for job in job_dict:
            # 计算每个作业的剩余时间：迭代时间 * 总迭代数 - 已获得服务量
            job_dict[job]["time_remaining"] = (
                job_dict[job]["job_iteration_time"]
                * job_dict[job]["job_total_iteration"]
                - job_dict[job]["tracked_metrics"]["attained_service"]
            )
        # 根据优先级和剩余时间对作业排序
        sorted_job_order = sorted(
            job_dict.items(),
            key=lambda x: (x[1]["job_priority"], x[1]["time_remaining"]),
        )

        schedule_info = dict()  # 创建调度信息字典
        schedule_info["job_order"] = sorted_job_order  # 记录排序后的作业顺序
        schedule_info["run_all_jobs"] = False  # 设置是否运行所有作业的标志

        # NOTE: 参考自 https://github.com/kzhang28/Optimus 中的实现
        for jobs in sorted_job_order:
            # 设置初始GPU需求为所需GPU数量，并记录总GPU负载
            jobs[1]["job_gpu_demand"] = jobs[1]["num_GPUs"]
            jobs[1]["total_gpus"] = os.environ["sched_load"]

        total_gpu_demand = self._total_gpu_demand(sorted_job_order)  # 计算当前总GPU需求
        free_gpus = self._get_free_gpus(gpu_df) - total_gpu_demand  # 计算剩余可用GPU数量

        # 如果还有空闲GPU，则继续分配给作业
        if len(sorted_job_order) > 0:
            while free_gpus > 0:
                for jobs in sorted_job_order:
                    # 给作业增加一个GPU需求
                    jobs[1]["job_gpu_demand"] += 1
                    free_gpus -= 1  # 减少可用GPU计数
                    if free_gpus == 0:  # 如果没有更多GPU可分配则退出
                        break

        return schedule_info  # 返回调度信息

    def _total_gpu_demand(self, sorted_job_order):
        """
        计算所有作业的总GPU需求
        :param sorted_job_order: 排序后的作业列表
        :return: GPU需求总数
        """
        gpu_demand = 0
        for jobs in sorted_job_order:
            gpu_demand += int(jobs[1]["job_gpu_demand"])  # 累加每个作业的GPU需求
        return gpu_demand

    def _get_free_gpus(self, gpu_df: pd.DataFrame) -> dict:
        """
        获取当前可用GPU的数量
        :param gpu_df: 包含GPU信息的DataFrame
        :return: 可用GPU的总数
        """
        # 找出未被占用的GPU并按节点分组
        free_gpus = (
            gpu_df.loc[gpu_df["IN_USE"] == False]
            .groupby("Node_ID")["GPU_ID"]
            .apply(list)
            .to_dict()
        )
        number_free_gpus = sum([len(free_gpus[x]) for x in free_gpus])  # 统计总可用GPU数
        return number_free_gpus