"""Time single-slot selection to launch on llama-server b13468. Never copy log content."""
import argparse
import json
from pathlib import Path
import re
import statistics

EVENT = re.compile(
    r'^(\d+)\.(\d+)\.(\d{3})\.(\d{3}) I slot\s+(select|launch_slot_): id\s+0\s+\|'
)


def measure(path, skip, count):
    start = None
    samples = []
    with path.open(encoding='utf8', errors='replace') as log:
        for line in log:
            event = EVENT.match(line)
            if not event:
                continue
            m, s, ms, us = map(int, event.groups()[:4])
            now = ((60*m+s)*1000+ms)*1000+us
            if event[5] == 'select':
                if start is not None:
                    raise ValueError('Overlapping selections')
                start = now
                continue
            if start is None or start > now:
                raise ValueError('Missing selection or disordered log')
            samples.append((now-start)/1000)
            start = None
            if len(samples) == skip+count:
                break
    if len(samples) < skip+count:
        raise ValueError('Too few complete slot launches')
    return samples[skip:]


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('log', type=Path)
    parser.add_argument('--skip', type=int, default=1, help='Exclude startup query')
    parser.add_argument('--count', type=int, default=15)
    args = parser.parse_args()
    if args.skip < 0 or args.count <= 0:
        parser.error('Expected nonnegative skip and positive count')
    times = measure(args.log, args.skip, args.count)
    print(json.dumps(dict(median_ms=statistics.median(times), samples_ms=times)))
