import warnings  # 导入 warnings 库，用于管理警告信息

warnings.simplefilter(action="ignore", category=FutureWarning)  # 忽略 FutureWarning 类型的警告
import os  # 导入 os 模块，用于环境变量等操作
import argparse  # 导入 argparse 库，用于命令行参数解析
import schedulers  # 导入调度器相关模块
from placement import placement  # 从 placement 模块导入 placement 类或方法
import admission_control  # 导入入场控制模块
from blox import BloxManager  # 从 blox 包中导入 BloxManager 管理器
from blox import ClusterState  # 从 blox 包中导入 ClusterState，表示集群状态
from blox import JobState  # 从 blox 包中导入 JobState，表示作业状态
import blox.utils as utils  # 导入 blox.utils 模块并简写为 utils

def main(args):  # 主函数，args 为命令行参数
    admission_policy = admission_control.acceptAll(args)  # 设置默认的接纳策略为全部接受
    placement_policy = placement.JobPlacement(args)  # 设置默认的放置策略
    scheduling_policy = schedulers.Las(args)  # 设置默认的调度策略

    # blox_mgr = BloxManager(args)  # 初始化 BloxManager（初始化注释掉）

    if args.simulate:  # 如果启用仿真模式
        while True:  # 循环仿真，直到服务器主动结束
            # 需要实例化 BloxManager，因为它维护和 grpc 的连接
            blox_mgr = BloxManager(args)  # 新建 BloxManager 实例
            new_config = blox_mgr.rmserver.get_new_sim_config()  # 从远程服务端获取新的模拟配置
            if args.scheduler_name == "":  # 如果服务器配置调度器名称为空，则退出
                # 当 blox manager 不再发送名称时，终止
                blox_mgr.terminate_server()  # 终止服务器
                break  # 跳出循环，结束仿真
            if new_config["scheduler"] == "":  # 如果服务器返回的调度器名为空，说明结束
                break  # 跳出循环
            args.scheduler_name = new_config["scheduler"]  # 根据新的服务器配置，调整调度器名称
            args.load = new_config["load"]  # 调整当前负载
            args.placement_name = new_config["placement_policy"]  # 调整放置策略名称
            args.acceptance_policy = new_config["acceptance_policy"]  # 调整接纳策略名称
            args.start_id_track = new_config["start_id_track"]  # 跟踪起始 ID
            args.stop_id_track = new_config["stop_id_track"]  # 跟踪终止 ID

            # 更新新接收到的配置，重置实验环境
            blox_mgr.reset(args)  # 重置 BloxManager 状态
            cluster_state = ClusterState(args)  # 新建集群状态对象
            job_state = JobState(args)  # 新建作业状态对象

            # 选择要运行的策略模块
            if args.placement_name == "Place":  # 如果选择的放置策略为 "Place"
                placement_policy = placement.JobPlacement(args)  # 使用 Place 放置策略
            else:
                raise NotImplemented(  # 未实现的策略直接抛出异常
                    f"Placement Policy {args.placement_policy} not Implemented"
                )

            if args.acceptance_policy == "AcceptAll":  # 如果接纳策略为全部接受
                admission_policy = admission_control.acceptAll(args)

            elif args.acceptance_policy == "LoadBasedAccept-1.2x":  # 基于负载的 1.2倍门槛
                admission_policy = admission_control.loadBasedAccept(args, 1.2)
            elif args.acceptance_policy == "LoadBasedAccept-1.4x":  # 基于负载的 1.4倍门槛
                admission_policy = admission_control.loadBasedAccept(args, 1.4)
            else:
                raise NotImplemented(f"{args.acceptance_policy} not Implemented")  # 其他未实现直接报错

            if args.scheduler_name == "Las":  # LAS 调度策略
                scheduling_policy = schedulers.Las(args)

            elif args.scheduler_name == "Fifo":  # 先到先服务 FIFO
                scheduling_policy = schedulers.Fifo(args)

            elif args.scheduler_name == "Srtf":  # 短作业优先
                scheduling_policy = schedulers.Srtf(args)

            elif args.scheduler_name == "Optimus":  # Optimus 调度
                scheduling_policy = schedulers.Optimus(args)
            elif args.scheduler_name == "Tiresias":  # Tiresias 调度
                scheduling_policy = schedulers.Tiresias(args)

            else:
                raise NotImplemented(f"{args.scheduler_name} not Implemented")  # 其他未实现抛出异常

            simulator_time = 0  # 初始化仿真时间

            os.environ["sched_policy"] = args.scheduler_name  # 设置环境变量的调度策略名称
            os.environ["sched_load"] = str(args.load)  # 设置环境变量的负载指标

            while True:  # 内层循环，执行直到结束当前实验配置
                if blox_mgr.terminate:  # 检查是否需要终止
                    # 打印 JCT 和平均值
                    blox_mgr.terminate_server()  # 告知服务器终止
                    print("Terminate current config {}".format(args))  # 打印终止信息
                    break  # 结束本组配置循环

                blox_mgr.update_cluster(cluster_state)  # 更新集群状态
                # TODO: Clean update metrics  # 待完善：优化指标更新

                blox_mgr.update_metrics(cluster_state, job_state)  # 更新调度/集群运行指标
                new_jobs = blox_mgr.pop_wait_queue(args.simulate)  # 从等待队列中取出新作业

                accepted_jobs = admission_policy.accept(
                    new_jobs,
                    cluster_state,
                    job_state,
                )  # 按照接纳策略判断是否可以接纳新作业

                print("GPU Df {}".format(cluster_state.gpu_df))  # 打印 GPU 资源分布信息

                job_state.add_new_jobs(accepted_jobs)  # 将新接纳的作业加入 job_state
                new_job_schedule = scheduling_policy.schedule(job_state, cluster_state)  # 调用调度算法获得调度结果
                to_suspend, to_launch = placement_policy.place(
                    job_state, cluster_state, new_job_schedule
                )  # 按照放置策略得到要挂起和要启动的作业列表

                # 收集自定义指标
                utils.collect_custom_metrics(
                    job_state, cluster_state, {"num_preemptions": len(to_suspend)}
                )  # 记录抢占发生次数等自定义指标

                blox_mgr.exec_jobs(to_launch, to_suspend, cluster_state, job_state)  # 执行作业的启动与挂起操作
                if args.simulate:  # 如果为仿真模式，更新时间
                    simulator_time += args.round_duration  # 仿真时钟步进
                    blox_mgr.time += args.round_duration  # BloxManager 时间步进
                    job_state.time += args.round_duration  # 作业状态时间步进
                    # admission_policy.time += args.round_duration  # 可选：接纳策略的时间（如果有使用）

