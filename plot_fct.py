#!/usr/bin/env python3
import matplotlib.pyplot as plt
import json
import glob
import os
import sys
import numpy as np

# ================= CONFIGURATION =================

# If None, automatically finds the latest "experiment_results_curl_*" folder
TARGET_DIR = None 

# Visual Settings
COLORS = {
    'cubic': 'tab:blue',
    'bbr':   'tab:orange'
}

STYLES = {
    'aggregation': {'ls': '-',  'marker': 'o'}, # Solid Line
    'backup':      {'ls': '--', 'marker': 'x'}  # Dashed Line
}

# ================= UTILS =================

def find_latest_dir():
    dirs = glob.glob("./experiment_results_curl_*")
    if not dirs:
        print("No 'experiment_results_curl_*' directories found!")
        sys.exit(1)
    # Return the newest one
    return max(dirs, key=os.path.getmtime)

def parse_filename(filename):
    """
    Parses: {mode}_{cc}_{scenario}_{size}.json
    """
    base = os.path.splitext(os.path.basename(filename))[0]
    parts = base.split('_')
    
    mode = parts[0]       
    cc = parts[1]         
    size = parts[-1]      
    scenario = "_".join(parts[2:-1])
    
    return mode, cc, scenario, size

# ================= PLOTTING LOGIC =================

def plot_timeline(data_group, scenario, size, output_dir):
    plt.figure(figsize=(10, 6))
    
    data_group.sort(key=lambda x: (x['cc'], x['mode']))

    for entry in data_group:
        mode = entry['mode']
        cc = entry['cc']
        stats = entry['data']
        
        valid_points = [p for p in stats['timeline'] if p['fct'] is not None]
        if not valid_points:
            continue

        x = [p['timestamp'] for p in valid_points]
        y = [p['fct'] for p in valid_points]
        
        line_color = COLORS.get(cc, 'black')
        line_style = STYLES.get(mode, {'ls': '-', 'marker': '.'})
        label_text = f"{cc.upper()} + {mode.capitalize()}"
        
        plt.plot(x, y, label=label_text, color=line_color, 
                 linestyle=line_style['ls'], marker=line_style['marker'], 
                 markersize=4, alpha=0.8, linewidth=2)

    if scenario != "baseline":
        plt.axvline(x=8, color='red', linestyle=':', label="Fault (t=8s)", alpha=0.5)
        
    plt.title(f"FCT Timeline: {scenario} ({size})")
    plt.xlabel("Time (s)")
    plt.ylabel("Flow Completion Time (s)")
    plt.grid(True, linestyle='--', alpha=0.3)
    plt.legend()
    
    filename = f"timeline_{scenario}_{size}.png"
    save_path = os.path.join(output_dir, filename)
    plt.savefig(save_path, dpi=150)
    plt.close()
    print(f"Generated: {filename}")

def plot_bar_summary(data_group, scenario, size, output_dir):
    """
    Generates Bar Chart with Zoomed Y-Axis for small differences.
    """
    data_group.sort(key=lambda x: (x['cc'], x['mode']))
    
    labels = []
    avg_scores = []
    bar_colors = []
    
    for entry in data_group:
        labels.append(f"{entry['cc'].upper()}\n{entry['mode']}")
        avg_scores.append(entry['data']['avg_fct'])
        bar_colors.append(COLORS.get(entry['cc'], 'gray'))
        
    x = np.arange(len(labels))
    
    plt.figure(figsize=(8, 6))
    
    bars = plt.bar(x, avg_scores, width=0.5, color=bar_colors, alpha=0.9, edgecolor='black')
    
    if avg_scores:
        min_val = min(avg_scores)
        max_val = max(avg_scores)
        
        if min_val > 0 and max_val / min_val > 5:
            plt.yscale('log')
            plt.ylabel("Avg FCT (s) [Log Scale]")
        else:
            padding = (max_val - min_val) * 0.3
            if padding == 0: padding = max_val * 0.1
            
            lower_bound = max(0, min_val - padding)
            upper_bound = max_val + padding
            
            plt.ylim(bottom=lower_bound, top=upper_bound)
            plt.ylabel("Avg FCT (s)")

    for bar in bars:
        height = bar.get_height()
        plt.text(bar.get_x() + bar.get_width()/2., height,
                 f'{height:.3f}s',
                 ha='center', va='bottom', fontsize=10, fontweight='bold')
    
    plt.xticks(x, labels)
    plt.title(f"Summary: {scenario} ({size})", pad=20)
    plt.grid(axis='y', linestyle='--', alpha=0.4, which="both")
    
    filename = f"summary_{scenario}_{size}.png"
    save_path = os.path.join(output_dir, filename)
    plt.savefig(save_path, dpi=150)
    plt.close()

# ================= MAIN =================

def main():
    target_dir = TARGET_DIR if TARGET_DIR else find_latest_dir()
    print(f"Analyzing: {target_dir}")
    
    output_dir = os.path.join(target_dir, "plots")
    os.makedirs(output_dir, exist_ok=True)
    
    database = {}
    json_files = glob.glob(os.path.join(target_dir, "*.json"))
    
    if not json_files:
        print("No JSON files found in the target directory!")
        sys.exit(1)

    for jf in json_files:
        try:
            mode, cc, scenario, size = parse_filename(jf)
            with open(jf, 'r') as f:
                data = json.load(f)
            
            key = (scenario, size)
            if key not in database:
                database[key] = []
            database[key].append({'mode': mode, 'cc': cc, 'data': data})
        except Exception as e:
            print(f"Skipping {jf}: {e}")

    print(f"Found {len(database)} unique test scenarios. Generating plots...")

    for (scenario, size), group in database.items():
        plot_timeline(group, scenario, size, output_dir)
        plot_bar_summary(group, scenario, size, output_dir)

    print(f"Done! Plots saved to {output_dir}/")

if __name__ == "__main__":
    main()