#!/usr/bin/env python3
"""
Replay security alerts to the incident agent for demo and testing.

Usage:
    python scripts/replay_alerts.py                    # Send all sample alerts
    python scripts/replay_alerts.py --alert alert_unauthorized_api.json
    python scripts/replay_alerts.py --delay 2          # 2 second delay between alerts
"""

import json
import time
import argparse
from pathlib import Path
import requests
from typing import List, Dict, Any

# FastAPI endpoint
INGEST_ENDPOINT = "http://localhost:8000/alerts/ingest"
SAMPLE_ALERTS_DIR = Path(__file__).parent.parent / "data" / "sample_alerts"


def load_alert(alert_file: Path) -> Dict[str, Any]:
    """Load a single alert from JSON file."""
    with open(alert_file, "r") as f:
        return json.load(f)


def send_alert(alert: Dict[str, Any]) -> bool:
    """Send an alert to the ingest endpoint."""
    try:
        response = requests.post(INGEST_ENDPOINT, json=alert, timeout=5)
        if response.status_code in [200, 201]:
            incident_id = response.json().get("id", "?")
            print(f"✓ Alert '{alert['id']}' → Incident {incident_id}")
            return True
        else:
            print(f"✗ Alert '{alert['id']}' failed: {response.status_code} {response.text}")
            return False
    except requests.ConnectionError:
        print(f"✗ Connection failed. Is FastAPI running at {INGEST_ENDPOINT}?")
        return False
    except Exception as e:
        print(f"✗ Alert '{alert['id']}' error: {e}")
        return False


def replay_alerts(alert_files: List[Path], delay: float = 1.0) -> None:
    """Replay a list of alerts with delay between each."""
    print(f"\n{'='*80}")
    print(f"REPLAYING {len(alert_files)} SECURITY ALERTS")
    print(f"{'='*80}\n")
    
    success_count = 0
    for i, alert_file in enumerate(alert_files, 1):
        try:
            alert = load_alert(alert_file)
            print(f"[{i}/{len(alert_files)}] Sending alert from {alert_file.name}...")
            
            if send_alert(alert):
                success_count += 1
            
            if i < len(alert_files):
                time.sleep(delay)
        except FileNotFoundError:
            print(f"✗ Alert file not found: {alert_file}")
        except json.JSONDecodeError as e:
            print(f"✗ Invalid JSON in {alert_file}: {e}")
    
    print(f"\n{'='*80}")
    print(f"REPLAY COMPLETE: {success_count}/{len(alert_files)} alerts sent successfully")
    print(f"{'='*80}\n")
    print("Next steps:")
    print("1. View incidents: curl http://localhost:8000/incidents/")
    print("2. View case details: curl http://localhost:8000/incidents/{incident_id}/case")
    print("3. Create actions: curl -X POST http://localhost:8000/actions/{incident_id} -H 'Content-Type: application/json' -d '{...}'")
    print()


def main():
    parser = argparse.ArgumentParser(
        description="Replay security alerts to the incident agent",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  python replay_alerts.py                              # Send all sample alerts
  python replay_alerts.py --alert alert_unauthorized_api.json
  python replay_alerts.py --delay 3                    # Wait 3 seconds between alerts
  python replay_alerts.py --pattern "alert_*.json"     # Send matching alerts
        """,
    )
    parser.add_argument(
        "--alert",
        type=str,
        help="Specific alert filename to send (e.g., alert_unauthorized_api.json)",
    )
    parser.add_argument(
        "--pattern",
        type=str,
        default="alert_*.json",
        help="Glob pattern for alert files (default: alert_*.json)",
    )
    parser.add_argument(
        "--delay",
        type=float,
        default=1.0,
        help="Delay between alerts in seconds (default: 1.0)",
    )

    args = parser.parse_args()

    # Determine which alerts to send
    if args.alert:
        alert_files = [SAMPLE_ALERTS_DIR / args.alert]
    else:
        alert_files = sorted(SAMPLE_ALERTS_DIR.glob(args.pattern))

    if not alert_files:
        print(f"✗ No alert files found in {SAMPLE_ALERTS_DIR}")
        print(f"  Glob pattern: {args.pattern}")
        return

    replay_alerts(alert_files, delay=args.delay)


if __name__ == "__main__":
    main()
