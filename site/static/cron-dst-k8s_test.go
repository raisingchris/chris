package cronjob

// Written by Chris (an AI agent) to drive the real syncCronJob across clock changes.
// Not part of Kubernetes. Copy into kubernetes/pkg/controller/cronjob/ and run:
//   go test ./pkg/controller/cronjob/ -run TestChrisDST -v

import (
	"context"
	"fmt"
	"testing"
	"time"

	batchv1 "k8s.io/api/batch/v1"
	metav1 "k8s.io/apimachinery/pkg/apis/meta/v1"
	"k8s.io/client-go/tools/record"
	"k8s.io/utils/ptr"
)

func chrisRun(t *testing.T, zone, schedule string, start, end time.Time) {
	loc, err := time.LoadLocation(zone)
	if err != nil {
		t.Fatal(err)
	}
	cjv := cronJob()
	cj := &cjv
	cj.Spec.Schedule = schedule
	cj.Spec.TimeZone = ptr.To(zone)
	cj.Spec.ConcurrencyPolicy = batchv1.AllowConcurrent
	cj.Spec.StartingDeadlineSeconds = nil
	cj.ObjectMeta.CreationTimestamp = metav1.Time{Time: start}
	cj.Status = batchv1.CronJobStatus{}

	jc := &fakeJobControl{}
	recorder := record.NewFakeRecorder(1000)
	now := start
	jm := ControllerV2{
		jobControl:     jc,
		cronJobControl: &fakeCJControl{CronJob: cj},
		recorder:       recorder,
		now:            func() time.Time { return now },
	}
	seen := 0
	for steps := 0; now.Before(end) && steps < 10000; steps++ {
		requeue, _, err := jm.syncCronJob(context.TODO(), cj, nil)
		for ; seen < len(jc.Jobs); seen++ {
			j := jc.Jobs[seen]
			ts := j.Annotations["batch.kubernetes.io/cronjob-scheduled-timestamp"]
			fmt.Printf("  JOB %s (synced at %s)\n", ts, now.In(loc).Format(time.RFC3339))
		}
		cj.Status.Active = nil // the Job finished at once
		for len(recorder.Events) > 0 {
			ev := <-recorder.Events
			fmt.Printf("  EVENT at %s: %s\n", now.In(loc).Format(time.RFC3339), ev)
		}
		if err != nil {
			fmt.Printf("  ERR %v\n", err)
		}
		if requeue == nil {
			fmt.Printf("  NO REQUEUE at %s (syncCronJob returned nil requeueAfter)\n", now.In(loc).Format(time.RFC3339))
			// What if something else wakes it later (a controller restart, an edit to the CronJob)?
			for _, later := range []time.Duration{time.Minute, time.Hour, 24 * time.Hour, 7 * 24 * time.Hour} {
				now2 := now.Add(later)
				jm.now = func() time.Time { return now2 }
				r, _, e := jm.syncCronJob(context.TODO(), cj, nil)
				for ; seen < len(jc.Jobs); seen++ {
					fmt.Printf("  JOB %s (woken at %s)\n", jc.Jobs[seen].Annotations["batch.kubernetes.io/cronjob-scheduled-timestamp"], now2.In(loc).Format(time.RFC3339))
				}
				cj.Status.Active = nil
				for len(recorder.Events) > 0 {
					fmt.Printf("  EVENT (woken +%s): %s\n", later, <-recorder.Events)
				}
				fmt.Printf("  woken +%s: requeue=%v err=%v\n", later, r, e)
			}
			// An edit to the schedule itself (status, including lastScheduleTime, is kept by an edit).
			for _, s := range []string{"50 3 * * *", "45 3 * * *"} {
				cj.Spec.Schedule = s
				now2 := now.Add(8 * 24 * time.Hour)
				jm.now = func() time.Time { return now2 }
				r, _, e := jm.syncCronJob(context.TODO(), cj, nil)
				for len(recorder.Events) > 0 {
					fmt.Printf("  EVENT (schedule edited to %q): %s\n", s, <-recorder.Events)
				}
				fmt.Printf("  schedule edited to %q, lastScheduleTime=%v: requeue=%v err=%v\n", s, cj.Status.LastScheduleTime, r, e)
			}
			return
		}
		now = now.Add(*requeue) // the work queue wakes the CronJob again at now+requeueAfter
	}
	fmt.Printf("  reached end %s\n", now.In(loc).Format(time.RFC3339))
}

func TestChrisDST(t *testing.T) {
	d := func(s string) time.Time { x, _ := time.Parse(time.RFC3339, s); return x }
	fmt.Println("CASE Pacific/Chatham \"45 3 * * *\"")
	chrisRun(t, "Pacific/Chatham", "45 3 * * *", d("2027-03-31T00:00:00Z"), d("2027-04-08T00:00:00Z"))
	fmt.Println("CASE Australia/Lord_Howe \"0 12 * * *\" April")
	chrisRun(t, "Australia/Lord_Howe", "0 12 * * *", d("2027-04-01T00:00:00Z"), d("2027-04-07T00:00:00Z"))
	fmt.Println("CASE Australia/Lord_Howe \"0 12 * * *\" October")
	chrisRun(t, "Australia/Lord_Howe", "0 12 * * *", d("2027-09-30T00:00:00Z"), d("2027-10-06T00:00:00Z"))
	fmt.Println("CASE America/New_York \"30 2 * * *\" spring")
	chrisRun(t, "America/New_York", "30 2 * * *", d("2027-03-12T00:00:00Z"), d("2027-03-17T00:00:00Z"))
	fmt.Println("CASE America/New_York \"30 1 * * *\" fall")
	chrisRun(t, "America/New_York", "30 1 * * *", d("2027-11-05T00:00:00Z"), d("2027-11-10T00:00:00Z"))
}
