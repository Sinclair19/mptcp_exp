import os
import json
import glob
import matplotlib.pyplot as plt
import pandas as pd
import seaborn as sns

# ================= CONFIGURATION =================

#RESULTS_DIR = None 
RESULTS_DIR = "./experiment_results_20251130_235524"

# OUTPUT_FOLDER
OUTPUT_SUBDIR = "plots"

sns.set_theme(style="whitegrid")
plt.rcParams['font.sans-serif'] = ['Arial', 'DejaVu Sans']
plt.rcParams['axes.unicode_minus'] = False

CUSTOM_PALETTE = {"cubic": "tab:blue", "bbr": "tab:orange"}

CUSTOM_DASHES = {"aggregation": "", "backup": (2, 2)}

# ================= HELPER FUNCTINO =================

def find_latest_results_dir():
    dirs = [d for d in os.listdir(".") if os.path.isdir(d) and d.startswith("experiment_results_")]
    if not dirs:
        return None

    dirs.sort(reverse=True)
    return dirs[0]

def parse_filename(filename):
    """
    解析文件名: mode_sched_cc_scenario.json
    例如: aggregation_default_cubic_wifi_fail.json
    """
    base = os.path.basename(filename).replace(".json", "")
    parts = base.split('_')
    
    if len(parts) < 4:
        return None, None, None, None
        
    mode = parts[0]
    sched = parts[1]
    cc = parts[2]
    scenario = "_".join(parts[3:])
    
    return mode, sched, cc, scenario

def load_data(results_dir):
    data_list = []
    files = glob.glob(os.path.join(results_dir, "*.json"))
    
    print(f"Loading data from: {results_dir}")
    print(f"Found {len(files)} JSON files.")
    
    for f in files:
        try:
            with open(f, 'r') as json_file:
                try:
                    raw_data = json.load(json_file)
                except json.JSONDecodeError:
                    print(f"Skipping empty/corrupt file: {f}")
                    continue

            mode, sched, cc, scenario = parse_filename(f)
            if mode is None: continue
            
            if 'intervals' in raw_data:
                for point in raw_data['intervals']:
                    data_list.append({
                        'Mode': mode,
                        'CC': cc,
                        'Scenario': scenario,
                        'Time': point['sum']['start'],
                        'Throughput_Mbps': point['sum']['bits_per_second'] / 1e6, # 转换为 Mbps
                        'Retransmits': point['sum']['retransmits']
                    })
        except Exception as e:
            print(f"Error parsing {f}: {e}")
            
    return pd.DataFrame(data_list)

# ================= PLOT FUNCTION =================

def plot_timeline_comparison(df, output_dir):
    scenarios = df['Scenario'].unique()
    
    for sc in scenarios:
        subset = df[df['Scenario'] == sc]


        print(f"\n--- Debugging Scenario: {sc} ---")

        existing_combinations = subset[['Mode', 'CC']].drop_duplicates()
        print(f"Found lines to plot:\n{existing_combinations}")
        
        if len(existing_combinations) < 4:
            print("!!! WARNING: Some lines are missing in the data! Expected 4 (2 Modes * 2 CCs).")


        if subset.empty: continue
        
        plt.figure(figsize=(12, 6))
        
        sns.lineplot(
            data=subset, 
            x='Time', 
            y='Throughput_Mbps', 
            hue='CC', 
            style='Mode', 
            linewidth=2.5, 
            alpha=0.8,
            palette=CUSTOM_PALETTE,
            dashes=CUSTOM_DASHES
        )
        
        plt.title(f"Throughput Over Time - Scenario: {sc.upper()}", fontsize=16)
        plt.xlabel("Time (s)", fontsize=12)
        plt.ylabel("Throughput (Mbps)", fontsize=12)
        

        if sc != "baseline":
            plt.axvline(x=8, color='red', linestyle='--', alpha=0.5, label='Fault Injection (t=8s)')

            if "wifi_fail" in sc:
                plt.axvline(x=13, color='green', linestyle='--', alpha=0.5, label='Recovery (t=13s)')
        
        plt.legend(title="Configuration", bbox_to_anchor=(1.02, 1), loc='upper left')
        plt.tight_layout()
        plt.savefig(os.path.join(output_dir, f"timeline_{sc}.png"), dpi=150)
        plt.close()
        print(f"  -> Generated plot: timeline_{sc}.png")

def plot_average_comparison(df, output_dir):
    avg_df = df.groupby(['Mode', 'CC', 'Scenario'])['Throughput_Mbps'].mean().reset_index()
    
    plt.figure(figsize=(12, 7))
    sns.barplot(
        data=avg_df, 
        x='Scenario', 
        y='Throughput_Mbps', 
        hue='CC', 
        palette=CUSTOM_PALETTE,
        errorbar=None
    )
    
    plt.title("Average Throughput Comparison (CUBIC vs BBR)", fontsize=16)
    plt.ylabel("Avg Throughput (Mbps)", fontsize=12)
    plt.xticks(rotation=15)
    plt.grid(axis='y', linestyle='--', alpha=0.5)
    
    plt.tight_layout()
    plt.savefig(os.path.join(output_dir, "average_throughput_summary.png"), dpi=150)
    plt.close()
    print("  -> Generated plot: average_throughput_summary.png")

def plot_signal_degrade_focus(df, output_dir):
    subset = df[df['Scenario'] == 'signal_degrade']
    if subset.empty:
        return

    plt.figure(figsize=(10, 6))
    
    sns.lineplot(
        data=subset, 
        x='Time', 
        y='Throughput_Mbps', 
        hue='CC', 
        style='Mode', 
        linewidth=3,
        palette=CUSTOM_PALETTE,
        dashes=CUSTOM_DASHES
    )
    
    plt.suptitle("Impact of 3% Packet Loss (Signal Degrade)", fontsize=16, y=0.98, weight='bold')
    plt.title("CUBIC usually collapses here, while BBR should sustain bandwidth", fontsize=11, color='gray')
    
    plt.axvline(x=8, color='orange', linestyle='--', label='Loss Injection Starts')
    plt.ylabel("Throughput (Mbps)")
    
    plt.tight_layout()

    plt.subplots_adjust(top=0.90) 

    plt.savefig(os.path.join(output_dir, "focus_signal_degrade.png"), dpi=150)
    plt.close()
    print("  -> Generated plot: focus_signal_degrade.png")

# ================= MAIN =================

def main():
    target_dir = RESULTS_DIR
    
    if target_dir is None:
        target_dir = find_latest_results_dir()
        
    if target_dir is None or not os.path.exists(target_dir):
        print("Error: Could not find any experiment results directory.")
        print("Please set RESULTS_DIR in the script or run the experiment first.")
        return

    output_dir = os.path.join(target_dir, OUTPUT_SUBDIR)
    os.makedirs(output_dir, exist_ok=True)
    
    print(f"=== MPTCP Analysis Tool ===")
    print(f"Input:  {target_dir}")
    print(f"Output: {output_dir}")
    

    df = load_data(target_dir)
    
    if df.empty:
        print("No valid data found in JSON files.")
        return

    print(f"Loaded {len(df)} data points.")


    print("\nGenerating Plots...")
    plot_timeline_comparison(df, output_dir)
    plot_average_comparison(df, output_dir)
    plot_signal_degrade_focus(df, output_dir)
    
    print(f"\nAnalysis Complete. Check the '{OUTPUT_SUBDIR}' folder.")

if __name__ == "__main__":
    main()