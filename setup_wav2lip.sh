#!/usr/bin/env bash
# Cài Wav2Lip (khớp khẩu hình). Chạy trong thư mục server/
set -e
[ -d Wav2Lip ] || git clone https://github.com/Rudrabha/Wav2Lip.git
mkdir -p Wav2Lip/checkpoints
wget -nc https://www.adrianbulat.com/downloads/python-fan/s3fd-619a316812.pth \
     -O Wav2Lip/face_detection/detection/sfd/s3fd.pth || true
cat <<MSG

Còn 2 việc làm tay:
1) Tải checkpoint wav2lip_gan.pth (link trong README của repo Rudrabha/Wav2Lip)
   và đặt vào: server/Wav2Lip/checkpoints/wav2lip_gan.pth
2) Wav2Lip cần thư viện cũ. Nên tạo môi trường Python riêng (3.8-3.10):
     python3.9 -m venv w2l-env && w2l-env/bin/pip install -r Wav2Lip/requirements.txt
   rồi chạy server với:  export WAV2LIP_PYTHON=\$PWD/w2l-env/bin/python
MSG
