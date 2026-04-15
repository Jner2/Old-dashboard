#!/usr/bin/env python3
"""
Train a TFLite pool water level classification model using MobileNetV2.

Usage:
  python train_pool_model.py --dataset <path_to_dataset> --output <model_name>

Examples:
  python train_pool_model.py --dataset "D:\\Program\\pool_training\\cam1" --output pool_model_cam1
  python train_pool_model.py --dataset "D:\\Program\\pool_training\\cam2" --output pool_model_cam2

The dataset folder must contain subfolders named after classes:
  dataset/
    EMPTY/
    NORMAL/
    WARNING/
    CRITICAL/
    OVERFLOW/
"""

import argparse
import os
import sys

import numpy as np

os.environ['TF_CPP_MIN_LOG_LEVEL'] = '2'

import tensorflow as tf

gpus = tf.config.list_physical_devices('GPU')
if gpus:
    for gpu in gpus:
        tf.config.experimental.set_memory_growth(gpu, True)
    print(f'GPU enabled: {[g.name for g in gpus]}')
from tensorflow import keras
from tensorflow.keras import layers
from tensorflow.keras.applications import MobileNetV2

IMG_SIZE = 224
BATCH_SIZE = 32
EPOCHS = 20
CLASS_NAMES = ['EMPTY', 'NORMAL', 'WARNING', 'CRITICAL', 'OVERFLOW']


def load_dataset(dataset_dir: str):
    """Load and split dataset into train/validation sets."""
    train_ds = keras.utils.image_dataset_from_directory(
        dataset_dir,
        validation_split=0.2,
        subset='training',
        seed=42,
        image_size=(IMG_SIZE, IMG_SIZE),
        batch_size=BATCH_SIZE,
        label_mode='categorical',
        class_names=CLASS_NAMES,
    )

    val_ds = keras.utils.image_dataset_from_directory(
        dataset_dir,
        validation_split=0.2,
        subset='validation',
        seed=42,
        image_size=(IMG_SIZE, IMG_SIZE),
        batch_size=BATCH_SIZE,
        label_mode='categorical',
        class_names=CLASS_NAMES,
    )

    return train_ds, val_ds


def build_model(num_classes: int):
    """Build MobileNetV2-based classification model."""
    base_model = MobileNetV2(
        input_shape=(IMG_SIZE, IMG_SIZE, 3),
        include_top=False,
        weights='imagenet',
    )
    base_model.trainable = False

    data_augmentation = keras.Sequential([
        layers.RandomContrast(factor=0.2),
        layers.RandomRotation(factor=0.05),
        layers.RandomZoom(height_factor=0.1),
        layers.RandomFlip('horizontal'),
    ])

    inputs = keras.Input(shape=(IMG_SIZE, IMG_SIZE, 3))
    x = data_augmentation(inputs)
    x = keras.applications.mobilenet_v2.preprocess_input(x)
    x = base_model(x, training=False)
    x = layers.GlobalAveragePooling2D()(x)
    x = layers.Dropout(0.3)(x)
    x = layers.Dense(64, activation='relu')(x)
    x = layers.Dropout(0.2)(x)
    outputs = layers.Dense(num_classes, activation='softmax')(x)

    model = keras.Model(inputs, outputs)
    return model, base_model


def fine_tune_model(model, base_model, train_ds, val_ds):
    """Unfreeze top layers and fine-tune with lower learning rate."""
    base_model.trainable = True
    for layer in base_model.layers[:-30]:
        layer.trainable = False

    model.compile(
        optimizer=keras.optimizers.Adam(learning_rate=1e-5),
        loss='categorical_crossentropy',
        metrics=['accuracy'],
    )

    fine_tune_epochs = 10
    print(f'\n--- Fine-tuning (top 30 layers) for {fine_tune_epochs} epochs ---')

    history = model.fit(
        train_ds,
        validation_data=val_ds,
        epochs=fine_tune_epochs,
        callbacks=[
            keras.callbacks.EarlyStopping(
                monitor='val_accuracy',
                patience=4,
                restore_best_weights=True,
            ),
        ],
    )
    return history


def export_tflite(model, output_name: str):
    """Export model to TFLite format."""
    converter = tf.lite.TFLiteConverter.from_keras_model(model)
    converter.optimizations = [tf.lite.Optimize.DEFAULT]
    tflite_model = converter.convert()

    tflite_path = f'{output_name}.tflite'
    with open(tflite_path, 'wb') as f:
        f.write(tflite_model)
    print(f'\nTFLite model saved: {tflite_path} ({len(tflite_model) / 1024 / 1024:.1f} MB)')
    return tflite_path


def export_labels(output_name: str):
    """Write labels file compatible with the existing app."""
    labels_path = 'pool_labels.txt'
    with open(labels_path, 'w', encoding='utf-8') as f:
        for i, name in enumerate(CLASS_NAMES):
            f.write(f'{i} {name}\n')
    print(f'Labels saved: {labels_path}')
    return labels_path


