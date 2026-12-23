package mx.boviscale.campo;

import java.io.File;
import java.io.IOException;
import java.nio.file.Files;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.List;
import java.util.Random;

public final class TrainerTest {
    private static void require(boolean ok) {
        if (!ok) throw new AssertionError();
    }

    private static void invalid(Runnable task) {
        try {
            task.run();
            throw new AssertionError("Se esperaba un dato inválido.");
        } catch (IllegalArgumentException expected) {
            // Correcto.
        }
    }

    private static float[] vector(int seed) {
        Random rng = new Random(seed);
        float[] output = new float[Trainer.FEATURES];
        for (int i = 0; i < output.length; i++) output[i] = rng.nextFloat();
        Trainer.normalize(output);
        return output;
    }

    private static Trainer.Sample sample(int i) {
        return new Trainer.Sample("R-" + i, vector(i), vector(500+i), 330 + 18*i, 163 + 2*i);
    }

    private static void verifyValidation(List<Trainer.Sample> samples, Trainer.Model fitted) {
        // Validación independiente de la fórmula rápida. Volvemos a ajustar
        // el regresor por cada exclusión completa de ambas vistas del animal.
        double photoError = 0, tapeError = 0;
        int photoHits = 0, tapeHits = 0;
        for (int i = 0; i < samples.size(); i++) {
            List<Trainer.Sample> others = new ArrayList<>(samples);
            others.remove(i);
            Trainer.Model fold = Trainer.fit(others);
            require(!fold.contains("r-" + i));
            double actual = 330 + 18*i;
            double photos = Math.abs(fold.predict(vector(i), vector(500+i), 0) - actual);
            double tape = Math.abs(fold.predict(vector(i), vector(500+i), 163 + 2*i) - actual);
            if (photos <= .1 * actual + 1e-9) photoHits++;
            if (tape <= .1 * actual + 1e-9) tapeHits++;
            photoError += photos;
            tapeError += tape;
        }
        require(fitted.photos.hits == photoHits && fitted.tape.hits == tapeHits);
        require(Math.abs(fitted.photos.maeKg - photoError / fitted.n) < 1e-8);
        require(Math.abs(fitted.tape.maeKg - tapeError / fitted.girthN) < 1e-8);
    }

    public static void main(String[] args) throws Exception {
        List<Trainer.Sample> samples = new ArrayList<>();
        for (int i = 0; i < 12; i++) samples.add(sample(i));
        Trainer.Model fitted = Trainer.fit(samples);
        require(fitted.n == 12 && fitted.girthN == 12 && fitted.contains(" r-3 "));
        verifyValidation(samples, fitted);
        List<Trainer.Sample> few = new ArrayList<>(samples.subList(0, 4));
        invalid(() -> Trainer.fit(few));
        few.add(new Trainer.Sample("Nuevo", vector(300), null, 470, 0));
        Trainer.Model partial = Trainer.fit(few);
        require(partial.girthN == 4 && partial.tape == null);
        require(partial.predict(vector(2), null, 170) == Trainer.tapeBaseline(170));
        few.add(new Trainer.Sample(" R-0 ", vector(7), null, 450, 185));
        invalid(() -> Trainer.fit(few));
        few.set(5, new Trainer.Sample("R-55", vector(0), null, 450, 185));
        invalid(() -> Trainer.fit(few));
        invalid(() -> Trainer.tapeBaseline(Double.NaN));
        invalid(() -> Trainer.tapeBaseline(69));
        invalid(() -> new Trainer.Sample("", vector(0), null, 300, 180));
        invalid(() -> new Trainer.Sample("R", new float[1280], null, 300, 0));
        invalid(() -> new Trainer.Sample("R", vector(0), null, Double.NaN, 0));

        float[] input = vector(22);
        require(Arrays.equals(input, Trainer.unpack(Trainer.pack(input))));
        require(Trainer.unpack(Trainer.pack(null)) == null);
        invalid(() -> Trainer.unpack(new byte[19]));
        File file = File.createTempFile("boviscale", ".model");
        try {
            partial.save(file);
            require(Trainer.load(file).tape == null);
            fitted.save(file);
            Trainer.Model loaded = Trainer.load(file);
            require(loaded.n == fitted.n && loaded.contains("R-8"));
            require(loaded.photos.hits == fitted.photos.hits && loaded.tape.maeKg == fitted.tape.maeKg);
            require(loaded.predict(input, null, 180) == fitted.predict(input, null, 180));
            require(loaded.predict(input, vector(2), 0) == fitted.predict(input, vector(2), 0));
            Files.write(file.toPath(), new byte[]{1, 2, 3});
            try {
                Trainer.load(file);
                throw new AssertionError("Se esperaba rechazar un modelo truncado.");
            } catch (IOException expected) {
                // Correcto.
            }
        } finally {
            Files.deleteIfExists(file.toPath());
        }
        System.out.println("Trainer OK · validación por bovino, mediciones, serialización y recarga");
    }
}
