import os  # 引入os模块，用于文件和操作系统交互
import sys  # 引入sys模块，用于操作Python运行环境
import pickle  # 引入pickle模块，用于对象的序列化和反序列化
import math  # 引入math模块，进行数学运算
import logging  # 引入logging模块，用于日志管理
import numpy as np  # 引入numpy模块，进行科学计算和矩阵运算
import pandas as pd  # 引入pandas模块，进行数据处理

# 添加当前文件路径到sys.path，以便导入本地模块
sys.path.append(os.path.dirname(__file__))  # 将当前脚本所在目录添加到模块搜索路径
print(sys.path)  # 打印当前的模块搜索路径，方便调试

# 引入自定义模块parse_philly_jobs
import parse_philly_jobs
from utils import (
    poisson_next_arrival_time,  # 从utils导入泊松到达时间生成函数
    get_total_iteration,  # 获取总迭代次数函数
    get_total_iteration_exp,  # 获取指数分布迭代次数函数
    get_job_gpu_demand,  # 获取作业所需GPU函数
    get_gavel_like_iter,  # 获取类似gavel的迭代次数函数
)
from job import Job  # 从job模块导入Job类
from stats import DataSeries  # 从stats模块导入DataSeries类
from queue import PriorityQueue  # 从queue模块导入优先队列
from model_zoo import ModelZoo  # 从model_zoo模块导入ModelZoo类
from model_zoo import ModelAssignment  # 导入模型分配方式枚举
from task import TaskName  # 从task模块导入任务名称枚举


