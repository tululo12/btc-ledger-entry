# BTC Ledger Keeper v7

![make.fun](https://make.fun/badge/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4.svg)
![rank](https://make.fun/badge/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4/tululo12/btc-ledger-entry/rank.svg)
![reward](https://make.fun/badge/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4/tululo12/btc-ledger-entry/reward.svg)

Entry for the make.fun bounty [BTC Ledger: Trade 14 Assets, Keep the Most BTC](https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4).

Bot trading deterministik untuk kampanye make.fun BTC Ledger: menjaga saldo BTC
sambil berdagang 14 aset (praktik menilai ETH, SOL, dan RAY) selama 288 langkah
per aset. Bot membaca baris JSON per aset dari stdin dan menulis tepat satu
keputusan JSON per baris ke stdout (`hold`, `buy` dengan `pct`, atau
`sell` 100).

## Strategi V7-F1

V7-F1 adalah bot tren lambat yang sangat selektif:

- Fitur siap setelah 162 close: tren terhadap rata-rata 162, momentum 48 dan
  12 langkah, volatilitas log-return 24 langkah, dan jumlah flip arah 12-langkah.
- Entry hanya pada aset terkuat (tren + 0,5 × momentum48), atau aset kedua
  bila breadth penuh (3 aset tren positif) dan rata-rata tren > 0,03.
- Batas eksposur efektif 98% hanya saat breadth penuh dan rata-rata tren
  > 0,02; selain itu 45%. Ukuran entry 30–35%, turun ke 20% saat flip ≥ 4
  atau loss streak ≥ 2, dan selalu dibatasi sisa kapasitas.
- Add pertama +25% saat gain > 1,6% dengan momentum12 sehat; add kedua +25%
  hanya pada pullback terkendali dari puncak kuat (gain > 4%, peak gain > 5%,
  giveback ≤ −0,8%, momentum12 ≤ 1%, umur posisi ≥ 76 langkah).
- Exit berlapis: stop keras −3%, trailing giveback 1,2–1,8% setelah gain
  > 1,5%, tembus rata-rata lambat −1%, umur ≥ 160 langkah, drawdown ≥ 2%,
  dan penutupan paksa di 12 langkah terakhir. Cooldown 4–24 langkah menahan
  entry ulang setelah exit.
- Bila belum ada fill sama sekali hingga langkah 200, posisi paksa 20% pada
  aset volatilitas terendah memastikan bot tetap berdagang.

## Hasil terukur (practice)

- Saldo akhir practice: **1,071952 BTC**
- Faktor F: **1,084901**
- Drawdown maksimum D: **1,194%**
- Trades: **9** (0 rejected)

Kode Python stdlib saja, deterministik, tanpa network dan tanpa akses file.
Lihat `STRATEGY.md` untuk rincian aturan.
