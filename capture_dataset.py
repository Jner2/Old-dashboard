#!/usr/bin/env python3
"""
Capture dataset images from USB or RTSP cameras for pool model training.

Usage:
  python3 capture_dataset.py <CLASS> <MODE> <SOURCE> [--day DAY] [--time TIME]

Arguments:
  CLASS   : EMPTY, NORMAL, WARNING, CRITICAL, or OVERFLOW
  MODE    : usb or rtsp
  SOURCE  : device index (for usb) or RTSP URL (for rtsp)
  --day   : Day label (e.g. day1, day2, day3)
  --time  : Time slot label (e.g. 6am, 12pm, 8pm)

Examples:
  python3 capture_dataset.py NORMAL usb 0 --day day1 --time 6am
  python3 capture_dataset.py WARNING rtsp "rtsp://user:pass@192.168.1.13:554/media/video1" --day day2 --time 12pm

Folder structure produced:
  dataset_cam1/                          <- Uniarch RTSP (Camera 1)
    day1/
      6am_EMPTY/
      8am_NORMAL/
      ...
    day2/
    day3/
    EMPTY/                               <- flattened for training (created by --flatten)
    NORMAL/
    ...
  dataset_cam2/                          <- A4Tech USB (Camera 2)
    day1/
    day2/
    day3/
    EMPTY/
    NORMAL/
    ...

Flatten for training (run after all captures are done):
  python3 capture_dataset.py --flatten cam1
  python3 capture_dataset.py --flatten cam2
"""

import cv2
import os
import shutil
import sys
import time

VALID_CLASSES = {'EMPTY', 'NORMAL', 'WARNING', 'CRITICAL', 'OVERFLOW'}


def flatten_dataset(cam_name: str):
    """Copy all images from day/time subfolders into flat class folders for training."""
    base = f'dataset_{cam_name}'
    if not os.path.isdir(base):
        print(f'ERROR: Directory not found: {base}')
        sys.exit(1)

    for cls in VALID_CLASSES:
        flat_dir = os.path.join(base, cls)
        os.makedirs(flat_dir, exist_ok=True)

    copied = 0
    for day_dir in sorted(os.listdir(base)):
        day_path = os.path.join(base, day_dir)
        if not os.path.isdir(day_path) or day_dir in VALID_CLASSES:
            continue
        for time_cls_dir in sorted(os.listdir(day_path)):
            time_cls_path = os.path.join(day_path, time_cls_dir)
            if not os.path.isdir(time_cls_path):
                continue
            cls = time_cls_dir.split('_')[-1].upper()
            if cls not in VALID_CLASSES:
                cls = time_cls_dir.upper()
            if cls not in VALID_CLASSES:
                print(f'  SKIP: {time_cls_path} (class "{cls}" not recognized)')
                continue
            flat_dir = os.path.join(base, cls)
            for img_file in os.listdir(time_cls_path):
                if not img_file.lower().endswith(('.jpg', '.jpeg', '.png')):
                    continue
                src = os.path.join(time_cls_path, img_file)
                prefix = f'{day_dir}_{time_cls_dir}'
                dst_name = f'{prefix}_{img_file}' if not img_file.startswith(prefix) else img_file
                dst = os.path.join(flat_dir, dst_name)
                if not os.path.exists(dst):
                    shutil.copy2(src, dst)
                    copied += 1

    print(f'\nFlatten complete for dataset_{cam_name}:')
    for cls in sorted(VALID_CLASSES):
        flat_dir = os.path.join(base, cls)
        count = len([f for f in os.listdir(flat_dir) if f.lower().endswith(('.jpg', '.jpeg', '.png'))]) if os.path.isdir(flat_dir) else 0
        print(f'  {cls}: {count} images')
    print(f'Total copied: {copied} new images')


def parse_args():
    args = {
        'label': 'NORMAL',
        'mode': 'usb',
        'source': '0',
        'day': '',
        'time': '',
        'flatten': '',
    }
    positional = []
    i = 1
    while i < len(sys.argv):
        arg = sys.argv[i]
        if arg == '--day' and i + 1 < len(sys.argv):
            args['day'] = sys.argv[i + 1]
            i += 2
        elif arg == '--time' and i + 1 < len(sys.argv):
            args['time'] = sys.argv[i + 1]
            i += 2
        elif arg == '--flatten' and i + 1 < len(sys.argv):
            args['flatten'] = sys.argv[i + 1]
            i += 2
        else:
            positional.append(arg)
            i += 1

    if positional:
        args['label'] = positional[0].upper()
    if len(positional) > 1:
        args['mode'] = positional[1].lower()
    if len(positional) > 2:
        args['source'] = positional[2]

    return args


def main():
    args = parse_args()

    if args['flatten']:
        flatten_dataset(args['flatten'])
        return

    label = args['label']
    mode = args['mode']
    source = args['source']
    day = args['day']
    time_slot = args['time']

    if label not in VALID_CLASSES:
        print(f'ERROR: Invalid class "{label}". Must be one of: {", ".join(sorted(VALID_CLASSES))}')
        sys.exit(1)

    if mode == 'rtsp':
        cam_name = 'cam1'
        print(f'[cam1] Opening RTSP stream: {source}')
        cap = cv2.VideoCapture(source)
    else:
        cam_name = 'cam2'
        device_idx = int(source)
        print(f'[cam2] Opening USB camera /dev/video{device_idx}')
        cap = cv2.VideoCapture(device_idx)
        cap.set(cv2.CAP_PROP_FRAME_WIDTH, 1920)
        cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 1080)

    if not cap.isOpened():
        print(f'ERROR: Could not open camera ({mode}: {source})')
        sys.exit(1)

    ret, test_frame = cap.read()
    res_label = 'unknown'
    if ret and test_frame is not None:
        actual_h, actual_w = test_frame.shape[:2]
        res_label = f'{actual_w}x{actual_h}'
        print(f'[{cam_name}] Actual resolution: {res_label}')
    else:
        print('WARNING: Could not read test frame, camera may not be ready')

    if day and time_slot:
        folder_name = f'{time_slot}_{label}'
        output_dir = os.path.join(f'dataset_{cam_name}', day, folder_name)
    elif day:
        output_dir = os.path.join(f'dataset_{cam_name}', day, label)
    else:
        output_dir = os.path.join(f'dataset_{cam_name}', label)

    os.makedirs(output_dir, exist_ok=True)

    existing = [f for f in os.listdir(output_dir) if f.lower().endswith(('.jpg', '.jpeg', '.png'))]
    count = len(existing)

    day_info = f', {day}' if day else ''
    time_info = f' {time_slot}' if time_slot else ''
    print(f'[{cam_name}] Capturing "{label}" ({res_label}{day_info}{time_info}) -> {output_dir}/')
    print(f'[{cam_name}] Starting from image #{count} ({count} existing images found)')
    print(f'[{cam_name}] Press Ctrl+C to stop.\n')

    try:
        while True:
            ret, frame = cap.read()
            if ret and frame is not None:
                path = os.path.join(output_dir, f'{label}_{count:05d}.jpg')
                cv2.imwrite(path, frame, [int(cv2.IMWRITE_JPEG_QUALITY), 95])
                count += 1
                print(f'  [{cam_name}] Saved {count} images', end='\r')
            else:
                print(f'  [{cam_name}] Frame read failed, retrying...', end='\r')
            time.sleep(0.5)
    except KeyboardInterrupt:
        print(f'\n\n[{cam_name}] Done. Saved {count} images to {output_dir}/')
    finally:
        cap.release()


if __name__ == '__main__':
    main()
