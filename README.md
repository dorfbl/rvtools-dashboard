# RVTools VMware Capacity Dashboard

An interactive Hebrew RTL web dashboard for analyzing VMware infrastructure capacity from RVTools Excel exports.

## Features

- **Capacity Gauges** — CPU, Memory, and Storage radial gauges with dual-fill:
  - Green/Yellow/Red fill for VM usage (threshold-aware coloring)
  - Blue fill extension for VCF overhead
- **Group by** Datacenter / Cluster / Host
- **Host filter** — include/exclude specific ESXi hosts from capacity calculations
- **VCF Overhead sizing** — predefined sizes (XS → XL) in Simple or HA mode, added to the demand side
- **Active-Active toggle** — divides all capacity by 2
- **Growth threshold** — configurable % target; shows headroom or "no growth" warning
- **1:4 CPU overcommit** — capacity shown as physical cores × 4
- **Decimal TB memory** — vHost MiB × 1.048576 / 1,000,000

## Tech Stack

- **Backend**: Python / Flask + pandas + openpyxl
- **Frontend**: Bootstrap 5 RTL, vanilla JS, SVG gauges, Bootstrap Icons

## Getting Started

### Requirements

```
Flask
pandas
openpyxl
```

Install:
```bash
pip install -r requirements.txt
```

### Run

```bash
python app.py
```

Or on Windows, double-click `run.bat`.

Then open [http://localhost:5000](http://localhost:5000) in your browser.

### Usage

1. Export your VMware environment from RVTools → **Export All to Excel**
2. Upload the `.xlsx` file to the dashboard
3. Select grouping (DC / Cluster / Host) from the left panel
4. Optionally configure:
   - **Active-Active** architecture toggle
   - **VCF Overhead** size and HA/Simple mode
   - **Growth threshold** percentage
   - **Host inclusion** checkboxes per cluster/DC

## RVTools Sheets Used

| Sheet | Fields Used |
|-------|-------------|
| `vInfo` | CPUs, Memory (MB) |
| `vHost` | Cores, Memory (MiB) |
| `vDatastore` | Capacity (MB), Free (MB) |

## Memory Calculations

| Source | Formula | Unit |
|--------|---------|------|
| vHost Memory | `MiB × 1.048576 / 1,000,000` | Decimal TB |
| vInfo Memory | `MB ÷ 1024` | GB / TB |

## License

MIT
