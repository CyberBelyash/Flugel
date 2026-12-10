import numpy as np
from PIL import Image


def image_to_binary_npy(
    input_path: str,
    output_npy: str,
    mode: str = "auto",
    threshold: int = 128,
    invert: bool = False,
) -> np.ndarray:
    """
    Конвертирует готовую картинку в бинарный .npy (0/1, uint8).

    Параметры:
        input_path  : путь к картинке (png/jpg/bmp/tiff/...)
        output_npy  : куда сохранить .npy
        mode        : "auto"   — определить автоматически
                      "gray"   — порог по яркости (threshold)
                      "binary" — картинка уже 0/255 (или 0/1), просто нормируем
                      "alpha"  — использовать альфа-канал как маску
        threshold   : порог для режима "gray" (0..255)
        invert      : инвертировать результат (0<->1)
    """
    img = Image.open(input_path)

    if mode == "auto":
        # Если есть альфа-канал и он не полностью непрозрачный — используем его
        if img.mode in ("RGBA", "LA") or (img.mode == "P" and "transparency" in img.info):
            arr_a = np.array(img.convert("RGBA"))[..., 3]
            if arr_a.min() < 255:
                mode = "alpha"
            else:
                mode = "gray"
        else:
            mode = "gray"

    if mode == "alpha":
        arr = np.array(img.convert("RGBA"))[..., 3]
        binary = (arr > 0).astype(np.uint8)

    elif mode == "binary":
        arr = np.array(img.convert("L"))
        # Уже бинарная: 0/255 или 0/1 -> приводим к 0/1
        binary = (arr > 0).astype(np.uint8)

    elif mode == "gray":
        arr = np.array(img.convert("L"))
        binary = (arr > threshold).astype(np.uint8)

    else:
        raise ValueError(f"Неизвестный mode: {mode}")

    if invert:
        binary = 1 - binary

    np.save(output_npy, binary)

    print(f"[OK] {input_path} -> {output_npy}")
    print(f"     shape={binary.shape}, dtype={binary.dtype}, mode={mode}")
    print(f"     единиц: {binary.sum()} / {binary.size} "
          f"({100 * binary.sum() / binary.size:.2f}%)")
    return binary


if __name__ == "__main__":
    # Пример использования
    binary = image_to_binary_npy(
        input_path="edges.png",       # ваша готовая картинка
        output_npy="edges_binary.npy",
        mode="auto",
        threshold=128,
        invert=False,
    )