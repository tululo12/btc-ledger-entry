# Strategi V8-F1 — BTC Ledger Keeper v8

## Protokol

- Input: baris JSON per aset dari stdin, field `asset`, `open`, `close` (string integer pBTC per unit; harga = int/10^12). Aset berurutan ETH, SOL, RAY; 288 langkah per aset.
- Output: tepat satu baris JSON per baris input, lalu flush: `{"action":"hold"}`, `{"action":"buy","pct":N}`, atau `{"action":"sell","pct":100}`.
- Urutan per baris: terapkan fill pending aset itu di open baris ini, set last_close dan append close, lalu putuskan. Fill buy memakai fee 0,3% (spend×0,997/harga); fill sell mengembalikan qty×harga×0,997.

## Fitur (siap bila ≥162 close)

- trend = harga / rata-rata 162 close terakhir − 1
- mom48 = harga / close 48 langkah lalu − 1; mom12 = harga / close 12 langkah lalu − 1
- vol24 = simpangan baku populasi log-return 24 langkah terakhir (0 bila <8 return)
- flips = transisi tanda (close vs close 12 langkah lalu) pada jendela 48..13 langkah lalu
- slow2_trend = harga / rata-rata 192 close − 1 (bila ≥192 close)
- breadth = jumlah aset siap dengan trend>0 dan mom48>0; strongest = argmax(trend + 0,5×mom48); eff_cap = 99 bila breadth=3 dan avgtrend>0,02, selain itu 45

## Entry

- Normal (langkah < 272, di luar cooldown, fitur siap): aset terkuat, atau posisi kedua bila sudah ada 1 posisi, breadth=3, avgtrend>0,03, trend>0,02, mom12>0,01. Syarat: mom48>0,004, total expo < cap, posisi < 2. Blokir: vol24>0,005 atau mom12>0,02; posisi pertama juga diblokir bila aset siap <3 atau avgtrend ≤ −0,005.
- Ukuran: 35% bila trend>0,02 selain itu 30%; flips≥4 → 22%; loss streak≥2 → maks 20%; dipangkas ke sisa cap; minimum 20%.
- Force: bila fills=0 pada langkah ≥200 (<275), masuk 20% pada aset siap bervol24 terendah (default SOL), keluar paksa langkah berikutnya.

## Add (posisi berjalan)

- Ambang gain: >1,6% (add pertama), >4% (add kedua). Syarat: mom12 dalam (0,005; 0,04], vol24 ≤ 0,01, expo+25 ≤ cap, langkah < 264.
- Add kedua menambah empat gerbang pemenang terbukti: mom12 ≤ 0,01, peak gain > 5%, giveback ≤ −0,8%, umur posisi ≥ 76 langkah. Ukuran +25%.

## Exit (berurutan, yang pertama cocok menang)

1. gain ≤ −3% → hard
2. gain > 1,5% dan giveback ≤ −trail → soft; trail = 2,5% (posisi kedua), 1,2% (gain>5%), selain itu 1,8%
3. harga < slow_avg × 0,99 → soft
4. slow2_trend < −0,5% → hard
5. umur ≥ 60 langkah dan gain < 1% → soft (time-stop)
6. drawdown portofolio ≥ 2% → hard (+ cooldown drawdown 24 langkah)
7. langkah ≥ 276 → soft

Cooldown sesudah exit: hard 12 langkah (24 bila loss streak ≥2), soft 4 langkah.

## Hasil terukur

- Practice: **1,081841 BTC** (1081840917337 pBTC), 9 trades, 0 ditolak; +0,0099 atas v7 (1,071952 BTC); jarak di atas batas practice #3 ≈1,0608 melebar 0,0112 → 0,0210
- F 1,095242; D 1,224%
- Empat sumbu worst naik, nol turun: fee worst 0,9641→0,9749; sintetis worst 0,9709→0,9814; perturbasi worst 0,9709→0,9744; ekstra worst 0,9521→0,9557
- Guardrail 0/54; determinisme identik pada grade berulang
- Keputusan practice: ETH buy22 @172, RAY buy22 @228, ETH add25 @232, RAY add25 @240, RAY sell @252, ETH add25 @254, SOL buy27 @255, ETH sell @276, SOL sell @276
