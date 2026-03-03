from .scheduler_policy import SchedulingPolicy  # 导入调度策略基类
import pandas as pd  # 导入pandas库用于数据处理
from operator import getitem  # 导入getitem函数用于获取对象的元素

from typing import Optional  # 导入Optional类型用于类型注解


class Tiresias(SchedulingPolicy):
    """
    实现Tiresias调度器，基于最小已获得服务量的调度策略
    """

    def __init__(self, args, num_queus=1, service_per_queue=[1]):
        """
        初始化调度器，可以保存调度器需要的任何额外状态
        :param args: 参数对象，包含配置信息
        :param num_queus: 队列数量，默认为1
        :param service_per_queue: 每个队列的服务量限制列表，默认为[1]
        """
        self.metric_to_track = ["per_iter_time", "attained_service"]  # 要跟踪的指标
        self.default_metric_value = [0, 0]  # 指标的默认值
        self.queues = [[] for _ in range(num_queus)]  # 初始化队列
        self.service_per_queue = service_per_queue  # 每个队列的服务量限制

    @SchedulingPolicy.copy_arguments
    def schedule(
        self,
        job_dict: dict,
        node_info: dict,
        gpu_df: pd.DataFrame,
        global_placement_policy: Optional[str] = None,
    ) -> dict:
        # 对作业按照优先级和已获得服务量进行排序
        sorted_job_order = sorted(
            job_dict.items(),
            key=lambda x: (
                x[1]["job_priority"],
                x[1]["tracked_metrics"]["attained_service"],
            ),
        )
        schedule_info = dict()  # 创建调度信息字典
        queue_to_put_a_job = 0  # 初始化队列索引
        schedule_info["job_order"] = sorted_job_order  # 记录排序后的作业顺序
        schedule_info["run_all_jobs"] = False  # 设置是否运行所有作业的标志
        for jobs in sorted_job_order:
            # 遍历排序后的作业，将它们放入相应的队列中
            if (
                jobs[1]["tracked_metrics"]["attained_service"]
                < self.service_per_queue[queue_to_put_a_job]
            ):
                self.queues[queue_to_put_a_job].append(jobs)  # 将作业添加到队列中
        # 合并所有队列中的作业
        combine_across_all_list = list()
        for q in self.queues:
            combine_across_all_list.extend(q)  # 将队列中的作业合并到一个列表中
        return schedule_info  # 返回调度信息