def print_confusion_matrix(model, val_ds):
    """Print confusion matrix and per-class metrics."""
    y_true = []
    y_pred = []

    for images, labels in val_ds:
        preds = model.predict(images, verbose=0)
        y_true.extend(np.argmax(labels.numpy(), axis=1))
        y_pred.extend(np.argmax(preds, axis=1))

    y_true = np.array(y_true)
    y_pred = np.array(y_pred)

    num_classes = len(CLASS_NAMES)
    matrix = np.zeros((num_classes, num_classes), dtype=int)
    for t, p in zip(y_true, y_pred):
        matrix[t][p] += 1

    print('\n' + '=' * 60)
    print('CONFUSION MATRIX')
    print('=' * 60)

    label = "Actual \\ Pred"
    header = f'{label:<14}'
    for name in CLASS_NAMES:
        header += f'{name:>10}'
    print(header)
    print('-' * (14 + 10 * num_classes))

    for i, name in enumerate(CLASS_NAMES):
        row = f'{name:<14}'
        for j in range(num_classes):
            row += f'{matrix[i][j]:>10}'
        print(row)

    print('\n' + '-' * 60)
    print(f'{"Class":<12} {"Precision":>10} {"Recall":>10} {"F1-Score":>10} {"Support":>10}')
    print('-' * 60)

    for i, name in enumerate(CLASS_NAMES):
        tp = matrix[i][i]
        fp = matrix[:, i].sum() - tp
        fn = matrix[i, :].sum() - tp
        precision = tp / max(1, tp + fp)
        recall = tp / max(1, tp + fn)
        f1 = 2 * precision * recall / max(1e-8, precision + recall)
        support = matrix[i, :].sum()
        print(f'{name:<12} {precision:>10.3f} {recall:>10.3f} {f1:>10.3f} {support:>10}')

    accuracy = np.sum(np.diag(matrix)) / max(1, np.sum(matrix))
    print(f'\nOverall accuracy: {accuracy:.4f} ({accuracy * 100:.1f}%)')
    print('=' * 60)

    return accuracy


def main():
    parser = argparse.ArgumentParser(description='Train pool water level TFLite model')
    parser.add_argument('--dataset', required=True, help='Path to dataset folder with class subfolders')
    parser.add_argument('--output', default='pool_model', help='Output model name (without extension)')
    parser.add_argument('--epochs', type=int, default=EPOCHS, help='Training epochs (default: 20)')
    args = parser.parse_args()

    if not os.path.isdir(args.dataset):
        print(f'ERROR: Dataset directory not found: {args.dataset}')
        sys.exit(1)

    found_classes = sorted([d for d in os.listdir(args.dataset)
                            if os.path.isdir(os.path.join(args.dataset, d)) and d in CLASS_NAMES])
    print(f'Dataset: {args.dataset}')
    print(f'Found classes: {found_classes}')

    for cls in CLASS_NAMES:
        cls_dir = os.path.join(args.dataset, cls)
        if os.path.isdir(cls_dir):
            count = len([f for f in os.listdir(cls_dir) if f.lower().endswith(('.jpg', '.jpeg', '.png'))])
            print(f'  {cls}: {count} images')
        else:
            print(f'  {cls}: MISSING (create folder and add images)')

    if len(found_classes) < 2:
        print('\nERROR: Need at least 2 classes with images to train.')
        sys.exit(1)

    print(f'\nLoading dataset...')
    train_ds, val_ds = load_dataset(args.dataset)

    train_ds = train_ds.prefetch(tf.data.AUTOTUNE)
    val_ds = val_ds.prefetch(tf.data.AUTOTUNE)

    print(f'Building MobileNetV2 model (input: {IMG_SIZE}x{IMG_SIZE}, classes: {len(CLASS_NAMES)})...')
    model, base_model = build_model(len(CLASS_NAMES))

    model.compile(
        optimizer=keras.optimizers.Adam(learning_rate=1e-3),
        loss='categorical_crossentropy',
        metrics=['accuracy'],
    )

    print(f'\n--- Training (frozen backbone) for {args.epochs} epochs ---')
    model.fit(
        train_ds,
        validation_data=val_ds,
        epochs=args.epochs,
        callbacks=[
            keras.callbacks.EarlyStopping(
                monitor='val_accuracy',
                patience=5,
                restore_best_weights=True,
            ),
        ],
    )

    fine_tune_model(model, base_model, train_ds, val_ds)

    accuracy = print_confusion_matrix(model, val_ds)

    tflite_path = export_tflite(model, args.output)
    labels_path = export_labels(args.output)

    print(f'\n{"=" * 60}')
    print(f'TRAINING COMPLETE')
    print(f'{"=" * 60}')
    print(f'Model:    {tflite_path}')
    print(f'Labels:   {labels_path}')
    print(f'Accuracy: {accuracy * 100:.1f}%')

    if accuracy >= 0.90:
        print(f'STATUS:   READY TO DEPLOY')
    else:
        print(f'STATUS:   ACCURACY BELOW 90% — consider adding more training data')

    print(f'\nDeploy to Pi:')
    print(f'  scp {tflite_path} raspberrypi@169.254.10.227:/home/raspberrypi/riverlevel_dev/')
    print(f'  scp {labels_path} raspberrypi@169.254.10.227:/home/raspberrypi/riverlevel_dev/')


if __name__ == '__main__':
    main()
