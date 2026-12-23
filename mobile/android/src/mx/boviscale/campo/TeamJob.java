package mx.boviscale.campo;

import android.app.job.JobInfo;
import android.app.job.JobParameters;
import android.app.job.JobScheduler;
import android.app.job.JobService;
import android.content.ComponentName;
import android.content.Context;
import android.os.Handler;
import android.os.Looper;
import java.util.HashMap;
import java.util.List;
import java.util.Map;

/** Android conserva las tareas tras reiniciar. La cola de trabajo real vive en SQLite. */
public final class TeamJob extends JobService {
    private static final int SEND = 27201, RECOVER = 27202;
    private final Map<Integer, Thread> tasks = new HashMap<>();
    private final Handler main = new Handler(Looper.getMainLooper());

    private static JobInfo.Builder builder(Context app, int id) {
        return new JobInfo.Builder(id, new ComponentName(app, TeamJob.class))
                .setRequiredNetworkType(JobInfo.NETWORK_TYPE_ANY).setPersisted(true);
    }

    static boolean schedule(Context app, FieldStore store, boolean force) {
        try {
            List<FieldStore.Team> active = store.activeTeams();
            JobScheduler jobs = app.getSystemService(JobScheduler.class);
            if (active.isEmpty()) {
                jobs.cancel(SEND);
                jobs.cancel(RECOVER);
                return true;
            }
            // También cubre un cierre justo después del commit y antes de programar SEND.
            if (jobs.getPendingJob(RECOVER) == null) {
                jobs.schedule(builder(app, RECOVER).setPeriodic(60L * 60 * 1000).build());
            }
            for (FieldStore.Team team : active) {
                if (team.pending > 0 && (force || jobs.getPendingJob(SEND) == null)) {
                    return jobs.schedule(builder(app, SEND)
                            .setBackoffCriteria(30000, JobInfo.BACKOFF_POLICY_EXPONENTIAL).build())
                            == JobScheduler.RESULT_SUCCESS;
                }
            }
            return true;
        } catch (RuntimeException problem) {
            // Una restricción de Android nunca debe invalidar un pesaje confirmado localmente.
            return false;
        }
    }

    @Override public boolean onStartJob(JobParameters params) {
        int id = params.getJobId();
        Thread worker = new Thread(() -> {
            boolean retry;
            try { retry = TeamSync.drain(getApplicationContext()); }
            catch (RuntimeException error) { retry = true; }
            final boolean reschedule = id == SEND && retry;
            Thread current = Thread.currentThread();
            main.post(() -> {
                if (tasks.get(id) == current) {
                    tasks.remove(id);
                    jobFinished(params, reschedule);
                }
            });
        }, "campo-envio");
        tasks.put(id, worker);
        worker.start();
        return true;
    }

    @Override public boolean onStopJob(JobParameters params) {
        Thread worker = tasks.remove(params.getJobId());
        if (worker != null) worker.interrupt();
        return params.getJobId() == SEND;
    }
}
