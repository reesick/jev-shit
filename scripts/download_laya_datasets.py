"""Download the public datasets Laya's own docs say were in its training mix (and its fine-tune set).

Source of the list: Laya's research/scripts/bench_apps.py (``in_training=True``) and README
("AG News, BoolQ: in training mix"). Laya does not publish its complete pre-training mix, so this
is the documented part of it. Files land in ``D:/tmp/laya-datasets/<name>`` as parquet/json.

    uv run python scripts/download_laya_datasets.py            # all
    uv run python scripts/download_laya_datasets.py ag_news    # one
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

from huggingface_hub import snapshot_download

OUT = Path(os.environ.get("LAYA_DATA_DIR", "D:/tmp/laya-datasets"))

# name -> (hub repo, file patterns to keep the download small, why it is here)
DATASETS = {
    "ag_news": ("fancyzhx/ag_news", ["*.parquet", "**/*.parquet", "README.md"], "in training mix (README)"),
    "boolq": ("google/boolq", ["*.parquet", "**/*.parquet", "README.md"], "in training mix (README)"),
    "customer_support_tickets": ("Tobi-Bueck/customer-support-tickets", None, "in training mix (bench_apps)"),
    "enron_spam": ("SetFit/enron_spam", None, "in training mix (bench_apps)"),
    "phishing_email": ("zefang-liu/phishing-email-dataset", None, "in training mix (bench_apps)"),
    "ms_marco_v1.1": ("microsoft/ms_marco", ["v1.1/*", "README.md"], "in training mix (bench_apps)"),
    "typed_decisions": ("LocalLLaMA/typed-decisions", None, "fine-tune set of laya-typed-decisions"),
}


def main(names: list[str]) -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    failed = []
    for name in names or list(DATASETS):
        repo, patterns, why = DATASETS[name]
        dest = OUT / name
        print(f"==> {name:26} {repo}  [{why}]", flush=True)
        try:
            snapshot_download(repo_id=repo, repo_type="dataset", local_dir=dest, allow_patterns=patterns)
        except Exception as exc:  # gated, renamed or offline: report and keep going
            print(f"    FAILED: {type(exc).__name__}: {str(exc)[:160]}", flush=True)
            failed.append(name)
            continue
        size = sum(f.stat().st_size for f in dest.rglob("*") if f.is_file()) / 1e6
        print(f"    ok  {size:,.1f} MB  -> {dest}", flush=True)
    print(f"\ndone: {len(names or DATASETS) - len(failed)} ok, failed: {failed or 'none'}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
