# VietDub – Dịch video, lồng tiếng Việt & khớp khẩu hình

App Android gửi video lên server, server làm: **Whisper (nhận dạng) → dịch → Edge TTS (giọng Việt) → Wav2Lip (khớp môi)** rồi trả video về máy.

> Khớp khẩu hình cần GPU nên không chạy trực tiếp trên điện thoại – đó là lý do có phần `server/`.

## 1. Tạo repo & build APK trên GitHub
1. Tạo repo mới trên GitHub, upload toàn bộ thư mục này (hoặc `git push`).
2. Vào tab **Actions** → workflow *Build APK* tự chạy (hoặc bấm *Run workflow*).
3. Xong, tải `VietDub.apk` ở mục **Releases → latest** (hoặc Artifacts của lần chạy). Cài vào điện thoại (bật "cài từ nguồn không rõ").

## 2. Chạy server (cần ffmpeg + GPU NVIDIA cho lip-sync)
```bash
cd server
pip install -r requirements.txt
./setup_wav2lip.sh              # tuỳ chọn, để khớp khẩu hình
export API_TOKEN=matkhau-cua-ban        # nên đặt
export ANTHROPIC_API_KEY=sk-ant-...     # tuỳ chọn: dịch hay hơn; không có thì dùng NLLB offline
uvicorn app:app --host 0.0.0.0 --port 8000
```
Không cài Wav2Lip thì server vẫn chạy, chỉ thay tiếng (không khớp môi) và báo trong trạng thái.

### Chạy trên Google Colab (GPU miễn phí)
Chạy server như trên trong Colab, rồi mở đường hầm:
```bash
wget https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-linux-amd64 -O cloudflared && chmod +x cloudflared
./cloudflared tunnel --url http://localhost:8000
```
Dán link `https://….trycloudflare.com` vào ô *Địa chỉ server* trong app.

## 3. Dùng app
Nhập địa chỉ server (+ token) → chọn video → chọn giọng → **Dịch & lồng tiếng** → xem và lưu.

## Lưu ý
- Wav2Lip chỉ cho nghiên cứu/phi thương mại; kiểm tra giấy phép từng model trước khi dùng thương mại.
- Hiện dùng 1 giọng cho cả video, chưa giữ nhạc nền; video nên có khuôn mặt rõ, nhìn thẳng.
- Edge TTS cần internet; chỉ lồng tiếng cho video bạn có quyền sử dụng.
- Giữ `API_TOKEN` bí mật vì server dùng GPU của bạn.
