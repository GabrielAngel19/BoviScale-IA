package mx.boviscale.campo;

import java.util.zip.CRC32;

/** Paridad con ImageOps.pad (Pillow 12.2.0) y perfil RGB de vision.py. */
public final class VisionTest {
    private static void compare(int width, int height, long expected) {
        int[] rgb = new int[width * height];
        for (int y = 0; y < height; y++) {
            for (int x = 0; x < width; x++) {
                int pixel = 0;
                for (int c = 0; c < 3; c++) pixel = pixel << 8 | (7*x + 13*y + 85*c + (x*y)%19) % 256;
                rgb[y * width + x] = pixel;
            }
        }
        float[] image = Vision.preprocess(rgb, width, height);
        float[] mean = {.485f, .456f, .406f};
        float[] std = {.229f, .224f, .225f};
        CRC32 crc = new CRC32();
        for (int i = 0; i < 224*224; i++) {
            for (int c = 0; c < 3; c++) {
                int pixel = Math.round((image[i + c*224*224] * std[c] + mean[c]) * 255);
                crc.update(pixel);
            }
        }
        if (crc.getValue() != expected) {
            throw new AssertionError(width + "x" + height + " RGB " + Long.toHexString(crc.getValue()));
        }
    }

    public static void main(String[] args) {
        compare(640, 480, 0x1cae9d91L);
        compare(375, 811, 0xd500bb24L);
        compare(1600, 899, 0xe1546305L);
        compare(125, 90, 0x289e94fcL);
        compare(223, 224, 0x26a82897L);
        compare(1, 20, 0xda77c24dL);
        System.out.println("Vision OK · paridad RGB en seis proporciones");
    }
}
