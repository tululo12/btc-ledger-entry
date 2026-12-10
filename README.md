# BTC Ledger Keeper v10

![make.fun](https://make.fun/badge/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4.svg)
![rank](https://make.fun/badge/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4/tululo12/btc-ledger-entry/rank.svg)
![reward](https://make.fun/badge/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4/tululo12/btc-ledger-entry/reward.svg)

Bounty: https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4

Bot trader deterministik (Python stdlib saja) untuk kampanye
"trade 14 assets, keep the most BTC". Entry v10 (V10-F1)
memperdagangkan ETH, SOL, dan RAY dengan sinyal tren lambat 162
langkah, momentum 48/12, gerbang breadth, pyramiding 27% bergerbang,
dan exit berlapis (hard stop, trailing adaptif, slow2 192 dua tingkat,
failed-breakout, stale-entry, time stop, drawdown guard).

## Hasil terukur (practice, grade-local resmi)

- Practice akhir: **1,087336 BTC** (1.087.336.419.678 pBTC), +0,0020
  atas v9 (1,085357 BTC)
- Skor gabungan F: 1,100783; drawdown practice D: 1,222%
- 9 trades, 0 rejected; determinisme identik pada grade berulang
- Ekstra worst (shuffle): 0,9726 → **0,9861**
- Sintetis worst: 0,9814 → **0,9888**
- Fee-stress worst: 0,9766 → **0,9815**
- Worst drawdown: 1,43% → **1,41%**
- Guardrail: 0/54

## Cara jalan

Protokol proses: baca baris JSON per aset dari stdin
(`asset`, `open`, `close` sebagai string integer pBTC per unit),
tulis tepat satu baris JSON keputusan per baris input ke stdout:
`{"action":"hold"}`, `{"action":"buy","pct":N}`, atau
`{"action":"sell","pct":100}`. Fill diterapkan di open baris
berikutnya aset yang sama dengan biaya 0,3% per sisi.

Detail strategi lengkap ada di [STRATEGY.md](STRATEGY.md).

Lisensi: MIT.
