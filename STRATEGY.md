# Strategi V7-F1 — BTC Ledger Keeper v7

## Protokol

- Input: baris JSON per aset dari stdin dengan field `asset`, `open`, `close`
  untuk ETH, SOL, RAY. Total 288 langkah per aset.
- Output: tepat satu baris JSON per baris input ke stdout:
  `{"action":"hold"}`, `{"action":"buy","pct":N}`, atau
  `{"action":"sell","pct":100}`.
- Urutan per baris: fill pending aset itu diterapkan di `open`, lalu `close`
  ditambahkan ke riwayat, lalu keputusan dibuat.
- Fill buy memakai faktor 0,997; fill sell memakai faktor 0,997. Harga
  referensi posisi adalah rata-rata tertimbang harga fill buy.

## Fitur (siap bila ≥ 162 close)

- `slow_avg`: rata-rata 162 close terakhir; `trend = price/slow_avg − 1`.
- `mom48 = price/close[-49] − 1`; `mom12 = price/close[-13] − 1`.
- `vol24`: simpangan baku populasi log-return 24 langkah terakhir.
- `flips`: perubahan tanda arah 12-langkah selama 36 langkah terakhir.
- `breadth`: jumlah aset siap-fitur dengan tren dan mom48 positif.
- `avgtrend`: rata-rata tren aset siap-fitur.
- Aset terkuat: argmax `trend + 0,5 × mom48` (seri dimenangkan urutan
  ETH, SOL, RAY).
- Batas eksposur efektif: 98% bila breadth ≥ 3 dan avgtrend > 0,02,
  selain itu 45%.

## Entry

- Syarat umum: langkah < 272, cooldown aset dan cooldown drawdown lewat,
  fitur siap, eksposur total di bawah batas efektif, posisi long < 2.
- Aset terkuat: tren > 0, mom48 > 0,004, mom12 > 0. Aset kedua (bukan
  terkuat, sudah ada ≥ 1 long, breadth ≥ 3): tren > 0,02, mom12 > 0,01,
  dan avgtrend > 0,03 dengan 3 aset siap-fitur.
- Blokir bila vol24 > 0,005 atau mom12 > 0,02.
- Ukuran: 35% bila tren > 0,02, selain itu 30%; 20% bila flips ≥ 4 atau
  loss streak ≥ 2. Ukuran dibatasi sisa kapasitas; di bawah 20% tidak entry.
- Posisi paksa: bila belum ada fill hingga langkah 200, buy 20% pada aset
  siap-fitur bervolatilitas terendah (fallback SOL), lalu sell pada langkah
  berikutnya.

## Add

Syarat umum: mom12 di (0,005; 0,04], vol24 ≤ 0,01, eksposur total + 25 ≤
batas efektif, langkah < 264.

- Add pertama (+25%): gain > 0,016.
- Add kedua (+25%): gain > 0,04, mom12 ≤ 0,01, peak gain > 0,05,
  giveback ≤ −0,008, dan umur posisi ≥ 76 langkah. Add kedua hanya membeli
  pullback kecil dari puncak yang sudah kuat, bukan mengejar lonjakan.

## Exit (urutan pertama yang cocok menang)

1. Gain ≤ −0,03 → exit keras.
2. Gain > 0,015 dan giveback ≤ −0,012 (gain > 0,05) atau −0,018 → exit lunak.
3. Close < slow_avg × 0,99 → exit lunak.
4. Umur posisi ≥ 160 langkah → exit lunak.
5. Drawdown ekuitas ≥ 0,02 → exit keras.
6. Langkah ≥ 276 → exit lunak.

Cooldown setelah exit: 24 langkah (keras + loss streak ≥ 2), 12 (keras),
4 (lunak). Drawdown ≥ 0,02 juga memasang cooldown global 24 langkah.
Loss streak diperbarui saat fill sell dengan membandingkan ekuitas terhadap
ekuitas saat entry terisi.

## Hasil terukur (practice)

- Saldo akhir: **1,071952 BTC**; F **1,084901**; D **1,194%**; **9 trades**.
- Keputusan practice: ETH buy20 @172, RAY buy20 @228, ETH add25 @232,
  RAY add25 @240, RAY sell @252, ETH add25 kedua @254, SOL buy28 @255,
  SOL sell @272, ETH sell @276.