def parse_args(parser):  # 解析命令行参数的函数
    """
    parser : argparse.ArgumentParser
    返回带有实验相关的命令行参数的 parser
    """  # 解析参数描述翻译为中文
    parser.add_argument(
        "--scheduler", default="Las", type=str, help="调度策略名称"
    )  # 添加 --scheduler 参数，字符串类型，默认值 Las

    parser.add_argument(
        "--scheduler-name",
        default="Las",
        type=str,
        help="调度策略名称",
    )  # 添加 --scheduler-name 参数，字符串类型，默认 Las

    parser.add_argument(
        "--node-manager-port", default=50052, type=int, help="节点管理器 RPC 端口"
    )  # 节点管理器端口

    parser.add_argument(
        "--central-scheduler-port",
        default=50051,
        type=int,
        help="中心调度器 RPC 端口",
    )  # 中调度端口

    parser.add_argument(
        "--simulator-rpc-port",
        default=50050,
        type=int,
        help="仿真器 RPC 端口（获取配置用）",
    )  # 仿真端口

    parser.add_argument(
        "--acceptance-policy",
        default="accept_all",
        type=str,
        help="入场策略名称",
    )  # 作业入场策略

    parser.add_argument(
        "--placement-name",
        default="Las",
        type=str,
        help="放置策略名称",
    )  # 放置策略参数

    parser.add_argument(
        "--plot", action="store_true", default=False, help="是否绘图"
    )  # 是否输出作业/调度性能图表

    parser.add_argument(
        "--exp-prefix", type=str, help="log 文件名前缀（实验唯一标识）"
    )  # 实验前缀名

    parser.add_argument("--load", type=int, help="每小时作业数量")  # 作业负载

    parser.add_argument("--simulate", action="store_true", help="是否启用仿真模式")  # 仿真开关

    parser.add_argument(
        "--round-duration", type=int, default=300, help="每回合时长，单位秒"
    )  # 回合时长

    parser.add_argument(
        "--start-id-track", type=int, default=3000, help="起始跟踪作业 ID"
    )  # 跟踪 ID 起始

    parser.add_argument(
        "--stop-id-track", type=int, default=4000, help="终止跟踪作业 ID"
    )  # 跟踪 ID 终止

    args = parser.parse_args()  # 解析输入参数
    return args  # 返回参数对象

def _get_avg_jct(time_dict):  # 计算平均作业完成时间的辅助函数
    """
    从传入的字典里计算平均作业完成时间（JCT）
    """  # 注释翻译为中文
    values = list(time_dict.values())  # 取出所有时间数据元组
    count = 0  # 作业数量
    jct_time = 0  # 总 JCT
    for v in values:  # 遍历所有作业的提交和完成时间
        jct_time += v[1] - v[0]  # 完成-到达=每个 JCT
        count += 1  # 作业数加一

    return jct_time / count  # 返回平均值

if __name__ == "__main__":  # 脚本主入口
    args = parse_args(
        argparse.ArgumentParser(description="用于启动调度器的参数")  # 参数说明翻译成中文
    )

    main(args)  # 调用主调度算法
