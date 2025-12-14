#!/usr/bin/env python3
import subprocess
import os
import shutil
import time

# ================= CONFIGURATION =================

IFACE_NAME = "ens192" 
SERVER_IP  = "192.168.227.130"

# ================= UTILS =================

def run_cmd(cmd):
    """Runs a shell command."""
    print(f"CMD: {cmd}")
    subprocess.run(cmd, shell=True, check=False)

def check_requirements():
    if os.geteuid() != 0:
        print("Error: Must run as root.")
        exit(1)
    if shutil.which("mptcpize") is None:
        print("Error: 'mptcpize' not found. Please install mptcpd.")
        exit(1)
    if shutil.which("iperf3") is None:
        print("Error: 'iperf3' not found.")
        exit(1)

def setup_network():
    print(f">>> Configuring Interface {IFACE_NAME}...")
    
    run_cmd(f"ip link set dev {IFACE_NAME} up")

    run_cmd("ip mptcp limits set subflow 2")
    
    run_cmd("ip mptcp limits set add_addr_accepted 2")
    
    run_cmd("ip mptcp endpoint flush")

    print(">>> Network Configured.")

def start_iperf_server():
    print(">>> Starting iperf3 Server (Daemon Mode)...")
    
    run_cmd("killall iperf3 2> /dev/null")
    time.sleep(1)
    
    # Start mptcpize iperf3 server
    cmd = "mptcpize run iperf3 -s -D"
    run_cmd(cmd)
    
    print(f">>> iperf3 is listening on {SERVER_IP} (MPTCP enabled)")

# ================= MAIN =================

def main():
    check_requirements()
    
    print("=== MPTCP SINGLE-HOMED SERVER SETUP ===")
    
    setup_network()
    start_iperf_server()
    
    print("\nServer is ready.")
    print(f"Monitor active MPTCP sockets with: watch -n 1 'ss -M'")

if __name__ == "__main__":
    main()
