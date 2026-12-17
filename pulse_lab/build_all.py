"""Rebuild everything local: data, trap proofs, Drive documents, website and expected answers.

Run:  python -m pulse_lab.build_all [--base-url https://dxxxx.cloudfront.net]
"""
import argparse
import os

os.environ.setdefault("PYTHONUTF8", "1")

from . import answers, docs, generate, prove_traps, site  # noqa: E402

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--base-url", default=site.DEFAULT_BASE)
    args = ap.parse_args()
    generate.main()
    prove_traps.main()
    docs.main()
    site.build(args.base_url)
    answers.main()
