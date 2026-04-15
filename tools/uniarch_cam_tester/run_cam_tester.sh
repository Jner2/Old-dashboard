#!/usr/bin/env bash
cd /home/raspberrypi/uniarch_cam_test || exit 1
source venv/bin/activate
exec python3 uniarch_cam_tester.py
