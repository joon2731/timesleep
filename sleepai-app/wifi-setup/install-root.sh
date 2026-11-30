#!/bin/sh
# sleep ai BLE Wi-Fi 설정 서비스를 systemd(root)로 등록한다. 라즈베리파이에서 실행:
#   sudo ./install-root.sh            Wi-Fi가 없을 때만 광고 (기본)
#   sudo ./install-root.sh always     Wi-Fi가 있어도 광고 (시연·시험)
# 먼저 이 폴더에서 python3 -m venv .venv && .venv/bin/pip install -r requirements.txt 를 실행해 둔다.
set -e
DIR=$(cd "$(dirname "$0")" && pwd)
MODE=${1:-auto}

# 라즈베리파이 OS 기본 상태에서 블루투스가 rfkill로 차단돼 있었다 (2026-12-01, sleep1)
rfkill unblock bluetooth
sleep 1
bluetoothctl power on || true

sed -e "s#/home/pi/timesleep/sleepai-app/wifi-setup#$DIR#g" -e "s#--mode auto#--mode $MODE#" \
  "$DIR/sleepai-wifi-setup.service" > /etc/systemd/system/sleepai-wifi-setup.service
systemctl daemon-reload
systemctl enable sleepai-wifi-setup
systemctl restart sleepai-wifi-setup
sleep 4
systemctl --no-pager --lines=8 status sleepai-wifi-setup
