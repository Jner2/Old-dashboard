#!/usr/bin/env python3
"""
Organize raw dataset into class-based folders for training.

Maps day/time folders to classes based on the 3-day capture plan:
  Day 1: EMPTY + NORMAL
  Day 2: WARNING + CRITICAL
  Day 3: OVERFLOW

Reads from: dataset_raw/<camera>/<day>/<time>/
Writes to:  dataset_cam1/<class>/  and  dataset_cam2/<class>/
"""

import os
import shutil
import sys

BASE = os.path.dirname(os.path.abspath(__file__))
RAW_DIR = os.path.join(BASE, 'dataset_raw')

CAMERA_MAP = {
    'Uniarch Uho-P1A-M3F4D (3MP PT Camera)': 'cam1',
    'A4Tech PK-910H': 'cam2',
}

DAY1_MAP = {
    'time(6am-8am)': 'EMPTY',
    'time(6-8am)': 'EMPTY',
    '6am-8am': 'EMPTY',
    '6-8am': 'EMPTY',
    'time 6-8am': 'EMPTY',

    'time(8-9am)': 'NORMAL',
    '8-9am': 'NORMAL',
    'time 8-9am': 'NORMAL',

    'time(11-12am)': 'EMPTY',
    'time(11-12pm)': 'EMPTY',
    '11-12am': 'EMPTY',
    '11-12pm': 'EMPTY',
    'time 11-12pm': 'EMPTY',

    'time(12-1pm)': 'NORMAL',
    '12-1pm': 'NORMAL',
    'time 12-1pm': 'NORMAL',

    'time(3-5pm)': 'NORMAL',
    '3-5pm': 'NORMAL',
    'time 3-5pm': 'NORMAL',

    'time(5-6pm)': 'EMPTY',
    '5-6pm': 'EMPTY',
    'time(6-7pm)': 'EMPTY',
    '6-7pm': 'EMPTY',

    'time(7-8pm)': 'NORMAL',
    '7-8pm': 'NORMAL',

    'time(8-9pm)': 'EMPTY',
    '8-9pm': 'EMPTY',

    'time(9-10pm)': 'NORMAL',
    '9-10pm': 'NORMAL',
}

DAY2_MAP = {
    'time(6-8am)': 'WARNING',
    '6-8am': 'WARNING',
    'time 6-8am': 'WARNING',
    'time(6am-8am)': 'WARNING',

    'time(8-9am)': 'CRITICAL',
    '8-9am': 'CRITICAL',
    'time 8-9am': 'CRITICAL',

    'time(11-12pm)': 'WARNING',
    '11-12pm': 'WARNING',
    'time 11-12pm': 'WARNING',
    'time(11-12am)': 'WARNING',

    'time(12-1pm)': 'CRITICAL',
    '12-1pm': 'CRITICAL',
    'time 12-1pm': 'CRITICAL',

    'time(3-5pm)': 'WARNING',
    '3-5pm': 'WARNING',
    'time 3-5pm': 'WARNING',

    'time(5-6pm)': 'CRITICAL',
    '5-6pm': 'CRITICAL',
    'time 5-6pm': 'CRITICAL',

    'time(8-9pm)': 'WARNING',
    '8-9pm': 'WARNING',

    'time(9-10pm)': 'CRITICAL',
    '9-10pm': 'CRITICAL',
}

DAY3_MAP = 'OVERFLOW'

DAY_CLASS_MAPS = {
    'day 1': DAY1_MAP,
    'day1': DAY1_MAP,
    'day 2': DAY2_MAP,
    'day2': DAY2_MAP,
    'day 3': DAY3_MAP,
    'day3': DAY3_MAP,
}


def organize():
    if not os.path.isdir(RAW_DIR):
        print(f'ERROR: Raw dataset not found at {RAW_DIR}')
        sys.exit(1)

    stats = {}

    for cam_folder in sorted(os.listdir(RAW_DIR)):
        cam_path = os.path.join(RAW_DIR, cam_folder)
        if not os.path.isdir(cam_path):
            continue

        cam_name = CAMERA_MAP.get(cam_folder)
        if not cam_name:
            print(f'SKIP: Unknown camera folder "{cam_folder}"')
            continue

        out_base = os.path.join(BASE, f'dataset_{cam_name}')
        for cls in ['EMPTY', 'NORMAL', 'WARNING', 'CRITICAL', 'OVERFLOW']:
            os.makedirs(os.path.join(out_base, cls), exist_ok=True)

        print(f'\n=== {cam_folder} -> dataset_{cam_name} ===')
        stats[cam_name] = {'EMPTY': 0, 'NORMAL': 0, 'WARNING': 0, 'CRITICAL': 0, 'OVERFLOW': 0}

        for day_folder in sorted(os.listdir(cam_path)):
            day_path = os.path.join(cam_path, day_folder)
            if not os.path.isdir(day_path):
                continue

            day_key = day_folder.lower().strip()
            class_map = DAY_CLASS_MAPS.get(day_key)
            if class_map is None:
                print(f'  SKIP: Unknown day folder "{day_folder}"')
                continue

            for time_folder in sorted(os.listdir(day_path)):
                time_path = os.path.join(day_path, time_folder)
                if not os.path.isdir(time_path):
                    continue

                if isinstance(class_map, str):
                    cls = class_map
                else:
                    time_key = time_folder.strip()
                    cls = class_map.get(time_key)
                    if cls is None:
                        time_lower = time_key.lower()
                        for k, v in class_map.items():
                            if k.lower() == time_lower:
                                cls = v
                                break
                    if cls is None:
                        print(f'  SKIP: {day_folder}/{time_folder} (no class mapping)')
                        continue

                images = [f for f in os.listdir(time_path) if f.lower().endswith(('.jpg', '.jpeg', '.png'))]
                if not images:
                    continue

                dst_dir = os.path.join(out_base, cls)
                copied = 0
                for img in images:
                    src = os.path.join(time_path, img)
                    safe_day = day_folder.replace(' ', '_')
                    safe_time = time_folder.replace(' ', '_').replace('(', '').replace(')', '')
                    dst_name = f'{safe_day}_{safe_time}_{img}'
                    dst = os.path.join(dst_dir, dst_name)
                    if not os.path.exists(dst):
                        shutil.copy2(src, dst)
                        copied += 1

                stats[cam_name][cls] += copied
                print(f'  {day_folder}/{time_folder} -> {cls}: {copied} images')

    print('\n' + '=' * 50)
    print('SUMMARY')
    print('=' * 50)
    for cam_name, counts in stats.items():
        total = sum(counts.values())
        print(f'\ndataset_{cam_name}:')
        for cls in ['EMPTY', 'NORMAL', 'WARNING', 'CRITICAL', 'OVERFLOW']:
            print(f'  {cls}: {counts[cls]} images')
        print(f'  TOTAL: {total} images')


if __name__ == '__main__':
    organize()
