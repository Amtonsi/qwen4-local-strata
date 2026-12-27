"""Check GGUF files against the pinned Hugging Face revisions in docs/MODELS.md."""
import argparse
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SHA = {
    'qwen4-standard': [
        '6c9edd5ee7913f23bb57160408b0f9c7acf9d92354b84dcaba7bdbc0a0e5b033',
        '537fac733dd303202d4d13e517fd27eb0726b4e6452a45ae6540fa5db067ba0e',
        '93d26db1c905ea7fe0635cd85ff7622c477b94dc5d6fbe3f9926a14ad123d69a',
    ],
    'qwen4-heretic': [
        '4be680a43890d90b1be05f9e9a8e834955b2078ad2c95ffd2d9ec999f2a11a2f',
    ],
}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('profile', choices=SHA)
    parser.add_argument('--root', type=Path, default=ROOT, help='Base directory for relative weight paths')
    args = parser.parse_args()
    config = json.loads((ROOT / 'config/strata-models.json').read_text(encoding='utf-8-sig'))
    profile = config[args.profile]
    weights = args.root / profile['weights']
    files = [weights]
    if args.profile == 'qwen4-standard':
        files += [weights.with_name(weights.name.replace('00001-of-00002', '00002-of-00002')),
                  args.root / profile['vision']]
    failed = False
    for path, expected in zip(files, SHA[args.profile], strict=True):
        try:
            with path.open('rb') as stream:
                digest = hashlib.file_digest(stream, 'sha256').hexdigest()
            print('OK' if digest == expected else 'MISMATCH', path.name, digest)
            failed |= digest != expected
        except OSError as exc:
            print('ERROR', exc)
            failed = True
    return int(failed)


if __name__ == '__main__':
    raise SystemExit(main())
