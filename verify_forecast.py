"""Read-only actual model diagnostic; no FastAPI or database connection."""
import argparse
import json
import sys
from prediction import FORECAST_VERSION, forecast_coverage, predict_enhanced, predict_snapshot
import prediction


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--city', default='Hyderabad')
    parser.add_argument('--pollutant', default='PM2.5')
    parser.add_argument('--dates', nargs='+', default=['2024-12-06', '2028-12-06', '2030-12-06', '2050-12-06'])
    args = parser.parse_args()
    print('Python:', sys.executable)
    print('Prediction module:', prediction.__file__)
    print('Forecast version:', FORECAST_VERSION)
    print(json.dumps(forecast_coverage(args.city, args.pollutant), indent=2))
    failures = 0
    for day in args.dates:
        try:
            result = predict_enhanced(args.city, day, args.pollutant)
            snapshot = predict_snapshot(result['date'], 0, 0)
            value = snapshot['cities'][result['city']][result['pollutant']][0]
            assert value == result['predicted_amount'], 'Snapshot and prediction mismatch'
            print(json.dumps({k: result[k] for k in ('date', 'predicted_amount', 'forecast_method', 'forecast_steps', 'lag_source', 'explanation')}))
        except (ValueError, AssertionError) as exc:
            failures += 1
            print(f'{day}: UNAVAILABLE: {exc}')
    return int(failures > 0)


if __name__ == '__main__':
    sys.exit(main())
