import numpy as np
from PIL import Image
from scipy.signal import convolve2d

def jpg_to_binary_edges(input_path, output_path, threshold=100, use_sobel=True):
    """
    Преобразует JPG в бинарное изображение границ.
    
    Параметры:
        input_path: путь к входному JPG
        output_path: путь к выходному PNG (бинарному)
        threshold: порог для определения границы (пиксель > threshold -> 1)
        use_sobel: True - оператор Собеля, False - оператор Превитта
    """
    # 1. Загружаем изображение и переводим в оттенки серого
    img = Image.open(input_path).convert('L')
    gray = np.array(img, dtype=np.float64)
    
    # 2. Ядра свёртки
    if use_sobel:
        # Оператор Собеля
        Kx = np.array([[-1, 0, 1],
                       [-2, 0, 2],
                       [-1, 0, 1]], dtype=np.float64)
        Ky = np.array([[-1, -2, -1],
                       [ 0,  0,  0],
                       [ 1,  2,  1]], dtype=np.float64)
    else:
        # Оператор Превитта
        Kx = np.array([[-1, 0, 1],
                       [-1, 0, 1],
                       [-1, 0, 1]], dtype=np.float64)
        Ky = np.array([[-1, -1, -1],
                       [ 0,  0,  0],
                       [ 1,  1,  1]], dtype=np.float64)
    
    # 3. Математическая свёртка (свёртка, а не корреляция — ядра симметричны,
    #    поэтому результат идентичен, но для строгости используем 'same' + full)
    Gx = convolve2d(gray, Kx, mode='same', boundary='symm')
    Gy = convolve2d(gray, Ky, mode='same', boundary='symm')
    
    # 4. Магнитуда градиента (величина отклика на границу)
    magnitude = np.sqrt(Gx**2 + Gy**2)
    
    # 5. Нормируем в диапазон 0..255 (для наглядности)
    if magnitude.max() > 0:
        magnitude_norm = magnitude / magnitude.max() * 255.0
    else:
        magnitude_norm = magnitude
    
    # 6. Бинаризация: граница -> 1, иначе 0
    binary = (magnitude_norm > threshold).astype(np.uint8)
    
    # 7. Сохраняем результат
    # Для сохранения как 0/1 используем режим 'L' (0 или 255) 
    # или сохраняем как есть в режиме '1' — там значения 0/1.
    result = Image.fromarray(binary * 255, mode='L')
    result.save(output_path)
    
    # Дополнительно: сохраняем «чистую» бинарную матрицу 0/1
    np.save(output_path.replace('.png', '_binary.npy'), binary)
    
    print(f"Готово: {output_path}")
    print(f"Пикселей-границ: {binary.sum()} из {binary.size} "
          f"({100*binary.sum()/binary.size:.2f}%)")
    return binary


if __name__ == "__main__":
    binary = jpg_to_binary_edges(
        input_path=r"C:\Users\magika\Downloads\EU_Skandi_036-Fragment_4.jpg",
        output_path="edges.png",
        threshold=100,     # подберите под вашу картинку (0..255)
        use_sobel=True
    )