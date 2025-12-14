#!/usr/bin/env python3
import subprocess
import time
import os
import threading
import datetime
import shutil
import json
import statistics

# ================= CONFIGURATION =================

# Target Server IP
SERVER_IP = "192.168.227.130"
SERVER_PORT = 8000

# SSH Remote Control
REMOTE_SSH_TARGET = f"root@{SERVER_IP}" 

# Interface Names
IFACE_WIFI = "ens192"  # Link 1
IFACE_5G   = "ens224"  # Link 2

# Experiment Matrix
PATH_MODES = ["aggregation", "backup"]
CC_ALGOS = ["cubic", "bbr"] 

# Fault Scenarios
SCENARIOS = {
    "baseline":       "Normal operation",
    "wifi_fail":      "Failover Test: Cut off Wi-Fi at t=8s",
    "lte_fail":       "Robustness Test: Cut off 5G at t=8s",
    "signal_degrade": "BBR vs CUBIC Test: High BW + Packet Loss"
}

# Workloads
WORKLOADS = [
    {"type": "fct", "size": "200K", "total_time": 25, "interval": 0.5}, 
    {"type": "fct", "size": "2M",   "total_time": 30, "interval": 1.0}
]

# Result Path
RESULTS_DIR = f"./experiment_results_curl_{datetime.datetime.now().strftime('%Y%m%d_%H%M%S')}"

# ================= UTILS =================

