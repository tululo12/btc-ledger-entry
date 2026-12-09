# BTC Ledger Keeper v8

![make.fun](https://make.fun/badge/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4.svg)
![rank](https://make.fun/badge/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4/tululo12/btc-ledger-entry/rank.svg)
![reward](https://make.fun/badge/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4/tululo12/btc-ledger-entry/reward.svg)

Bounty: https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4

Bot trading deterministik untuk kampanye BTC Ledger (trade 14 assets, keep the most). Bot membaca baris JSON per aset (ETH, SOL, RAY) dari stdin dan menulis satu keputusan JSON per baris ke stdout: hold, buy dengan persen, atau sell 100%.

## Hasil terukur (practice)

- Skor practice: **1,081841 BTC** (1081840917337 pBTC), naik **+0,0099** atas v7 (1,071952 BTC)
- 9 trades, 0 ditolak
- Faktor F: 1,095242; drawdown D: 1,224%
- Empat sumbu worst ketahanan naik tanpa regresi: fee worst 0,9641 → 0,9749; sintetis worst 0,9709 → 0,9814; perturbasi worst 0,9709 → 0,9744; ekstra worst 0,9521 → 0,9557
- Guardrail: 0/54 pelanggaran

## Strategi V8-F1

- Entry: hanya aset terkuat (trend + 0,5×mom48) atau posisi kedua yang terkonfirmasi breadth penuh (3 aset) dengan avgtrend > 0,03 dan trend > 0,02. Filter vol24 ≤ 0,005 dan mom12 ≤ 0,02. Ukuran 30–35%, dipangkas menjadi 22% saat flips ≥ 4 dan 20% saat loss streak ≥ 2. Cap eksposur 99% saat breadth penuh dan avgtrend > 0,02, selain itu 45%.
- Add: dua lapis +25% saat gain melewati ambang (1,6% lalu 4%) dengan gerbang momentum/volatilitas; add kedua menuntut pullback terbukti (peak gain > 5%, giveback ≤ −0,8%, umur ≥ 76 langkah, mom12 ≤ 0,01).
- Exit berurutan: hard stop −3%; trailing (2,5% untuk posisi kedua, 1,2% saat gain > 5%, selain itu 1,8%) saat gain > 1,5%; harga di bawah slow avg −1%; slow2 trend (192 langkah) < −0,5% hard; time-stop 60 langkah bila gain < 1%; drawdown portofolio ≥ 2% hard; keluar paksa di 12 langkah terakhir.
- Force entry: bila belum ada fill hingga langkah 200, masuk 20% pada aset bervolatilitas terendah dan keluar langkah berikutnya.

Detail lengkap di [STRATEGY.md](STRATEGY.md).
