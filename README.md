# MPTCP over Heterogeneous Paths: Wi-Fi + Cellular Scheduling Resilience

## Overview
This project evaluates the performance of Multipath TCP (MPTCP) in a heterogeneous network environment emulating **Wi-Fi** (Low Latency, Moderate Bandwidth) and **Cellular/5G** (High Latency, High Bandwidth). 

The testbed compares different MPTCP Schedulers (**Default** vs. **Backup**) and Congestion Control algorithms (**CUBIC** vs. **BBR**) to determine the optimal configuration for throughput stability and Flow Completion Time (FCT).

## Prerequisites

* **Operating System**: Ubuntu 24.04 LTS (or any Linux Distro with Kernel $\ge 5.6$).
* **Virtualization**: VMware Workstation/ESXi.
    * **CRITICAL**: Network Adapters must be set to **VMXNET3**. The default `e1000` driver causes instability, interrupt latency issues, and artificial throughput drops when testing MPTCP.
* **Dependencies**:
    ```bash
    sudo apt update
    sudo apt install iperf3 curl mptcpd python3-pip net-tools openssh-server
    pip3 install matplotlib pandas seaborn
    ```
* **Network Topology**:
    * **Server**: 1 NIC (IP: `192.168.227.130`)
    * **Client**: 2 NICs (Simulating Wi-Fi + Cellular, IP: `192.168.227.128`,IP: `192.168.227.129`).

## File Structure

### Experiment Orchestration
* `run_throughput_exp.py`: Automates `iperf3` tests for bulk data transfer. Handles fault injection (Link cuts) and metrics collection.
* `run_curl_fct_exp.py`: Automates `curl` tests to measure Flow Completion Time (FCT) for web-like traffic (200KB and 2MB objects).
* `run_iperf_fct_exp.py`: Variant of the experiment runner focusing on specific iperf scenarios.

### Server Utilities
* `iperf_server.py`: Simple Python wrapper to launch the iperf3 server in daemon mode.
* `curl_server.sh`: Sets up a Python `http.server` to serve files for the download tests.
* `tuning_tcp_buffers.sh`: **Important Script.** Increases kernel TCP read/write buffers (`rmem`/`wmem`) to prevent Head-of-Line (HoL) blocking during aggregation tests.

### Analysis & Visualization
* `plot_throughput.py`: Parses JSON logs from throughput experiments and generates timeline/bar charts.
* `plot_fct.py`: Parses JSON logs from curl experiments and generates FCT timeline/summary grids.

## Installation & Setup

1.  **Configure SSH (Client to Server):**
    The client scripts require password-less SSH access to the server to change Congestion Control settings dynamically (e.g., switching the server from Cubic to BBR).

2.  **Tune TCP Buffers:**
    Run this on **both** Client and Server. This is critical for high-bandwidth aggregation across heterogeneous links.
    ```bash
    sudo ./tuning_tcp_buffers.sh
    ```

## Running Experiments

### 1. Throughput Experiment (Bulk Data)
1.  **Server Side**: Start the iperf listener.
    ```bash
    sudo python3 iperf_server.py
    ```
2.  **Client Side**: Run the automated experiment suite.
    ```bash
    sudo python3 run_throughput_exp.py
    ```
    *This script will iterate through Aggregation/Backup modes and Cubic/BBR algorithms, injecting faults (link cuts) at t=8s.*

### 2. Flow Completion Time Experiment (Web Traffic)
1.  **Server Side**: Generate dummy files and start the web server.
    ```bash
    sudo sh curl_server.sh
    ```
2.  **Client Side**: Run the FCT automation.
    ```bash
    sudo python3 run_curl_fct_exp.py
    ```

## Analyzing Results
After experiments complete, results are saved in timestamped `experiment_results_*` directories. To generate graphs:

```bash
python3 plot_throughput.py
python3 plot_fct.py
```