class Workload(object):  # 定义Workload类，用于生成训练作业负载
    """
    生成训练任务负载（工作集）
    """

    def __init__(
        self,
        cluster_job_log,  # 群集作业日志
        jobs_per_hour=5,  # 每小时作业数，默认为5
        sum_attempts=True,  # 是否统计尝试次数，默认为True
        exponential=False,  # 是否用指数分布产生作业，默认为False
        multigpu=False,  # 是否为多GPU作业，默认为False
        debug_multi=False,  # 多GPU调试开关
        prioritize=False,  # 是否优先级调度
        small_trace=False,  # 是否只用小规模trace
        series_id_filter=(4000, 5000),  # 用于优先级过滤的series id范围
        model_class_split=(30, 60, 10),  # 模型类型占比：图片、文本、语音
        per_server_size=None,  # 服务器资源配置
        num_jobs_default=5,  # 合成负载时的默认作业数量
        trace=None,  # 记录回放文件
    ):
        if trace is not None:  # 如果指定了trace文件
            self.workload_type = "replay"  # 使用回放模式
        elif cluster_job_log is None:  # 如果没有群作业日志
            self.workload_type = "synthetic"  # 使用合成数据
        else:  # 默认
            self.workload_type = "philly"  # 使用philly集群日志
        self.job_id = 0  # 作业id从0开始
        self.jobs_per_hour = jobs_per_hour  # 每小时作业数
        self.prioritize = prioritize  # 是否优先级
        self.series_id_filter = series_id_filter  # 优先级id区间

        self.per_server_size = per_server_size  # 服务器资源上限

        # 三类任务的比例顺序：图片，文本，语音
        self.model_class_split = model_class_split  # 模型类别比例设置

        # 模型分配方式
        # self.model_assignment_option = ModelAssignment.FAIR  # 公平分配
        # self.model_assignment_option = ModelAssignment.RANDOM  # 随机分配
        self.model_assignment_option = ModelAssignment.OVERALL  # 全局分配
        # self.model_assignment_option = ModelAssignment.RUNNABLE  # 可运行分配
        # 初始化模型库
        self.model_zoo = ModelZoo(
            image_percent=model_class_split[0],  # 图像模型百分比
            lang_percent=model_class_split[1],  # 语言模型百分比
            speech_percent=model_class_split[2],  # 语音模型百分比
            assignment=self.model_assignment_option,  # 模型分配方式
        )

        self.num_classes = len(self.model_zoo)  # 模型总类别数
        if self.workload_type == "philly":  # 如果是philly日志负载
            self.jobs = self.get_philly_jobs(
                cluster_job_log,
                sum_attempts,
                exponential,
                multigpu,
                debug_multi,
                small_trace,
            )
            self.total_jobs = len(self.jobs)  # 总作业数

        elif self.workload_type == "replay":  # 如果是trace文件
            self.jobs = self.populate_from_trace(self.trace)  # 从trace加载作业
            self.total_jobs = len(self.jobs)  # 总作业数
        else:  # 默认合成负载
            self.jobs = self.default_workload(jobs=num_jobs_default)  # 生成默认负载
            self.total_jobs = len(self.jobs)  # 总作业数

    def add_runnable_job(self, job_class_id):  # 添加可运行作业
        self.model_zoo.add_runnable_job(job_class_id)  # 通知模型库

    def remove_runnable_job(self, job_class_id):  # 移除可运行作业
        self.model_zoo.remove_runnable_job(job_class_id)  # 通知模型库

    def get_philly_jobs(
        self,
        cluster_job_log,
        sum_attempts,
        exponential=False,
        multigpu=False,
        debug_multi=False,
        small_trace=False,
    ):
        jobs = []  # 作业列表
        if not sum_attempts:  # 不合并重复尝试
            # 根据不同组合，确定pickle文件名，便于缓存
            if small_trace and not multigpu:
                fname = "philly_jobs_no_sum_attempts_static_single.pickle"
            elif small_trace and multigpu:
                fname = "philly_jobs_no_sum_attempts_static_multi.pickle"
            elif exponential and debug_multi:
                fname = "philly_jobs_no_sum_attempts_exp_multidebug.pickle"
            elif not exponential and debug_multi:
                fname = "philly_jobs_no_sum_attempts_multidebug.pickle"
            elif exponential and multigpu:
                fname = "philly_jobs_no_sum_attempts_exp_multi.pickle"
            elif exponential and not multigpu:
                fname = "philly_jobs_no_sum_attempts_exp_single.pickle"
            elif not exponential and not multigpu:
                fname = "philly_jobs_no_sum_attempts_single.pickle"
            elif not exponential and multigpu:
                fname = "philly_jobs_no_sum_attempts_multi.pickle"
            else:
                fname = "philly_jobs_no_sum_attempts.pickle"

            if os.path.exists(fname):  # 如果pickle缓存文件已经存在
                jobs = pickle.load(open(fname, "rb"))  # 直接加载
            else:  # 否则重新解析并保存
                jobs = parse_philly_jobs.parse_jobs(
                    cluster_job_log,
                    sum_attempts,
                    exponential,
                    multigpu,
                    debug_multi,
                    small_trace,
                )
                pickle.dump(jobs, open(fname, "wb"))
        else:  # 合并重试
            # 下面同理构造文件名
            if small_trace and not multigpu:
                fname = "philly_jobs_sum_attempts_static_single.pickle"
            elif small_trace and multigpu:
                fname = "philly_jobs_sum_attempts_static_multi.pickle"
            elif exponential and debug_multi:
                fname = "philly_jobs_sum_attempts_exp_multidebug.pickle"
            elif not exponential and debug_multi:
                fname = "philly_jobs_sum_attempts_multidebug.pickle"
            elif exponential and multigpu:
                fname = "philly_jobs_sum_attempts_exp_multi.pickle"
            elif exponential and not multigpu:
                fname = "philly_jobs_sum_attempts_exp_single.pickle"
            elif not exponential and not multigpu:
                fname = "philly_jobs_sum_attempts_single.pickle"
            elif not exponential and multigpu:
                fname = "philly_jobs_sum_attempts_multi.pickle"
            else:
                fname = "philly_jobs_sum_attempts.pickle"

            if os.path.exists(fname):  # 存在文件，直接读取
                jobs = pickle.load(open(fname, "rb"))
            else:  # 否则重新解析并保存
                jobs = parse_philly_jobs.parse_jobs(
                    cluster_job_log,
                    sum_attempts,
                    exponential,
                    multigpu,
                    debug_multi,
                    small_trace,
                )
                pickle.dump(jobs, open(fname, "wb"))

        return jobs  # 返回作业列表

    def add_synergy_profile(self, job):  # 为作业添加synergy性能和资源曲线
        # 获取对应的模型对象
        model_id = job.job_class_id  # 获取作业的模型类别
        job_model = self.model_zoo.model(model_id, job.job_gpu_demand)  # 获取模型
        job.job_model = job_model  # 赋值作业模型
        job.synergy_speedup = job.job_model.speedup  # synergy加速比
        job.tput = job_model.tput  # 吞吐
        update_speed = False  # 是否需要调整speedup
        try:
            job.synergy_res_matrix = job_model.synergy_res_score  # 资源矩阵
            job.synergy_storage_matrix = job_model.synergy_storage_score  # 存储矩阵
            job.job_placement_penalty = job_model.placement_penalty  # 位置惩罚

            # 作业CPU、内存、存储需求的理想计算（单位：原始值）
            job.job_cpu_demand_orig = job.job_gpu_demand * job_model.cpu_per_gpu  # CPU总需求
            job.job_mem_demand_orig = job.job_gpu_demand * job_model.mem_per_gpu  # 内存总需求
            job.job_sspeed_demand_orig = job.job_gpu_demand * job_model.sspeed_per_gpu  # 存储带宽需求

            if job.job_cpu_demand_orig > self.per_server_size[1]:  # 超出CPU上限
                cpu_ratio = self.per_server_size[1] / job.job_cpu_demand_orig  # 调整系数
                job.job_cpu_demand_orig = self.per_server_size[1]  # 限制为最大
                update_speed = True  # 需要调整速度
                if job.job_gpu_demand > self.per_server_size[0]:  # GPU也超出
                    job.job_cpu_demand_orig = job.job_gpu_demand * (
                        self.per_server_size[1] / self.per_server_size[0]
                    )
                    job.synergy_speedup = 1  # 速度降为1
                    update_speed = False

            if job.job_mem_demand_orig > self.per_server_size[2]:  # 超出内存上限
                mem_ratio = self.per_server_size[2] / job.job_mem_demand_orig
                job.job_mem_demand_orig = self.per_server_size[2]
                update_speed = True
                if job.job_gpu_demand > self.per_server_size[0]:
                    job.job_mem_demand_orig = job.job_gpu_demand * (
                        self.per_server_size[2] / self.per_server_size[0]
                    )
                    job.synergy_speedup = 1
                    update_speed = False

            if job.job_sspeed_demand_orig > self.per_server_size[3]:  # 超出存储上限
                sspeed_ratio = self.per_server_size[3] / job.job_sspeed_demand_orig
                job.job_sspeed_demand_orig = self.per_server_size[3]
                update_speed = True
                if job.job_gpu_demand > self.per_server_size[0]:
                    job.job_sspeed_demand_orig = job.job_gpu_demand * (
                        self.per_server_size[3] / self.per_server_size[0]
                    )
                    job.synergy_speedup = 1
                    update_speed = False

            job.job_cpu_demand = job.job_cpu_demand_orig  # 最终CPU需求
            job.job_mem_demand = job.job_mem_demand_orig  # 最终内存
            job.job_sspeed_demand = job.job_sspeed_demand_orig  # 最终存储带宽
        except:
            raise ValueError("没有找到合适的模型(profile)")

        # 目前只用CPU调整训练速度。真实profile矩阵能更精确
        # 近似：用理想配置与公平share直线拟合
        if update_speed:
            speedup_diff = job.synergy_speedup - 1  # 速度增益
            ideal_cpu = job.job_gpu_demand * job_model.cpu_per_gpu  # 理想CPU
            fair_cpu = job.job_gpu_demand * (
                self.per_server_size[1] / self.per_server_size[0]
            )  # 公平分配下的CPU
            cpu_diff = ideal_cpu - fair_cpu  # 差值
            # TODO: 注释日志输出
            # if cpu_diff == 0:
            # self.logger.info(
            # "{}: fair={}, ideal={}".format(str(job), fair_cpu, ideal_cpu)
            # )
            # raise ValueError("Shoudl not adjust speedup here")
            slope = speedup_diff / cpu_diff  # 斜率（线性变化）
            # y = y1 + m(x-x1) 线性公式
            # x1 = 修改前的cpu
            new_speedup = 1 + slope * (job.job_cpu_demand - fair_cpu)  # 线性推算新speedup

            # self.logger.info("{}: orig={}, new={}, old_cpu={}, new_cpu={}".format(str(job), job.synergy_speedup, new_speedup, ideal_cpu, job.job_cpu_demand))
            job.synergy_speedup = new_speedup  # 更新speedup
        # 更新迭代时间与次数。模型自带每GPU下的公平迭代时间
        job.job_iteration_time = job_model.iteration_time  # 作业每次迭代时间
        job.synergy_speedup_orig = job.synergy_speedup  # 原始speedup保存
        # job.job_iteration_time = (job_model.iteration_time/job.job_gpu_demand)

        # 仅对philly数据集，统一设置#iteration
        # 总迭代步数固定，假设全用fair-share资源（[1s每步]）
        if job.iter_is_duration:
            job.job_total_iteration = int(
                job.job_total_iteration / job.job_iteration_time
            )

    def analyze_philly_trace(self):  # 统计philly trace的信息
        total_job_durations = DataSeries(
            ["empty column", "time (hours)"],
            series_id_filter=(0, self.total_jobs),
            no_filter=True,
        )

        total_gpu_demand = DataSeries(
            ["time (hours)", "total gpu demand"],
            series_id_filter=(0, self.total_jobs),
            no_filter=True,
        )

        self.jobs.sort(key=lambda job: job.job_arrival_time)  # 按到达时间排序
        q = PriorityQueue()  # 优先队列
        for job in self.jobs:
            total_job_durations.put(0, job.job_duration, 0)  # 作业持续时间
            q.put((job.job_arrival_time, job.job_gpu_demand))  # 到达时间增加GPU需求
            q.put((job.job_arrival_time + job.job_duration, -job.job_gpu_demand))  # 结束时间减少GPU需求
        while not q.empty():
            (time, delta_gpu_demand) = q.get()  # 事件出队
            total_gpu_demand.put_delta(time, delta_gpu_demand, 0)  # 更新GPU利用序列
        total_gpu_demand.plot_step()  # 绘制随时间GPU需求
        total_job_durations.plot_cdf()  # 绘制作业时长分布

    def generate_next_job(self, last_job_arrival_time, arrival=-1):  # 生成下一个作业
        if self.workload_type == "philly":  # 如果采用philly trace
            job = self.jobs[self.job_id % self.total_jobs]  # 循环获取现有作业
            job.job_id = self.job_id  # 重新设置job id
            if arrival >= 0:  # 如果外部指定到达时间
                job.job_arrival_time = round(arrival + job.job_id * 0.001, 3)  # 细微扰动防止冲突
            else:  # 不指定，泊松过程生成作业
                inter_arrival_time = poisson_next_arrival_time(self.jobs_per_hour)  # 生成到达间隔
                job.job_arrival_time = last_job_arrival_time + inter_arrival_time  # 计算到达时间
            if self.prioritize:
                if self.series_id_filter[0] <= job.job_id < self.series_id_filter[1]:
                    job.job_priority = 1
        else:  # 合成负载
            job_id = self.job_id
            tenant_id = 0
            inter_arrival_time = poisson_next_arrival_time(self.jobs_per_hour)
            job_arrival_time = last_job_arrival_time + inter_arrival_time

            job_iteration_time = 1  # 默认每步1秒
            job_total_iteration = get_gavel_like_iter()  # 迭代步数
            # job_total_iteration = get_total_iteration_exp(5000, 600000)
            # job_total_iteration = get_total_iteration(5000, 140000)

            # job_total_iteration = get_total_iteration(5000, 500000)
            # job_total_iteration = get_total_iteration(5000, 50000)
            # job_total_iteration = get_total_iteration(360, 1080)
            job_gpu_demand = get_job_gpu_demand()  # GPU需求
            job_packing_score = None
            job_placement_score = None
            synergy_res_matrix = None
            synergy_storage_matrix = None
            job = Job(
                job_id,
                job_arrival_time,
                job_iteration_time,
                job_total_iteration,
                job_gpu_demand,
                job_packing_score,
                job_placement_score,
                synergy_res_matrix,
                synergy_storage_matrix,
                tenant_id,
                iter_is_duration=True,  # 默认按duration
            )
        self.job_id += 1  # 作业计数加一

        job.job_task, job.job_class_id = self.model_zoo.get_job_class()  # 分配类别

        # 更新job迭代时间等属性，根据选定的模型和配置
        # 添加模型分配与性能profile

        # TODO: 目前暂不自动加synergy profile
        # self.add_synergy_profile(job)

        # self.logger.info("Job {}, class={}, task={}".format(job.job_id, job.job_class_id, job.job_task))
        return job  # 返回生成的作业对象

    def print_job_task_split(self):  # 打印不同类别任务比例
        print("-" * 50)
        self.model_zoo.print_task_splits()  # 调用模型库打印分布
        print("-" * 50)

    def get_job_task_split(self):  # 获取不同任务类别的可运行/总作业
        tasks = self.model_zoo.tasks  # 获取各类任务
        return (
            list(task.runnable_jobs for task in tasks.values()),  # 可运行作业数
            list(task.total_jobs for task in tasks.values()),  # 总作业数
        )

    def get_current_job_id(self):  # 当前job id指针
        return self.job_id

    def online_workload(self, jobs_per_hour):  # 生成在线负载，按给定速率
        num_hours = 24 * 4  # 总模拟时长 4天
        num_jobs = int(math.ceil(jobs_per_hour)) * num_hours  # 总作业量
        tenant_id = 0
        job_ids = np.arange(num_jobs)  # 作业id数组
        job_arrival_times = [0] * num_jobs
        last_arrival_time = 0
        for i in job_ids:
            inter_arrival_time = poisson_next_arrival_time(jobs_per_hour)  # 泊松间隔
            last_arrival_time = last_arrival_time + inter_arrival_time  # 累计到达时间
            job_arrival_times[i] = last_arrival_time
        job_iteration_times = [5] * num_jobs  # 固定迭代时间
        job_total_iterations = [720] * num_jobs  # 固定总迭代
        job_gpu_demands = [4] * num_jobs  # 固定需求
        job_packing_scores = np.zeros((num_jobs, num_jobs))  # 全零packing分数
        num_placement_options = 2
        job_placement_scores = np.ones((num_jobs, num_placement_options))  # 全1的placement分数

        jobs = []
        for job_id in job_ids:
            job = Job(
                job_id,
                job_arrival_times[job_id],
                job_iteration_times[job_id],
                job_total_iterations[job_id],
                job_gpu_demands[job_id],
                job_packing_scores[job_id],
                job_placement_scores[job_id],
                None,
                None,
                tenant_id,
            )
            jobs.append(job)
        return jobs

    def populate_from_trace(self, trace):  # 从trace文件恢复作业
        # trace格式: <job_id, model_name, arrival_time, num_iters, gpu_demand>
        jobs = []
        with open(trace, "r") as fr:
            for line in fr:
                job_stats = line.strip().split(",")  # 切分字段
                job = Job(
                    int(job_stats[0]),
                    float(job_stats[2]),
                    1,
                    int(job_stats[3]),
                    # 1,
                    int(job_stats[4]),
                    None,
                    None,
                    None,
                    None,
                    0,
                    iter_is_duration=False,  # 按迭代步数
                )
                job.job_task, job.job_class_id = self.model_zoo.get_job_class_by_name(
                    job_stats[1]
                )  # 按名称匹配类别
                self.add_synergy_profile(job)  # 添加profile
                jobs.append(job)
        return jobs

    def default_workload(self, jobs=5):  # 默认合成负载生成
        tenant_id = 0
        num_jobs = jobs  # 指定作业数
        job_ids = np.arange(num_jobs)  # 作业id
        job_arrival_times = [0] * num_jobs  # 默认0到达
        job_iteration_times = [1] * num_jobs  # 每步1秒
        # job_total_iterations = [1000, 2000 ,3000 ,3000 ,3000]
        # job_total_iterations = [1000, 2000 ,3000 ,3000]
        # job_total_iterations = [2000]
        job_total_iterations = [2000] * num_jobs  # 固定2000步
        job_gpu_demands = [1] * num_jobs  # 单GPU

        jobs = []
        for job_id in job_ids:
            job = Job(
                job_id,
                job_arrival_times[job_id],
                job_iteration_times[job_id],
                job_total_iterations[job_id],
                job_gpu_demands[job_id],
                None,
                None,
                None,
                None,
                tenant_id,
                iter_is_duration=True,
            )
            jobs.append(job)
            job.job_task = TaskName.IMAGE  # 全部归为图像
            job.job_class_id = 0
            self.add_synergy_profile(job)  # 生成profile
        return jobs

    def get_all_jobs(self):  # 获取全部作业
        return self.jobs

    def get_num_jobs(self):  # 获取作业总数
        return len(self.jobs)
