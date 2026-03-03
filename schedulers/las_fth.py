from .scheduler_policy import SchedulingPolicy  # 导入调度策略基类
import pandas as pd  # 导入pandas库用于数据处理
from operator import getitem  # 导入getitem函数用于获取对象的元素

from typing import Optional  # 导入Optional类型用于类型注解


class Las(SchedulingPolicy):
    """
    实现Las调度器，基于最小已获得服务量的调度策略
    """

    def __init__(self, args):
        """
        初始化调度器，可以保存调度器需要的任何额外状态
        :param args: 参数对象，包含配置信息
        """
        self.metric_to_track = ["per_iter_time", "attained_service"]  # 要跟踪的指标
        self.default_metric_value = [0, 0]  # 指标的默认值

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
        schedule_info["job_order"] = sorted_job_order  # 记录排序后的作业顺序
        schedule_info["run_all_jobs"] = False  # 设置是否运行所有作业的标志

        return schedule_info  # 返回调度信息