# BTC Ledger Keeper v10 — Strategy (V10-F1)

Bot trader deterministik untuk ledger BTC melawan 14 aset; entry ini
memperdagangkan ETH, SOL, dan RAY dalam jendela 288 langkah per aset.
Modal awal 1 BTC (ekuivalen), biaya fill 0,3% per sisi, keputusan
buy/sell/hold per baris dengan fill di open baris berikutnya.

## Hasil terukur (practice, grade-local resmi)

| Metrik | v10 (V10-F1) | v9 (V9-F1) |
|---|---|---|
| Practice akhir | **1,087336 BTC** | 1,085357 BTC |
| Selisih | **+0,0020 BTC** | — |
| Skor gabungan F | 1,100783 | — |
| Drawdown practice D | 1,222% | — |
| Trades / rejected | 9 / 0 | 9 / 0 |
| Ekstra worst (shuffle) | **0,9861** | 0,9726 |
| Sintetis worst | **0,9888** | 0,9814 |
| Fee-stress worst | **0,9815** | 0,9766 |
| Worst drawdown (worstD) | **1,41%** | 1,43% |
| Guardrail | 0/54 | 0/54 |

v10 mengelola sisi exit entri basi (entri bermomentum lama yang gagal
membuktikan diri dipotong dengan rem re-entry panjang), menutup celah
failed-breakout di bawah arm trailing, dan memblokir entri chop
ber-breadth tunggal: tiga sumbu worst naik jelas, nol regresi,
determinisme identik pada grade berulang.

## Sinyal dan fitur

Fitur siap setelah 162 close per aset:

- `trend` = harga / rata-rata 162 − 1 (tren lambat)
- `mom48`, `mom12` = momentum 48 dan 12 langkah
- `vol24` = simpangan baku populasi 24 return log terakhir
- `jump12` = return log absolut terbesar dari 12 return terakhir
- `flips` = transisi tanda harga-vs-10-langkah-lalu dalam 36 langkah
- `slow2_trend` = harga / rata-rata 192 − 1 (tren sangat lambat)

Breadth = aset fitur-siap dengan trend dan mom48 positif. Cap eksposur
efektif 100% bila breadth = 3 dan rata-rata trend > 2%, selain itu 45%.
Gain dan peak gain dihitung terhadap harga referensi posisi, yang
bergeser (blend berbobot alokasi) ke harga add setiap kali pyramiding.

## Entry

- Hanya aset terkuat keseluruhan (skor trend + 0,5·mom48 tertinggi
  dari close terakhir yang terlihat) boleh masuk jalur utama, bila
  trend > 0, mom48 > 0,4%, mom12 > 0, rata-rata trend > −0,5%.
- Posisi kedua butuh breadth 3, rata-rata trend > 3%, trend aset
  > 2%, mom12 > 0,5%.
- Blokir bersama: vol24 > 0,5% (0,6% untuk posisi kedua),
  mom12 > 2%, slow2 ≤ −0,2%, tren terlalu panas (trend > 4% dan
  mom48 > 5%), breadth < 2 bila slow2 tersedia, dan pada langkah
  ≥ 240 mom12 ≤ 0,3%.
- Entri dengan mom48 > 6% dan mom12 < 1% ditandai basi (stale).
- Ukuran: 35% bila trend > 2%, selain itu 30%; 22% bila flips ≥ 4,
  20% saat loss streak ≥ 2; dipotong cap efektif, minimum 20%.
- Maksimal 2 posisi bersamaan; entry berhenti di langkah 260.
- Bila belum ada fill sampai langkah 200, forced entry 20% sekali
  saja di aset paling tenang (vol24 terkecil), keluar di langkah
  berikutnya.

## Add (pyramiding)

Add 27%, maksimal 2 kali, hanya dalam tren yang terbukti:

- Add pertama: gain > 1,6%; add kedua: gain > 4%.
- Syarat umum: 0,5% < mom12 ≤ 4,5%, vol24 ≤ 1%, cap cukup,
  sebelum langkah 264.
- Gerbang jump: jump12 > 1,4% pada hold < 12 dengan gain < 2%
  memblokir add (menghindari lonjakan splice).
- Gerbang hi: mom12 > 4% tanpa pullback (giveback > −0,4%) memblokir.
- Add kedua menambah empat gerbang "pemenang terbukti yang sudah
  melewati pullback": mom12 ≤ 1%, peak gain > 5%, giveback ≤ −0,8%,
  hold ≥ 76 langkah.

## Exit (berurutan, yang pertama cocok menang)

1. Hard stop: gain ≤ −3%.
2. Trailing: gain > 1,5% dan giveback ≤ −trail (1,8%; 1,2% bila
   gain > 5%; 2,5% untuk posisi kedua).
3. Harga menembus rata-rata 162 × 0,99.
4. slow2 < −0,45% dengan konfirmasi (streak ≥ 2, mom12 < −1,2%,
   atau slow2 sebelumnya < −0,45%).
5. slow2 < −0,3%, mom12 < −0,9%, gain negatif, slow2 sebelumnya
   negatif → cooldown panjang 36 langkah.
6. Failed breakout: peak gain ≥ 1,1%, gain ≤ 0, mom12 < 0,
   hold ≥ 24 → keluar (cooldown lunak 4).
7. Stale exit: posisi basi dengan gain < 0, mom12 < 0, hold ≥ 12
   → keluar dengan cooldown keras 48 langkah.
8. Time stop: hold ≥ 60 langkah dan gain < 1%.
9. Drawdown portofolio ≥ 2% (memicu cooldown drawdown 24 langkah).
10. Penutupan akhir jendela di langkah 276.

Cooldown: 24 langkah (hard + loss streak ≥ 2), 12 (hard), 4 (soft),
36 (tier2), 48 (stale), 12 (force-exit).

## Keputusan practice

ETH buy22 @172, RAY buy22 @228, ETH add27 @232, RAY add27 @236,
RAY sell @252, ETH add27 kedua @254, SOL buy24 @254 (posisi kedua,
dipotong cap 100 − 76), ETH sell @276, SOL sell @276. Skor akhir
1.087.336.419.678 pBTC (1,087336 BTC), 9 trades, 0 rejected.
