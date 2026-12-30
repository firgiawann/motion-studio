# Contributing to motion-studio

motion-studio terbuka untuk kolaborator sukarela. Kalau kamu mau ikut memperbarui skill, preset, atau engine-nya, kamu sangat diterima.

## Cara berkontribusi

1. Fork repo ini, lalu buat branch baru dari `main`.
2. Kerjakan perubahanmu. Untuk skill, jaga `SKILL.md` tetap ramping (<=150 baris) dan taruh detail di `references/`.
3. Untuk preset atau pola visual baru, ikuti loop belajar repo ini: masuk sebagai `candidate` di `library/learned/`, lalu naik ke `learned` dan `promoted` setelah lolos gerbang kualitas.
4. Jalankan validasi dan QA yang ada sebelum membuka pull request.
5. Buka pull request ke `main` dengan penjelasan singkat: apa yang berubah, kenapa, dan bagaimana cara mengujinya.

## Aturan main

- **Aturan Rilis (Wajib):** Tidak ada rilis baru tanpa test end-to-end yang benar-benar merender MP4 nyata dan memverifikasinya dengan `ffprobe` (video codec, dimensi/FPS, stream audio, dan paritas durasi A/V). Test `dryRun: true` saja tidak cukup.
- Hormati lisensi MIT dan kredit upstream (`RajaskaJanuardani/motion-craft`, `kunchenguid/reav`, `heygen-com/hyperframes`).
- Jangan masukkan aset berhak cipta tanpa izin, termasuk musik, font berbayar, dan klip film.
- Perubahan besar, misalnya arsitektur atau engine baru, diskusikan dulu lewat issue supaya tidak kerja dua kali.
- Tulis commit dan PR dalam Bahasa Indonesia atau Inggris, dua-duanya diterima.

## Jadi kolaborator tetap

Kontributor yang PR-nya konsisten diterima akan diundang jadi collaborator dengan akses tulis. Mulai saja dari PR pertama, atau buka issue kalau mau kenalan dan tanya-tanya dulu.

Terima kasih sudah mau ikut membangun.
