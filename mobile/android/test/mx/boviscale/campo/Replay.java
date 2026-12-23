package mx.boviscale.campo;

import java.io.BufferedInputStream;
import java.io.DataInputStream;
import java.io.IOException;
import java.util.ArrayList;
import java.util.List;

/** Alimentado por evaluate_training.py. No necesita ni inicia Android. */
public final class Replay {
    private static float[] vector(DataInputStream in) throws IOException {
        byte[] data = new byte[Trainer.FEATURES * 4];
        in.readFully(data);
        return Trainer.unpack(data);
    }

    public static void main(String[] args) throws Exception {
        try (DataInputStream in = new DataInputStream(new BufferedInputStream(System.in))) {
            int runs = in.readInt();
            for (int r = 0; r < runs; r++) {
                int n = in.readInt(), test = in.readInt();
                List<Trainer.Sample> training = new ArrayList<>();
                for (int i = 0; i < n; i++) {
                    training.add(new Trainer.Sample("animal" + i, vector(in), vector(in),
                            in.readDouble(), in.readDouble()));
                }
                Trainer.Model model = Trainer.fit(training);
                for (int i = 0; i < test; i++) {
                    float[] first = vector(in), second = vector(in);
                    double cm = in.readDouble();
                    double photo = model.predict(first, second, 0);
                    double tape = cm == 0 ? Double.NaN : model.predict(first, second, cm);
                    System.out.println(photo + " " + tape);
                }
            }
        }
    }
}
