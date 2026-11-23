"""Monitor one campaign with separate valid, missing, error and review counts."""
import argparse
import time
from evaluation.campaign_report import report_campaign, markdown


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('directory')
    parser.add_argument('--watch', action='store_true')
    parser.add_argument('--interval', type=int, default=10)
    args = parser.parse_args()
    if args.interval < 1:
        parser.error('Positive interval required')
    try:
        while True:
            try:
                report = report_campaign(args.directory)
                print(markdown(report), flush=True)
                print('Request reservations:', report['request_reservations'])
                print('Error attempt records:', report['error_attempt_records'])
            except (ValueError, OSError) as exc:
                if not args.watch:
                    raise
                print('Snapshot unavailable (writer may be active):', type(exc).__name__, flush=True)
            if not args.watch:
                break
            time.sleep(args.interval)
    except KeyboardInterrupt:
        return 130
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
