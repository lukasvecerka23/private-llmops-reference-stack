# Bailian workload traces

The benchmark replays request-length and prefix-sharing patterns from the
**Alibaba Bailian (Qwen) anonymized usage traces**:

- Source: <https://github.com/alibaba-edu/qwen-bailian-usagetraces-anon>
  (pinned to commit `5f7439c`)
- License: [Apache License 2.0](LICENSE). Copyright belongs to the original
  authors; this repository does not modify the upstream files.

The traces are **not redistributed** here. Fetch them with:

```bash
../download_dataset.sh
```

The script downloads the four upstream sub-traces, checks their SHA-256
against the pinned commit, and rebuilds the two derived files:

| File | Origin |
|---|---|
| `qwen_traceA_blksz_16.jsonl` | Upstream, unmodified — To-C chat-style traffic |
| `qwen_traceB_blksz_16.jsonl` | Upstream, unmodified — To-B API-driven traffic |
| `qwen_coder_blksz_16.jsonl` | Upstream, unmodified — code generation |
| `qwen_thinking_blksz_16.jsonl` | Upstream, unmodified — reasoning (long outputs) |
| `qwen_all.jsonl` | Derived: the four files concatenated in alphabetical order (used by `analyze_dataset.ipynb`) |
| `qwen_all_no_ts.jsonl` | Derived: `qwen_all.jsonl` with `timestamp` and `type` removed (AIPerf input, see `run_sweep.sh`) |

The traces contain no prompt text, only token lengths, timestamps and
hashed KV-cache block ids, so AIPerf synthesizes the prompt content.

## Citation

If you use the traces, please cite the original authors:

```bibtex
@inproceedings{kvcache,
  title     = {KVCache Cache in the Wild: Characterizing and Optimizing KVCache Cache at a Large Cloud Provider},
  author    = {Wang, Jiahao and Han, Jinbo and Wei, Xingda and Shen, Sijie and Zhang, Dingyan and Fang, Chenguang and Chen, Rong and Yu, Wenyuan and Chen, Haibo},
  booktitle = {2025 USENIX Annual Technical Conference (USENIX ATC 25)},
  year      = {2025},
  month     = jul,
  publisher = {USENIX Association},
  url       = {https://www.usenix.org/conference/atc25/presentation/wang-jiahao}
}
```
