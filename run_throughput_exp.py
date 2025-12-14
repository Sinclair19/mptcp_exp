#!/usr/bin/env python3
import subprocess
import time
import os
import threading
import datetime
import shutil

# ================= 配置区域 =================

# 目标服务器 IP
SERVER_IP = "192.168.227.130"

# 接口名称
IFACE_WIFI = "ens192"  # Link 1
IFACE_5G   = "ens224"  # Link 2

# 实验矩阵
PATH_MODES = ["aggregation", "backup"]
CC_ALGOS = ["cubic", "bbr"] 
SCHEDULERS = ["default"] 

# 故障场景
SCENARIOS = {
    "baseline":      "Normal operation",
    "wifi_fail":     "Failover Test: Cut off Wi-Fi at t=8s",
    "lte_fail":      "Robustness Test: Cut off 5G at t=8s",
    "signal_degrade":"BBR vs CUBIC Test: High BW + Packet Loss"
}

# 负载
WORKLOADS = [
    {"type": "throughput", "duration": 20}
]

# 结果保存路径
RESULTS_DIR = f"./experiment_results_{datetime.datetime.now().strftime('%Y%m%d_%H%M%S')}"

# ================= 工具函数 =================

def run_cmd(cmd, bg=False):
    if bg:
        return subprocess.Popen(cmd, shell=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return subprocess.run(cmd, shell=True, check=False, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

def check_requirements():
    if os.geteuid() != 0:
        print("Error: Must run as root.")
        exit(1)
    if shutil.which("mptcpize") is None:
        print("Error: 'mptcpize' not found. Please install mptcpd.")
        exit(1)

def setup_network_init(mode="aggregation"):
    # print(f"    >>> [NET SETUP] Mode: {mode.upper()}") # 减少日志输出，保持清爽
    run_cmd(f"tc qdisc del dev {IFACE_WIFI} root 2> /dev/null")
    run_cmd(f"tc qdisc del dev {IFACE_5G} root 2> /dev/null")
    
    run_cmd(f"tc qdisc add dev {IFACE_WIFI} root netem delay 5ms 1ms rate 100mbit")
    run_cmd(f"tc qdisc add dev {IFACE_5G} root netem delay 40ms 15ms rate 500mbit")

    run_cmd(f"ip link set dev {IFACE_WIFI} up")
    run_cmd(f"ip link set dev {IFACE_5G} up")

    run_cmd("ip mptcp limits set subflow 2")
    run_cmd("ip mptcp limits set add_addr_accepted 2")
    run_cmd("ip mptcp endpoint flush") 

    run_cmd(f"ip mptcp endpoint add 192.168.227.128 dev {IFACE_WIFI} subflow")

    if mode == "backup":
        run_cmd(f"ip mptcp endpoint add 192.168.227.129 dev {IFACE_5G} subflow backup")
    else:
        run_cmd(f"ip mptcp endpoint add 192.168.227.129 dev {IFACE_5G} subflow")

def apply_kernel_config(sched, cc):
    run_cmd(f"sysctl -w net.ipv4.tcp_congestion_control={cc}")
    try:
        run_cmd(f"sysctl -w net.mptcp.scheduler={sched}")
    except:
        run_cmd(f"sysctl -w net.mptcp.mptcp_scheduler={sched}")

def inject_fault_thread(scenario_name, delay_sec=8):
    time.sleep(delay_sec)
    
    if scenario_name == "wifi_fail":
        print(f"    !!! [FAULT] Cutting Wi-Fi Link ({IFACE_WIFI}) !!!")
        run_cmd(f"ip link set dev {IFACE_WIFI} down")
        time.sleep(5)
        print(f"    >>> [RECOVERY] Restoring Wi-Fi Link")
        run_cmd(f"ip link set dev {IFACE_WIFI} up")
        
    elif scenario_name == "lte_fail":
        print(f"    !!! [FAULT] Cutting 5G Link ({IFACE_5G}) !!!")
        run_cmd(f"ip link set dev {IFACE_5G} down")
        time.sleep(5)
        run_cmd(f"ip link set dev {IFACE_5G} up")

    elif scenario_name == "signal_degrade":
        print(f"    !!! [FAULT] 5G Signal Lossy (BW=500M, Loss=3%) !!!")
        run_cmd(f"tc qdisc change dev {IFACE_5G} root netem delay 50ms 10ms loss 3% rate 500mbit")

# ================= 核心测试逻辑封装 =================

def run_single_test(mode, sched, cc, scenario_name, workload, test_id):
    """
    运行单个测试用例。
    返回: True (成功), False (失败/报错)
    """
    run_cmd("killall iperf3 2> /dev/null")
    
    # 1. 网络初始化
    setup_network_init(mode=mode)
    apply_kernel_config(sched, cc)
    time.sleep(2) # 等待路由稳定

    json_file = os.path.join(RESULTS_DIR, f"{test_id}.json")

    if os.path.exists(json_file):
        os.remove(json_file)

    # 2. 故障注入线程准备
    fault_thread = None
    if scenario_name != "baseline":
        fault_thread = threading.Thread(target=inject_fault_thread, args=(scenario_name, 8))
        fault_thread.start()

    # 3. 运行负载
    print(f"    >>> Running iperf3 ({workload['duration']}s)...")
    iperf_cmd = [
        "mptcpize", "run", "iperf3", 
        "-c", SERVER_IP, 
        "-t", str(workload['duration']),
        "--connect-timeout", "5000", # 连接超时
        "-J", "--logfile", json_file
    ]
    
    success = True
    try:
        subprocess.run(iperf_cmd, check=True)
    except subprocess.CalledProcessError:
        print(f"    XXX [ERROR] iperf3 failed for {test_id}")
        success = False

    # 4. 清理线程
    if fault_thread and fault_thread.is_alive():
        fault_thread.join()
    
    print(f"    >>> Cooling down...")
    time.sleep(3)
    return success

# ================= 主程序 =================

def main():
    check_requirements()
    os.makedirs(RESULTS_DIR, exist_ok=True)
    
    print(f"=== MPTCP EXPERIMENT SUITE (With Retry Logic) ===")
    print(f"Output: {RESULTS_DIR}")

    # 生成测试队列
    test_queue = []
    for mode in PATH_MODES:
        for sched in SCHEDULERS:
            for cc in CC_ALGOS:
                for scenario_name in SCENARIOS:
                    for workload in WORKLOADS:
                        test_queue.append({
                            "mode": mode,
                            "sched": sched,
                            "cc": cc,
                            "scenario_name": scenario_name,
                            "workload": workload,
                            "desc": SCENARIOS[scenario_name]
                        })

    total_tests = len(test_queue)
    failed_tests = [] # 存储失败的测试用例

    # --- 第一轮：主测试循环 ---
    print(f"\n=== PHASE 1: Main Execution ({total_tests} Tests) ===")
    
    for i, test in enumerate(test_queue):
        test_id = f"{test['mode']}_{test['sched']}_{test['cc']}_{test['scenario_name']}"
        print(f"\nTest [{i+1}/{total_tests}]: {test_id}")
        print(f"    Desc: {test['desc']}")

        success = run_single_test(
            test['mode'], test['sched'], test['cc'], 
            test['scenario_name'], test['workload'], test_id
        )

        if not success:
            failed_tests.append(test)

    # 清理环境
    run_cmd(f"tc qdisc del dev {IFACE_WIFI} root 2> /dev/null")
    run_cmd(f"tc qdisc del dev {IFACE_5G} root 2> /dev/null")

    # --- 第二轮：重试失败项目 ---
    if len(failed_tests) > 0:
        print(f"\n\n==============================================")
        print(f"=== PHASE 2: Retrying {len(failed_tests)} Failed Tests ===")
        print(f"==============================================\n")
        
        still_failed = []
        
        for i, test in enumerate(failed_tests):
            test_id = f"{test['mode']}_{test['sched']}_{test['cc']}_{test['scenario_name']}"
            print(f"\n[RETRY] [{i+1}/{len(failed_tests)}]: {test_id}")
            
            # 在重试前给一点额外的稳定时间
            time.sleep(2)
            
            success = run_single_test(
                test['mode'], test['sched'], test['cc'], 
                test['scenario_name'], test['workload'], test_id
            )
            
            if not success:
                still_failed.append(test_id)
        
        print("\n=== Experiment Finished ===")
        if still_failed:
            print(f"Final Failures ({len(still_failed)}):")
            for f in still_failed:
                print(f" - {f}")
        else:
            print("All retries succeeded!")
            
    else:
        print("\n=== Experiment Finished: No Failures! ===")

    # 最终环境恢复
    run_cmd(f"tc qdisc del dev {IFACE_WIFI} root 2> /dev/null")
    run_cmd(f"tc qdisc del dev {IFACE_5G} root 2> /dev/null")

if __name__ == "__main__":
    main()