def run_cmd(cmd, bg=False):
    if bg:
        return subprocess.Popen(cmd, shell=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return subprocess.run(cmd, shell=True, check=False, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

def check_requirements():
    if os.geteuid() != 0:
        print("Error: Must run as root.")
        exit(1)
    if shutil.which("curl") is None:
        print("Error: 'curl' not found.")
        exit(1)

def configure_remote_server(cc):
    """
    Uses SSH to set the Congestion Control on the SERVER (Sender).
    """
    if not REMOTE_SSH_TARGET:
        return

    print(f"    [REMOTE] Setting Server CC to {cc}...")
    try:
        cmd = f"ssh {REMOTE_SSH_TARGET} 'sysctl -w net.ipv4.tcp_congestion_control={cc}'"
        subprocess.run(cmd, shell=True, timeout=5, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except Exception as e:
        print(f"    [WARN] Failed to configure remote server via SSH: {e}")

def setup_network_init(mode="aggregation"):

    run_cmd(f"tc qdisc del dev {IFACE_WIFI} root 2> /dev/null")
    run_cmd(f"tc qdisc del dev {IFACE_5G} root 2> /dev/null")
    
    
    run_cmd(f"tc qdisc add dev {IFACE_WIFI} root netem delay 10ms 2ms rate 100mbit")
    run_cmd(f"tc qdisc add dev {IFACE_5G} root netem delay 20ms 5ms rate 500mbit")

    run_cmd(f"ip link set dev {IFACE_WIFI} up")
    run_cmd(f"ip link set dev {IFACE_5G} up")

    # MPTCP Limits
    run_cmd("ip mptcp limits set subflow 2")
    run_cmd("ip mptcp limits set add_addr_accepted 2")
    run_cmd("ip mptcp endpoint flush") 

    # Add Endpoints
    run_cmd(f"ip mptcp endpoint add 192.168.227.128 dev {IFACE_WIFI} subflow")

    if mode == "backup":
        run_cmd(f"ip mptcp endpoint add 192.168.227.129 dev {IFACE_5G} subflow backup")
    else:
        run_cmd(f"ip mptcp endpoint add 192.168.227.129 dev {IFACE_5G} subflow")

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

# ================= CORE LOGIC =================

def run_fct_loop(workload, json_file_path):
    """
    Simulates a session of Web Downloads using CURL.
    """
    filename = f"{workload['size']}.dat"
    target_url = f"http://{SERVER_IP}:{SERVER_PORT}/{filename}"
    
    total_time = workload['total_time']
    interval = workload['interval']
    
    start_time = time.time()
    flows_data = []
    
    print(f"    >>> Starting CURL Loop: {filename}, Window={total_time}s")

    while (time.time() - start_time) < total_time:
        loop_start = time.time()
        

        curl_cmd = [
            "mptcpize", "run", "curl", 
            "-s", 
            "--connect-timeout", "2",
            "-o", "/dev/null", 
            "-w", "%{time_total}", 
            target_url
        ]
        
        proc = subprocess.run(curl_cmd, capture_output=True, text=True, check=False)
        
        fct = None
        status = "error"
        
        if proc.returncode == 0:
            try:
                val = float(proc.stdout.strip())
                if val > 0:
                    fct = val
                    status = "ok"
            except ValueError:
                pass
        
        flows_data.append({
            "timestamp": round(loop_start - start_time, 2), 
            "fct": fct, 
            "status": status
        })
        
        if status == "ok":
            print(".", end="", flush=True)
        else:
            print("x", end="", flush=True)

        time.sleep(interval)

    print()

    valid_fcts = [x['fct'] for x in flows_data if x['fct'] is not None]
    

    if len(valid_fcts) == 0:
        print(f"    XXX [CRITICAL] 0 flows succeeded. Marking for Retry.")
        return False

    stats = {
        "count": len(valid_fcts),
        "failures": len(flows_data) - len(valid_fcts),
        "avg_fct": statistics.mean(valid_fcts) if valid_fcts else 0,
        "p95_fct": sorted(valid_fcts)[int(len(valid_fcts)*0.95)] if valid_fcts else 0,
        "min_fct": min(valid_fcts) if valid_fcts else 0,
        "max_fct": max(valid_fcts) if valid_fcts else 0,
        "timeline": flows_data
    }
    
    with open(json_file_path, 'w') as f:
        json.dump(stats, f, indent=4)

    return True

def run_single_test(mode, cc, scenario_name, workload, test_id):

    setup_network_init(mode=mode)
    
    configure_remote_server(cc)
    
    time.sleep(2) 

    final_json_file = os.path.join(RESULTS_DIR, f"{test_id}.json")


    fault_thread = None
    if scenario_name != "baseline":
        fault_thread = threading.Thread(target=inject_fault_thread, args=(scenario_name, 8))
        fault_thread.start()


    success = run_fct_loop(workload, final_json_file)


    if fault_thread and fault_thread.is_alive():
        fault_thread.join()
    
    print(f"    >>> Cooling down...")
    time.sleep(2)
    return success

# ================= MAIN =================

def main():
    check_requirements()
    os.makedirs(RESULTS_DIR, exist_ok=True)
    
    print(f"=== MPTCP CURL (FCT) SUITE ===")
    print(f"Output: {RESULTS_DIR}")

    test_queue = []
    for mode in PATH_MODES:
        for cc in CC_ALGOS:
            for scenario_name in SCENARIOS:
                for workload in WORKLOADS:
                    test_queue.append({
                        "mode": mode,
                        "cc": cc,
                        "scenario_name": scenario_name,
                        "workload": workload,
                        "desc": SCENARIOS[scenario_name]
                    })

    total_tests = len(test_queue)
    failed_tests = []


    print(f"\n=== PHASE 1: Execution ({total_tests} Tests) ===")
    
    for i, test in enumerate(test_queue):
        test_id = f"{test['mode']}_{test['cc']}_{test['scenario_name']}_{test['workload']['size']}"
        print(f"\nTest [{i+1}/{total_tests}]: {test_id}")
        print(f"    Desc: {test['desc']}")
        
        success = run_single_test(
            test['mode'], test['cc'], 
            test['scenario_name'], test['workload'], test_id
        )

        if not success:
            failed_tests.append(test)


    run_cmd(f"tc qdisc del dev {IFACE_WIFI} root 2> /dev/null")
    run_cmd(f"tc qdisc del dev {IFACE_5G} root 2> /dev/null")


    if len(failed_tests) > 0:
        print(f"\n\n=== PHASE 2: Retrying {len(failed_tests)} Failed Tests ===")
        still_failed = []
        
        for i, test in enumerate(failed_tests):
            test_id = f"{test['mode']}_{test['cc']}_{test['scenario_name']}_{test['workload']['size']}"
            print(f"\n[RETRY] [{i+1}/{len(failed_tests)}]: {test_id}")
            time.sleep(5)
            
            success = run_single_test(
                test['mode'], test['cc'], 
                test['scenario_name'], test['workload'], test_id
            )
            
            if not success:
                still_failed.append(test_id)
        
        if still_failed:
            print(f"\nFinal Failures: {len(still_failed)}")
        else:
            print("\nAll retries succeeded!")
    else:
        print("\n=== Experiment Finished: Perfect Run! ===")

if __name__ == "__main__":
    main()